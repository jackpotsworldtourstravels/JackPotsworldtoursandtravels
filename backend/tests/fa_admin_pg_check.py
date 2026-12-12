"""PostgreSQL check for the Phase 6 admin aggregation (dashboard + search).

Standalone (no test_ prefix). Run against a migrated PostgreSQL DATABASE_URL.
Proves the KPI aggregation (GROUP BY / COUNT / demo-vs-live split) and the ILIKE
server-side search + pagination behave on REAL PostgreSQL. Exits non-zero on any
unexpected outcome.
"""
import datetime as dt
import os
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Customer, CustomerEventNotification, CustomerFareAlert, CustomerFareAlertObservation,
    CustomerFareAlertTrigger, FlightProductConfig,
)
from app.services import admin_fare_alert_service as adm
from app.services import flight_products_service as products

URL = os.environ["DATABASE_URL"]
assert URL.startswith("postgresql")
engine = create_engine(URL)
Session = sessionmaker(bind=engine)
CID = 950001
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


def _alert(ref, dest, status="active"):
    return CustomerFareAlert(alert_ref=ref, customer_id=CID, origin_code="HYD",
        destination_code=dest, journey_type="one_way", departure_date=dt.date(2099, 6, 1),
        cabin_class="economy", adults=1, children=0, infants=0, track_mode="exact",
        flight_id="6E707", baseline_flight_id="6E707", baseline_price_minor=500000,
        target_price_minor=300000, currency="INR", status=status, mode="demo")


def main():
    with Session() as s:
        _reset(s)
        products.set_config(s, "fare_alerts", enabled=True)
        s.add(Customer(customer_id=CID, customer_code="PGADM", full_name="PG Admin",
                       email="pgadm@example.test", mobile="9000095001"))
        s.flush()
        s.add(_alert("JFA-ADM-1", "DEL", "active"))
        s.add(_alert("JFA-ADM-2", "BOM", "paused"))
        a3 = _alert("JFA-ADM-3", "CCU", "active"); s.add(a3); s.flush()
        s.add(CustomerFareAlertObservation(alert_id=a3.alert_id, batch_ref="B1", status="observed",
            mode="demo", observed_price_minor=490000, currency="INR", comparable=True))
        s.add(CustomerFareAlertObservation(alert_id=a3.alert_id, batch_ref="B2", status="error",
            mode="demo", comparable=False, error_detail="route_unavailable"))
        s.add(CustomerEventNotification(customer_id=CID, event_type="fare_alert_price_drop",
            event_ref="JFA-ADM-3", channel="email", recipient="x@x.test", body="b",
            status="suppressed", is_demo=True, idempotency_key="fa-JFA-ADM-3-1-price_drop:email"))
        s.commit()

        summ = adm.dashboard_summary(s)
        check("dashboard counts active=2 paused=1", summ["alerts"]["active"] == 2 and summ["alerts"]["paused"] == 1)
        check("dashboard monitoring failures=1 checks=2", summ["monitoring"]["failures"] == 1 and summ["monitoring"]["checks_completed"] == 2)
        check("dashboard notifications suppressed=1 delivered=0 demo=1",
              summ["notifications"]["suppressed"] == 1 and summ["notifications"]["delivered"] == 0 and summ["notifications"]["demo"] == 1)

        # ILIKE search + destination filter + pagination
        res = adm.search_alerts(s, destination="BOM")
        check("search destination=BOM -> 1", res["total"] == 1 and res["items"][0]["destination"] == "BOM")
        res2 = adm.search_alerts(s, q="jfa-adm")   # case-insensitive
        check("ILIKE search q='jfa-adm' -> 3", res2["total"] == 3)
        res3 = adm.search_alerts(s, page_size=2)
        check("pagination page_size=2 -> 2 of 3", len(res3["items"]) == 2 and res3["total"] == 3)

        _reset(s); s.commit()

    if failures:
        print(f"FAILED: {failures}")
        return 1
    print("ALL PG ADMIN CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
