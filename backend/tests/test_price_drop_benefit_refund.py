"""Price-drop benefit refund — the payout lifecycle through the existing
maker-checker, against a fake provider.

NO REAL PROVIDER IS EVER CALLED. The database is SQLite in memory.
Tests cover:
  - benefit refund creation (happy path, idempotency, claim status gates)
  - payment-level guards (remaining-refundable across cancellation + benefit)
  - maker-checker separation for benefit payouts
  - one-in-flight guard per claim
  - benefit capped by claim.benefit_minor, configured cap and captured amount
  - finalise_success marks claim as benefit_paid
  - dispatch_attempt resolves payment from claim not cancellation
  - source_type / CHECK constraint enforcement
  - no real payment or refund
"""
from __future__ import annotations

import datetime as dt
import decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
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
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
)
from app.models_v2 import UserRole
from app.services import customer_refund_service as svc
from app.services import payments as payment_providers
from app.services.payments import base as P
from tests.conftest import _next_id, make_booking, make_payment


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def _tables():
    return [
        Customer.__table__, CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerCancellationRequest.__table__, CustomerRefundAttempt.__table__,
        CustomerAdminAuditLog.__table__,
        CustomerPriceDropProtection.__table__,
        CustomerPriceDropMonitorRun.__table__,
        CustomerPriceDropClaim.__table__,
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
    monkeypatch.setattr(svc, "_user_names", lambda db, ids: {i: SimpleNamespace(full_name=f"Admin {i}") for i in ids})
    monkeypatch.setattr(settings, "refund_approval_threshold_minor", 10**12)
    monkeypatch.setattr(settings, "refund_reconcile_min_age_seconds", 0)


class Gateway:
    def __init__(self, name="mock", mode="ok"):
        self.name = name
        self.mode = mode
        self.calls = []
        self.by_key = {}

    def refund(self, *, provider_payment_id, amount_minor, idempotency_key, notes=None):
        self.calls.append({"payment": provider_payment_id, "amount": amount_minor, "key": idempotency_key})
        if idempotency_key in self.by_key:
            return self.by_key[idempotency_key]
        if self.mode == "refuse":
            e = P.PaymentFailed("refused")
            e.definitive = True
            raise e
        if self.mode == "unsupported":
            raise P.PaymentProviderError("none", code="refund_unsupported")
        status = P.PROCESSING if self.mode == "pending" else P.REFUNDED
        r = P.ProviderRefund(
            provider_refund_id=f"rfnd_{len(self.by_key)+1:04d}", status=status,
            provider_status="processed" if status == P.REFUNDED else "pending",
            amount_minor=amount_minor, currency="INR", raw={"id": "x"},
            request_ref=idempotency_key, provider_payment_id=provider_payment_id,
        )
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


def actor(user_id, *grants, role=UserRole.ADMIN):
    return SimpleNamespace(user_id=user_id, role=role, merchant_role=None,
                           permissions=list(grants), full_name=f"Admin {user_id}", merchant_id=None)


B2C = "b2c.refunds.view"
MAKER = actor(1, B2C)
CHECKER = actor(3, "refund.authorize", B2C)


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code="CUST-PD1", full_name="PriceDrop Traveller",
                 email="pricedrop@example.test", mobile="9000000002")
    db.add(c)
    db.flush()
    return c


def captured_payment(db, customer, *, ref="JPH200001", amount="10000.00", provider="mock", pid="pay_PD1"):
    booking = make_booking(db, customer, ref=ref, total=amount, status="confirmed")
    pay = make_payment(db, booking, amount=amount, status=CustomerPaymentStatus.CAPTURED.value,
                       provider=provider, order_id=f"order_{ref}", payment_id=pid)
    db.commit()
    return booking, pay


_PD = {"n": 0}


def protection(db, customer, booking, *, mode="demo", fee=50000, max_benefit=200000,
               window_hours=72, fare=1000000, status="active"):
    _PD["n"] += 1
    p = CustomerPriceDropProtection(
        protection_id=_next_id(),
        protection_ref=f"JPD-TEST-{_PD['n']:06d}",
        customer_id=customer.customer_id,
        booking_ref=booking.booking_ref,
        product="hotel",
        purchase_mode=mode,
        purchase_fee_minor=fee,
        currency="INR",
        purchase_status=status,
        max_benefit_minor=max_benefit,
        monitoring_window_hours=window_hours,
        original_fare_minor=fare,
        original_route="BOM-DEL",
        original_travel_date=dt.date(2026, 12, 15),
        original_journey_type="one_way",
        original_cabin="economy",
        original_adults=1,
        original_children=0,
        original_infants=0,
        expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=window_hours),
    )
    db.add(p)
    db.flush()
    return p


_CL = {"n": 0}


def claim(db, prot, customer, *, benefit=150000, drop=200000, comparison_fare=800000, status="confirmed"):
    _CL["n"] += 1
    c = CustomerPriceDropClaim(
        claim_id=_next_id(),
        claim_ref=f"JPC-TEST-{_CL['n']:06d}",
        protection_id=prot.protection_id,
        customer_id=customer.customer_id,
        status=status,
        comparison_fare_minor=comparison_fare,
        drop_amount_minor=drop,
        benefit_minor=benefit,
        comparison_at=dt.datetime.now(dt.timezone.utc),
        comparison_route="BOM-DEL",
        comparison_travel_date=dt.date(2026, 12, 15),
        comparison_journey_type="one_way",
        comparison_cabin="economy",
        comparison_adults=1,
        comparison_children=0,
        comparison_infants=0,
    )
    db.add(c)
    db.commit()
    return c


# ---------------------------------------------------------------------------
# Tests — benefit refund happy path
# ---------------------------------------------------------------------------
def test_benefit_refund_happy_path(db, customer, gateway):
    """A confirmed claim produces a succeeded benefit refund via the gateway."""
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking, max_benefit=200000)
    cl = claim(db, prot, customer, benefit=150000, drop=200000)

    attempt, outcome = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert outcome == "succeeded"
    assert attempt.source_type == "price_drop_benefit"
    assert attempt.price_drop_claim_ref == cl.claim_ref
    assert attempt.cancellation_ref is None
    assert attempt.amount_minor == 150000
    assert attempt.status == "succeeded"
    assert len(gateway.calls) == 1


def test_benefit_refund_idempotency(db, customer, gateway):
    """A repeated benefit refund request returns the existing open attempt."""
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    gateway.mode = "pending"
    a1, o1 = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert o1 == "processing"
    a2, o2 = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert o2 == "existing"
    assert a2.refund_attempt_id == a1.refund_attempt_id
    assert len(gateway.calls) == 1


def test_benefit_refund_wrong_claim_state(db, customer, gateway):
    """Only 'confirmed' or 'benefit_pending' claims can initiate a payout."""
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, status="detected")

    with pytest.raises(svc.RefundError) as exc:
        svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert exc.value.code == "wrong_state"


def test_benefit_refund_nonexistent_claim(db, customer, gateway):
    with pytest.raises(svc.RefundError) as exc:
        svc.initiate_benefit_refund(db, "JPC-NONEXISTENT-000001", MAKER)
    assert exc.value.code == "not_found"


def test_benefit_refund_claim_advances_to_benefit_pending(db, customer, gateway):
    """Initiating a benefit refund moves the claim from 'confirmed' to 'benefit_pending'."""
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)
    assert cl.status == "confirmed"

    gateway.mode = "pending"
    svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    db.refresh(cl)
    assert cl.status == "benefit_pending"


def test_benefit_refund_claim_advances_to_benefit_paid(db, customer, gateway):
    """A succeeded benefit refund marks the claim as benefit_paid."""
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    db.refresh(cl)
    assert cl.status == "benefit_paid"


# ---------------------------------------------------------------------------
# Tests — payment-level guards
# ---------------------------------------------------------------------------
def test_benefit_cannot_exceed_claim_benefit(db, customer, gateway):
    """The payout amount cannot exceed the claim's benefit_minor."""
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    with pytest.raises(svc.RefundError) as exc:
        svc.initiate_benefit_refund(db, cl.claim_ref, MAKER, amount_minor=60000)
    assert exc.value.code == "exceeds_benefit"


def test_benefit_cannot_exceed_captured_amount(db, customer, gateway):
    """A benefit refund cannot exceed the remaining captured amount."""
    booking, pay = captured_payment(db, customer, amount="100.00")  # 10000 minor
    prot = protection(db, customer, booking, max_benefit=5000000)
    cl = claim(db, prot, customer, benefit=5000000, drop=5000000)

    with pytest.raises(svc.RefundError) as exc:
        svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert exc.value.code == "exceeds_remaining"


def test_cancellation_and_benefit_share_payment_guard(db, customer, gateway):
    """A cancellation refund and a benefit refund against the same payment share
    the payment-level remaining-refundable guard."""
    booking, pay = captured_payment(db, customer, amount="100.00")  # 10000 minor

    # First: a cancellation takes 6000
    cxl = CustomerCancellationRequest(
        cancellation_id=_next_id(), cancellation_ref=f"CXL-PD-001",
        customer_id=customer.customer_id, product="hotel",
        booking_ref=booking.booking_ref, status="approved",
        refund_amount=decimal.Decimal("60.00"),
    )
    db.add(cxl)
    db.commit()
    a_cxl, o_cxl = svc.initiate_refund(db, cxl.cancellation_ref, MAKER)
    assert o_cxl == "succeeded"
    assert a_cxl.amount_minor == 6000

    # Then: a benefit claim with benefit=5000, only 4000 remains on payment
    prot = protection(db, customer, booking, max_benefit=500000)
    cl = claim(db, prot, customer, benefit=5000, drop=6000)

    # Default amount (5000) exceeds the 4000 remaining on the payment
    with pytest.raises(svc.RefundError) as exc:
        svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert exc.value.code == "exceeds_remaining"

    # Explicit amount_minor=4000 fits within the payment remainder
    a_b, o_b = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER, amount_minor=4000)
    assert o_b == "succeeded"
    assert a_b.amount_minor == 4000


def test_fully_refunded_payment_blocks_benefit(db, customer, gateway):
    """A fully refunded payment blocks any benefit payout."""
    booking, pay = captured_payment(db, customer, amount="100.00")

    cxl = CustomerCancellationRequest(
        cancellation_id=_next_id(), cancellation_ref="CXL-PD-002",
        customer_id=customer.customer_id, product="hotel",
        booking_ref=booking.booking_ref, status="approved",
        refund_amount=decimal.Decimal("100.00"),
    )
    db.add(cxl)
    db.commit()
    svc.initiate_refund(db, cxl.cancellation_ref, MAKER)

    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=10000, drop=20000)
    with pytest.raises(svc.RefundError) as exc:
        svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert exc.value.code == "fully_refunded"


# ---------------------------------------------------------------------------
# Tests — maker-checker
# ---------------------------------------------------------------------------
def test_benefit_refund_requires_refund_execute(db, customer, gateway):
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)
    view_only = actor(99, role=UserRole.SUPER_ADMIN)
    with pytest.raises(svc.RefundError) as exc:
        svc.initiate_benefit_refund(db, cl.claim_ref, view_only)
    assert exc.value.code == "forbidden"


def test_benefit_refund_maker_checker(db, customer, gateway, monkeypatch):
    """With maker-checker ON, a benefit refund needs a different authoriser."""
    monkeypatch.setattr(settings, "refund_approval_threshold_minor", 0)
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    attempt, outcome = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert outcome == "awaiting_approval"
    assert attempt.status == "pending"

    with pytest.raises(svc.RefundError) as exc:
        svc.authorize_refund(db, attempt.refund_attempt_id, actor(1, "refund.authorize", B2C))
    assert exc.value.code == "self_approval"

    attempt, outcome = svc.authorize_refund(db, attempt.refund_attempt_id, CHECKER)
    assert outcome == "succeeded"
    assert attempt.status == "succeeded"


# ---------------------------------------------------------------------------
# Tests — manual benefit (provider with no refund adapter)
# ---------------------------------------------------------------------------
def test_legacy_provider_benefit_is_manual_required(db, customer, gateway):
    booking, pay = captured_payment(db, customer, provider="legacygw", pid="pay_LG1")
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    attempt, outcome = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert outcome == "manual_required"
    assert attempt.is_manual is True
    assert attempt.status == "manual_required"


# ---------------------------------------------------------------------------
# Tests — source_type constraints
# ---------------------------------------------------------------------------
def test_benefit_attempt_has_correct_source_type(db, customer, gateway):
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    attempt, _ = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert attempt.source_type == "price_drop_benefit"
    assert attempt.price_drop_claim_ref == cl.claim_ref
    assert attempt.cancellation_ref is None


def test_cancellation_attempt_still_has_cancellation_source(db, customer, gateway):
    """Existing cancellation refund path sets source_type='cancellation'."""
    booking, pay = captured_payment(db, customer, amount="100.00")
    cxl = CustomerCancellationRequest(
        cancellation_id=_next_id(), cancellation_ref="CXL-PD-SRC",
        customer_id=customer.customer_id, product="hotel",
        booking_ref=booking.booking_ref, status="approved",
        refund_amount=decimal.Decimal("50.00"),
    )
    db.add(cxl)
    db.commit()

    attempt, outcome = svc.initiate_refund(db, cxl.cancellation_ref, MAKER)
    assert attempt.source_type == "cancellation"
    assert attempt.cancellation_ref == "CXL-PD-SRC"
    assert attempt.price_drop_claim_ref is None


def test_idempotency_key_includes_pdp_prefix(db, customer, gateway):
    """Benefit refund idempotency keys use 'rfnd-pdp-' prefix, distinct from cancellation keys."""
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    attempt, _ = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert attempt.idempotency_key.startswith("rfnd-pdp-")


# ---------------------------------------------------------------------------
# Tests — model constraints
# ---------------------------------------------------------------------------
def test_protection_check_constraints(db, customer):
    """Protections with invalid status or negative fee are rejected."""
    booking, _ = captured_payment(db, customer)
    # negative fee
    with pytest.raises(IntegrityError):
        p = CustomerPriceDropProtection(
            protection_id=_next_id(), protection_ref="JPD-BAD-001",
            customer_id=customer.customer_id, booking_ref=booking.booking_ref,
            purchase_fee_minor=-100, max_benefit_minor=100, monitoring_window_hours=24,
            original_fare_minor=100000,
            expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=24),
        )
        db.add(p)
        db.flush()
    db.rollback()


def test_claim_benefit_cannot_exceed_drop(db, customer):
    """The benefit_minor CHECK ensures it never exceeds drop_amount_minor."""
    booking, _ = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    with pytest.raises(IntegrityError):
        c = CustomerPriceDropClaim(
            claim_id=_next_id(), claim_ref="JPC-BAD-001",
            protection_id=prot.protection_id, customer_id=customer.customer_id,
            comparison_fare_minor=800000, drop_amount_minor=200000, benefit_minor=300000,
            comparison_at=dt.datetime.now(dt.timezone.utc),
        )
        db.add(c)
        db.flush()
    db.rollback()


def test_monitor_run_records_check_outcome(db, customer):
    """Monitor runs can be created with their status and results."""
    booking, _ = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    run = CustomerPriceDropMonitorRun(
        run_id=_next_id(), protection_id=prot.protection_id,
        status="completed", supplier_queried="duffel",
        fare_found_minor=900000, fare_equivalent=True, drop_detected=True,
        completed_at=dt.datetime.now(dt.timezone.utc),
    )
    db.add(run)
    db.flush()
    assert run.fare_equivalent is True
    assert run.drop_detected is True


# ---------------------------------------------------------------------------
# Tests — reconciliation works across source types
# ---------------------------------------------------------------------------
def test_reconcile_settles_benefit_processing_attempt(db, customer, gateway):
    """Reconciliation resolves benefit-sourced processing attempts the same as cancellation ones."""
    gateway.mode = "pending"
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    attempt, outcome = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert outcome == "processing"

    gateway.mode = "ok"
    gateway.by_key[attempt.idempotency_key] = P.ProviderRefund(
        provider_refund_id="rfnd_recon_001", status=P.REFUNDED,
        provider_status="processed", amount_minor=50000, currency="INR",
        raw={"id": "x"}, request_ref=attempt.idempotency_key,
        provider_payment_id=pay.provider_payment_id,
    )
    tally = svc.reconcile_pending_refunds(db)
    assert tally["succeeded"] == 1
    db.refresh(attempt)
    assert attempt.status == "succeeded"
    db.refresh(cl)
    assert cl.status == "benefit_paid"


# ---------------------------------------------------------------------------
# Tests — dispatch resolves payment from claim
# ---------------------------------------------------------------------------
def test_dispatch_resolves_payment_from_claim(db, customer, gateway, monkeypatch):
    """dispatch_attempt for a benefit refund resolves the payment via the claim's protection,
    not via a cancellation."""
    monkeypatch.setattr(settings, "refund_approval_threshold_minor", 0)
    booking, pay = captured_payment(db, customer)
    prot = protection(db, customer, booking)
    cl = claim(db, prot, customer, benefit=50000, drop=60000)

    attempt, outcome = svc.initiate_benefit_refund(db, cl.claim_ref, MAKER)
    assert outcome == "awaiting_approval"

    result = svc.dispatch_attempt(db, attempt.refund_attempt_id, CHECKER)
    assert result == "succeeded"
    assert len(gateway.calls) == 1
    assert gateway.calls[0]["amount"] == 50000


# ---------------------------------------------------------------------------
# Tests — existing cancellation refunds still work
# ---------------------------------------------------------------------------
def test_existing_cancellation_path_unchanged(db, customer, gateway):
    """The full cancellation refund path is unaffected by the generalisation."""
    booking, pay = captured_payment(db, customer, amount="200.00")
    cxl = CustomerCancellationRequest(
        cancellation_id=_next_id(), cancellation_ref="CXL-PD-COMPAT",
        customer_id=customer.customer_id, product="hotel",
        booking_ref=booking.booking_ref, status="approved",
        refund_amount=decimal.Decimal("200.00"),
    )
    db.add(cxl)
    db.commit()

    attempt, outcome = svc.initiate_refund(db, cxl.cancellation_ref, MAKER)
    assert outcome == "succeeded"
    assert attempt.source_type == "cancellation"
    assert attempt.cancellation_ref == "CXL-PD-COMPAT"
    assert attempt.price_drop_claim_ref is None
    assert attempt.amount_minor == 20000
    assert attempt.status == "succeeded"
