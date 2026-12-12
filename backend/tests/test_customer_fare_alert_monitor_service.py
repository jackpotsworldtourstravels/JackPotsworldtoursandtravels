"""Fare Alerts — Phase 4 monitoring engine tests (SQLite, demo).

NO real supplier/payment/notification. Prices are server-authoritative (demo
board); controlled scenarios inject a ``fare_source``/``fare`` so drops and target
hits can be exercised without the deterministic demo price moving. Outbox events
are enqueued demo-suppressed (never sent).
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base, Customer, CustomerEventNotification, CustomerFareAlert,
    CustomerFareAlertObservation, CustomerFareAlertTrigger, CustomerNotification,
    CustomerNotificationPreferences, FlightProductConfig,
)
from app.services import customer_fare_alert_service as fa
from app.services import customer_fare_alert_monitor_service as mon
from app.services import flight_products_service as products
from tests.conftest import _next_id

FUTURE = "2099-03-15"


def _tables():
    return [
        Customer.__table__, FlightProductConfig.__table__,
        CustomerFareAlert.__table__, CustomerFareAlertObservation.__table__,
        CustomerFareAlertTrigger.__table__, CustomerEventNotification.__table__,
        CustomerNotification.__table__, CustomerNotificationPreferences.__table__,
    ]


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=_tables())
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    products.set_config(s, "fare_alerts", enabled=True)
    s.flush()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


def _cust(db):
    cid = _next_id()
    c = Customer(customer_id=cid, customer_code=f"C{cid}", full_name="C",
                 email=f"c{cid}@example.test", mobile=f"90{cid % 100000000:08d}")
    db.add(c)
    db.flush()
    return c


def _p(**over):
    p = {"origin": "HYD", "destination": "DEL", "journey_type": "one_way",
         "departure_date": FUTURE, "cabin_class": "economy", "adults": 1,
         "track_mode": "exact", "flight_id": "6E707", "target_price_minor": 300000}
    p.update(over)
    return p


def _alert(db, cust=None, **over):
    cust = cust or _cust(db)
    return fa.create(db, cust, _p(**over))


def _fare(price, **over):
    f = {"price_minor": price, "currency": "INR", "flight_id": "6E707",
         "cabin": "economy", "fare_family": None, "refundable": None, "baggage": None,
         "supplier": "demo", "mode": "demo"}
    f.update(over)
    return f


# ── due discovery ─────────────────────────────────────────────────────────────
def test_find_due_includes_active_due(db):
    a = _alert(db)
    due = mon.find_due_alerts(db)
    assert a.alert_id in [x.alert_id for x in due]


def test_find_due_excludes_future(db):
    a = _alert(db)
    a.next_check_at = mon._now() + dt.timedelta(hours=2)
    db.flush()
    assert a.alert_id not in [x.alert_id for x in mon.find_due_alerts(db)]


def test_find_due_excludes_paused_deleted_expired(db):
    for st in ("paused", "deleted", "expired"):
        a = _alert(db, destination={"paused": "BOM", "deleted": "CCU", "expired": "MAA"}[st])
        a.status = st
        a.next_check_at = None
        db.flush()
        assert a.alert_id not in [x.alert_id for x in mon.find_due_alerts(db)]


def test_find_due_bounded_batch(db):
    for _ in range(5):
        _alert(db)  # distinct customers -> distinct alerts
    assert len(mon.find_due_alerts(db, batch_size=3)) == 3


def test_group_identical_criteria_one_fetch(db):
    # three customers, identical criteria -> one search key -> one price fetch
    for _ in range(3):
        _alert(db)
    calls = {"n": 0}

    def counting(db_, alert):
        calls["n"] += 1
        return _fare(999999)  # above everything -> no trigger

    mon.run_monitoring_pass(db, fare_source=counting)
    assert calls["n"] == 1


# ── pricing (server-authoritative, fail-closed) ──────────────────────────────
def test_real_demo_fare_is_server_priced(db):
    a = _alert(db)
    fare = mon._retrieve_demo_fare(db, a)
    assert fare["price_minor"] == fa._price_minor("6E707", "economy")
    assert fare["mode"] == "demo" and fare["supplier"] == "demo"


def test_unknown_flight_unavailable(db):
    a = _alert(db)
    a.flight_id = "ZZ999"
    a.baseline_flight_id = "ZZ999"
    db.flush()
    with pytest.raises(mon.FareUnavailable) as ei:
        mon._retrieve_demo_fare(db, a)
    assert ei.value.reason == "flight_unavailable"


def test_unsupported_route_unavailable(db):
    c = _cust(db)
    a = fa.create(db, c, _p(track_mode="comparable", flight_id=None,
                            origin="HYD", destination="DEL"))
    a.origin_code = "BOM"  # board departs HYD only
    db.flush()
    with pytest.raises(mon.FareUnavailable) as ei:
        mon._retrieve_demo_fare(db, a)
    assert ei.value.reason == "route_unavailable"


def test_live_mode_fails_closed(db, monkeypatch):
    a = _alert(db)
    monkeypatch.setattr(products, "mode", lambda: "live")
    with pytest.raises(mon.FareUnavailable) as ei:
        mon._retrieve_demo_fare(db, a)
    assert ei.value.reason == "live_unavailable"


def test_unavailable_records_non_triggering_observation(db):
    a = _alert(db)
    res = mon.check_alert(db, a, batch_ref="B1", fare=None, fare_error=("route_unavailable", "x"))
    assert res.observation.status == "not_found"
    assert res.observation.comparable is False and res.trigger is None


# ── comparison ────────────────────────────────────────────────────────────────
def test_compare_decrease_is_comparable(db):
    a = _alert(db)
    ok, reason = mon.compare(a, _fare(200000))
    assert ok and reason is None


def test_compare_currency_mismatch(db):
    a = _alert(db)
    ok, reason = mon.compare(a, _fare(200000, currency="USD"))
    assert not ok and reason == "currency_mismatch"


def test_compare_cabin_mismatch(db):
    a = _alert(db)
    ok, reason = mon.compare(a, _fare(200000, cabin="business"))
    assert not ok and reason == "cabin_mismatch"


def test_compare_exact_flight_mismatch(db):
    a = _alert(db)
    ok, reason = mon.compare(a, _fare(200000, flight_id="6E999"))
    assert not ok and reason == "exact_flight_mismatch"


def test_compare_passenger_mismatch(db):
    a = _alert(db)
    ok, reason = mon.compare(a, _fare(200000, adults=2))
    assert not ok and reason == "passenger_mismatch"


def test_compare_child_age_mismatch(db):
    c = _cust(db)
    a = fa.create(db, c, _p(children=1, child_ages=[5], adults=1))
    ok, reason = mon.compare(a, _fare(200000, child_ages=[7]))
    assert not ok and reason == "child_age_mismatch"


def test_compare_fare_family_mismatch(db):
    a = _alert(db)
    a.baseline_fare_family = "SAVER"
    ok, reason = mon.compare(a, _fare(200000, fare_family="FLEX"))
    assert not ok and reason == "fare_family_mismatch"


def test_compare_missing_fare_family_fails_closed(db):
    a = _alert(db)
    a.baseline_fare_family = "SAVER"
    ok, reason = mon.compare(a, _fare(200000, fare_family=None))
    assert not ok and reason == "missing_fare_family"


def test_compare_refundability_mismatch(db):
    a = _alert(db)
    a.baseline_refundable = True
    ok, reason = mon.compare(a, _fare(200000, refundable=False))
    assert not ok and reason == "refundability_mismatch"


def test_compare_baggage_mismatch(db):
    a = _alert(db)
    a.baseline_baggage = "15kg"
    ok, reason = mon.compare(a, _fare(200000, baggage="0kg"))
    assert not ok and reason == "baggage_mismatch"


def test_non_comparable_observation_does_not_trigger(db):
    a = _alert(db, target_price_minor=100000)
    res = mon.check_alert(db, a, batch_ref="B1", fare=_fare(50000, currency="USD"))
    assert res.observation.comparable is False and res.trigger is None
    assert a.baseline_price_minor == fa._price_minor("6E707", "economy")  # baseline intact


# ── triggers (R1.1-4) ─────────────────────────────────────────────────────────
def test_target_hit_one_trigger_and_autopause(db):
    a = _alert(db, target_price_minor=250000)
    res = mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000))
    assert res.trigger is not None and res.trigger.kind == "target_hit"
    assert a.status == "paused"
    assert db.query(CustomerFareAlertTrigger).filter_by(alert_id=a.alert_id).count() == 1
    # in-app history created; demo email/SMS outbox rows are SUPPRESSED (never sent)
    assert db.query(CustomerNotification).filter_by(related_ref=a.alert_ref).count() == 1
    evs = db.scalars(select(CustomerEventNotification).where(
        CustomerEventNotification.event_ref == a.alert_ref)).all()
    assert evs and all(e.is_demo and e.status == "suppressed" for e in evs)


def test_repeated_target_hit_does_not_duplicate(db):
    a = _alert(db, target_price_minor=250000)
    o1 = mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000)).observation
    # alert is now paused -> a second check is skipped, no new trigger
    res2 = mon.check_alert(db, a, batch_ref="B2", fare=_fare(240000))
    assert res2.outcome == "skipped" and res2.trigger is None
    assert db.query(CustomerFareAlertTrigger).filter_by(alert_id=a.alert_id).count() == 1


def test_price_drop_new_low_triggers_and_stays_active(db):
    # baseline is the real 6E707 price; target well below so a drop (not target) fires
    a = _alert(db, target_price_minor=1)
    base = a.baseline_price_minor
    res = mon.check_alert(db, a, batch_ref="B1", fare=_fare(base - 1000))
    assert res.trigger is not None and res.trigger.kind == "price_drop"
    assert a.status == "active"   # keeps monitoring


def test_price_at_or_above_baseline_does_not_trigger(db):
    # With nothing delivered yet, the new-low basis is the baseline; a price at or
    # above it is not a new low and does not trigger. The delivery-aware "below last
    # NOTIFIED price" rule is covered in the Phase 5 throttle-correctness tests.
    a = _alert(db, target_price_minor=1)
    base = a.baseline_price_minor
    assert mon.check_alert(db, a, batch_ref="B1", fare=_fare(base + 1000)).trigger is None
    assert mon.check_alert(db, a, batch_ref="B2", fare=_fare(base)).trigger is None


def test_24h_throttle(db):
    a = _alert(db, target_price_minor=1)
    base = a.baseline_price_minor
    t0 = mon._now()
    mon.check_alert(db, a, batch_ref="B1", fare=_fare(base - 2000), now=t0)
    # a new low within 24h is throttled (no trigger), though the drop is recorded
    res = mon.check_alert(db, a, batch_ref="B2", fare=_fare(base - 4000), now=t0 + dt.timedelta(hours=5))
    assert res.trigger is None
    # after 24h the new low notifies
    res2 = mon.check_alert(db, a, batch_ref="B3", fare=_fare(base - 6000), now=t0 + dt.timedelta(hours=26))
    assert res2.trigger is not None and res2.trigger.kind == "price_drop"


# ── batch summary ─────────────────────────────────────────────────────────────
def test_run_pass_summary_and_disabled(db):
    _alert(db)
    out = mon.run_monitoring_pass(db, fare_source=lambda d, a: _fare(999999))
    assert out.enabled and out.considered >= 1 and out.observed >= 1
    # disable the product -> pass is a no-op
    products.set_config(db, "fare_alerts", enabled=False)
    db.flush()
    assert mon.run_monitoring_pass(db).enabled is False
