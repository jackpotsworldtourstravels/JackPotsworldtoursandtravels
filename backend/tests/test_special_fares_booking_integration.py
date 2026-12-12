"""Product D Phase 3 — Special Fares integrated into the REAL booking lifecycle.

Drives ``customer_booking_service.create_booking`` / ``create_multi_segment_booking``
/ ``record_payment`` directly (SQLite), with the pricing engine and the ref
sequence stubbed, so these tests prove the ACTUAL booking flow validates and
persists special fares — not that the service exists in isolation. No real
supplier/payment. Server derives eligibility, availability and price; the client
supplies only the category name.
"""
from __future__ import annotations

import datetime as dt
import decimal

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base, Customer, CustomerBooking, CustomerBookingAddon, CustomerBookingPassenger,
    CustomerBookingPayment, CustomerBookingSegment, FlightProductConfig,
)
from app.services import customer_booking_service as cbs
from tests.conftest import _next_id


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[
        Customer.__table__, CustomerBooking.__table__, CustomerBookingPassenger.__table__,
        CustomerBookingSegment.__table__, CustomerBookingAddon.__table__,
        CustomerBookingPayment.__table__, FlightProductConfig.__table__,
    ])
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code=f"CUS-SFB-{_next_id()}",
                 full_name="SF Booking", email=f"sfb{_next_id()}@example.test", mobile="9000000777")
    db.add(c)
    db.flush()
    return c


@pytest.fixture()
def config(db):
    db.add(FlightProductConfig(product_code="special_fares", enabled=True, settings={"categories": {
        "student": {"enabled": True, "min_age": 12, "max_age": 30, "demo_discount_pct": 15},
        "senior": {"enabled": True, "min_age": 60, "demo_discount_pct": 20},
        "corporate": {"enabled": True},
        "promotional": {"enabled": True, "demo_discount_pct": 10},
    }}))
    db.flush()


_PRICED = {
    "base_fare": decimal.Decimal("9000"), "taxes": decimal.Decimal("1000"),
    "seat_charges": decimal.Decimal("0"), "baggage_total": decimal.Decimal("0"),
    "meal_total": decimal.Decimal("0"), "service_total": decimal.Decimal("0"),
    "discount": decimal.Decimal("0"), "total_amount": decimal.Decimal("10000"),
    "currency": "INR", "coupon_code": None, "coupon_error": None,
    "priced_seats": [], "addon_rows": [],
}


@pytest.fixture(autouse=True)
def _stub(monkeypatch):
    monkeypatch.setattr(cbs.pricing, "quote", lambda *a, **k: dict(_PRICED))
    monkeypatch.setattr(cbs.pricing, "record_redemption", lambda *a, **k: None)
    monkeypatch.setattr(cbs, "next_booking_ref", lambda db: f"JPB{_next_id():06d}")


def _dob(age):
    return dt.date.today() - dt.timedelta(days=age * 365 + 10)


def _pax(*, age=None, contact=True, category=None, ttype="adult", **extra):
    p = {"traveller_type": ttype, "first_name": "A", "last_name": "B", "is_contact": contact}
    if age is not None:
        p["date_of_birth"] = _dob(age)
    if category is not None:
        p["special_fare_category"] = category
    p.update(extra)
    return p


def _payload(passengers):
    return {"flight": {"flight_key": "k", "flight_number": "6E815", "cabin_class": "economy",
                       "is_international": False, "travel_date": dt.date.today() + dt.timedelta(days=30)},
            "passengers": passengers}


def _passengers(db, booking):
    return db.execute(select(CustomerBookingPassenger).where(
        CustomerBookingPassenger.customer_booking_id == booking.customer_booking_id)
        .order_by(CustomerBookingPassenger.passenger_index)).scalars().all()


# ═══ Ordinary bookings unaffected ════════════════════════════════════════════
def test_ordinary_booking_no_special_fare(db, customer, config):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=40)]))
    db.commit()
    p = _passengers(db, bk)[0]
    assert p.special_fare_category is None and p.special_fare_price_minor is None


def test_ordinary_booking_without_config_row(db, customer):   # no special_fares config at all
    bk = cbs.create_booking(db, customer, _payload([_pax(age=40)]))
    db.commit()
    assert _passengers(db, bk)[0].special_fare_category is None


# ═══ Valid selections validated + persisted ══════════════════════════════════
def test_senior_selection_persisted(db, customer, config):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=65, category="senior")]))
    db.commit()
    p = _passengers(db, bk)[0]
    assert p.special_fare_category == "senior" and p.special_fare_mode == "demo"
    assert p.regular_price_minor == 1000000 and p.special_fare_price_minor == 800000   # 20% off
    assert p.special_fare_eligibility["rule"] == "min_age"
    assert p.special_fare_supplier_ref is None                 # demo: no fabricated supplier ref


def test_student_selection_persisted(db, customer, config):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=20, category="student")]))
    db.commit()
    p = _passengers(db, bk)[0]
    assert p.special_fare_category == "student" and p.special_fare_price_minor == 850000   # 15% off


# ═══ Fail-closed rejections roll the whole booking back ══════════════════════
def _expect_rollback(db, customer, payload, match):
    with pytest.raises(cbs.BookingError, match=match):
        cbs.create_booking(db, customer, payload)
    db.rollback()
    assert db.scalar(select(func.count()).select_from(CustomerBooking)) == 0
    assert db.scalar(select(func.count()).select_from(CustomerBookingPassenger)) == 0


def test_ineligible_age_rejected_and_rolls_back(db, customer, config):
    _expect_rollback(db, customer, _payload([_pax(age=40, category="senior")]), "not eligible|Special fare")


def test_disabled_category_rejected(db, customer):
    db.add(FlightProductConfig(product_code="special_fares", enabled=True, settings={"categories": {
        "senior": {"enabled": False, "min_age": 60, "demo_discount_pct": 20}}}))
    db.flush()
    _expect_rollback(db, customer, _payload([_pax(age=65, category="senior")]), "Special fare")


def test_product_disabled_rejected(db, customer):
    db.add(FlightProductConfig(product_code="special_fares", enabled=False, settings={"categories": {
        "senior": {"enabled": True, "min_age": 60, "demo_discount_pct": 20}}}))
    db.flush()
    _expect_rollback(db, customer, _payload([_pax(age=65, category="senior")]), "Special fare")


def test_corporate_unsupported_in_demo_rejected(db, customer, config):
    _expect_rollback(db, customer, _payload([_pax(age=40, category="corporate")]), "Special fare")


def test_unknown_category_rejected(db, customer, config):
    _expect_rollback(db, customer, _payload([_pax(age=40, category="armed_forces")]), "Special fare")


def test_client_supplied_price_is_ignored(db, customer, config):
    # A malicious client crams price/discount/supplier fields into the passenger;
    # the server reads only the category and derives everything itself.
    bk = cbs.create_booking(db, customer, _payload([_pax(
        age=65, category="senior", special_fare_price_minor=1, regular_price_minor=1,
        special_fare_supplier_ref="FAKE")]))
    db.commit()
    p = _passengers(db, bk)[0]
    assert p.special_fare_price_minor == 800000      # server value, not the client's 1
    assert p.special_fare_supplier_ref is None       # client "FAKE" ignored


# ═══ Multi-passenger / multi-segment ═════════════════════════════════════════
def test_multi_passenger_independent_eligibility(db, customer, config):
    # one eligible senior, one eligible student, one ordinary adult
    bk = cbs.create_booking(db, customer, _payload([
        _pax(age=65, category="senior", contact=True),
        _pax(age=20, category="student", contact=False),
        _pax(age=40, contact=False),
    ]))
    db.commit()
    rows = _passengers(db, bk)
    assert rows[0].special_fare_category == "senior"
    assert rows[1].special_fare_category == "student"
    assert rows[2].special_fare_category is None


def test_multi_passenger_one_ineligible_rolls_back_all(db, customer, config):
    _expect_rollback(db, customer, _payload([
        _pax(age=65, category="senior", contact=True),
        _pax(age=40, category="senior", contact=False),   # ineligible → whole booking fails
    ]), "Special fare")


def test_multi_segment_booking_persists_snapshot(db, customer, config):
    seg = {"flight": {"flight_key": "k", "flight_number": "6E815", "cabin_class": "economy",
                      "is_international": False, "travel_date": dt.date.today() + dt.timedelta(days=30)}}
    payload = {"segments": [seg, seg], "journey_type": "round_trip",
               "passengers": [_pax(age=65, category="senior")]}
    bk = cbs.create_multi_segment_booking(db, customer, payload)
    db.commit()
    p = _passengers(db, bk)[0]
    # regular base is summed across 2 segments: (9000+1000)*2 = 20000 → 2,000,000 minor; 20% off → 1,600,000
    assert p.special_fare_category == "senior"
    assert p.regular_price_minor == 2000000 and p.special_fare_price_minor == 1600000


# ═══ Pre-payment revalidation gate ═══════════════════════════════════════════
def test_record_payment_revalidates_fail_closed(db, customer, config):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=65, category="senior")]))
    db.commit()
    # Admin disables the category AFTER booking, before payment.
    cfg = db.get(FlightProductConfig, "special_fares")
    cfg.settings = {"categories": {"senior": {"enabled": False, "min_age": 60, "demo_discount_pct": 20}}}
    db.flush()
    with pytest.raises(cbs.BookingError, match="no longer valid|revalidation"):
        cbs.record_payment(db, bk, "upi")
    # no payment row was written
    assert bk.status == "pending"


def test_record_payment_ok_for_ordinary_booking(db, customer, config):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=40)]))
    db.commit()
    pay = cbs.record_payment(db, bk, "upi")   # no special fare → revalidation is a no-op
    assert pay.status == "pending"


# ═══ /checkout (start_checkout) revalidation gate — the second payment path ══
class _ReachedAdapter(Exception):
    """Raised by a stubbed provider lookup to prove start_checkout got PAST the
    Special Fares revalidation gate (i.e. the gate passed) without opening a real
    session."""


@pytest.fixture()
def _checkout_adapter_sentinel(monkeypatch):
    # get_provider_for_booking is the FIRST thing start_checkout calls AFTER the
    # revalidation gate. Making it raise proves whether the gate let us through.
    def _boom(*a, **k):
        raise _ReachedAdapter()
    monkeypatch.setattr(cbs.payment_providers, "get_provider_for_booking", _boom)


def _no_payment_rows(db):
    from app.models_customer import CustomerBookingPayment as _P
    return db.scalar(select(func.count()).select_from(_P)) == 0


def test_checkout_ordinary_passes_gate(db, customer, config, _checkout_adapter_sentinel):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=40)]))
    db.commit()
    with pytest.raises(_ReachedAdapter):     # gate is a no-op → checkout proceeds to the adapter
        cbs.start_checkout(db, customer, bk, idempotency_key="idem-check-1")


def test_checkout_valid_special_fare_passes_gate(db, customer, config, _checkout_adapter_sentinel):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=65, category="senior")]))
    db.commit()
    with pytest.raises(_ReachedAdapter):     # valid senior → gate passes → proceeds to the adapter
        cbs.start_checkout(db, customer, bk, idempotency_key="idem-check-2")


def test_checkout_disabled_category_blocked_no_session(db, customer, config, _checkout_adapter_sentinel):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=65, category="senior")]))
    db.commit()
    cfg = db.get(FlightProductConfig, "special_fares")
    cfg.settings = {"categories": {"senior": {"enabled": False, "min_age": 60, "demo_discount_pct": 20}}}
    db.flush()
    with pytest.raises(cbs.BookingError, match="no longer valid|revalidation"):
        cbs.start_checkout(db, customer, bk, idempotency_key="idem-check-3")
    assert _no_payment_rows(db)              # adapter sentinel never reached; no session/payment row


def test_checkout_product_disabled_blocked(db, customer, config, _checkout_adapter_sentinel):
    bk = cbs.create_booking(db, customer, _payload([_pax(age=65, category="senior")]))
    db.commit()
    cfg = db.get(FlightProductConfig, "special_fares")
    cfg.enabled = False
    db.flush()
    with pytest.raises(cbs.BookingError):
        cbs.start_checkout(db, customer, bk, idempotency_key="idem-check-4")
    assert _no_payment_rows(db)


def test_checkout_gate_runs_before_provider_lookup(db, customer, config):
    # Definitive ordering proof: patch the gate to a sentinel and confirm checkout
    # calls it (so no payment path can skip Special Fares revalidation).
    called = {"n": 0}
    import app.services.customer_booking_service as _cbs
    orig = _cbs.revalidate_special_fares
    try:
        def _spy(db_, booking_):
            called["n"] += 1
            return orig(db_, booking_)
        _cbs.revalidate_special_fares = _spy
        bk = cbs.create_booking(db, customer, _payload([_pax(age=40)]))
        db.commit()
        import app.services.payments as _pp
        _orig_get = _pp.get_provider_for_booking
        _pp.get_provider_for_booking = lambda *a, **k: (_ for _ in ()).throw(_ReachedAdapter())
        try:
            with pytest.raises(_ReachedAdapter):
                cbs.start_checkout(db, customer, bk, idempotency_key="idem-check-5")
        finally:
            _pp.get_provider_for_booking = _orig_get
        assert called["n"] == 1              # the checkout path invoked the gate
    finally:
        _cbs.revalidate_special_fares = orig
