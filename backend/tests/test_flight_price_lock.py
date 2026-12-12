"""Phase 5 Product A — Internal Price Hold, service layer.

Drives ``price_lock_service`` and ``flight_products_service`` against an in-memory
SQLite database (the conftest JSONB/BigInteger shims make the Postgres columns
render) with NO real supplier, payment or booking. It pins the contract the
product exists to keep:

* capability is honest — a product is offered only when BUILT and admin-ENABLED,
  and demo mode takes no real money;
* a hold is idempotent by key and by quote identity (one live hold per quote);
* expiry is DERIVED (a hold past its window reads expired) and settled by a
  callable pass, forfeiting or refunding the fee per the terms;
* conversion revalidates the fare, requires confirmation on a change, credits the
  fee toward the booking, and never moves money itself;
* cancellation forfeits the fee; ownership is a filter, not an afterthought.
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base, Customer, CustomerBooking, CustomerPriceLock, FlightProductConfig,
)
from app.services import flight_products_service as products
from app.services import price_lock_service as pl


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[
        Customer.__table__,
        CustomerBooking.__table__,
        FlightProductConfig.__table__,
        CustomerPriceLock.__table__,
    ])
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


_IDS = {"n": 5000}


def _id():
    _IDS["n"] += 1
    return _IDS["n"]


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_id(), customer_code="C1", full_name="A Traveller",
                 email="a@example.test", mobile="9000000001")
    db.add(c)
    db.flush()
    return c


@pytest.fixture()
def other(db):
    c = Customer(customer_id=_id(), customer_code="C2", full_name="B Traveller",
                 email="b@example.test", mobile="9000000002")
    db.add(c)
    db.flush()
    return c


@pytest.fixture()
def enabled(db):
    products.set_config(db, "price_lock", enabled=True)
    db.flush()


def _params(price_minor=500000, **over):
    p = {
        "from": "HYD", "to": "CJB", "date": "2099-01-20", "trip_type": "one_way",
        "cabin": "economy", "airline": "IndiGo", "flight_number": "6E6424",
        "flight_key": "k1", "adults": 1, "children": 0, "infants": 0,
        "price_minor": price_minor,
    }
    p.update(over)
    return p


# --- capability -------------------------------------------------------------
def test_disabled_product_is_not_available(db):
    cap = pl.capability(db)
    assert cap["available"] is False and cap["enabled"] is False
    assert "not currently available" in cap["message"]


def test_enabled_product_is_available_in_demo_mode(db, enabled):
    cap = pl.capability(db)
    assert cap["available"] is True and cap["mode"] == "demo"
    assert "no real payment is taken" in cap["message"]


def test_unbuilt_products_never_available_even_if_enabled(db):
    products.set_config(db, "zero_cancellation", enabled=True)
    db.flush()
    assert products.capability(db, "zero_cancellation")["available"] is False
    assert products.capability(db, "zero_cancellation")["built"] is False


# --- quote ------------------------------------------------------------------
def test_quote_reports_fee_duration_and_terms(db, enabled):
    q = pl.quote(db, _params())
    assert q["fee_minor"] == pl.DEFAULT_SETTINGS["fee_minor"]
    assert q["duration_hours"] == pl.DEFAULT_SETTINGS["duration_hours"]
    assert any("not a guaranteed fare lock" in t for t in q["terms"])
    assert q["label"] == "Internal Price Hold"


# --- create -----------------------------------------------------------------
def test_create_opens_a_held_demo_hold(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    assert lock.status == "held"
    assert lock.fee_mode == "demo" and lock.fee_status == "captured"
    assert lock.fee_minor == pl.DEFAULT_SETTINGS["fee_minor"]
    assert lock.locked_price_minor == 500000
    assert lock.expires_at is not None and lock.lock_ref.startswith("JPL-")


def test_create_refused_when_unavailable(db, customer):
    with pytest.raises(pl.PriceLockError) as exc:
        pl.create(db, customer, _params())
    assert exc.value.status_code == 409 and exc.value.code == "unavailable"


def test_create_rejects_bad_price(db, customer, enabled):
    with pytest.raises(pl.PriceLockError):
        pl.create(db, customer, _params(price_minor=0))


def test_create_is_idempotent_by_key(db, customer, enabled):
    a = pl.create(db, customer, _params(), idempotency_key="key-1")
    b = pl.create(db, customer, _params(price_minor=999999), idempotency_key="key-1")
    assert a.price_lock_id == b.price_lock_id            # same key -> same hold
    assert b.locked_price_minor == 500000               # the first one, not re-priced


def test_one_live_hold_per_identical_quote(db, customer, enabled):
    a = pl.create(db, customer, _params())
    b = pl.create(db, customer, _params())              # same quote, no key
    assert a.price_lock_id == b.price_lock_id
    assert db.query(CustomerPriceLock).count() == 1


def test_different_customers_get_their_own_holds(db, customer, other, enabled):
    a = pl.create(db, customer, _params())
    b = pl.create(db, other, _params())
    assert a.price_lock_id != b.price_lock_id


# --- derived expiry ---------------------------------------------------------
def test_hold_past_window_reads_expired(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    lock.expires_at = pl._now() - dt.timedelta(minutes=1)
    db.flush()
    assert pl.is_expired(lock) is True


def test_settle_expires_and_forfeits_fee(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    lock.expires_at = pl._now() - dt.timedelta(minutes=1)
    db.flush()
    pl.settle_if_expired(db, lock)
    assert lock.status == "expired" and lock.fee_status == "forfeited"


def test_settle_refunds_fee_when_admin_configured(db, customer):
    products.set_config(db, "price_lock", enabled=True, settings={"fee_refundable_on_expiry": True})
    db.flush()
    lock = pl.create(db, customer, _params())
    lock.expires_at = pl._now() - dt.timedelta(minutes=1)
    db.flush()
    pl.settle_if_expired(db, lock)
    assert lock.status == "expired" and lock.fee_status == "refunded"


def test_sweep_settles_only_expired_holds(db, customer, other, enabled):
    live = pl.create(db, customer, _params())
    dead = pl.create(db, other, _params())
    dead.expires_at = pl._now() - dt.timedelta(minutes=1)
    db.flush()
    n = pl.sweep(db)
    assert n == 1
    assert live.status == "held" and dead.status == "expired"


# --- conversion -------------------------------------------------------------
class _FakeBooking:
    def __init__(self, ref="JPB000777", total=6000.0):
        self.booking_ref = ref
        self.total_amount = total


def _make_booking(db, customer, payload):
    return _FakeBooking()


def test_convert_credits_fee_and_marks_converted(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    res = pl.convert(
        db, customer, lock, {"any": "payload"},
        revalidate=lambda d, l: {"changed": False, "new_price_minor": l.locked_price_minor},
        create_booking=_make_booking,
    )
    assert lock.status == "converted" and lock.fee_status == "credited"
    assert lock.converted_booking_ref == "JPB000777"
    assert res["credited_minor"] == lock.fee_minor
    assert res["server_total_minor"] == 600000
    assert res["net_payable_minor"] == 600000 - lock.fee_minor


def test_convert_requires_confirmation_when_fare_changed(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    changed = lambda d, l: {"changed": True, "new_price_minor": 560000}
    with pytest.raises(pl.PriceLockError) as exc:
        pl.convert(db, customer, lock, {}, revalidate=changed, create_booking=_make_booking)
    assert exc.value.code == "price_changed"
    assert exc.value.extra["new_price_minor"] == 560000
    assert lock.status == "held"                         # not converted


def test_convert_proceeds_after_confirmation(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    changed = lambda d, l: {"changed": True, "new_price_minor": 560000}
    res = pl.convert(db, customer, lock, {}, confirm_price_change=True,
                     revalidate=changed, create_booking=_make_booking)
    assert lock.status == "converted" and res["price_changed"] is True


def test_convert_rejected_when_expired(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    lock.expires_at = pl._now() - dt.timedelta(minutes=1)
    db.flush()
    with pytest.raises(pl.PriceLockError) as exc:
        pl.convert(db, customer, lock, {}, create_booking=_make_booking)
    assert exc.value.code == "expired"


def test_convert_is_idempotent_on_repeat(db, customer, enabled):
    """A duplicate/retried convert returns the SAME booking and credits once —
    never a second booking, never a second credit (one fee, credited once)."""
    calls = {"n": 0}

    def booking_factory(d, c, payload):
        calls["n"] += 1
        return _FakeBooking(ref="JPB000777", total=6000.0)

    lock = pl.create(db, customer, _params())
    first = pl.convert(db, customer, lock, {}, revalidate=lambda d, l: {"changed": False},
                       create_booking=booking_factory)
    second = pl.convert(db, customer, lock, {}, revalidate=lambda d, l: {"changed": False},
                        create_booking=booking_factory)
    assert calls["n"] == 1                                  # booking made once
    assert second["replay"] is True and first.get("replay") is False
    assert second["booking_ref"] == first["booking_ref"] == "JPB000777"
    assert second["credited_minor"] == first["credited_minor"] == lock.fee_minor
    assert lock.status == "converted" and lock.credited_minor == lock.fee_minor


def test_two_converts_from_a_held_view_make_one_booking(db, customer, enabled):
    """Simulates two requests that both read the hold as 'held': the second,
    serialized behind the first, sees 'converted' and replays — so only one
    booking is created and the fee is not credited twice."""
    calls = {"n": 0}

    def booking_factory(d, c, payload):
        calls["n"] += 1
        return _FakeBooking(ref="JPB000888", total=6000.0)

    lock = pl.create(db, customer, _params())
    assert lock.status == "held"                            # both requests saw this
    pl.convert(db, customer, lock, {}, revalidate=lambda d, l: {"changed": False},
               create_booking=booking_factory)
    pl.convert(db, customer, lock, {}, revalidate=lambda d, l: {"changed": False},
               create_booking=booking_factory)
    assert calls["n"] == 1
    assert db.query(CustomerBooking).count() in (0, 1)      # fake booking not persisted


def test_convert_does_not_credit_an_uncaptured_fee(db, customer, enabled):
    """A lock cannot discount a booking without a corresponding CAPTURED fee: if
    the fee was never collected, the booking is created with zero credit."""
    lock = pl.create(db, customer, _params())
    lock.fee_status = "pending"                             # fee not actually collected
    db.flush()
    res = pl.convert(db, customer, lock, {}, revalidate=lambda d, l: {"changed": False},
                     create_booking=_make_booking)
    assert res["credited_minor"] == 0
    assert res["net_payable_minor"] == res["server_total_minor"]   # no discount
    assert lock.status == "converted" and lock.credited_minor == 0


def test_cancel_is_idempotent(db, customer, enabled):
    """Releasing an already-released hold is a no-op success, not a 409."""
    lock = pl.create(db, customer, _params())
    pl.cancel(db, customer, lock, reason="first")
    again = pl.cancel(db, customer, lock, reason="second")
    assert again.status == "cancelled" and again.cancel_reason == "first"


# --- cancellation -----------------------------------------------------------
def test_cancel_forfeits_fee(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    pl.cancel(db, customer, lock, reason="changed my mind")
    assert lock.status == "cancelled" and lock.fee_status == "forfeited"


def test_cannot_cancel_a_converted_hold(db, customer, enabled):
    lock = pl.create(db, customer, _params())
    pl.convert(db, customer, lock, {}, revalidate=lambda d, l: {"changed": False},
               create_booking=_make_booking)
    with pytest.raises(pl.PriceLockError) as exc:
        pl.cancel(db, customer, lock)
    assert exc.value.code == "not_cancellable"


# --- ownership --------------------------------------------------------------
def test_get_owned_is_scoped_to_the_customer(db, customer, other, enabled):
    lock = pl.create(db, customer, _params())
    assert pl.get_owned(db, customer, lock.lock_ref) is not None
    assert pl.get_owned(db, other, lock.lock_ref) is None


# --- admin config -----------------------------------------------------------
def test_admin_can_set_fee_and_duration(db):
    products.set_config(db, "price_lock", enabled=True,
                        settings={"fee_minor": 29900, "duration_hours": 24})
    db.flush()
    s = pl.settings(db)
    assert s["fee_minor"] == 29900 and s["duration_hours"] == 24


def test_list_all_includes_every_product_with_capability(db):
    rows = products.list_all(db)
    codes = {r["product"] for r in rows}
    assert codes == set(products.PRODUCTS)
    pl_row = next(r for r in rows if r["product"] == "price_lock")
    assert pl_row["built"] is True and pl_row["enabled"] is False
