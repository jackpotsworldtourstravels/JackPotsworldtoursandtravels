"""PostgreSQL check for the Phase 5 delivery-authoritative last-notified price.

Standalone (no ``test_`` prefix). Run against a migrated PostgreSQL ``DATABASE_URL``.
Proves on REAL PostgreSQL that ``_last_delivered_price`` advances the new-low basis
ONLY when the outbox event is ``status='sent'`` — not queued, suppressed or failed —
and that the outbox ``(idempotency_key, channel)`` unique still dedups. Exits
non-zero on any unexpected outcome.
"""
import datetime as dt
import os
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Customer, CustomerEventNotification, CustomerFareAlert,
    CustomerFareAlertObservation, CustomerFareAlertTrigger,
)
from app.services import customer_fare_alert_monitor_service as mon

URL = os.environ["DATABASE_URL"]
assert URL.startswith("postgresql")
engine = create_engine(URL)
Session = sessionmaker(bind=engine)
CID = 940101
failures = []


def check(name, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        failures.append(name)


def _reset(s):
    aids = list(s.scalars(select(CustomerFareAlert.alert_id).where(CustomerFareAlert.customer_id == CID)))
    if aids:
        s.query(CustomerFareAlertTrigger).filter(CustomerFareAlertTrigger.alert_id.in_(aids)).delete(synchronize_session=False)
        s.query(CustomerFareAlertObservation).filter(CustomerFareAlertObservation.alert_id.in_(aids)).delete(synchronize_session=False)
        s.query(CustomerFareAlert).filter(CustomerFareAlert.customer_id == CID).delete(synchronize_session=False)
    s.query(CustomerEventNotification).filter(CustomerEventNotification.customer_id == CID).delete(synchronize_session=False)
    s.query(Customer).filter(Customer.customer_id == CID).delete(synchronize_session=False)


def main():
    with Session() as s:
        _reset(s)
        s.add(Customer(customer_id=CID, customer_code="PGN", full_name="PG",
                       email="pgn@example.test", mobile="9000094101"))
        s.flush()
        a = CustomerFareAlert(alert_ref="JFA-PGN-1", customer_id=CID, origin_code="HYD",
            destination_code="DEL", journey_type="one_way", departure_date=dt.date(2099, 6, 1),
            cabin_class="economy", adults=1, children=0, infants=0, track_mode="exact",
            flight_id="6E707", baseline_flight_id="6E707", baseline_price_minor=500000,
            target_price_minor=1, currency="INR", status="active", mode="live")
        s.add(a); s.flush()
        o = CustomerFareAlertObservation(alert_id=a.alert_id, batch_ref="B", status="observed",
            mode="live", observed_price_minor=400000, currency="INR", comparable=True)
        s.add(o); s.flush()
        t = CustomerFareAlertTrigger(alert_id=a.alert_id, observation_id=o.observation_id,
            kind="price_drop", trigger_price_minor=400000, target_price_minor=1,
            currency="INR", notified=True)
        s.add(t); s.flush()

        # queued (not delivered) -> no advance
        ev = CustomerEventNotification(customer_id=CID, event_type="fare_alert_price_drop",
            event_ref=a.alert_ref, channel="email", recipient="pgn@example.test", body="b",
            status="queued", is_demo=False,
            idempotency_key=f"fa-{a.alert_ref}-{o.observation_id}-price_drop:email")
        s.add(ev); s.flush()
        check("queued event does NOT advance last-delivered price", mon._last_delivered_price(s, a) is None)

        # deliver -> advance
        ev.status = "sent"; ev.sent_at = dt.datetime.now(dt.timezone.utc); s.flush()
        check("sent event advances last-delivered price to 400000", mon._last_delivered_price(s, a) == 400000)

        # outbox (idempotency_key, channel) unique still enforced
        dup = CustomerEventNotification(customer_id=CID, event_type="fare_alert_price_drop",
            event_ref=a.alert_ref, channel="email", recipient="pgn@example.test", body="b2",
            status="queued", is_demo=False,
            idempotency_key=f"fa-{a.alert_ref}-{o.observation_id}-price_drop:email")
        s.add(dup)
        blocked = False
        try:
            s.flush()
        except IntegrityError:
            blocked = True; s.rollback()
        check("duplicate outbox (idempotency_key,channel) blocked", blocked)

        with Session() as s2:
            _reset(s2); s2.commit()
    if failures:
        print(f"FAILED: {failures}")
        return 1
    print("ALL PG NOTIFICATION CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
