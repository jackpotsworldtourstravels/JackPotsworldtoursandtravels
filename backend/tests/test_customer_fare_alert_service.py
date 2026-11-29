"""Customer Fare Alerts — Phase 3 service tests (SQLite, demo supplier).

NO REAL SUPPLIER, PAYMENT OR NOTIFICATION. The database is in-memory SQLite; the
baseline is computed by the SERVER pricer (``customer_pricing_service`` over the
demo board), so these tests also prove the price is server-authoritative — a
client-supplied price is never trusted, and a flight the server cannot price
fails closed (no alert).
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base,
    Customer,
    CustomerEventNotification,
    CustomerFareAlert,
    CustomerFareAlertObservation,
    CustomerFareAlertTrigger,
    CustomerNotification,
    FlightProductConfig,
)
from app.services import customer_fare_alert_service as fa
from app.services import flight_products_service as products
from tests.conftest import _next_id

FUTURE = "2099-03-15"
RETURN = "2099-03-22"


def _tables():
    return [
        Customer.__table__, FlightProductConfig.__table__,
        CustomerFareAlert.__table__, CustomerFareAlertObservation.__table__,
        CustomerFareAlertTrigger.__table__, CustomerEventNotification.__table__,
        CustomerNotification.__table__,
    ]


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=_tables())
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


@pytest.fixture()
def enabled(db):
    products.set_config(db, "fare_alerts", enabled=True)
    db.flush()


def _cust(db, cid=None):
    cid = cid or _next_id()
    c = Customer(customer_id=cid, customer_code=f"CUST-FA-{cid}", full_name="FA",
                 email=f"fa{cid}@example.test", mobile=f"90000{cid % 100000:05d}")
    db.add(c)
    db.flush()
    return c


def _params(**over):
    p = {
        "origin": "HYD", "destination": "DEL", "journey_type": "one_way",
        "departure_date": FUTURE, "cabin_class": "economy", "adults": 1,
        "children": 0, "infants": 0, "track_mode": "exact", "flight_id": "6E707",
        "target_price_minor": 600000,
    }
    p.update(over)
    return p


# ── create: trusted baseline ─────────────────────────────────────────────────
def test_create_exact_captures_server_baseline(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    assert a.alert_id is not None
    assert a.status == "active" and a.mode == "demo"
    # The baseline equals the SERVER's own price for that flight/cabin.
    assert a.baseline_price_minor == fa._price_minor("6E707", "economy")
    assert a.baseline_price_minor > 0
    assert a.baseline_flight_id == "6E707"
    # demo has no fare family / refundability / baggage
    assert a.baseline_fare_family is None and a.baseline_refundable is None


def test_create_ignores_client_supplied_price(db, enabled):
    c = _cust(db)
    honest = fa.create(db, c, _params(flight_id="6E707"))
    c2 = _cust(db)
    # A client trying to inject a cheap baseline is ignored — server recomputes.
    tampered = fa.create(db, c2, _params(
        flight_id="6E707", baseline_price_minor=1, fare_minor=1,
        baseline_fare_family="FORGED", price_minor=1,
    ))
    assert tampered.baseline_price_minor == honest.baseline_price_minor
    assert tampered.baseline_fare_family is None


def test_create_comparable_picks_cheapest_on_board(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params(track_mode="comparable", flight_id=None, destination="DEL"))
    assert a.track_mode == "comparable"
    assert a.baseline_flight_id is not None  # the chosen cheapest board flight
    assert a.baseline_price_minor == fa._price_minor(a.baseline_flight_id, "economy")


# ── create: fail-closed baseline ─────────────────────────────────────────────
def test_create_unknown_flight_fails_closed(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(flight_id="ZZ999"))
    assert ei.value.code == "baseline_unavailable"
    assert db.query(CustomerFareAlert).count() == 0  # nothing created


def test_create_comparable_unknown_route_fails_closed(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(track_mode="comparable", flight_id=None,
                                  origin="BOM", destination="DEL"))
    assert ei.value.code == "baseline_unavailable"
    assert db.query(CustomerFareAlert).count() == 0


# ── create: validation ───────────────────────────────────────────────────────
def test_create_rejects_when_disabled(db):  # no `enabled` fixture
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params())
    assert ei.value.code == "unavailable" and ei.value.status_code == 409


def test_create_invalid_route(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(destination="HYD"))  # same as origin
    assert ei.value.code == "invalid_route"


def test_create_past_date(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(departure_date="2000-01-01"))
    assert ei.value.code == "invalid_dates"


def test_create_roundtrip_requires_return(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(journey_type="round_trip", return_date=None))
    assert ei.value.code == "invalid_dates"


def test_create_infants_exceed_adults(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(adults=1, infants=2))
    assert ei.value.code == "invalid_pax"


def test_create_child_age_count_mismatch(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(children=2, child_ages=[6]))
    assert ei.value.code == "invalid_child_ages"


def test_create_child_ages_ok(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params(children=2, child_ages=[6, 11], adults=1))
    assert a.child_ages == [6, 11]


def test_create_target_must_be_positive(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(target_price_minor=0))
    assert ei.value.code == "invalid_target"


def test_create_exact_requires_flight(db, enabled):
    c = _cust(db)
    with pytest.raises(fa.FareAlertError) as ei:
        fa.create(db, c, _params(track_mode="exact", flight_id=None))
    assert ei.value.code == "invalid_flight"


# ── duplicate / idempotency ──────────────────────────────────────────────────
def test_duplicate_active_returns_existing(db, enabled):
    c = _cust(db)
    a1 = fa.create(db, c, _params())
    a2 = fa.create(db, c, _params())
    assert a2.alert_ref == a1.alert_ref
    assert db.query(CustomerFareAlert).count() == 1


def test_one_way_duplicate_caught_by_service(db, enabled):
    # return_date is NULL for one-way, so the DB index cannot catch it — the
    # service guard must. Proves the primary guard covers the index NULL gap.
    c = _cust(db)
    a1 = fa.create(db, c, _params(journey_type="one_way"))
    a2 = fa.create(db, c, _params(journey_type="one_way"))
    assert a2.alert_ref == a1.alert_ref


def test_idempotent_create(db, enabled):
    c = _cust(db)
    a1 = fa.create(db, c, _params(), idempotency_key="k-1")
    a2 = fa.create(db, c, _params(destination="BOM"), idempotency_key="k-1")
    assert a2.alert_ref == a1.alert_ref  # same key -> same alert, ignores new body


# ── ownership ────────────────────────────────────────────────────────────────
def test_get_owned_scopes_to_customer(db, enabled):
    c1 = _cust(db)
    c2 = _cust(db)
    a = fa.create(db, c1, _params())
    assert fa.get_owned(db, c1, a.alert_ref) is not None
    assert fa.get_owned(db, c2, a.alert_ref) is None  # not the owner


def test_list_only_own(db, enabled):
    c1 = _cust(db)
    c2 = _cust(db)
    fa.create(db, c1, _params())
    fa.create(db, c2, _params(destination="BOM"))
    rows, total = fa.list_for(db, c1)
    assert total == 1 and all(r.customer_id == c1.customer_id for r in rows)


def test_list_pagination(db, enabled):
    c = _cust(db)
    for d in ("DEL", "BOM", "CCU"):
        fa.create(db, c, _params(destination=d, track_mode="exact", flight_id="6E707"))
    page1, total = fa.list_for(db, c, limit=2, offset=0)
    page2, _ = fa.list_for(db, c, limit=2, offset=2)
    assert total == 3 and len(page1) == 2 and len(page2) == 1


def test_history_scoped_and_paginated(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    for i in range(3):
        db.add(CustomerFareAlertObservation(
            observation_id=_next_id(), alert_id=a.alert_id, status="observed",
            mode="demo", observed_price_minor=500000 + i, currency="INR",
            comparable=True))
    db.flush()
    rows, total = fa.history_for(db, c, a, limit=2, offset=0)
    assert total == 3 and len(rows) == 2


# ── edit ─────────────────────────────────────────────────────────────────────
def test_edit_target_ok(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params(target_price_minor=600000))
    fa.edit(db, c, a, {"target_price_minor": 450000})
    assert a.target_price_minor == 450000


def test_edit_rejects_baseline_field(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    with pytest.raises(fa.FareAlertError) as ei:
        fa.edit(db, c, a, {"baseline_price_minor": 1})
    assert ei.value.code == "field_not_editable"


def test_edit_rejects_criteria_field(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    with pytest.raises(fa.FareAlertError) as ei:
        fa.edit(db, c, a, {"departure_date": "2099-04-04"})
    assert ei.value.code == "field_not_editable"


def test_edit_resets_paused_to_active(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    fa.pause(db, c, a)
    fa.edit(db, c, a, {"target_price_minor": 400000})
    assert a.status == "active"


# ── pause / resume ───────────────────────────────────────────────────────────
def test_pause_idempotent(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    fa.pause(db, c, a)
    fa.pause(db, c, a)  # no error
    assert a.status == "paused"


def test_resume_ok(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    fa.pause(db, c, a)
    fa.resume(db, c, a)
    assert a.status == "active"


def test_resume_rejects_active_duplicate(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    fa.pause(db, c, a)
    dup = fa.create(db, c, _params())  # a new active alert on the same criteria
    assert dup.alert_ref != a.alert_ref
    with pytest.raises(fa.FareAlertError) as ei:
        fa.resume(db, c, a)
    assert ei.value.code == "active_duplicate_exists" and ei.value.status_code == 409


# ── delete ───────────────────────────────────────────────────────────────────
def test_delete_soft_and_preserves_evidence(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    obs = CustomerFareAlertObservation(
        observation_id=_next_id(), alert_id=a.alert_id, status="observed",
        mode="demo", observed_price_minor=500000, currency="INR", comparable=True)
    db.add(obs)
    db.flush()
    fa.delete(db, c, a)
    assert a.status == "deleted"
    # evidence preserved
    assert db.query(CustomerFareAlertObservation).filter_by(alert_id=a.alert_id).count() == 1


def test_delete_idempotent(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    fa.delete(db, c, a)
    fa.delete(db, c, a)  # no error
    assert a.status == "deleted"


def test_deleted_does_not_block_new_active(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    fa.delete(db, c, a)
    a2 = fa.create(db, c, _params())  # same criteria, previous one deleted
    assert a2.alert_ref != a.alert_ref and a2.status == "active"


# ── notifications ────────────────────────────────────────────────────────────
def test_notifications_scoped_to_owner_and_alert(db, enabled):
    c = _cust(db)
    a = fa.create(db, c, _params())
    other = _cust(db)
    # one event belonging to this alert, one to another ref, one to another owner
    db.add(CustomerEventNotification(
        event_notification_id=_next_id(), customer_id=c.customer_id,
        event_type="fare_alert_drop", event_ref=a.alert_ref, channel="in_app",
        recipient="demo", body="x", status="sent",
        idempotency_key=f"fa-{a.alert_ref}-1-price_drop"))
    db.add(CustomerEventNotification(
        event_notification_id=_next_id(), customer_id=c.customer_id,
        event_type="other", event_ref="SOMETHING-ELSE", channel="in_app",
        recipient="demo", body="y", status="sent", idempotency_key="other-1"))
    db.add(CustomerEventNotification(
        event_notification_id=_next_id(), customer_id=other.customer_id,
        event_type="fare_alert_drop", event_ref=a.alert_ref, channel="in_app",
        recipient="demo", body="z", status="sent", idempotency_key="foreign-1"))
    db.flush()
    items = fa.notifications_for(db, c, a)
    assert len(items) == 1 and items[0]["event_type"] == "fare_alert_drop"
