"""Fare Alerts — Phase 5 Product E, Phase 2 model / schema tests.

NO REAL SUPPLIER, PAYMENT OR NOTIFICATION IS EVER CALLED. The database is SQLite
in memory and the models' ``__table_args__`` mirror migration 0114, so every
CHECK, UNIQUE and partial-unique index that SQLite can enforce is exercised here.
Foreign-key integrity is NOT enforced by SQLite (PRAGMA foreign_keys off, as in
the rest of the suite) and is verified on PostgreSQL by the migration pass.

Covered:
  - Alert: create + defaults; journey / track / status / mode CHECKs; target>0;
    pax non-negativity; baseline / last-price non-negativity; ref + idempotency
    uniqueness; child_ages + baseline JSON round-trip; one-ACTIVE-per-criteria
    partial-unique; a paused duplicate NOT blocking a new active (design R1.1-3);
    and the one-way (NULL return_date) backstop gap the service layer must cover.
  - Observation: create + defaults; status CHECK; price non-negativity; a NULL
    price allowed for a fail-closed error observation.
  - Trigger: create; kind CHECK; price non-negativity; one-trigger-per-
    (alert, observation) dedup.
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
    CustomerFareAlert,
    CustomerFareAlertObservation,
    CustomerFareAlertTrigger,
)
from tests.conftest import _next_id


def _tables():
    return [
        Customer.__table__,
        CustomerFareAlert.__table__,
        CustomerFareAlertObservation.__table__,
        CustomerFareAlertTrigger.__table__,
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
    c = Customer(customer_id=_next_id(), customer_code=f"CUST-FA-{_next_id()}",
                 full_name="FA Traveller", email=f"fa{_next_id()}@example.test",
                 mobile="9000000222")
    db.add(c)
    db.flush()
    return c


def _dep():
    return dt.date(2026, 12, 20)


def _ret():
    return dt.date(2026, 12, 27)


def _alert(db, customer, *, ref=None, journey="round_trip", origin="DEL",
           dest="BOM", dep=None, ret="__default__", cabin="economy", adults=1,
           children=0, infants=0, child_ages=None, track="comparable",
           flight_id=None, target=5000000, status="active", mode="demo",
           last_price=None, baseline_price=None, idem=None):
    if ret == "__default__":
        ret = _ret() if journey == "round_trip" else None
    a = CustomerFareAlert(
        alert_id=_next_id(),
        alert_ref=ref or f"JFA-{_next_id():06d}",
        customer_id=customer.customer_id,
        origin_code=origin,
        destination_code=dest,
        journey_type=journey,
        departure_date=dep or _dep(),
        return_date=ret,
        adults=adults, children=children, infants=infants,
        child_ages=child_ages,
        cabin_class=cabin,
        track_mode=track,
        flight_id=flight_id,
        target_price_minor=target,
        currency="INR",
        baseline_price_minor=baseline_price,
        status=status,
        mode=mode,
        last_price_minor=last_price,
        idempotency_key=idem,
    )
    db.add(a)
    db.flush()
    return a


def _observation(db, alert, *, status="observed", mode="demo", price=4800000,
                 currency="INR", comparable=True, drop=False, flight_id=None):
    o = CustomerFareAlertObservation(
        observation_id=_next_id(),
        alert_id=alert.alert_id,
        batch_ref=f"FAB-{_next_id():06d}",
        status=status,
        supplier="demo",
        mode=mode,
        flight_id=flight_id,
        observed_price_minor=price,
        currency=currency,
        cabin_class="economy",
        fare_family="SAVER",
        refundable=False,
        baggage="15kg",
        comparable=comparable,
        drop_detected=drop,
    )
    db.add(o)
    db.flush()
    return o


def _trigger(db, alert, observation, *, kind="price_drop", trigger_price=4800000,
             target_price=5000000):
    t = CustomerFareAlertTrigger(
        trigger_id=_next_id(),
        alert_id=alert.alert_id,
        observation_id=observation.observation_id,
        kind=kind,
        trigger_price_minor=trigger_price,
        target_price_minor=target_price,
        currency="INR",
    )
    db.add(t)
    db.flush()
    return t


# ── Alert ────────────────────────────────────────────────────────────────────
def test_alert_create_defaults(db, customer):
    a = _alert(db, customer)
    assert a.alert_id is not None
    assert a.status == "active"
    assert a.mode == "demo"
    assert a.track_mode == "comparable"
    assert a.flexible_dates is False
    assert a.currency == "INR"
    assert a.baseline_price_minor is None


def test_alert_child_ages_and_baseline_roundtrip(db, customer):
    a = _alert(db, customer, children=2, child_ages=[4, 9], baseline_price=5200000)
    a.baseline_fare_family = "FLEX"
    a.baseline_refundable = True
    a.baseline_baggage = "20kg"
    a.baseline_included = {"meal": True, "seat": "free"}
    a.baseline_flight_id = "AI-2026"
    a.baseline_captured_at = dt.datetime.now(dt.timezone.utc)
    db.flush()
    db.expire(a)
    got = db.get(CustomerFareAlert, a.alert_id)
    assert got.child_ages == [4, 9]
    assert got.baseline_included == {"meal": True, "seat": "free"}
    assert got.baseline_refundable is True
    assert got.baseline_price_minor == 5200000


def test_alert_invalid_journey_type(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, journey="multi_city", ret=None)


def test_alert_invalid_track_mode(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, track="cheapest")


def test_alert_invalid_status(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, status="watching")


def test_alert_invalid_mode(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, mode="sandbox")


def test_alert_target_must_be_positive(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, target=0)


def test_alert_negative_pax_rejected(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, infants=-1)


def test_alert_negative_baseline_price_rejected(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, baseline_price=-1)


def test_alert_negative_last_price_rejected(db, customer):
    with pytest.raises(IntegrityError):
        _alert(db, customer, last_price=-1)


def test_alert_ref_unique(db, customer):
    _alert(db, customer, ref="JFA-SAME")
    with pytest.raises(IntegrityError):
        _alert(db, customer, ref="JFA-SAME", origin="MAA")


def test_alert_idempotency_unique(db, customer):
    _alert(db, customer, idem="idem-fa-1")
    with pytest.raises(IntegrityError):
        _alert(db, customer, idem="idem-fa-1", origin="MAA")


def test_alert_one_active_per_criteria(db, customer):
    _alert(db, customer, origin="DEL", dest="BOM", status="active")
    with pytest.raises(IntegrityError):
        _alert(db, customer, origin="DEL", dest="BOM", status="active")


def test_alert_paused_does_not_block_new_active(db, customer):
    # design R1.1-3: a paused alert must NOT occupy the one-active slot.
    _alert(db, customer, origin="DEL", dest="GOI", status="paused")
    a = _alert(db, customer, origin="DEL", dest="GOI", status="active")
    assert a.status == "active"


def test_alert_one_way_duplicates_not_blocked_by_index(db, customer):
    # design R1.1-3 nuance: return_date is NULL for one-way, and a unique index
    # treats NULLs as DISTINCT, so the DB backstop does not fire for one-way.
    # The SERVICE layer is the primary one-active guard (Phase 3). This test
    # pins the current DB behaviour so any future change is a deliberate one.
    _alert(db, customer, journey="one_way", origin="DEL", dest="CCU", status="active", ret=None)
    a = _alert(db, customer, journey="one_way", origin="DEL", dest="CCU", status="active", ret=None)
    assert a.alert_id is not None


# ── Observation ───────────────────────────────────────────────────────────────
def test_observation_create_defaults(db, customer):
    a = _alert(db, customer)
    o = _observation(db, a, comparable=False, drop=False)
    assert o.observation_id is not None
    assert o.status == "observed"
    assert o.comparable is False
    assert o.drop_detected is False


def test_observation_invalid_status(db, customer):
    a = _alert(db, customer)
    with pytest.raises(IntegrityError):
        _observation(db, a, status="weird")


def test_observation_negative_price_rejected(db, customer):
    a = _alert(db, customer)
    with pytest.raises(IntegrityError):
        _observation(db, a, price=-1)


def test_observation_null_price_allowed_for_error(db, customer):
    a = _alert(db, customer)
    o = _observation(db, a, status="error", price=None, currency=None, comparable=False)
    assert o.status == "error"
    assert o.observed_price_minor is None


# ── Trigger ───────────────────────────────────────────────────────────────────
def test_trigger_create(db, customer):
    a = _alert(db, customer)
    o = _observation(db, a)
    t = _trigger(db, a, o, kind="target_hit")
    assert t.trigger_id is not None
    assert t.kind == "target_hit"
    assert t.notified is False


def test_trigger_invalid_kind(db, customer):
    a = _alert(db, customer)
    o = _observation(db, a)
    with pytest.raises(IntegrityError):
        _trigger(db, a, o, kind="flash_sale")


def test_trigger_negative_price_rejected(db, customer):
    a = _alert(db, customer)
    o = _observation(db, a)
    with pytest.raises(IntegrityError):
        _trigger(db, a, o, trigger_price=-1)


def test_trigger_one_per_observation(db, customer):
    a = _alert(db, customer)
    o = _observation(db, a)
    _trigger(db, a, o, kind="price_drop")
    with pytest.raises(IntegrityError):
        _trigger(db, a, o, kind="target_hit")
