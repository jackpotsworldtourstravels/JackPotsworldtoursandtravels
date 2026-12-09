"""Zero Cancellation — Product C, Increment 3A: purchase & activation service.

NO REAL SUPPLIER OR PAYMENT IS EVER CALLED. SQLite in memory; demo mode forced.
Covers configuration (fail-closed), fee calculation/rounding, purchase lifecycle,
booking eligibility, and the live-payment safety boundary. Concurrency under a real
unique index is proved separately on PostgreSQL (see
tests/zc_purchase_concurrency_check.py) — SQLite alone cannot show it.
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
    CustomerHotelBooking,
    CustomerHotelBookingPayment,
    CustomerPackageBooking,
    CustomerPackageBookingPayment,
    CustomerPaymentStatus,
    CustomerZeroCancellationProtection,
    FlightProductConfig,
)
from app.services import flight_products_service as products
from app.services import flight_supplier_service as supplier
from app.services import zero_cancellation_service as svc
from app.services.zero_cancellation_service import ZeroCancellationError
from tests.conftest import _next_id


def _tables():
    return [
        Customer.__table__,
        CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerZeroCancellationProtection.__table__,
        FlightProductConfig.__table__,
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
def _demo_mode(monkeypatch):
    monkeypatch.setattr(supplier, "active_provider", lambda: "demo")
    monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: False)


def _go_live(monkeypatch):
    monkeypatch.setattr(supplier, "active_provider", lambda: "tbo")
    monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: True)


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code=f"CUST-ZCS-{_next_id()}",
                 full_name="ZC Svc", email=f"zcs{_next_id()}@example.test", mobile="9000000222")
    db.add(c)
    db.flush()
    return c


VALID_SETTINGS = {
    "protection_rate_pct": 5,
    "benefit_rate_pct": 80,
    "max_benefit_minor": 500000,
    "eligible_value_basis": "total_amount",
    "coverage_window_hours": 72,
    "covered_reasons": ["medical", "bereavement"],
}


def _enable(db, **overrides):
    s = dict(VALID_SETTINGS)
    s.update(overrides)
    products.set_config(db, "zero_cancellation", enabled=True, settings=s)
    db.flush()


def _booking(db, customer, *, ref="JPH-ZCS-1", status="confirmed", total="10000.00",
             base="9000.00", taxes="1000.00", product_type="flight", currency="INR"):
    b = CustomerBooking(
        customer_booking_id=_next_id(), booking_ref=ref, customer_id=customer.customer_id,
        product_type=product_type, status=status, journey_type="one_way",
        base_fare=decimal.Decimal(base), taxes=decimal.Decimal(taxes),
        total_amount=decimal.Decimal(total), currency=currency,
        travel_date=dt.date(2026, 12, 20),
    )
    db.add(b)
    db.flush()
    return b


def _captured(db, booking, *, amount="10000.00"):
    p = CustomerBookingPayment(
        customer_booking_payment_id=_next_id(), customer_booking_id=booking.customer_booking_id,
        method="gateway", status=CustomerPaymentStatus.CAPTURED.value,
        amount=decimal.Decimal(amount), currency="INR", provider="razorpay",
        provider_order_id=f"order_{_next_id()}", provider_payment_id=f"pay_{_next_id()}",
    )
    db.add(p)
    db.flush()
    return p


def _ready(db, customer, **bk):
    b = _booking(db, customer, **bk)
    _captured(db, b, amount=str(bk.get("total", "10000.00")))
    return b


def _payment_count(db):
    return db.scalar(select(func.count()).select_from(CustomerBookingPayment))


def _protection_count(db):
    return db.scalar(select(func.count()).select_from(CustomerZeroCancellationProtection))


# ── Configuration (fail-closed) ──────────────────────────────────────────────
def test_config_disabled(db, customer):
    b = _ready(db, customer)
    with pytest.raises(ZeroCancellationError) as e:
        svc.quote(db, customer, b.booking_ref)
    assert e.value.code == "config_disabled"


def test_config_missing_settings(db, customer):
    products.set_config(db, "zero_cancellation", enabled=True, settings=None)
    db.flush()
    b = _ready(db, customer)
    with pytest.raises(ZeroCancellationError) as e:
        svc.quote(db, customer, b.booking_ref)
    assert e.value.code in ("config_missing", "config_incomplete")


@pytest.mark.parametrize("missing", ["protection_rate_pct", "benefit_rate_pct",
                                     "max_benefit_minor", "eligible_value_basis",
                                     "coverage_window_hours", "covered_reasons"])
def test_config_missing_required_key(db, customer, missing):
    s = {k: v for k, v in VALID_SETTINGS.items() if k != missing}
    products.set_config(db, "zero_cancellation", enabled=True, settings=s)
    db.flush()
    b = _ready(db, customer)
    with pytest.raises(ZeroCancellationError) as e:
        svc.quote(db, customer, b.booking_ref)
    assert e.value.code == "config_incomplete"


@pytest.mark.parametrize("bad", [
    {"protection_rate_pct": 0}, {"protection_rate_pct": 150},
    {"benefit_rate_pct": 0}, {"benefit_rate_pct": 200},
    {"max_benefit_minor": -1}, {"eligible_value_basis": "whatever"},
    {"coverage_window_hours": 0}, {"covered_reasons": []},
])
def test_config_invalid_values(db, customer, bad):
    _enable(db, **bad)
    b = _ready(db, customer)
    with pytest.raises(ZeroCancellationError) as e:
        svc.quote(db, customer, b.booking_ref)
    assert e.value.code in ("config_invalid", "config_incomplete")


def test_config_valid(db, customer):
    _enable(db)
    b = _ready(db, customer)
    q = svc.quote(db, customer, b.booking_ref)
    assert q["fee_minor"] > 0 and q["currency"] == "INR"


# ── Fee calculation ──────────────────────────────────────────────────────────
def test_fee_percentage(db, customer):
    _enable(db)  # 5% of total_amount 10000.00 -> 500.00 -> 50000 minor
    b = _ready(db, customer)
    q = svc.quote(db, customer, b.booking_ref)
    assert q["eligible_value_minor"] == 1000000
    assert q["fee_minor"] == 50000


def test_fee_minor_unit_precision(db, customer):
    _enable(db, protection_rate_pct=10)  # 10% of 123.45 -> 12.345 -> 1234.5 minor -> 1235
    b = _ready(db, customer, total="123.45")
    q = svc.quote(db, customer, b.booking_ref)
    assert q["eligible_value_minor"] == 12345
    assert q["fee_minor"] == 1235  # ROUND_HALF_UP


def test_fee_rounding_half_up(db, customer):
    _enable(db, protection_rate_pct=50)  # 50% of 1.01 -> 0.505 -> 50.5 minor -> 51
    b = _ready(db, customer, total="1.01", base="1.01", taxes="0.00")
    q = svc.quote(db, customer, b.booking_ref)
    assert q["eligible_value_minor"] == 101
    assert q["fee_minor"] == 51


def test_fee_basis_base_fare(db, customer):
    _enable(db, eligible_value_basis="base_fare")  # 5% of base 9000 -> 45000 minor
    b = _ready(db, customer)
    q = svc.quote(db, customer, b.booking_ref)
    assert q["eligible_value_minor"] == 900000
    assert q["fee_minor"] == 45000


def test_fee_invalid_zero_value(db, customer):
    _enable(db, eligible_value_basis="base_fare")
    b = _ready(db, customer, base="0.00")
    with pytest.raises(ZeroCancellationError) as e:
        svc.quote(db, customer, b.booking_ref)
    assert e.value.code == "invalid_booking_value"


def test_value_band_below_min(db, customer):
    _enable(db, min_booking_value_minor=2000000)  # needs >= 20000.00; booking is 10000
    b = _ready(db, customer)
    with pytest.raises(ZeroCancellationError) as e:
        svc.quote(db, customer, b.booking_ref)
    assert e.value.code == "below_min_value"


# ── Purchase lifecycle ───────────────────────────────────────────────────────
def test_demo_purchase_activates(db, customer):
    _enable(db)
    b = _ready(db, customer)
    before = _payment_count(db)
    r = svc.create(db, customer, b.booking_ref, accepted_terms_version="zc-v1")
    assert r["outcome"] == "created"
    assert r["demo"] is True
    assert r["purchase_status"] == "active"
    assert r["protection"].purchase_mode == "demo"
    assert r["protection"].fee_provider == "demo"
    # demo NEVER carries a capture timestamp — no real money moved
    assert r["protection"].fee_paid_at is None
    assert r["protection"].activated_at is not None
    assert r["protection"].expires_at is not None
    assert r["protection"].coverage_snapshot["protection_rate_pct"] == "5"
    # the premium is on the protection row — NOT a CustomerBookingPayment
    assert _payment_count(db) == before


def test_duplicate_idempotency_key(db, customer):
    _enable(db)
    b = _ready(db, customer)
    r1 = svc.create(db, customer, b.booking_ref, idempotency_key="zc-idem-1")
    r2 = svc.create(db, customer, b.booking_ref, idempotency_key="zc-idem-1")
    assert r2["outcome"] == "existing"
    assert r2["protection_ref"] == r1["protection_ref"]
    assert _protection_count(db) == 1


def test_duplicate_active_protection_returns_existing(db, customer):
    _enable(db)
    b = _ready(db, customer)
    r1 = svc.create(db, customer, b.booking_ref)
    r2 = svc.create(db, customer, b.booking_ref)  # no idem key, same booking
    assert r2["outcome"] == "existing"
    assert r2["protection_ref"] == r1["protection_ref"]
    assert _protection_count(db) == 1


def test_expired_protection_does_not_block_new(db, customer):
    _enable(db)
    b = _ready(db, customer)
    r1 = svc.create(db, customer, b.booking_ref)
    # force expiry in the past, then a new purchase is allowed
    r1["protection"].expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)
    db.flush()
    r2 = svc.create(db, customer, b.booking_ref)
    assert r2["outcome"] == "created"
    assert r2["protection_ref"] != r1["protection_ref"]
    assert r1["protection"].purchase_status == "expired"


def test_expiry_settlement_and_no_reactivation(db, customer):
    _enable(db)
    b = _ready(db, customer)
    r = svc.create(db, customer, b.booking_ref)
    prot = r["protection"]
    prot.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.flush()
    assert svc.is_expired(prot) is True
    svc.settle_expiry(db, prot)
    assert prot.purchase_status == "expired"
    # cannot be cancelled (reactivated) once expired
    with pytest.raises(ZeroCancellationError) as e:
        svc.cancel(db, customer, prot.protection_ref)
    assert e.value.code == "not_cancellable"


def test_process_expiries_sweep(db, customer):
    _enable(db)
    b = _ready(db, customer)
    r = svc.create(db, customer, b.booking_ref)
    r["protection"].expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
    db.flush()
    out = svc.process_expiries(db)
    assert out["expired"] == 1
    assert r["protection"].purchase_status == "expired"


def test_cancel_active(db, customer):
    _enable(db)
    b = _ready(db, customer)
    r = svc.create(db, customer, b.booking_ref)
    out = svc.cancel(db, customer, r["protection_ref"])
    assert out["purchase_status"] == "cancelled"


def test_activate_invalid_transition(db, customer):
    _enable(db)
    cfg = svc.validate_config(db)
    # a non-pending protection cannot be (re)activated
    prot = CustomerZeroCancellationProtection(
        protection_id=_next_id(), protection_ref="JZC-X", customer_id=customer.customer_id,
        booking_ref="JPH-X", product="flight", purchase_mode="demo", purchase_fee_minor=1,
        currency="INR", purchase_status="expired",
    )
    with pytest.raises(ZeroCancellationError) as e:
        svc._activate(prot, cfg, dt.datetime.now(dt.timezone.utc))
    assert e.value.code == "invalid_transition"


# ── Booking eligibility ──────────────────────────────────────────────────────
def test_wrong_customer(db, customer):
    _enable(db)
    other = Customer(customer_id=_next_id(), customer_code="OTHER", full_name="Other",
                     email="other@example.test", mobile="9")
    db.add(other)
    db.flush()
    b = _ready(db, other)  # booking belongs to `other`
    with pytest.raises(ZeroCancellationError) as e:
        svc.create(db, customer, b.booking_ref)
    assert e.value.code == "not_found"   # ownership failure masked as 404


def test_invalid_booking_status(db, customer):
    _enable(db)
    b = _ready(db, customer, status="pending")
    with pytest.raises(ZeroCancellationError) as e:
        svc.create(db, customer, b.booking_ref)
    assert e.value.code == "invalid_booking_status"


def test_unsupported_product(db, customer):
    _enable(db)
    b = _ready(db, customer, product_type="hotel")
    with pytest.raises(ZeroCancellationError) as e:
        svc.create(db, customer, b.booking_ref)
    assert e.value.code in ("unsupported_product", "not_found")


def test_no_captured_payment(db, customer):
    _enable(db)
    b = _booking(db, customer)  # booking but NO captured payment
    with pytest.raises(ZeroCancellationError) as e:
        svc.create(db, customer, b.booking_ref)
    assert e.value.code == "no_captured_payment"


def test_failed_purchase_creates_no_row(db, customer):
    _enable(db)
    b = _booking(db, customer)  # no captured payment -> purchase fails
    with pytest.raises(ZeroCancellationError):
        svc.create(db, customer, b.booking_ref)
    assert _protection_count(db) == 0


# ── Live-payment safety ──────────────────────────────────────────────────────
def test_live_mode_unavailable_creates_nothing(db, customer, monkeypatch):
    _enable(db)
    b = _ready(db, customer)
    _go_live(monkeypatch)
    assert products.mode() == "live"
    pay_before = _payment_count(db)
    with pytest.raises(ZeroCancellationError) as e:
        svc.create(db, customer, b.booking_ref)
    assert e.value.code == "live_premium_unavailable"
    assert _protection_count(db) == 0          # no record
    assert _payment_count(db) == pay_before    # no captured payment created


def test_demo_creates_no_booking_payment(db, customer):
    _enable(db)
    b = _ready(db, customer)
    before = _payment_count(db)
    svc.create(db, customer, b.booking_ref)
    assert _payment_count(db) == before        # premium is on the protection row only


# ── Demo payment-semantics audit (Increment 3A final) ────────────────────────
def test_demo_has_no_real_captured_premium(db, customer):
    """Property 1/5: a demo purchase is not a real captured premium and nothing
    can read a non-null fee_paid_at as proof of payment — because demo leaves it
    NULL, distinguished only by mode/provider."""
    _enable(db)
    b = _ready(db, customer)
    prot = svc.create(db, customer, b.booking_ref)["protection"]
    assert prot.purchase_mode == "demo"
    assert prot.fee_provider == "demo"
    assert prot.fee_paid_at is None
    assert svc.represents_real_premium(prot) is False


def test_demo_excluded_from_live_revenue_query(db, customer):
    """Property 3: the canonical 'real premium revenue' filter
    (purchase_mode='live' AND fee_paid_at IS NOT NULL) excludes demo rows."""
    _enable(db)
    b = _ready(db, customer)
    svc.create(db, customer, b.booking_ref)
    real_revenue_minor = db.scalar(
        select(func.coalesce(func.sum(CustomerZeroCancellationProtection.purchase_fee_minor), 0)).where(
            CustomerZeroCancellationProtection.purchase_mode == "live",
            CustomerZeroCancellationProtection.fee_paid_at.isnot(None),
        )
    )
    assert real_revenue_minor == 0             # the demo purchase contributes nothing


def test_demo_and_live_distinguishable_in_queries(db, customer):
    _enable(db)
    b = _ready(db, customer)
    svc.create(db, customer, b.booking_ref)
    demo_rows = db.scalar(select(func.count()).select_from(CustomerZeroCancellationProtection).where(
        CustomerZeroCancellationProtection.purchase_mode == "demo"))
    live_rows = db.scalar(select(func.count()).select_from(CustomerZeroCancellationProtection).where(
        CustomerZeroCancellationProtection.purchase_mode == "live"))
    assert demo_rows == 1 and live_rows == 0


def test_activate_live_requires_real_capture(db, customer):
    """Property 4/5: a LIVE protection cannot activate without a capture timestamp,
    and once a real fee_paid_at is present it activates and reads as real premium."""
    _enable(db)
    cfg = svc.validate_config(db)
    now = dt.datetime.now(dt.timezone.utc)
    live = CustomerZeroCancellationProtection(
        protection_id=_next_id(), protection_ref="JZC-LIVE", customer_id=customer.customer_id,
        booking_ref="JPH-LIVE", product="flight", purchase_mode="live", purchase_fee_minor=50000,
        currency="INR", purchase_status="pending", fee_provider="razorpay", fee_paid_at=None,
    )
    with pytest.raises(ZeroCancellationError) as e:
        svc._activate(live, cfg, now)
    assert e.value.code == "not_payable"
    assert svc.represents_real_premium(live) is False
    # a verified capture timestamp allows activation and marks it as real premium
    live.fee_paid_at = now
    svc._activate(live, cfg, now)
    assert live.purchase_status == "active"
    assert svc.represents_real_premium(live) is True
