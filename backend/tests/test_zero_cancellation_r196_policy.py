"""Zero Cancellation — R1.9.6 Option B policy regression.

CONFIRMED POLICY: whenever the recalculated benefit differs from the previously
approved amount (decrease OR increase), the payout is BLOCKED and a fresh,
independent review + approval is required. The authorized amount is NEVER
auto-adjusted and a different amount is never dispatched.

These are VERIFICATION tests — the enforcement already exists in Increment 3C/3D
(approve_claim, initiate_zero_cancellation_benefit_refund, _zc_predispatch_guard).
No real provider is called (a fake Gateway stands in); SQLite in memory.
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
    Base, Customer, CustomerAdminAuditLog, CustomerBooking, CustomerBookingPayment,
    CustomerCancellationRequest, CustomerHotelBooking, CustomerHotelBookingPayment,
    CustomerPackageBooking, CustomerPackageBookingPayment, CustomerPaymentStatus,
    CustomerRefundAttempt, CustomerZeroCancellationClaim, CustomerZeroCancellationProtection,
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
        Customer.__table__, CustomerBooking.__table__, CustomerBookingPayment.__table__,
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
    monkeypatch.setattr(settings, "refund_approval_threshold_minor", 0)   # approval always required
    monkeypatch.setattr(settings, "refund_reconcile_min_age_seconds", 0)


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code=f"CUST-R196-{_next_id()}",
                 full_name="R196", email=f"r196{_next_id()}@example.test", mobile="9000000666")
    db.add(c)
    db.flush()
    return c


def _now():
    return dt.datetime.now(dt.timezone.utc)


class Gateway:
    def __init__(self):
        self.calls = []
        self.by_key = {}

    def refund(self, *, provider_payment_id, amount_minor, idempotency_key, notes=None):
        self.calls.append({"amount": amount_minor, "key": idempotency_key})
        r = P.ProviderRefund(provider_refund_id=f"rfnd_{len(self.by_key)+1}", status=P.REFUNDED,
                             provider_status="processed", amount_minor=amount_minor, currency="INR",
                             raw={"id": "x"}, request_ref=idempotency_key, provider_payment_id=provider_payment_id)
        self.by_key[idempotency_key] = r
        return r

    def fetch_refund(self, *, provider_payment_id, provider_refund_id=None, idempotency_key=None):
        return self.by_key.get(idempotency_key)


@pytest.fixture()
def gateway(monkeypatch):
    gw = Gateway()
    monkeypatch.setattr(payment_providers, "get_provider_named", lambda name: gw)
    return gw


def _admin(user_id, *perms):
    return SimpleNamespace(user_id=user_id, role=None, merchant_role=None, permissions=list(perms))


EXEC, AUTH = "refund.execute", "refund.authorize"


def _patch_benefit(monkeypatch, benefit):
    monkeypatch.setattr(claim_svc, "calculate_benefit", lambda db, prot, cxl, reason_code=None: {
        "outcome": "valid", "reason": None, "currency": "INR", "covered_loss_minor": 300000,
        "gross_benefit_minor": benefit, "max_benefit_minor": 500000, "remaining_refundable_minor": 1000000,
        "airline_committed_minor": 0, "airline_outstanding_minor": 700000, "zc_headroom_minor": 300000,
        "final_benefit_minor": benefit})


def _setup(db, customer, *, claim_status="approved", benefit=240000, reviewed_by=1, approved_by=2,
           refund_amount="7000.00"):
    bref = f"JPH-{_next_id()}"
    b = CustomerBooking(customer_booking_id=_next_id(), booking_ref=bref, customer_id=customer.customer_id,
                        product_type="flight", status="confirmed", journey_type="one_way",
                        base_fare=decimal.Decimal("9000"), taxes=decimal.Decimal("1000"),
                        total_amount=decimal.Decimal("10000"), currency="INR",
                        travel_date=dt.date.today() + dt.timedelta(days=30))
    db.add(b)
    db.flush()
    db.add(CustomerBookingPayment(customer_booking_payment_id=_next_id(),
                                  customer_booking_id=b.customer_booking_id, method="gateway",
                                  status=CustomerPaymentStatus.CAPTURED.value, amount=decimal.Decimal("10000"),
                                  currency="INR", provider="razorpay",
                                  provider_order_id=f"o_{_next_id()}", provider_payment_id=f"p_{_next_id()}"))
    prot = CustomerZeroCancellationProtection(
        protection_id=_next_id(), protection_ref=f"JZC-{_next_id():06d}", customer_id=customer.customer_id,
        booking_ref=bref, product="flight", purchase_mode="live", purchase_fee_minor=49900, currency="INR",
        purchase_status="active", fee_provider="live", benefit_rate_pct=decimal.Decimal("80"),
        max_benefit_minor=500000, original_booking_value_minor=1000000,
        coverage_snapshot={"covered_reasons": ["medical"], "excluded_reasons": []},
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=72))
    db.add(prot)
    db.flush()
    cxl = CustomerCancellationRequest(cancellation_id=_next_id(), cancellation_ref=f"CXL-{_next_id():06d}",
                                      customer_id=customer.customer_id, product="flight", booking_ref=bref,
                                      status="approved", refund_amount=decimal.Decimal(refund_amount))
    db.add(cxl)
    db.flush()
    claim = CustomerZeroCancellationClaim(
        claim_id=_next_id(), claim_ref=f"JZCC-{_next_id():06d}", protection_id=prot.protection_id,
        customer_id=customer.customer_id, cancellation_ref=cxl.cancellation_ref, status=claim_status,
        cancellation_reason="medical", covered_loss_minor=300000, requested_benefit_minor=benefit,
        benefit_minor=benefit, cap_minor=500000, currency="INR",
        reviewed_by_user_id=reviewed_by, reviewed_at=_now(),
        approved_by_user_id=approved_by if claim_status in ("approved", "benefit_pending") else None,
        approved_at=_now() if claim_status in ("approved", "benefit_pending") else None,
        evidence={"demo": False})
    db.add(claim)
    db.commit()
    return prot, cxl, claim


def _open_zc_attempts(db, claim_ref):
    return list(db.scalars(select(CustomerRefundAttempt).where(
        CustomerRefundAttempt.zero_cancellation_claim_ref == claim_ref,
        CustomerRefundAttempt.status.in_(("pending", "processing")))).all())


# ═══ 1 & 2 & 3: a changed benefit blocks payout (decrease and increase) ══════
def test_benefit_decrease_after_approval_blocks_payout(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 200000)                 # recompute < approved 240000
    _prot, _cxl, claim = _setup(db, customer, benefit=240000)
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "benefit_changed"
    assert _open_zc_attempts(db, claim.claim_ref) == []      # no reservation created
    assert gateway.calls == []


def test_benefit_increase_after_approval_blocks_payout(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 260000)                 # recompute > approved 240000
    _prot, _cxl, claim = _setup(db, customer, benefit=240000)
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "benefit_changed"
    assert gateway.calls == []


def test_no_auto_adjust_amount_unchanged_on_block(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 150000)
    _prot, _cxl, claim = _setup(db, customer, benefit=240000)
    with pytest.raises(svc.RefundError):
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    c = admin_svc.get_claim(db, claim.claim_ref)
    assert c.benefit_minor == 240000                    # NOT silently adjusted to 150000
    assert c.status == "approved"


# ═══ 4: old approval cannot authorize a changed amount ═══════════════════════
def test_old_approval_cannot_authorize_changed_amount(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer, benefit=240000)
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))   # reserve @240000
    _patch_benefit(monkeypatch, 180000)                 # evidence changes before release
    _a, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert outcome == "failed"                           # dispatch guard refuses the stale authorization
    assert gateway.calls == []                           # no money moved
    # And the old approval cannot be re-used to pay the new amount either.
    with pytest.raises(svc.RefundError) as e:
        admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert e.value.code == "benefit_changed"
    c = admin_svc.get_claim(db, claim.claim_ref)
    assert c.status == "benefit_pending" and c.paid_at is None


# ═══ 7: existing reservation handled safely during recalculation ═════════════
def test_existing_reservation_fails_closed_on_recalc(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer, benefit=240000)
    attempt, _ = admin_svc.initiate_payout(db, claim.claim_ref, _admin(5, EXEC))
    assert len(_open_zc_attempts(db, claim.claim_ref)) == 1    # reservation active
    _patch_benefit(monkeypatch, 220000)
    svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert gateway.calls == []
    assert _open_zc_attempts(db, claim.claim_ref) == []        # slot released (attempt failed)
    c = admin_svc.get_claim(db, claim.claim_ref)
    assert c.status == "benefit_pending" and c.paid_at is None


# ═══ 5 & 6: fresh independent review+approval required; history preserved ════
def test_reversal_preserves_original_approval_and_history(db, customer, monkeypatch):
    _patch_benefit(monkeypatch, 240000)
    _prot, _cxl, claim = _setup(db, customer, benefit=240000, approved_by=2)
    out = admin_svc.reverse_approval(db, claim.claim_ref, _admin(7, AUTH), reason="evidence changed")
    assert out.status == "rejected"
    assert out.approved_by_user_id == 2 and out.approved_at is not None   # original approval PRESERVED
    decisions = (out.evidence or {}).get("decisions")
    assert decisions[-1]["action"] == "reverse_approval"                  # distinct event, append-only


def test_fresh_review_and_independent_approval_enables_new_amount(db, customer, gateway, monkeypatch):
    # The stale claim is reversed; a FRESH claim at the new amount must be
    # independently reviewed and approved before any payout.
    _patch_benefit(monkeypatch, 240000)
    prot, cxl, stale = _setup(db, customer, benefit=240000)
    admin_svc.reverse_approval(db, stale.claim_ref, _admin(7, AUTH), reason="recalc needed")

    # Fresh claim at the recalculated amount (200000), awaiting review.
    fresh = CustomerZeroCancellationClaim(
        claim_id=_next_id(), claim_ref=f"JZCC-{_next_id():06d}", protection_id=prot.protection_id,
        customer_id=customer.customer_id, cancellation_ref=cxl.cancellation_ref, status="pending_review",
        cancellation_reason="medical", covered_loss_minor=300000, requested_benefit_minor=200000,
        benefit_minor=200000, cap_minor=500000, currency="INR", reviewed_by_user_id=None,
        evidence={"demo": False})
    db.add(fresh)
    db.commit()

    _patch_benefit(monkeypatch, 200000)
    # Independent review + approval: reviewer (1) != approver (2).
    admin_svc.submit_for_review(db, fresh.claim_ref, _admin(1, EXEC))
    with pytest.raises(ZeroCancellationClaimError) as e:                   # same person cannot approve
        admin_svc.approve_claim(db, fresh.claim_ref, _admin(1, AUTH))
    assert e.value.code == "self_approval"
    approved = admin_svc.approve_claim(db, fresh.claim_ref, _admin(2, AUTH))
    assert approved.status == "approved" and approved.benefit_minor == 200000
    # Payout now proceeds at the freshly authorized amount.
    attempt, outcome = admin_svc.initiate_payout(db, fresh.claim_ref, _admin(5, EXEC))
    assert attempt.amount_minor == 200000 and outcome == "awaiting_approval"


def test_fresh_approval_then_success_pays_new_amount(db, customer, gateway, monkeypatch):
    _patch_benefit(monkeypatch, 200000)
    prot, cxl, _stale = _setup(db, customer, claim_status="pending_review", benefit=200000, reviewed_by=None)
    admin_svc.submit_for_review(db, _stale.claim_ref, _admin(1, EXEC))
    admin_svc.approve_claim(db, _stale.claim_ref, _admin(2, AUTH))
    attempt, _ = admin_svc.initiate_payout(db, _stale.claim_ref, _admin(5, EXEC))
    _a, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, _admin(6, AUTH))
    assert outcome == "succeeded" and gateway.calls[0]["amount"] == 200000
    c = admin_svc.get_claim(db, _stale.claim_ref)
    assert c.status == "benefit_paid"
