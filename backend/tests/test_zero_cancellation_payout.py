"""Zero Cancellation — Product C, Increment 3D: payout reservation, dispatch
protection, airline-target protection, payout lifecycle and reversal.

NO REAL PROVIDER IS EVER CALLED (a fake Gateway stands in). SQLite in memory for
the lifecycle/guard logic; the two-session row-lock concurrency acceptance runs
on PostgreSQL in tests/zc_payout_concurrency_check.py. The authoritative
covered-loss recompute (``calculate_benefit``, proven in 3B) is monkeypatched to
a deterministic 'valid' outcome so these tests exercise the RESERVATION and
DISPATCH mechanics, not the benefit engine.
"""
from __future__ import annotations

import datetime as dt
import decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models_customer import (
    Base,
    Customer,
    CustomerAdminAuditLog,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerCancellationRequest,
    CustomerHotelBooking,
    CustomerHotelBookingPayment,
    CustomerPackageBooking,
    CustomerPackageBookingPayment,
    CustomerPaymentStatus,
    CustomerRefundAttempt,
    CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from app.services import customer_refund_service as svc
from app.services import payments as payment_providers
from app.services import zero_cancellation_admin_service as admin_svc
from app.services import zero_cancellation_claim_service as claim_svc
from app.services.payments import base as P
from app.services.zero_cancellation_claim_service import ZeroCancellationClaimError
from tests.conftest import _next_id


def _tables():
    return [
        Customer.__table__,
        CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerCancellationRequest.__table__, CustomerRefundAttempt.__table__,
        CustomerAdminAuditLog.__table__,
        CustomerZeroCancellationProtection.__table__, CustomerZeroCancellationClaim.__table__,
    ]


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=_tables())
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    # Approval always required (maker-checker on the money movement): initiate
    # creates a PENDING attempt; a different checker dispatches via authorize.
    monkeypatch.setattr(settings, "refund_approval_threshold_minor", 0)
    monkeypatch.setattr(settings, "refund_reconcile_min_age_seconds", 0)
    monkeypatch.setattr(settings, "refund_stale_hours", 24)


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code=f"CUST-ZCP-{_next_id()}",
                 full_name="ZC Payout", email=f"zcp{_next_id()}@example.test", mobile="9000000555")
    db.add(c)
    db.flush()
    return c


def _now():
    return dt.datetime.now(dt.timezone.utc)


class Gateway:
    def __init__(self, name="razorpay", mode="ok"):
        self.name = name
        self.mode = mode
        self.calls = []
        self.by_key = {}

    def refund(self, *, provider_payment_id, amount_minor, idempotency_key, notes=None):
        self.calls.append({"amount": amount_minor, "key": idempotency_key})
        if idempotency_key in self.by_key:
            return self.by_key[idempotency_key]
        if self.mode == "refuse":
            e = P.PaymentFailed("refused")
            e.definitive = True
            raise e
        status = P.PROCESSING if self.mode == "pending" else P.REFUNDED
        r = P.ProviderRefund(
            provider_refund_id=f"rfnd_{len(self.by_key)+1:04d}", status=status,
            provider_status="processed" if status == P.REFUNDED else "pending",
            amount_minor=amount_minor, currency="INR", raw={"id": "x"},
            request_ref=idempotency_key, provider_payment_id=provider_payment_id)
        self.by_key[idempotency_key] = r
        return r

    def fetch_refund(self, *, provider_payment_id, provider_refund_id=None, idempotency_key=None):
        for r in self.by_key.values():
            if (provider_refund_id and r.provider_refund_id == provider_refund_id) or \
               (idempotency_key and r.request_ref == idempotency_key):
                return r
        return None


@pytest.fixture()
def gateway(monkeypatch):
    gw = Gateway()
    monkeypatch.setattr(payment_providers, "get_provider_named", lambda name: gw)
    return gw


def _admin(user_id, *perms):
    return SimpleNamespace(user_id=user_id, role=None, merchant_role=None, permissions=list(perms))


EXEC = "refund.execute"
AUTH = "refund.authorize"


def _patch_benefit(monkeypatch, benefit):
    def _calc(db, prot, cxl, reason_code=None):
        return {"outcome": "valid", "reason": None, "currency": prot.currency or "INR",
                "covered_loss_minor": max(benefit, 1), "gross_benefit_minor": benefit,
                "max_benefit_minor": int(prot.max_benefit_minor or 0),
                "remaining_refundable_minor": None, "airline_committed_minor": None,
                "airline_outstanding_minor": None, "zc_headroom_minor": None,
                "final_benefit_minor": benefit}
    monkeypatch.setattr(claim_svc, "calculate_benefit", _calc)


def _booking(db, customer, *, ref, total="10000.00"):
    b = CustomerBooking(customer_booking_id=_next_id(), booking_ref=ref, customer_id=customer.customer_id,
                        product_type="flight", status="confirmed", journey_type="one_way",
                        base_fare=decimal.Decimal("9000"), taxes=decimal.Decimal("1000"),
                        total_amount=decimal.Decimal(total), currency="INR",
                        travel_date=dt.date.today() + dt.timedelta(days=30))
    db.add(b)
    db.flush()
    return b


def _captured(db, booking, *, amount="10000.00"):
    p = CustomerBookingPayment(customer_booking_payment_id=_next_id(),
                               customer_booking_id=booking.customer_booking_id, method="gateway",
                               status=CustomerPaymentStatus.CAPTURED.value, amount=decimal.Decimal(amount),
                               currency="INR", provider="razorpay",
                               provider_order_id=f"o_{_next_id()}", provider_payment_id=f"p_{_next_id()}")
    db.add(p)
    db.flush()
    return p


def _protection(db, customer, booking, *, mode="live", status="active"):
    p = CustomerZeroCancellationProtection(
        protection_id=_next_id(), protection_ref=f"JZC-{_next_id():06d}",
        customer_id=customer.customer_id, booking_ref=booking.booking_ref, product="flight",
        purchase_mode=mode, purchase_fee_minor=49900, currency="INR", purchase_status=status,
        fee_provider=mode, benefit_rate_pct=decimal.Decimal("80"), max_benefit_minor=500000,
        original_booking_value_minor=1000000,
        coverage_snapshot={"benefit_rate_pct": "80", "covered_reasons": ["medical"], "excluded_reasons": []},
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=72))
    db.add(p)
    db.flush()
    return p


def _cancellation(db, customer, booking, *, status="approved", refund_amount="7000.00", ref=None):
    c = CustomerCancellationRequest(
        cancellation_id=_next_id(), cancellation_ref=ref or f"CXL-{_next_id():06d}",
        customer_id=customer.customer_id, product="flight", booking_ref=booking.booking_ref,
        status=status, refund_amount=(decimal.Decimal(refund_amount) if refund_amount is not None else None))
    db.add(c)
    db.flush()
    return c


def _claim(db, customer, prot, cxl, *, status="approved", benefit=240000, reviewed_by=1, approved_by=2):
    c = CustomerZeroCancellationClaim(
        claim_id=_next_id(), claim_ref=f"JZCC-{_next_id():06d}", protection_id=prot.protection_id,
        customer_id=customer.customer_id, cancellation_ref=cxl.cancellation_ref, status=status,
        cancellation_reason="medical", covered_loss_minor=300000, requested_benefit_minor=benefit,
        benefit_minor=benefit, cap_minor=500000, currency="INR",
        reviewed_by_user_id=reviewed_by, reviewed_at=_now(),
        approved_by_user_id=approved_by if status in ("approved", "benefit_pending") else None,
        approved_at=_now() if status in ("approved", "benefit_pending") else None,
        evidence={"demo": prot.purchase_mode == "demo"})
    db.add(c)
    db.flush()
    return c


def _setup(db, customer, *, mode="live", claim_status="approved", benefit=240000,
           refund_amount="7000.00", captured="10000.00", bref=None):
    bref = bref or f"JPH-{_next_id()}"
    b = _booking(db, customer, ref=bref)
    _captured(db, b, amount=captured)
    prot = _protection(db, customer, b, mode=mode)
    cxl = _cancellation(db, customer, b, refund_amount=refund_amount)
    claim = _claim(db, customer, prot, cxl, status=claim_status, benefit=benefit)
    db.commit()
    return prot, cxl, claim


def _zc_attempts(db, claim_ref):
    return list(db.scalars(select(CustomerRefundAttempt).where(
        CustomerRefundAttempt.zero_cancellation_claim_ref == claim_ref)).all())


# ═══ Reservation acquisition ═════════════════════════════════════════════════
def test_payout_creates_pending_reservation_no_money(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    attempt, outcome = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert outcome == "awaiting_approval"
    assert attempt.source_type == "zero_cancellation_benefit"
    assert attempt.zero_cancellation_claim_ref == claim.claim_ref
    assert attempt.amount_minor == 240000 and attempt.status == "pending"
    assert gateway.calls == []                                  # nothing sent at reservation
    c = admin_svc.get_claim(db, claim.claim_ref)
    assert c.status == "benefit_pending" and c.paid_at is None  # reserved, not paid
    assert len(_zc_attempts(db, claim.claim_ref)) == 1


def test_payout_requires_approved_claim(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer, claim_status="pending_review")
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "wrong_state"


def test_payout_requires_refund_execute(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, AUTH))   # authorize != execute
    assert e.value.code == "forbidden"


def test_demo_claim_never_pays(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer, mode="demo")   # approved + demo protection
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "demo_not_payable"
    assert _zc_attempts(db, claim.claim_ref) == []


def test_airline_refund_undecided_blocks_payout(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer, refund_amount=None)
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "airline_refund_undecided"


def test_stale_benefit_at_reservation_blocked(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 200000)                     # recompute != approved 240000
    _prot, _cxl, claim = _setup(db, customer, benefit=240000)
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "benefit_changed"


def test_reservation_headroom_exhausted_at_init(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    # captured 10000 (1,000,000), airline target 9000 (900,000) -> headroom 100,000 < 240,000
    _prot, _cxl, claim = _setup(db, customer, refund_amount="9000.00")
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "zc_headroom_exhausted"


def test_duplicate_payout_idempotent(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    a1, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    a2, outcome2 = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert outcome2 == "existing" and a2.refund_attempt_id == a1.refund_attempt_id
    assert len(_zc_attempts(db, claim.claim_ref)) == 1


# ═══ Dispatch (checker release) + maker-checker on money ═════════════════════
def test_full_payout_success_marks_paid(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    # a DIFFERENT admin authorises -> dispatch -> provider REFUNDED -> succeeded
    out_attempt, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert outcome == "succeeded"
    assert len(gateway.calls) == 1
    c = admin_svc.get_claim(db, claim.claim_ref)
    assert c.status == "benefit_paid" and c.paid_at is not None


def test_self_authorize_blocked(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    with pytest.raises(svc.RefundError) as e:
        svc.authorize_refund(db, attempt.refund_attempt_id, _admin(5, AUTH))   # same person
    assert e.value.code == "self_approval"
    assert gateway.calls == []


def test_dispatch_stale_benefit_fails_closed(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    _patch_benefit(monkeypatch, 150000)                       # benefit changes before dispatch
    out_attempt, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert outcome == "failed"
    assert gateway.calls == []                                # nothing sent
    assert "benefit" in (out_attempt.failure_reason or "").lower()
    c = admin_svc.get_claim(db, claim.claim_ref)
    assert c.status == "benefit_pending" and c.paid_at is None


def test_dispatch_headroom_recheck_fails_closed(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    # headroom OK at reserve (airline 700,000; remaining 1,000,000 -> 300,000 >= 240,000)
    _prot, cxl, claim = _setup(db, customer, refund_amount="7000.00")
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    # A separate succeeded refund now consumes remaining: generic ceiling still
    # passes (remaining 500,000 >= 240,000) but the reserved airline slice
    # (700,000) leaves negative ZC headroom -> fail closed at dispatch.
    pay_id = attempt.payment_row_id
    db.add(CustomerRefundAttempt(
        refund_attempt_id=_next_id(), source_type="price_drop_benefit",
        price_drop_claim_ref="PD-DUMMY-1", attempt_number=1,
        payment_table="customer_booking_payments", payment_row_id=pay_id, provider="razorpay",
        idempotency_key=f"rfnd-pd-{_next_id()}", amount_minor=500000, currency="INR", status="succeeded"))
    db.commit()
    out_attempt, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert outcome == "failed"
    assert gateway.calls == []
    assert "headroom" in (out_attempt.failure_reason or "").lower()


def test_uncertain_outcome_stays_processing_no_retry(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    gateway.mode = "pending"                                  # provider: processing / uncertain
    _prot, _cxl, claim = _setup(db, customer)
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    _a, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert outcome == "processing"
    # No automatic retry: a second payout resolves to the in-flight attempt.
    a2, outcome2 = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert outcome2 == "existing" and len(_zc_attempts(db, claim.claim_ref)) == 1


def test_definitive_failure_frees_retry(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    gateway.mode = "refuse"                                   # definitive 4xx refusal
    _prot, _cxl, claim = _setup(db, customer)
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    _a, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert outcome == "failed"
    # one-in-flight slot freed: a fresh payout makes attempt #2 (manual retry only)
    gateway.mode = "ok"
    a2, outcome2 = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert outcome2 == "awaiting_approval" and a2.attempt_number == 2
    assert len(_zc_attempts(db, claim.claim_ref)) == 2


# ═══ Airline target protection (reservation_locked, R1.9.2) ══════════════════
def test_airline_target_raise_blocked_by_reservation(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, cxl, claim = _setup(db, customer, refund_amount="5000.00")   # approved ZC reserves
    with pytest.raises(svc.RefundError) as e:
        svc.initiate_refund(db, cxl.cancellation_ref, _admin(5, EXEC), target_minor=800000)  # raise
    assert e.value.code == "reservation_locked"


def test_airline_target_lower_allowed_with_reservation(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, cxl, claim = _setup(db, customer, refund_amount="7000.00")
    # Lowering only frees ZC headroom -> permitted; proceeds to create an airline attempt.
    attempt, outcome = svc.initiate_refund(db, cxl.cancellation_ref, _admin(5, EXEC), target_minor=600000)
    assert attempt.source_type == "cancellation" and attempt.amount_minor == 600000


def test_airline_raise_allowed_without_reservation(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    # claim only pending_review (NOT reserved) -> airline target may be raised freely
    _prot, cxl, claim = _setup(db, customer, claim_status="pending_review", refund_amount="5000.00")
    attempt, outcome = svc.initiate_refund(db, cxl.cancellation_ref, _admin(5, EXEC), target_minor=800000)
    assert attempt.amount_minor == 800000


# ═══ Reversal (design §9 / 3C audit gap) ═════════════════════════════════════
def test_reject_approved_via_reject_blocked(db, customer):
    _prot, _cxl, claim = _setup(db, customer)   # status 'approved'
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.reject_claim(db, claim.claim_ref, _admin(1, EXEC), reason="no")
    assert e.value.code == "wrong_state"


def test_reverse_approval_success_preserves_approval(db, customer, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    out = admin_svc.reverse_approval(db, claim.claim_ref, _admin(7, AUTH), reason="fraud found")
    assert out.status == "rejected" and out.rejection_reason == "fraud found"
    assert out.approved_by_user_id == 2                        # original approval record preserved
    decisions = (out.evidence or {}).get("decisions")
    assert decisions[-1]["action"] == "reverse_approval"


def test_reverse_requires_authorize(db, customer, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.reverse_approval(db, claim.claim_ref, _admin(7, EXEC), reason="x")
    assert e.value.code == "forbidden"


def test_reverse_reason_required(db, customer, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.reverse_approval(db, claim.claim_ref, _admin(7, AUTH), reason="  ")
    assert e.value.code == "reason_required"


def test_reverse_after_payout_blocked(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer)
    admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))   # claim -> benefit_pending
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.reverse_approval(db, claim.claim_ref, _admin(7, AUTH), reason="late")
    assert e.value.code == "wrong_state"


# ═══ Financial safety: no over-refund across airline + ZC ════════════════════
def test_airline_plus_zc_never_exceed_captured(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    # captured 10000 (1,000,000); airline target 7000 (700,000); ZC benefit 240,000.
    _prot, cxl, claim = _setup(db, customer, refund_amount="7000.00")
    # Airline refund first (within its decided headroom), succeeds.
    air, _ = svc.initiate_refund(db, cxl.cancellation_ref, _admin(5, EXEC))
    svc.authorize_refund(db, air.refund_attempt_id, _admin(6, AUTH))     # 700,000 succeeded
    # Now ZC payout: reserve + dispatch; total must stay <= captured.
    zc, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    svc.authorize_refund(db, zc.refund_attempt_id, _admin(6, AUTH))      # 240,000 succeeded
    total = db.scalar(select(func.coalesce(func.sum(CustomerRefundAttempt.amount_minor), 0)).where(
        CustomerRefundAttempt.payment_row_id == air.payment_row_id,
        CustomerRefundAttempt.status == "succeeded"))
    assert total == 940000 and total <= 1000000
