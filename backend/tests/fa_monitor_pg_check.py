"""PostgreSQL concurrency / uniqueness check for the Fare Alerts monitor (Product E).

Standalone (no ``test_`` prefix). Run against a REAL migrated PostgreSQL
``DATABASE_URL`` (the disposable PG18 container). Proves the concurrency and
backstop behaviour the engine relies on and that SQLite cannot model:

  1. ``SELECT ... FOR UPDATE SKIP LOCKED`` partitions due alerts — a second worker
     sees none of the alerts a first worker has claimed.
  2. ``uq_fao_alert_batch`` blocks a duplicate observation for the same
     (alert, batch) — one observation per alert per run.
  3. ``uq_fat_one_per_observation`` blocks a duplicate trigger for the same
     (alert, observation).
  4. The outbox ``(idempotency_key, channel)`` unique blocks a duplicate event.

Exits non-zero on any unexpected outcome.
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
assert URL.startswith("postgresql"), f"PostgreSQL required, got {URL!r}"
engine = create_engine(URL)
Session = sessionmaker(bind=engine)
CID = 930001
failures = []


def check(name, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        failures.append(name)


def _alert(ref, dest="DEL"):
    return CustomerFareAlert(
        alert_ref=ref, customer_id=CID, origin_code="HYD", destination_code=dest,
        journey_type="one_way", departure_date=dt.date(2099, 6, 1),
        cabin_class="economy", adults=1, children=0, infants=0, track_mode="exact",
        flight_id="6E707", baseline_flight_id="6E707", baseline_price_minor=500000,
        target_price_minor=300000, currency="INR", status="active", mode="demo",
        next_check_at=None)


def _reset():
    with Session() as s:
        aids = list(s.scalars(select(CustomerFareAlert.alert_id).where(CustomerFareAlert.customer_id == CID)))
        if aids:
            s.query(CustomerFareAlertTrigger).filter(CustomerFareAlertTrigger.alert_id.in_(aids)).delete(synchronize_session=False)
            s.query(CustomerFareAlertObservation).filter(CustomerFareAlertObservation.alert_id.in_(aids)).delete(synchronize_session=False)
            s.query(CustomerFareAlert).filter(CustomerFareAlert.customer_id == CID).delete(synchronize_session=False)
        s.query(CustomerEventNotification).filter(CustomerEventNotification.customer_id == CID).delete(synchronize_session=False)
        s.query(Customer).filter(Customer.customer_id == CID).delete(synchronize_session=False)
        s.add(Customer(customer_id=CID, customer_code="PGMON", full_name="PG",
                       email="pgmon@example.test", mobile="9000093001"))
        s.commit()


def main():
    _reset()
    with Session() as s:
        s.add(_alert("JFA-MON-1"))
        s.add(_alert("JFA-MON-2", dest="CCU"))
        s.commit()
        aid = s.scalar(select(CustomerFareAlert.alert_id).where(CustomerFareAlert.customer_id == CID).limit(1))

    # 1. SKIP LOCKED partitions due alerts between two workers
    a1, a2 = Session(), Session()
    try:
        due1 = mon.find_due_alerts(a1, lock=True)
        due2 = mon.find_due_alerts(a2, lock=True)
        check("SKIP LOCKED partitions due alerts (worker 2 sees none)",
              len(due1) >= 2 and len(due2) == 0)
    finally:
        a1.rollback(); a2.rollback(); a1.close(); a2.close()

    # 2. duplicate observation for (alert_id, batch_ref) blocked
    with Session() as s:
        s.add(CustomerFareAlertObservation(alert_id=aid, batch_ref="BX", status="observed",
                                           mode="demo", observed_price_minor=400000,
                                           currency="INR", comparable=True))
        s.commit()
    dup_obs = False
    with Session() as s:
        s.add(CustomerFareAlertObservation(alert_id=aid, batch_ref="BX", status="observed",
                                           mode="demo", observed_price_minor=390000,
                                           currency="INR", comparable=True))
        try:
            s.commit()
        except IntegrityError:
            dup_obs = True; s.rollback()
    check("duplicate observation (alert_id,batch_ref) blocked by uq_fao_alert_batch", dup_obs)

    # 3. duplicate trigger for (alert_id, observation_id) blocked
    with Session() as s:
        obs = CustomerFareAlertObservation(alert_id=aid, batch_ref="BT", status="observed",
                                           mode="demo", observed_price_minor=300000,
                                           currency="INR", comparable=True)
        s.add(obs); s.commit(); oid = obs.observation_id
        s.add(CustomerFareAlertTrigger(alert_id=aid, observation_id=oid, kind="target_hit",
                                       trigger_price_minor=300000, target_price_minor=300000,
                                       currency="INR"))
        s.commit()
    dup_trig = False
    with Session() as s:
        s.add(CustomerFareAlertTrigger(alert_id=aid, observation_id=oid, kind="price_drop",
                                       trigger_price_minor=300000, target_price_minor=300000,
                                       currency="INR"))
        try:
            s.commit()
        except IntegrityError:
            dup_trig = True; s.rollback()
    check("duplicate trigger (alert_id,observation_id) blocked", dup_trig)

    # 4. duplicate outbox event (idempotency_key, channel) blocked
    with Session() as s:
        s.add(CustomerEventNotification(customer_id=CID, event_type="fare_alert_target_hit",
                                        event_ref="R", channel="in_app", recipient="",
                                        body="x", status="suppressed", is_demo=True,
                                        idempotency_key="fa-R-1-target_hit"))
        s.commit()
    dup_ev = False
    with Session() as s:
        s.add(CustomerEventNotification(customer_id=CID, event_type="fare_alert_target_hit",
                                        event_ref="R", channel="in_app", recipient="",
                                        body="y", status="suppressed", is_demo=True,
                                        idempotency_key="fa-R-1-target_hit"))
        try:
            s.commit()
        except IntegrityError:
            dup_ev = True; s.rollback()
    check("duplicate outbox event (idempotency_key,channel) blocked", dup_ev)

    _reset()
    if failures:
        print(f"FAILED: {failures}")
        return 1
    print("ALL PG MONITOR CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
