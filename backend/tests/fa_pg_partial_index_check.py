"""PostgreSQL partial-index / duplicate-backstop check for Fare Alerts (Product E).

NOT a pytest test (no ``test_`` prefix, so it is never auto-collected) — a
standalone check run against a REAL PostgreSQL ``DATABASE_URL`` (the disposable
PG18 container), mirroring the ``zc_*_check.py`` convention. It proves the
database-level behaviour the service relies on and that SQLite cannot fully
model:

  1. ``uq_fa_one_active`` blocks a SECOND active alert on identical round-trip
     criteria (the race backstop behind the service's own duplicate check).
  2. A ``paused`` duplicate is allowed (the index is partial, WHERE status=active).
  3. Two identical ONE-WAY active alerts (return_date NULL) BOTH insert — SQL
     treats NULLs as distinct — confirming the documented nuance that the SERVICE
     guard, not the index, is the primary one-active guard for one-way alerts.

Exits non-zero on any unexpected outcome.
"""
import datetime as dt
import os
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models_customer import Customer, CustomerFareAlert

URL = os.environ["DATABASE_URL"]
assert URL.startswith("postgresql"), f"this check requires PostgreSQL, got {URL!r}"

engine = create_engine(URL)
Session = sessionmaker(bind=engine)

DEP = dt.date(2099, 6, 1)
RET = dt.date(2099, 6, 10)
_CID = 920001
failures = []


def _alert(ref, *, journey="round_trip", ret=RET, status="active", dest="DEL"):
    return CustomerFareAlert(
        alert_ref=ref, customer_id=_CID, origin_code="HYD", destination_code=dest,
        journey_type=journey, departure_date=DEP, return_date=ret,
        cabin_class="economy", adults=1, children=0, infants=0,
        track_mode="comparable", target_price_minor=500000, currency="INR",
        status=status, mode="demo",
    )


def check(name, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        failures.append(name)


def main():
    # clean slate for this check's ids
    with Session() as s:
        s.query(CustomerFareAlert).filter(CustomerFareAlert.customer_id == _CID).delete()
        s.query(Customer).filter(Customer.customer_id == _CID).delete()
        s.add(Customer(customer_id=_CID, customer_code="PGFA", full_name="PG",
                       email="pgfa@example.test", mobile="9000090001"))
        s.commit()

    # 1. second ACTIVE round-trip duplicate -> blocked by uq_fa_one_active
    with Session() as s:
        s.add(_alert("JFA-PG-1"))
        s.commit()
    blocked = False
    with Session() as s:
        s.add(_alert("JFA-PG-2"))
        try:
            s.commit()
        except IntegrityError:
            blocked = True
            s.rollback()
    check("active round-trip duplicate blocked by uq_fa_one_active", blocked)

    # 2. a PAUSED duplicate of the same criteria is allowed (partial index)
    allowed = True
    with Session() as s:
        s.add(_alert("JFA-PG-3", status="paused"))
        try:
            s.commit()
        except IntegrityError:
            allowed = False
            s.rollback()
    check("paused duplicate allowed (index is WHERE status=active)", allowed)

    # 3. two identical ONE-WAY active alerts both insert (return_date NULL distinct)
    both_ok = True
    with Session() as s:
        s.add(_alert("JFA-PG-OW1", journey="one_way", ret=None, dest="CCU"))
        s.commit()
    with Session() as s:
        s.add(_alert("JFA-PG-OW2", journey="one_way", ret=None, dest="CCU"))
        try:
            s.commit()
        except IntegrityError:
            both_ok = False
            s.rollback()
    check("one-way duplicates both insert (service is the primary guard)", both_ok)

    # sequence exists and allocates
    with Session() as s:
        n = s.scalar(select(__import__("sqlalchemy").func.nextval("seq_fare_alert_number")))
    check("seq_fare_alert_number allocates", isinstance(n, int) and n >= 1)

    # cleanup
    with Session() as s:
        s.query(CustomerFareAlert).filter(CustomerFareAlert.customer_id == _CID).delete()
        s.query(Customer).filter(Customer.customer_id == _CID).delete()
        s.commit()

    if failures:
        print(f"FAILED: {failures}")
        return 1
    print("ALL PG CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
