"""Zero Cancellation — Phase 5 Product C, Increment 2 model/schema tests.

NO REAL SUPPLIER OR PAYMENT IS EVER CALLED. The database is SQLite in memory and
the models' ``__table_args__`` mirror migration 0112, so every CHECK, UNIQUE and
partial-unique index that SQLite can enforce is exercised here. Foreign-key
integrity is NOT enforced by SQLite (PRAGMA foreign_keys is off, as in the rest
of the suite) and is verified on PostgreSQL by the migration pass instead.

Covered:
  - Protection: creation + required fields; flight-only CHECK; mode/status
    CHECKs; fee/benefit/booking-value non-negativity; idempotency + one-active
    partial-unique guards.
  - Claim: creation + protection relationship; always-linked cancellation_ref;
    status CHECK; benefit <= covered-loss cap; non-negativity; one-open-claim +
    idempotency guards.
  - Shared refund anchor: the new 'zero_cancellation_benefit' source is accepted;
    the exactly-one-anchor CHECK holds for ALL three source types; existing
    'cancellation' and 'price_drop_benefit' rows remain valid; ZC attempt-number
    uniqueness and one-in-flight partial-unique behave.
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base,
    Customer,
    CustomerCancellationRequest,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
    CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from tests.conftest import _next_id


def _tables():
    return [
        Customer.__table__,
        CustomerCancellationRequest.__table__,
        CustomerPriceDropProtection.__table__,
        CustomerPriceDropMonitorRun.__table__,
        CustomerPriceDropClaim.__table__,
        CustomerZeroCancellationProtection.__table__,
        CustomerZeroCancellationClaim.__table__,
        CustomerRefundAttempt.__table__,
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
    c = Customer(customer_id=_next_id(), customer_code=f"CUST-ZC-{_next_id()}",
                 full_name="ZC Traveller", email=f"zc{_next_id()}@example.test",
                 mobile="9000000111")
    db.add(c)
    db.flush()
    return c


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _protection(db, customer, *, ref=None, booking="JPH-ZC-001", product="flight",
                mode="demo", status="active", fee=49900, max_benefit=None,
                idem=None):
    p = CustomerZeroCancellationProtection(
        protection_id=_next_id(),
        protection_ref=ref or f"JZC-{_next_id():06d}",
        customer_id=customer.customer_id,
        booking_ref=booking,
        product=product,
        purchase_mode=mode,
        purchase_fee_minor=fee,
        currency="INR",
        purchase_status=status,
        max_benefit_minor=max_benefit,
        idempotency_key=idem,
    )
    db.add(p)
    db.flush()
    return p


def _cancellation(db, customer, *, ref=None, booking="JPH-ZC-001"):
    c = CustomerCancellationRequest(
        cancellation_id=_next_id(),
        cancellation_ref=ref or f"CXL-ZC-{_next_id():06d}",
        customer_id=customer.customer_id,
        product="flight",
        booking_ref=booking,
        status="approved",
        refund_amount=None,
    )
    db.add(c)
    db.flush()
    return c


def _claim(db, customer, protection, cancellation, *, ref=None, status="detected",
           covered_loss=200000, benefit=0, idem=None):
    cl = CustomerZeroCancellationClaim(
        claim_id=_next_id(),
        claim_ref=ref or f"JZCC-{_next_id():06d}",
        protection_id=protection.protection_id,
        customer_id=customer.customer_id,
        cancellation_ref=cancellation.cancellation_ref,
        status=status,
        covered_loss_minor=covered_loss,
        benefit_minor=benefit,
        idempotency_key=idem,
    )
    db.add(cl)
    db.flush()
    return cl


def _attempt(db, *, source_type, number=1, cancellation_ref=None,
             price_drop_claim_ref=None, zero_cancellation_claim_ref=None,
             status="pending", amount=50000, idem=None):
    a = CustomerRefundAttempt(
        refund_attempt_id=_next_id(),
        source_type=source_type,
        cancellation_ref=cancellation_ref,
        price_drop_claim_ref=price_drop_claim_ref,
        zero_cancellation_claim_ref=zero_cancellation_claim_ref,
        attempt_number=number,
        payment_table="customer_booking_payments",
        payment_row_id=_next_id(),
        provider="razorpay",
        idempotency_key=idem or f"rfnd-{_next_id()}",
        amount_minor=amount,
        currency="INR",
        status=status,
        approval_required=True,
    )
    db.add(a)
    db.flush()
    return a


# ── Protection ──────────────────────────────────────────────────────────────
def test_protection_create_defaults(db, customer):
    p = _protection(db, customer)
    assert p.protection_id is not None
    assert p.product == "flight"
    assert p.purchase_mode == "demo"
    assert p.purchase_status == "active"
    assert p.max_benefit_minor is None          # commercial value stays unset
    assert p.currency == "INR"


def test_protection_flight_only(db, customer):
    with pytest.raises(IntegrityError):
        _protection(db, customer, product="hotel")


def test_protection_invalid_status(db, customer):
    with pytest.raises(IntegrityError):
        _protection(db, customer, status="live")        # not a protection status


def test_protection_invalid_mode(db, customer):
    with pytest.raises(IntegrityError):
        _protection(db, customer, mode="sandbox")


def test_protection_negative_fee_rejected(db, customer):
    with pytest.raises(IntegrityError):
        _protection(db, customer, fee=-1)


def test_protection_negative_max_benefit_rejected(db, customer):
    with pytest.raises(IntegrityError):
        _protection(db, customer, max_benefit=-5)


def test_protection_one_active_per_booking(db, customer):
    _protection(db, customer, booking="JPH-DUP", status="active")
    with pytest.raises(IntegrityError):
        _protection(db, customer, booking="JPH-DUP", status="active")


def test_protection_cancelled_does_not_block_new_active(db, customer):
    _protection(db, customer, booking="JPH-REUSE", status="cancelled")
    # a cancelled protection is outside the partial index, so a new active one is fine
    p = _protection(db, customer, booking="JPH-REUSE", status="active")
    assert p.purchase_status == "active"


def test_protection_idempotency_unique(db, customer):
    _protection(db, customer, booking="JPH-A", idem="idem-zc-1")
    with pytest.raises(IntegrityError):
        _protection(db, customer, booking="JPH-B", idem="idem-zc-1")


def test_protection_ref_unique(db, customer):
    _protection(db, customer, ref="JZC-SAME", booking="JPH-X")
    with pytest.raises(IntegrityError):
        _protection(db, customer, ref="JZC-SAME", booking="JPH-Y")


# ── Claim ───────────────────────────────────────────────────────────────────
def test_claim_create_and_protection_link(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    cl = _claim(db, customer, p, c, covered_loss=200000, benefit=150000)
    assert cl.claim_id is not None
    assert cl.protection_id == p.protection_id
    assert cl.cancellation_ref == c.cancellation_ref
    assert cl.status == "detected"


def test_claim_requires_cancellation_ref(db, customer):
    p = _protection(db, customer)
    bad = CustomerZeroCancellationClaim(
        claim_id=_next_id(), claim_ref=f"JZCC-{_next_id():06d}",
        protection_id=p.protection_id, customer_id=customer.customer_id,
        cancellation_ref=None,                       # NOT NULL -> must fail
        status="detected", covered_loss_minor=1000, benefit_minor=0,
    )
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.flush()


def test_claim_invalid_status(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    with pytest.raises(IntegrityError):
        _claim(db, customer, p, c, status="paid")     # not in the vocabulary


def test_claim_benefit_capped_at_covered_loss(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    with pytest.raises(IntegrityError):
        _claim(db, customer, p, c, covered_loss=100000, benefit=100001)


def test_claim_negative_amounts_rejected(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    with pytest.raises(IntegrityError):
        _claim(db, customer, p, c, covered_loss=-1, benefit=0)


def test_claim_one_open_per_protection(db, customer):
    p = _protection(db, customer)
    c1 = _cancellation(db, customer, ref="CXL-ONE")
    _claim(db, customer, p, c1, ref="JZCC-OPEN1", status="pending_review")
    c2 = _cancellation(db, customer, ref="CXL-TWO")
    with pytest.raises(IntegrityError):
        _claim(db, customer, p, c2, ref="JZCC-OPEN2", status="detected")


def test_claim_rejected_does_not_block_new_claim(db, customer):
    p = _protection(db, customer)
    c1 = _cancellation(db, customer, ref="CXL-R1")
    _claim(db, customer, p, c1, ref="JZCC-REJ", status="rejected")
    c2 = _cancellation(db, customer, ref="CXL-R2")
    cl = _claim(db, customer, p, c2, ref="JZCC-NEW", status="detected")
    assert cl.status == "detected"


def test_claim_idempotency_unique(db, customer):
    p1 = _protection(db, customer, booking="JPH-I1")
    p2 = _protection(db, customer, booking="JPH-I2")
    c1 = _cancellation(db, customer, ref="CXL-I1")
    c2 = _cancellation(db, customer, ref="CXL-I2")
    _claim(db, customer, p1, c1, ref="JZCC-I1", idem="claim-idem-1")
    with pytest.raises(IntegrityError):
        _claim(db, customer, p2, c2, ref="JZCC-I2", idem="claim-idem-1")


# ── Shared refund anchor (CustomerRefundAttempt) ─────────────────────────────
def test_refund_zero_cancellation_source_accepted(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    cl = _claim(db, customer, p, c)
    a = _attempt(db, source_type="zero_cancellation_benefit",
                 zero_cancellation_claim_ref=cl.claim_ref)
    assert a.refund_attempt_id is not None
    assert a.source_type == "zero_cancellation_benefit"


def test_refund_zero_cancellation_requires_its_anchor(db, customer):
    with pytest.raises(IntegrityError):
        _attempt(db, source_type="zero_cancellation_benefit",
                 zero_cancellation_claim_ref=None)       # anchor missing


def test_refund_zero_cancellation_rejects_foreign_anchor(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    cl = _claim(db, customer, p, c)
    with pytest.raises(IntegrityError):
        _attempt(db, source_type="zero_cancellation_benefit",
                 zero_cancellation_claim_ref=cl.claim_ref,
                 cancellation_ref="CXL-STRAY")           # two anchors -> invalid


def test_refund_invalid_source_type_rejected(db, customer):
    with pytest.raises(IntegrityError):
        _attempt(db, source_type="mystery_benefit",
                 zero_cancellation_claim_ref="whatever")


def test_refund_existing_cancellation_source_still_valid(db, customer):
    c = _cancellation(db, customer)
    a = _attempt(db, source_type="cancellation", cancellation_ref=c.cancellation_ref)
    assert a.source_type == "cancellation"
    assert a.zero_cancellation_claim_ref is None


def test_refund_existing_price_drop_source_still_valid(db, customer):
    a = _attempt(db, source_type="price_drop_benefit",
                 price_drop_claim_ref="JPD-CLAIM-1")
    assert a.source_type == "price_drop_benefit"
    assert a.zero_cancellation_claim_ref is None


def test_refund_zc_attempt_number_unique_per_claim(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    cl = _claim(db, customer, p, c)
    _attempt(db, source_type="zero_cancellation_benefit",
             zero_cancellation_claim_ref=cl.claim_ref, number=1, status="failed")
    with pytest.raises(IntegrityError):
        _attempt(db, source_type="zero_cancellation_benefit",
                 zero_cancellation_claim_ref=cl.claim_ref, number=1, status="pending")


def test_refund_one_zc_in_flight_per_claim(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    cl = _claim(db, customer, p, c)
    _attempt(db, source_type="zero_cancellation_benefit",
             zero_cancellation_claim_ref=cl.claim_ref, number=1, status="pending")
    with pytest.raises(IntegrityError):
        _attempt(db, source_type="zero_cancellation_benefit",
                 zero_cancellation_claim_ref=cl.claim_ref, number=2, status="processing")


def test_refund_zc_terminal_then_new_in_flight_ok(db, customer):
    p = _protection(db, customer)
    c = _cancellation(db, customer)
    cl = _claim(db, customer, p, c)
    _attempt(db, source_type="zero_cancellation_benefit",
             zero_cancellation_claim_ref=cl.claim_ref, number=1, status="failed")
    # a terminal (failed) attempt is outside the one-in-flight partial index,
    # so a fresh pending retry with a new number is allowed
    a2 = _attempt(db, source_type="zero_cancellation_benefit",
                  zero_cancellation_claim_ref=cl.claim_ref, number=2, status="pending")
    assert a2.status == "pending"
