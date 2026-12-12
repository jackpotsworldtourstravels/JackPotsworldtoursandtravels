"""PostgreSQL persistence + constraint check for Special Fares (Product D, 0113).

Product D moves no money and has no shared-balance concurrency, so the relevant
PostgreSQL checks are PERSISTENCE and CONSTRAINT enforcement on the new booking-
passenger snapshot columns, plus migration safety (run separately via alembic):

  1. A confirmed special-fare snapshot round-trips (service quote → confirm → read).
  2. The CHECK constraints reject an invalid category and a negative price.
  3. An ordinary passenger row (no special fare) stores NULLs — existing bookings
     are unaffected by the additive columns.

No ``test_`` prefix → pytest never collects it. Runs against a disposable
PostgreSQL migrated to head (0113):

    python -m tests.special_fares_pg_check postgresql://postgres:pw@localhost:55444/sf_verify
"""
from __future__ import annotations

import os
import sys
import uuid

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Customer, CustomerBooking, CustomerBookingPassenger, FlightProductConfig,
)
from app.services import special_fares_service as sf

_CUSTOMER_ID = None


def _ensure_customer(s, tag):
    global _CUSTOMER_ID
    if _CUSTOMER_ID is None:
        c = Customer(customer_code=f"CUS-SF-{tag}", full_name="SF Check",
                     email=f"sf-{tag}@example.test", mobile="9" + tag[:9])
        s.add(c)
        s.flush()
        _CUSTOMER_ID = c.customer_id
    return _CUSTOMER_ID


def _booking_and_pax(s, tag, **pax_kw):
    b = CustomerBooking(booking_ref=f"JPBSF{tag}", customer_id=_ensure_customer(s, tag), product_type="flight",
                        status="confirmed", journey_type="one_way", total_amount=1000, currency="INR")
    s.add(b)
    s.flush()
    p = CustomerBookingPassenger(customer_booking_id=b.customer_booking_id, passenger_index=0,
                                 traveller_type="adult", first_name="A", last_name="B", **pax_kw)
    s.add(p)
    s.flush()
    return b, p


def run(url: str) -> int:
    engine = create_engine(url)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    tag = uuid.uuid4().hex[:8].upper()
    ok = True

    s = Session()
    s.merge(FlightProductConfig(product_code="special_fares", enabled=True, settings={"categories": {
        "senior": {"enabled": True, "min_age": 60, "demo_discount_pct": 20}}}))   # idempotent across re-runs
    s.commit()

    # 1. round-trip a confirmed snapshot via the real service quote
    import datetime as dt
    dob = (dt.date.today() - dt.timedelta(days=65 * 365)).isoformat()
    q = sf.quote(s, "senior", {"date_of_birth": dob}, 100000)
    _b, p = _booking_and_pax(s, tag)
    sf.confirm_snapshot(p, category="senior", quote_result=q, mode="demo")
    s.commit()
    pid = p.customer_booking_passenger_id
    s.expire_all()
    got = s.get(CustomerBookingPassenger, pid)
    round_trip = (got.special_fare_category == "senior" and got.special_fare_price_minor == 80000
                  and got.regular_price_minor == 100000 and got.special_fare_mode == "demo"
                  and (got.special_fare_eligibility or {}).get("rule") == "min_age")
    print(f"[1] snapshot round-trip ok={round_trip}")
    ok = ok and round_trip
    s.close()

    # 2a. CHECK rejects an invalid category
    s = Session()
    bad_cat = False
    try:
        _booking_and_pax(s, tag + "C", special_fare_category="armed_forces")
        s.commit()
    except IntegrityError:
        s.rollback()
        bad_cat = True
    finally:
        s.close()
    print(f"[2a] invalid category rejected={bad_cat}")
    ok = ok and bad_cat

    # 2b. CHECK rejects a negative price
    s = Session()
    bad_price = False
    try:
        _booking_and_pax(s, tag + "P", special_fare_price_minor=-1)
        s.commit()
    except IntegrityError:
        s.rollback()
        bad_price = True
    finally:
        s.close()
    print(f"[2b] negative price rejected={bad_price}")
    ok = ok and bad_price

    # 3. ordinary passenger (no special fare) stores NULLs
    s = Session()
    _b, p2 = _booking_and_pax(s, tag + "N")
    s.commit()
    plain = (p2.special_fare_category is None and p2.special_fare_price_minor is None
             and p2.special_fare_eligibility is None)
    print(f"[3] ordinary passenger unaffected (all NULL)={plain}")
    ok = ok and plain
    s.close()

    # 4. REAL booking lifecycle atomicity on PostgreSQL: a valid special fare
    #    commits booking+snapshot together; an ineligible one rolls the whole
    #    booking back (no orphan booking, passenger or snapshot).
    from app.services import customer_booking_service as cbs
    import datetime as _dt
    cbs.pricing.quote = lambda *a, **k: {
        "base_fare": 9000, "taxes": 1000, "seat_charges": 0, "baggage_total": 0, "meal_total": 0,
        "service_total": 0, "discount": 0, "total_amount": 10000, "currency": "INR",
        "coupon_code": None, "coupon_error": None, "priced_seats": [], "addon_rows": []}
    cbs.pricing.record_redemption = lambda *a, **k: None
    cust_id = _CUSTOMER_ID
    flight = {"flight_key": "k", "flight_number": "6E815", "cabin_class": "economy",
              "is_international": False, "travel_date": _dt.date.today() + _dt.timedelta(days=30)}

    def _pax(age, cat):
        return {"traveller_type": "adult", "first_name": "A", "last_name": "B", "is_contact": True,
                "date_of_birth": _dt.date.today() - _dt.timedelta(days=age * 365 + 10),
                "special_fare_category": cat}

    s = Session()
    cust = s.get(Customer, cust_id)
    before = s.scalar(select(func.count()).select_from(CustomerBooking)) or 0
    bk = cbs.create_booking(s, cust, {"flight": flight, "passengers": [_pax(65, "senior")]})
    s.commit()
    pax = s.scalar(select(CustomerBookingPassenger).where(
        CustomerBookingPassenger.customer_booking_id == bk.customer_booking_id))
    committed_ok = pax.special_fare_category == "senior" and pax.special_fare_price_minor == 800000
    s.close()

    s = Session()
    cust = s.get(Customer, cust_id)
    mid = s.scalar(select(func.count()).select_from(CustomerBooking)) or 0
    rolled_back = False
    try:
        cbs.create_booking(s, cust, {"flight": flight, "passengers": [_pax(40, "senior")]})  # ineligible
        s.commit()
    except cbs.BookingError:
        s.rollback()
        rolled_back = True
    after = s.scalar(select(func.count()).select_from(CustomerBooking)) or 0
    s.close()
    atomic_ok = committed_ok and rolled_back and after == mid and mid == before + 1
    print(f"[4] booking atomicity: committed={committed_ok} rolled_back={rolled_back} "
          f"counts({before}->{mid}->{after})")
    ok = ok and atomic_ok

    engine.dispose()

    print("SPECIAL FARES PERSISTENCE: snapshot + CHECKs + additive-safety held — PASS" if ok
          else "SPECIAL FARES PERSISTENCE: FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1]).")
        raise SystemExit(2)
    raise SystemExit(run(target))
