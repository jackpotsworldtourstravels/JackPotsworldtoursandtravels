"""The B2C reschedule service — create, track, and the admin approve that APPLIES
the date change to the booking, preserving the original as history.

Runs against an in-memory SQLite built from the customer models (the same shape
the HTTP harnesses use), so no database or network is touched.
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData, create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models_customer import (
    Customer,
    CustomerBooking,
    CustomerBookingSegment,
    CustomerRescheduleRequest,
)
from app.services import customer_reschedule_service as svc
from tests._v2_harness import _sqlite_default

_MODELS = (Customer, CustomerBooking, CustomerBookingSegment, CustomerRescheduleRequest)
_N = {"n": 7000}


def _id():
    _N["n"] += 1
    return _N["n"]


def _make_engine():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    md = MetaData()
    for model in _MODELS:
        t = model.__table__.to_metadata(md)
        for con in list(t.constraints):
            if isinstance(con, (ForeignKeyConstraint, CheckConstraint)):
                t.constraints.discard(con)
        for idx in list(t.indexes):
            t.indexes.discard(idx)
        for col in t.columns:
            col.foreign_keys.clear()
            col.server_default = _sqlite_default(col)
            if not col.primary_key:
                col.nullable = True
        t.create(eng)
    return eng


@pytest.fixture()
def db():
    eng = _make_engine()
    Session = sessionmaker(bind=eng, expire_on_commit=False)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        eng.dispose()


def _customer(db):
    c = Customer(customer_id=_id(), customer_code=f"CUS{_id()}", full_name="Test Traveller",
                 email=f"t{_id()}@x.test", mobile="9000000000")
    db.add(c)
    db.flush()
    return c


def _booking(db, customer, *, flight="QP 1405", date=dt.date(2026, 12, 20), base=5100):
    ref = f"JPB{_id()}"
    b = CustomerBooking(
        customer_booking_id=_id(), booking_ref=ref, customer_id=customer.customer_id,
        product_type="flight", status="pending", journey_type="one_way",
        airline="Akasa Air", flight_number=flight, origin_code="HYD", origin_city="Hyderabad",
        destination_code="DEL", destination_city="Delhi", travel_date=date,
        departure_time="06:00", arrival_time="08:15", duration_label="2h 15m", cabin_class="economy",
        base_fare=base, taxes=920, seat_charges=1000, baggage_total=0, meal_total=0,
        service_total=0, discount=0, total_amount=base + 920 + 1000, currency="INR",
    )
    db.add(b)
    seg = CustomerBookingSegment(
        customer_booking_segment_id=_id(), customer_booking_id=b.customer_booking_id, segment_index=0,
        airline="Akasa Air", flight_number=flight, origin_code="HYD", destination_code="DEL",
        travel_date=date, departure_time="06:00", arrival_time="08:15", duration_label="2h 15m",
        cabin_class="economy", base_fare=base, taxes=920, total_amount=base + 920,
    )
    db.add(seg)
    db.flush()
    return b


def test_create_snapshots_original_and_prices_new(db):
    c = _customer(db)
    b = _booking(db, c, base=5100)
    req = svc.create_request(db, c, b, "AI1806", dt.date(2026, 12, 25), "Plans changed")
    assert req.reschedule_ref.startswith("RSH-")
    assert req.status == "requested"
    assert req.original_flight_number == "QP 1405"
    assert req.original_travel_date == dt.date(2026, 12, 20)
    assert float(req.original_base_fare) == 5100.0
    assert req.new_travel_date == dt.date(2026, 12, 25)
    # AI1806 base is 4550 (cheaper) -> payable is the change fee only, never a refund.
    assert float(req.change_fee) == 1500.0
    assert float(req.amount_payable) == 1500.0
    assert float(req.fare_difference) < 0


def test_duplicate_open_request_is_refused(db):
    c = _customer(db)
    b = _booking(db, c)
    svc.create_request(db, c, b, "AI1806", dt.date(2026, 12, 25), None)
    with pytest.raises(svc.RescheduleError) as ei:
        svc.create_request(db, c, b, "QP1405", dt.date(2026, 12, 26), None)
    assert ei.value.code == "duplicate"


def test_off_route_flight_is_refused(db):
    c = _customer(db)
    b = _booking(db, c)
    with pytest.raises(svc.RescheduleError) as ei:
        svc.create_request(db, c, b, "6E815", dt.date(2026, 12, 25), None)  # HYD->JAI, not this route
    assert ei.value.code == "invalid"


def test_approve_applies_change_and_preserves_original(db):
    c = _customer(db)
    b = _booking(db, c, flight="QP 1405", date=dt.date(2026, 12, 20), base=5100)
    bid = b.customer_booking_id
    req = svc.create_request(db, c, b, "AI1806", dt.date(2026, 12, 25), None)

    svc.decide(db, req, "approve", "ok")
    db.flush()

    moved = db.get(CustomerBooking, bid)
    assert moved.travel_date == dt.date(2026, 12, 25)
    assert moved.flight_number == "AI 1806"
    assert float(moved.base_fare) == 4550.0
    # total recomputed = new base 4550 + new taxes + seat 1000 (+0 others)
    assert float(moved.total_amount) == 4550.0 + float(moved.taxes) + 1000.0
    seg = db.scalar(select(CustomerBookingSegment).where(CustomerBookingSegment.customer_booking_id == bid))
    assert seg.travel_date == dt.date(2026, 12, 25) and seg.flight_number == "AI 1806"
    # history preserved on the request row
    assert req.status == "approved"
    assert req.original_flight_number == "QP 1405" and req.original_travel_date == dt.date(2026, 12, 20)


def test_reject_leaves_booking_unchanged(db):
    c = _customer(db)
    b = _booking(db, c, date=dt.date(2026, 12, 20))
    bid = b.customer_booking_id
    req = svc.create_request(db, c, b, "AI1806", dt.date(2026, 12, 25), None)
    svc.decide(db, req, "reject", "No")
    db.flush()
    unchanged = db.get(CustomerBooking, bid)
    assert unchanged.travel_date == dt.date(2026, 12, 20)
    assert req.status == "rejected"


def test_decide_from_terminal_is_refused(db):
    c = _customer(db)
    b = _booking(db, c)
    req = svc.create_request(db, c, b, "AI1806", dt.date(2026, 12, 25), None)
    svc.decide(db, req, "approve", None)
    with pytest.raises(svc.RescheduleError) as ei:
        svc.decide(db, req, "reject", None)
    assert ei.value.code == "terminal"


def test_list_for_customer_returns_their_requests(db):
    c = _customer(db)
    b = _booking(db, c)
    svc.create_request(db, c, b, "AI1806", dt.date(2026, 12, 25), None)
    rows = svc.list_for_customer(db, c)
    assert len(rows) == 1 and rows[0].booking_ref == b.booking_ref
