"""Zero Cancellation — Product C, Increment 3B: claim creation & eligibility.

NO REAL SUPPLIER OR PAYMENT IS EVER CALLED. SQLite in memory; demo mode. Covers
eligibility, claim creation + cancellation linkage + atomic rollback, idempotency /
one-open-claim, and the R1.8/R1.9 benefit reservation formula (covered loss monkey-
patched for determinism). Concurrency under real locks/indexes is proved on
PostgreSQL in tests/zc_claim_concurrency_check.py — SQLite cannot show it.
"""
from __future__ import annotations

import datetime as dt
import decimal

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base,
    Customer,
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
from app.services import flight_cancellation_policy as cxl_policy
from app.services import zero_cancellation_claim_service as claim_svc
from app.services.zero_cancellation_claim_service import ZeroCancellationClaimError
from tests.conftest import _next_id


def _tables():
    return [
        Customer.__table__,
        CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerCancellationRequest.__table__, CustomerRefundAttempt.__table__,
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


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code=f"CUST-ZCC-{_next_id()}",
                 full_name="ZC Claim", email=f"zcc{_next_id()}@example.test", mobile="9000000333")
    db.add(c)
    db.flush()
    return c


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _booking(db, customer, *, ref="JPH-ZCC-1", status="confirmed", base="9000.00",
             taxes="1000.00", total="10000.00", product_type="flight"):
    b = CustomerBooking(customer_booking_id=_next_id(), booking_ref=ref, customer_id=customer.customer_id,
                        product_type=product_type, status=status, journey_type="one_way",
                        base_fare=decimal.Decimal(base), taxes=decimal.Decimal(taxes),
                        total_amount=decimal.Decimal(total), currency="INR",
                        travel_date=dt.date.today() + dt.timedelta(days=30))
    db.add(b)
    db.flush()
    return b


def _hotel_booking(db, customer, *, ref="JHB-1"):
    b = CustomerHotelBooking(customer_hotel_booking_id=_next_id(), booking_ref=ref,
                             customer_id=customer.customer_id, hotel_id=1, hotel_name="H",
                             room_id=1, room_name="R", check_in_date=dt.date.today(),
                             check_out_date=dt.date.today() + dt.timedelta(days=1), nights=1,
                             total_amount=decimal.Decimal("5000.00"), currency="INR", status="confirmed")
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


def _snapshot(benefit_rate=80, covered=("medical", "bereavement"), excluded=()):
    return {"benefit_rate_pct": str(benefit_rate), "covered_reasons": list(covered),
            "excluded_reasons": list(excluded), "eligible_value_basis": "total_amount"}


def _protection(db, customer, booking, *, mode="demo", status="active", currency="INR",
                benefit_rate=80, max_benefit=500000, covered=("medical", "bereavement"),
                excluded=(), expires_in_hours=72, ref=None):
    p = CustomerZeroCancellationProtection(
        protection_id=_next_id(), protection_ref=ref or f"JZC-{_next_id():06d}",
        customer_id=customer.customer_id, booking_ref=booking.booking_ref, product="flight",
        purchase_mode=mode, purchase_fee_minor=49900, currency=currency, purchase_status=status,
        fee_provider=mode, benefit_rate_pct=decimal.Decimal(str(benefit_rate)),
        max_benefit_minor=max_benefit, original_booking_value_minor=1000000,
        coverage_snapshot=_snapshot(benefit_rate, covered, excluded),
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=expires_in_hours),
    )
    db.add(p)
    db.flush()
    return p


def _cancellation(db, customer, booking, *, status="requested", refund_amount=None, ref=None):
    c = CustomerCancellationRequest(
        cancellation_id=_next_id(), cancellation_ref=ref or f"CXL-{_next_id():06d}",
        customer_id=customer.customer_id, product="flight", booking_ref=booking.booking_ref,
        status=status, refund_amount=refund_amount)
    db.add(c)
    db.flush()
    return c


def _airline_attempt(db, cancellation, payment, *, status, amount_minor, number=1):
    a = CustomerRefundAttempt(
        refund_attempt_id=_next_id(), source_type="cancellation",
        cancellation_ref=cancellation.cancellation_ref, attempt_number=number,
        payment_table="customer_booking_payments", payment_row_id=payment.customer_booking_payment_id,
        provider="razorpay", idempotency_key=f"rfnd-{_next_id()}", amount_minor=amount_minor,
        currency="INR", status=status, approval_required=True)
    db.add(a)
    db.flush()
    return a


@pytest.fixture()
def fixed_charge(monkeypatch):
    """Monkeypatch the demo cancellation quote to a fixed charge for deterministic
    covered-loss in benefit tests."""
    def _set(charge_major):
        monkeypatch.setattr(cxl_policy, "quote", lambda booking, **kw: {
            "eligible": True, "cancellation_charge": charge_major, "currency": "INR"})
    return _set


def _claim_count(db):
    return db.scalar(select(func.count()).select_from(CustomerZeroCancellationClaim))


def _cancellation_count(db):
    return db.scalar(select(func.count()).select_from(CustomerCancellationRequest))


# ═══ Benefit calculation ═════════════════════════════════════════════════════
def test_benefit_valid_airline_outstanding(db, customer, fixed_charge):
    fixed_charge(3000.00)                       # covered_loss = 300000 minor
    b = _booking(db, customer)
    _captured(db, b, amount="10000.00")         # captured 1,000,000 minor
    prot = _protection(db, customer, b, benefit_rate=80)   # gross = 240000
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("7000.00"))  # airline target 700000
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["outcome"] == "valid"
    assert r["covered_loss_minor"] == 300000
    assert r["gross_benefit_minor"] == 240000
    assert r["airline_committed_minor"] == 0
    assert r["airline_outstanding_minor"] == 700000      # reserved for the airline
    assert r["remaining_refundable_minor"] == 1000000
    assert r["zc_headroom_minor"] == 300000
    assert r["final_benefit_minor"] == 240000


def test_benefit_existing_succeeded_airline_refund(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    pay = _captured(db, b)
    prot = _protection(db, customer, b)
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("7000.00"))
    _airline_attempt(db, cxl, pay, status="succeeded", amount_minor=700000)
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["airline_committed_minor"] == 700000
    assert r["airline_outstanding_minor"] == 0
    assert r["remaining_refundable_minor"] == 300000     # captured - succeeded
    assert r["final_benefit_minor"] == 240000


def test_benefit_existing_processing_airline_refund(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    pay = _captured(db, b)
    prot = _protection(db, customer, b)
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("7000.00"))
    _airline_attempt(db, cxl, pay, status="processing", amount_minor=700000)
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["airline_committed_minor"] == 700000        # processing counts
    assert r["remaining_refundable_minor"] == 300000
    assert r["final_benefit_minor"] == 240000


def test_benefit_pending_airline_refund_excluded(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    pay = _captured(db, b)
    prot = _protection(db, customer, b)
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("7000.00"))
    _airline_attempt(db, cxl, pay, status="pending", amount_minor=700000)   # NOT committed
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["airline_committed_minor"] == 0             # pending excluded
    assert r["remaining_refundable_minor"] == 1000000    # pending did not reduce remaining
    assert r["final_benefit_minor"] == 240000


def test_benefit_missing_refund_amount_fails_closed(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    cxl = _cancellation(db, customer, b, refund_amount=None)   # undecided
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["outcome"] == "inconclusive"
    assert r["final_benefit_minor"] == 0


def test_benefit_insufficient_headroom(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)                  # gross 240000
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("9000.00"))  # reserve 900000
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["zc_headroom_minor"] == 100000              # 1,000,000 - 900,000
    assert r["final_benefit_minor"] == 100000            # headroom caps below gross


def test_benefit_max_benefit_cap(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, max_benefit=50000)
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("1000.00"))
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["final_benefit_minor"] == 50000             # configured cap binds


def test_benefit_zero_covered_loss_ineligible(db, customer, fixed_charge):
    fixed_charge(0.00)                                   # nothing kept -> no covered loss
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("1000.00"))
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["outcome"] == "ineligible"


def test_benefit_excluded_reason_ineligible(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, excluded=("fraud",))
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("1000.00"))
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="fraud")
    assert r["outcome"] == "ineligible"


def test_benefit_currency_mismatch(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, currency="USD")  # payment is INR
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("1000.00"))
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["outcome"] == "ineligible"
    assert "currenc" in r["reason"].lower()


def test_benefit_missing_captured_payment(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)                           # NO captured payment
    prot = _protection(db, customer, b)
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("1000.00"))
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["outcome"] == "ineligible"


def test_benefit_minor_unit_rounding_floor(db, customer, fixed_charge):
    fixed_charge(1000.01)                                # covered_loss = 100001 minor
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, benefit_rate=80)  # 100001*0.8 = 80000.8 -> floor 80000
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("1000.00"))
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["covered_loss_minor"] == 100001
    assert r["gross_benefit_minor"] == 80000             # floored


def test_benefit_live_supplier_unavailable_inconclusive(db, customer, fixed_charge):
    fixed_charge(3000.00)
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, mode="live")     # live: no authoritative charge
    cxl = _cancellation(db, customer, b, refund_amount=decimal.Decimal("1000.00"))
    r = claim_svc.calculate_benefit(db, prot, cxl, reason_code="medical")
    assert r["outcome"] == "inconclusive"
    assert r["final_benefit_minor"] == 0


# ═══ Eligibility ═════════════════════════════════════════════════════════════
def test_claim_valid_active_protection(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    r = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert r["outcome"] == "created"
    assert r["status"] == "demo_confirmed"               # demo: terminal, never payable
    assert r["covered_loss_minor"] > 0
    assert r["benefit_minor"] == 0                       # refund amount undecided -> not payable


def test_claim_wrong_customer(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    other = Customer(customer_id=_next_id(), customer_code="OTHER", full_name="O",
                     email="o@example.test", mobile="9")
    db.add(other)
    db.flush()
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, other, prot.protection_ref, reason_code="medical")
    assert e.value.code == "not_found"


def test_claim_expired_protection(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, expires_in_hours=-1)
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert e.value.code == "protection_expired"


def test_claim_cancelled_protection(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, status="cancelled")
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert e.value.code == "protection_cancelled"


def test_claim_inactive_protection(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b, status="pending")
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert e.value.code == "protection_inactive"


def test_claim_unsupported_product_booking(db, customer):
    hotel = _hotel_booking(db, customer, ref="JHB-ZCC")
    prot = _protection(db, customer, hotel)              # protection points at a hotel booking_ref
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert e.value.code == "unsupported_product"


def test_claim_invalid_booking_status_not_cancellable(db, customer):
    b = _booking(db, customer, status="completed")       # not cancellable, no open cancellation
    _captured(db, b)
    prot = _protection(db, customer, b)
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert e.value.code == "not_cancellable"


def test_claim_missing_captured_payment_ineligible(db, customer):
    b = _booking(db, customer)                           # no captured payment
    prot = _protection(db, customer, b)
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert e.value.code == "ineligible"


def test_claim_partial_rejected(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    for bad in ("passenger", "segment", "partial_itinerary", "per_ticket"):
        with pytest.raises(ZeroCancellationClaimError) as e:
            claim_svc.create_claim(db, customer, prot.protection_ref,
                                   reason_code="medical", cancellation_type=bad)
        assert e.value.code == "partial_not_supported"


# ═══ Claim creation / linkage / lifecycle ════════════════════════════════════
def test_claim_creates_backing_cancellation(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    assert _cancellation_count(db) == 0
    r = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert _cancellation_count(db) == 1
    linked = db.scalar(select(CustomerCancellationRequest).where(
        CustomerCancellationRequest.cancellation_ref == r["cancellation_ref"]))
    assert linked is not None and linked.booking_ref == b.booking_ref


def test_claim_reuses_existing_cancellation(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    existing = _cancellation(db, customer, b, status="approved",
                             refund_amount=decimal.Decimal("7000.00"), ref="CXL-REUSE")
    r = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert r["cancellation_ref"] == "CXL-REUSE"
    assert _cancellation_count(db) == 1                  # reused, not duplicated


def test_claim_atomic_rollback_leaves_no_dangling_cancellation(db, customer, fixed_charge):
    fixed_charge(0.00)                                   # -> ineligible AFTER creating a cancellation
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    assert _cancellation_count(db) == 0
    with pytest.raises(ZeroCancellationClaimError) as e:
        claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert e.value.code == "ineligible"
    assert _cancellation_count(db) == 0                  # the new cancellation was rolled back
    assert _claim_count(db) == 0


def test_claim_duplicate_idempotency_key(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    r1 = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical", idempotency_key="k1")
    r2 = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical", idempotency_key="k1")
    assert r2["outcome"] == "existing" and r2["claim_ref"] == r1["claim_ref"]
    assert _claim_count(db) == 1


def test_claim_one_open_per_protection(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    r1 = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    r2 = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert r2["outcome"] == "existing" and r2["claim_ref"] == r1["claim_ref"]
    assert _claim_count(db) == 1


def test_rejected_claim_allows_resubmission_and_is_not_payable(db, customer):
    b = _booking(db, customer)
    _captured(db, b)
    prot = _protection(db, customer, b)
    r1 = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    # simulate an admin rejection (3C); rejected frees the one-open slot
    r1["claim"].status = "rejected"
    db.flush()
    r2 = claim_svc.create_claim(db, customer, prot.protection_ref, reason_code="medical")
    assert r2["outcome"] == "created" and r2["claim_ref"] != r1["claim_ref"]
    # the rejected claim stays rejected and un-payable (never silently revived)
    assert r1["claim"].status == "rejected"
    assert r1["claim"].benefit_minor == 0
