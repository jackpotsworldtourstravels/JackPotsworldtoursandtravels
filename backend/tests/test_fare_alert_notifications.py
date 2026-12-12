"""Fare Alerts — Phase 5 notification lifecycle tests (SQLite, mocked senders).

NO real email/SMS/WhatsApp provider is ever called (senders are mocked or demo-
suppressed). Covers event generation, delivery via the SHARED ``process_outbox``,
the delivery-authoritative throttle / last-notified-price correction, demo safety,
and notification-history security.
"""
from __future__ import annotations

import datetime as dt
import types

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.config as app_config
from app.models_customer import (
    Base, Customer, CustomerEventNotification, CustomerFareAlert,
    CustomerFareAlertObservation, CustomerFareAlertTrigger, CustomerNotification,
    CustomerNotificationPreferences, FlightProductConfig,
)
from app.services import customer_fare_alert_service as fa
from app.services import customer_fare_alert_monitor_service as mon
from app.services import customer_fare_alert_notification_service as notif
from app.services import email_service, sms_service
from app.services import flight_products_service as products
from app.services.price_drop_notification_service import process_outbox
from tests.conftest import _next_id

FUTURE = "2099-03-15"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[
        Customer.__table__, FlightProductConfig.__table__,
        CustomerFareAlert.__table__, CustomerFareAlertObservation.__table__,
        CustomerFareAlertTrigger.__table__, CustomerEventNotification.__table__,
        CustomerNotification.__table__, CustomerNotificationPreferences.__table__,
    ])
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    products.set_config(s, "fare_alerts", enabled=True)
    s.flush()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


def _cust(db, email="c@example.test", mobile=None):
    cid = _next_id()
    c = Customer(customer_id=cid, customer_code=f"C{cid}", full_name="C",
                 email=email, mobile=mobile or f"90{cid % 100000000:08d}")
    db.add(c)
    db.flush()
    return c


def _alert(db, cust=None, **over):
    cust = cust or _cust(db)
    p = {"origin": "HYD", "destination": "DEL", "journey_type": "one_way",
         "departure_date": FUTURE, "cabin_class": "economy", "adults": 1,
         "track_mode": "exact", "flight_id": "6E707", "target_price_minor": 300000}
    p.update(over)
    return fa.create(db, cust, p)


def _fare(price, **over):
    f = {"price_minor": price, "currency": "INR", "flight_id": "6E707",
         "cabin": "economy", "fare_family": None, "refundable": None, "baggage": None,
         "supplier": "demo", "mode": "demo"}
    f.update(over)
    return f


def _obs(db, alert, price=400000):
    o = CustomerFareAlertObservation(observation_id=_next_id(), alert_id=alert.alert_id,
        batch_ref="B", status="observed", mode="demo", observed_price_minor=price,
        currency="INR", comparable=True)
    db.add(o); db.flush()
    return o


def _trigger(db, alert, obs, kind="price_drop", price=400000):
    t = CustomerFareAlertTrigger(trigger_id=_next_id(), alert_id=alert.alert_id,
        observation_id=obs.observation_id, kind=kind, trigger_price_minor=price,
        target_price_minor=alert.target_price_minor, currency="INR", notified=True)
    db.add(t); db.flush()
    return t


def _event(db, alert, obs_id, kind, *, status, channel="email", is_demo=False):
    e = CustomerEventNotification(event_notification_id=_next_id(),
        customer_id=alert.customer_id, event_type=f"fare_alert_{kind}",
        event_ref=alert.alert_ref, channel=channel, recipient="x@x.test", body="b",
        status=status, is_demo=is_demo,
        idempotency_key=f"fa-{alert.alert_ref}-{obs_id}-{kind}:{channel}")
    db.add(e); db.flush()
    return e


# ── event generation (via the monitor) ───────────────────────────────────────
def test_target_hit_generates_inapp_and_outbox(db):
    a = _alert(db, target_price_minor=250000)
    res = mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000))
    assert res.trigger.kind == "target_hit" and a.status == "paused"
    inapp = db.scalars(select(CustomerNotification).where(
        CustomerNotification.related_ref == a.alert_ref)).all()
    assert len(inapp) == 1 and "Target fare reached" in inapp[0].title
    evs = db.scalars(select(CustomerEventNotification).where(
        CustomerEventNotification.event_ref == a.alert_ref)).all()
    assert evs and all(e.idempotency_key.startswith(f"fa-{a.alert_ref}-{res.observation.observation_id}-target_hit")
                       for e in evs)


def test_new_low_generates_event(db):
    a = _alert(db, target_price_minor=1)
    res = mon.check_alert(db, a, batch_ref="B1", fare=_fare(a.baseline_price_minor - 1000))
    assert res.trigger.kind == "price_drop" and a.status == "active"
    assert db.query(CustomerNotification).filter_by(related_ref=a.alert_ref).count() == 1


def test_non_comparable_generates_no_event(db):
    a = _alert(db, target_price_minor=100000)
    mon.check_alert(db, a, batch_ref="B1", fare=_fare(50000, currency="USD"))
    assert db.query(CustomerNotification).count() == 0
    assert db.query(CustomerEventNotification).count() == 0


def test_no_duplicate_target_hit(db):
    a = _alert(db, target_price_minor=250000)
    mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000))
    res2 = mon.check_alert(db, a, batch_ref="B2", fare=_fare(240000))  # paused -> skipped
    assert res2.trigger is None
    assert db.query(CustomerFareAlertTrigger).filter_by(alert_id=a.alert_id).count() == 1


def test_cross_channel_dedup(db):
    # same event dispatched twice -> one row per (idempotency_key, channel)
    c = _cust(db, email="x@example.test", mobile="9000000001")
    a = _alert(db, cust=c, target_price_minor=250000)
    o = _obs(db, a, price=240000)
    notif.notify_target_hit(db, a, o, is_demo=False)
    notif.notify_target_hit(db, a, o, is_demo=False)
    rows = db.scalars(select(CustomerEventNotification).where(
        CustomerEventNotification.event_ref == a.alert_ref)).all()
    keys = sorted(r.idempotency_key for r in rows)
    assert keys == sorted(set(keys))  # no duplicates
    assert all(r.channel in ("email", "sms") for r in rows)


# ── delivery via the shared process_outbox (mocked senders) ──────────────────
def test_email_delivery_mocked(db, monkeypatch):
    monkeypatch.setattr(app_config.settings, "lifecycle_emails_enabled", True, raising=False)
    calls = {"n": 0}
    monkeypatch.setattr(email_service, "_send", lambda *a, **k: calls.__setitem__("n", calls["n"] + 1) or True)
    c = _cust(db, email="x@example.test", mobile=None)
    a = _alert(db, cust=c, target_price_minor=250000)
    o = _obs(db, a, 240000)
    notif.notify_target_hit(db, a, o, is_demo=False)
    out = process_outbox(db)
    assert calls["n"] == 1 and out["sent"] == 1
    ev = db.scalar(select(CustomerEventNotification).where(CustomerEventNotification.channel == "email"))
    assert ev.status == "sent" and ev.sent_at is not None


def test_sms_delivery_mocked(db, monkeypatch):
    sent = {"n": 0}
    monkeypatch.setattr(sms_service, "send",
                        lambda to, body: sent.__setitem__("n", sent["n"] + 1) or
                        types.SimpleNamespace(ok=True, suppressed=False, detail=""))
    c = _cust(db, mobile="9000000001")  # valid email; lifecycle_emails off -> email auto-suppressed
    a = _alert(db, cust=c, target_price_minor=250000)
    o = _obs(db, a, 240000)
    notif.notify_target_hit(db, a, o, is_demo=False)
    out = process_outbox(db)
    assert sent["n"] == 1 and out["sent"] == 1


def test_disabled_channel_pref(db):
    c = _cust(db, email="x@example.test", mobile="9000000001")
    db.add(CustomerNotificationPreferences(customer_id=c.customer_id,
                                           booking_email=False, booking_sms=True))
    db.flush()
    a = _alert(db, cust=c, target_price_minor=250000)
    o = _obs(db, a, 240000)
    notif.notify_target_hit(db, a, o, is_demo=False)
    chans = {r.channel for r in db.scalars(select(CustomerEventNotification))}
    assert "email" not in chans and "sms" in chans


def test_provider_rejection_marks_failed(db, monkeypatch):
    monkeypatch.setattr(sms_service, "send",
                        lambda to, body: types.SimpleNamespace(ok=False, suppressed=False, detail="rejected"))
    c = _cust(db, mobile="9000000001")  # valid email; lifecycle_emails off -> email auto-suppressed
    a = _alert(db, cust=c, target_price_minor=250000)
    o = _obs(db, a, 240000)
    notif.notify_target_hit(db, a, o, is_demo=False)
    out = process_outbox(db)
    assert out["failed"] == 1
    ev = db.scalar(select(CustomerEventNotification).where(CustomerEventNotification.channel == "sms"))
    assert ev.status == "failed"


def test_duplicate_processing_no_double_send(db, monkeypatch):
    monkeypatch.setattr(sms_service, "send",
                        lambda to, body: types.SimpleNamespace(ok=True, suppressed=False, detail=""))
    c = _cust(db, mobile="9000000001")  # valid email; lifecycle_emails off -> email auto-suppressed
    a = _alert(db, cust=c, target_price_minor=250000)
    o = _obs(db, a, 240000)
    notif.notify_target_hit(db, a, o, is_demo=False)
    first = process_outbox(db)
    second = process_outbox(db)   # nothing queued now
    assert first["sent"] == 1 and second["total"] == 0


# ── throttle correctness (delivery-authoritative last-notified-price) ────────
def test_enqueued_not_delivered_does_not_advance_price(db):
    a = _alert(db, target_price_minor=1)
    o = _obs(db, a, 400000)
    _trigger(db, a, o, "price_drop", 400000)
    _event(db, a, o.observation_id, "price_drop", status="queued")  # enqueued, NOT sent
    assert mon._last_delivered_price(db, a) is None  # not advanced


def test_demo_suppressed_does_not_advance_price(db):
    a = _alert(db, target_price_minor=1)
    o = _obs(db, a, 400000)
    _trigger(db, a, o, "price_drop", 400000)
    _event(db, a, o.observation_id, "price_drop", status="suppressed", is_demo=True)
    assert mon._last_delivered_price(db, a) is None


def test_failed_delivery_does_not_advance_price(db):
    a = _alert(db, target_price_minor=1)
    o = _obs(db, a, 400000)
    _trigger(db, a, o, "price_drop", 400000)
    _event(db, a, o.observation_id, "price_drop", status="failed")
    assert mon._last_delivered_price(db, a) is None


def test_successful_delivery_advances_price(db):
    a = _alert(db, target_price_minor=1)
    o = _obs(db, a, 400000)
    _trigger(db, a, o, "price_drop", 400000)
    _event(db, a, o.observation_id, "price_drop", status="sent")
    assert mon._last_delivered_price(db, a) == 400000


def test_new_low_vs_delivered_reference(db):
    # baseline high; a delivered drop at 400000 becomes the reference.
    a = _alert(db, target_price_minor=1)
    base = a.baseline_price_minor
    o = _obs(db, a, 400000)
    _trigger(db, a, o, "price_drop", 400000)
    _event(db, a, o.observation_id, "price_drop", status="sent")
    future = mon._now() + dt.timedelta(hours=25)  # past the window
    # 410000 is below baseline but NOT below the last DELIVERED 400000 -> no trigger
    assert mon.check_alert(db, a, batch_ref="X", fare=_fare(410000), now=future).trigger is None
    # 390000 IS below the last delivered 400000 -> triggers
    assert mon.check_alert(db, a, batch_ref="Y", fare=_fare(390000), now=future).trigger is not None


# ── demo safety ───────────────────────────────────────────────────────────────
def test_demo_no_external_sender_called(db, monkeypatch):
    monkeypatch.setattr(app_config.settings, "lifecycle_emails_enabled", True, raising=False)
    email_calls = {"n": 0}
    sms_calls = {"n": 0}
    monkeypatch.setattr(email_service, "_send", lambda *a, **k: email_calls.__setitem__("n", email_calls["n"] + 1) or True)
    monkeypatch.setattr(sms_service, "send",
                        lambda *a, **k: sms_calls.__setitem__("n", sms_calls["n"] + 1) or
                        types.SimpleNamespace(ok=True, suppressed=False, detail=""))
    a = _alert(db, target_price_minor=250000)  # demo alert (mode=demo)
    mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000))
    out = process_outbox(db)
    assert email_calls["n"] == 0 and sms_calls["n"] == 0  # NO external send in demo
    assert out["sent"] == 0
    evs = db.scalars(select(CustomerEventNotification).where(
        CustomerEventNotification.event_ref == a.alert_ref)).all()
    assert evs and all(e.is_demo and e.status == "suppressed" for e in evs)  # suppressed, not delivered


def test_demo_inapp_history_kept(db):
    a = _alert(db, target_price_minor=250000)
    mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000))
    # the demo in-app notification is kept and clearly demo-marked
    n = db.scalar(select(CustomerNotification).where(CustomerNotification.related_ref == a.alert_ref))
    assert n is not None and "[DEMO]" in n.title


def test_no_whatsapp_channel_enqueued(db):
    a = _alert(db, target_price_minor=250000)
    mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000))
    chans = {r.channel for r in db.scalars(select(CustomerEventNotification))}
    assert "whatsapp" not in chans  # no verified transactional WhatsApp sender


# ── security / history ───────────────────────────────────────────────────────
def test_history_scoped_and_safe_fields(db):
    c1 = _cust(db)
    a = _alert(db, cust=c1, target_price_minor=250000)
    mon.check_alert(db, a, batch_ref="B1", fare=_fare(240000))
    items = fa.notifications_for(db, c1, a)
    assert items, "owner sees their notifications"
    # no internal fields leaked
    for it in items:
        assert "recipient" not in it and "error" not in it and "idempotency_key" not in it
    # another customer sees nothing for this alert
    c2 = _cust(db)
    assert fa.notifications_for(db, c2, a) == []
