"""Comprehensive tests for H2 Phase 2 — Multiple Room Rate Plans.

Covers the rate-plan service (resolution, validation, deadlines, the immutable
booked snapshot) and the booking flow that uses it, against a throw-away SQLite
database with the same ARRAY/nextval shim the sibling hotel-booking tests use.

What is pinned here:

  * A room may carry several rate plans; each prices and describes its own meal
    and cancellation terms, and a booking picks exactly one per room.
  * Invalid / inactive / out-of-validity plans, a plan from another room, and a
    plan that forbids the party's occupancy are all REFUSED (resolve raises, and
    a booking surfaces it as ``HotelBookingError``).
  * All plans on a room SHARE that room's Phase 1 stock — choosing a plan never
    creates a separate physical room, so cross-plan bookings contend for the
    same nights and the inventory cap counts per room, not per plan.
  * The booked snapshot is IMMUTABLE: editing or deactivating a plan afterwards
    never rewrites a booked room, and cancellation reads the frozen terms.
  * A room with NO plans (and any pre-Phase-2 request that names none) books
    through the implicit default and behaves exactly as before.

Nothing here touches PostgreSQL, ``.env`` or ``dev.db``. Cross-rate-plan
CONCURRENCY against a real Postgres is a separate, Postgres-only test
(``test_hotel_rate_plan_concurrency``); here inventory sharing is pinned at the
logical level.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
from decimal import Decimal

import pytest
from sqlalchemy import (
    CheckConstraint, ForeignKeyConstraint, MetaData, create_engine, event, select,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base, Customer, CustomerAuditLog, CustomerBookingNotification, CustomerCancellationRequest,
    CustomerCoupon, CustomerNotification,
    CustomerHotel, CustomerHotelBooking, CustomerHotelBookingAddon,
    CustomerHotelBookingGuest, CustomerHotelBookingPayment, CustomerHotelBookingReservation,
    CustomerHotelBookingRoom, CustomerHotelRatePlan, CustomerHotelRoom, CustomerHotelRoomInventory,
    CustomerPaymentStatus, CustomerRefundAttempt, FestivalDiscount,
    SupplierMarkup,
)
from app.schemas.customer_hotel_booking import HotelBookingCreate, HotelBookingResponse
from app.services import customer_audit_service
from app.services import customer_hotel_booking_service as bookings
from app.services import customer_hotel_rate_plan_service as rate_plans
from tests._v2_harness import _sqlite_default

D = Decimal
_N = {"n": 720000}
TOMORROW = dt.date.today() + dt.timedelta(days=1)
LATER = dt.date.today() + dt.timedelta(days=3)   # 2 nights (last night = TOMORROW+1)

_MODELS = (
    Customer, CustomerAuditLog, CustomerHotel, CustomerHotelRoom, CustomerHotelBooking,
    CustomerHotelBookingRoom, CustomerHotelBookingGuest, CustomerHotelBookingAddon,
    CustomerHotelBookingPayment, CustomerCancellationRequest, CustomerRefundAttempt,
    SupplierMarkup, FestivalDiscount, CustomerCoupon,
    CustomerNotification, CustomerBookingNotification,
    CustomerHotelRoomInventory, CustomerHotelBookingReservation,
    CustomerHotelRatePlan,
)


def _id():
    _N["n"] += 1
    return _N["n"]


class Env:
    def __init__(self, engine):
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)

    def db(self):
        return self.Session()


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setattr(ARRAY, "bind_processor",
                        lambda self, d: (lambda v: None if v is None else json.dumps(list(v))))
    monkeypatch.setattr(ARRAY, "result_processor",
                        lambda self, d, c: (lambda v: None if v is None else json.loads(v)))

    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    _seqs: dict[str, int] = {}

    @event.listens_for(engine, "connect")
    def _register_nextval(dbapi_conn, _rec):  # noqa: ANN001
        def _nextval(name):
            _seqs[name] = _seqs.get(name, 0) + 1
            return _seqs[name]
        dbapi_conn.create_function("nextval", 1, _nextval)

    md = MetaData()
    for model in _MODELS:
        tbl = model.__table__.to_metadata(md)
        for con in list(tbl.constraints):
            if isinstance(con, (ForeignKeyConstraint, CheckConstraint)):
                tbl.constraints.discard(con)
        for idx in list(tbl.indexes):
            tbl.indexes.discard(idx)
        for col in tbl.columns:
            col.foreign_keys.clear()
            col.server_default = _sqlite_default(col)
            if not col.primary_key:
                col.nullable = True
        tbl.create(engine)

    e = Env(engine)
    captured: list[dict] = []
    monkeypatch.setattr(customer_audit_service, "log",
                        lambda *a, **k: captured.append({"a": a, "k": k}))
    e.audit = captured
    yield e
    engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


# --------------------------------------------------------------- builders
def _customer(env):
    db = env.db()
    c = Customer(customer_id=_id(), customer_code=f"C{_N['n']}", full_name=f"T{_N['n']}",
                 email=f"c{_N['n']}@tt-qa.com", mobile="9000000000")
    db.add(c)
    db.commit()
    db.close()
    return c


def _hotel(env, *, rooms):
    """A hotel with the given rooms. ``rooms`` is a list of dicts with keys
    id, price, inventory, name (+ optional meal_plan, cancellation_policy)."""
    db = env.db()
    hid = _id()
    db.add(CustomerHotel(customer_hotel_id=hid, name="Grand Test", location="Abids, Hyderabad",
                         star_rating=3, image_key="hotel", amenities=[], is_active=True))
    rids = []
    for r in rooms:
        rid = r["id"]
        db.add(CustomerHotelRoom(
            customer_hotel_room_id=rid, hotel_id=hid, code=f"R{rid}", name=r["name"],
            base_price_per_night=D(str(r["price"])),
            meal_plan=r.get("meal_plan", "Room only"),
            cancellation_policy=r.get("cancellation_policy"),
            max_guests=r.get("max_guests", 3),
            perks=[], total_inventory=r["inventory"], is_active=True,
        ))
        rids.append(rid)
    db.commit()
    db.close()
    return hid, rids


def _plan(env, room_id, **kw):
    """Add a rate plan to a room; returns its id."""
    db = env.db()
    pid = _id()
    fields = dict(
        customer_hotel_rate_plan_id=pid, room_id=room_id,
        code=kw.pop("code", f"P{pid}"), name=kw.pop("name", "Plan"),
        meal_plan=kw.pop("meal_plan", "Room only"),
        is_refundable=kw.pop("is_refundable", False),
        price_per_night=D(str(kw.pop("price_per_night", "1000"))),
        is_active=kw.pop("is_active", True),
    )
    fields.update(kw)
    db.add(CustomerHotelRatePlan(**fields))
    db.commit()
    db.close()
    return pid


def _room(env, rid):
    """Re-read a room ORM object (fresh session) for direct resolve() calls."""
    db = env.db()
    room = db.get(CustomerHotelRoom, rid)
    db.expunge_all()
    db.close()
    return room


def _stay(hid, rid, *, rooms_count=1, adults=2, children=0, room_ids=None,
          room_selections=None, check_in=TOMORROW, check_out=LATER):
    stay = {
        "hotel_id": hid, "room_id": rid, "check_in": check_in, "check_out": check_out,
        "rooms_count": rooms_count, "adults": adults, "children": children,
        "child_ages": [], "room_ids": room_ids or [],
    }
    if room_selections is not None:
        stay["room_selections"] = room_selections
    return stay


def _guest(**kw):
    g = dict(guest_type="adult", first_name="Asha", last_name="Rao", is_contact=True)
    g.update(kw)
    return g


def _pay(env, booking, *, status="captured", amount=None):
    db = env.db()
    p = CustomerHotelBookingPayment(
        hotel_booking_id=booking.customer_hotel_booking_id, method="gateway",
        status=status, amount=D(str(amount if amount is not None else booking.total_amount)),
        currency="INR", provider="razorpay", provider_payment_id="pay_x", provider_order_id="ord_x",
    )
    db.add(p)
    db.commit()
    db.close()
    return p


def _booking_rooms(env, booking):
    db = env.db()
    rows = db.scalars(select(CustomerHotelBookingRoom).where(
        CustomerHotelBookingRoom.hotel_booking_id == booking.customer_hotel_booking_id
    ).order_by(CustomerHotelBookingRoom.room_index)).all()
    db.expunge_all()
    db.close()
    return rows


# ======================================================================= #
# 1. Rate-plan service — resolution, validation, deadlines, snapshot
# ======================================================================= #
def test_default_plan_for_a_legacy_room_with_no_plans(env):
    hid, (rid,) = _hotel(env, rooms=[{
        "id": _id(), "price": 1500, "inventory": 5, "name": "Deluxe",
        "meal_plan": "Breakfast", "cancellation_policy": "Free until 24h"}])
    room = _room(env, rid)
    d = rate_plans.default_plan(room)
    assert d["rate_plan_id"] is None
    assert d["meal_plan"] == "Breakfast"
    assert d["is_refundable"] is None            # unknown; desk still reviews
    assert d["cancellation_policy"] == "Free until 24h"
    assert d["price_per_night"] == D("1500")


def test_resolve_none_returns_the_implicit_default(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    room = _room(env, rid)
    db = env.db()
    r = rate_plans.resolve(db, room, None, check_in=TOMORROW, check_out=LATER)
    db.close()
    assert r["rate_plan_id"] is None and r["code"] == "DEFAULT"
    assert r["currency"] == "INR"
    assert r["free_cancellation_deadline"] is None


def test_resolve_a_valid_plan_returns_its_terms(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, code="BB", name="Breakfast Included", meal_plan="Breakfast",
                price_per_night="1800", is_refundable=True, free_cancellation_until_hours=48,
                cancellation_policy="Free cancellation up to 48h before check-in")
    room = _room(env, rid)
    db = env.db()
    r = rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER, guests_in_room=2)
    db.close()
    assert r["rate_plan_id"] == pid and r["code"] == "BB" and r["name"] == "Breakfast Included"
    assert r["meal_plan"] == "Breakfast" and r["is_refundable"] is True
    assert r["price_per_night"] == D("1800")
    assert r["free_cancellation_deadline"] is not None
    # 48h before a 14:00 IST check-in on TOMORROW, expressed in UTC.
    expected = rate_plans.free_cancellation_deadline(TOMORROW, 48)
    assert r["free_cancellation_deadline"] == expected


def test_a_refundable_plan_with_no_hours_has_no_deadline(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, is_refundable=True, free_cancellation_until_hours=None)
    room = _room(env, rid)
    db = env.db()
    r = rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER)
    db.close()
    assert r["is_refundable"] is True and r["free_cancellation_deadline"] is None


def test_deadline_anchors_to_ist_checkin(env):
    # 24h before 14:00 IST on a date == 14:00 IST the day before == 08:30 UTC.
    day = dt.date(2027, 3, 10)
    deadline = rate_plans.free_cancellation_deadline(day, 24)
    assert deadline == dt.datetime(2027, 3, 9, 8, 30, tzinfo=dt.timezone.utc)
    assert rate_plans.free_cancellation_deadline(day, None) is None


def test_resolve_rejects_an_unknown_plan_id(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    room = _room(env, rid)
    db = env.db()
    with pytest.raises(rate_plans.RatePlanError):
        rate_plans.resolve(db, room, 999999, check_in=TOMORROW, check_out=LATER)
    db.close()


def test_resolve_rejects_a_plan_belonging_to_another_room(env):
    a, b = _id(), _id()
    hid, _rids = _hotel(env, rooms=[
        {"id": a, "price": 1000, "inventory": 5, "name": "Deluxe"},
        {"id": b, "price": 1200, "inventory": 5, "name": "Premium"}])
    plan_on_b = _plan(env, b, code="BB")
    room_a = _room(env, a)
    db = env.db()
    with pytest.raises(rate_plans.RatePlanError):
        rate_plans.resolve(db, room_a, plan_on_b, check_in=TOMORROW, check_out=LATER)
    db.close()


def test_resolve_rejects_an_inactive_plan(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, is_active=False)
    room = _room(env, rid)
    db = env.db()
    with pytest.raises(rate_plans.RatePlanError):
        rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER)
    db.close()


def test_resolve_rejects_a_plan_before_its_validity_window(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    # valid_from a week out, but the stay starts tomorrow.
    pid = _plan(env, rid, valid_from=dt.date.today() + dt.timedelta(days=7))
    room = _room(env, rid)
    db = env.db()
    with pytest.raises(rate_plans.RatePlanError):
        rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER)
    db.close()


def test_resolve_rejects_a_plan_after_its_validity_window(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    # valid_to is today, but the last night is TOMORROW+1 — out of the window.
    pid = _plan(env, rid, valid_to=dt.date.today())
    room = _room(env, rid)
    db = env.db()
    with pytest.raises(rate_plans.RatePlanError):
        rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER)
    db.close()


def test_resolve_accepts_a_stay_fully_inside_the_validity_window(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, valid_from=TOMORROW, valid_to=LATER)
    room = _room(env, rid)
    db = env.db()
    r = rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER)
    db.close()
    assert r["rate_plan_id"] == pid


@pytest.mark.parametrize("guests,ok", [(1, False), (2, True), (4, False)])
def test_resolve_enforces_occupancy_limits(env, guests, ok):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, min_guests=2, max_guests=3)
    room = _room(env, rid)
    db = env.db()
    if ok:
        r = rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER, guests_in_room=guests)
        assert r["rate_plan_id"] == pid
    else:
        with pytest.raises(rate_plans.RatePlanError):
            rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER, guests_in_room=guests)
    db.close()


def test_occupancy_not_checked_when_guests_unknown(env):
    """An anonymous quote passes guests_in_room=None; occupancy is deferred to
    booking time, so a quote never fails on party size."""
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, min_guests=2, max_guests=2)
    room = _room(env, rid)
    db = env.db()
    r = rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER, guests_in_room=None)
    db.close()
    assert r["rate_plan_id"] == pid


def test_booked_snapshot_captures_everything_to_reproduce_the_price(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, code="BB", name="Breakfast", meal_plan="Breakfast",
                price_per_night="2000", is_refundable=True, free_cancellation_until_hours=24,
                cancellation_policy="Free 24h")
    room = _room(env, rid)
    db = env.db()
    resolved = rate_plans.resolve(db, room, pid, check_in=TOMORROW, check_out=LATER)
    db.close()
    snap = rate_plans.booked_snapshot(
        resolved, base_price_per_night=D("2000"), selling_price_per_night=D("2000"),
        markup={"supplier_subtotal": "4000"}, tax_rate="0.12", nights=2)
    assert snap["rate_plan_id"] == pid and snap["code"] == "BB"
    assert snap["meal_plan"] == "Breakfast" and snap["is_refundable"] is True
    assert snap["nights"] == 2 and snap["tax_rate"] == "0.12"
    assert snap["base_price_per_night"] == "2000" and snap["currency"] == "INR"
    assert snap["free_cancellation_deadline"] == resolved["free_cancellation_deadline"].isoformat()


# ======================================================================= #
# 2. Booking flow — pricing, snapshots, validation, shared inventory
# ======================================================================= #
def test_booking_a_plan_prices_and_snapshots_the_plan_not_the_room(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{
        "id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe", "meal_plan": "Room only"}])
    pid = _plan(env, rid, code="BB", name="Breakfast Included", meal_plan="Breakfast",
                price_per_night="2000", is_refundable=True, free_cancellation_until_hours=48,
                cancellation_policy="Free 48h")
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
        "guests": [_guest()],
    })
    db.commit()
    # Priced off the PLAN's 2000, not the room's 1000: 2000 × 2 = 4000, 12% = 480.
    assert booking.room_subtotal == D("4000.00")
    assert booking.taxes == D("480.00") and booking.total_amount == D("4480.00")
    assert booking.meal_plan == "Breakfast"      # parent summary reads the plan
    rooms = _booking_rooms(env, booking)
    assert len(rooms) == 1
    r0 = rooms[0]
    assert r0.rate_plan_id == pid and r0.rate_plan_code == "BB"
    assert r0.rate_plan_name == "Breakfast Included" and r0.rate_meal_plan == "Breakfast"
    assert r0.rate_is_refundable is True
    assert r0.rate_price_per_night == D("2000.00") and r0.rate_currency == "INR"
    assert r0.rate_free_cancellation_deadline is not None
    assert r0.rate_cancellation_policy == "Free 48h"
    assert r0.rate_snapshot["code"] == "BB" and r0.rate_snapshot["nights"] == 2
    db.close()


def test_two_plans_on_one_room_price_and_describe_differently(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 9, "name": "Deluxe"}])
    ro = _plan(env, rid, code="RO", name="Room Only", meal_plan="Room only", price_per_night="1000")
    bb = _plan(env, rid, code="BB", name="Breakfast", meal_plan="Breakfast", price_per_night="1400")
    db = env.db()
    b_ro = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": ro}]),
        "guests": [_guest()]}); db.commit()
    b_bb = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": bb}]),
        "guests": [_guest()]}); db.commit()
    assert b_ro.room_subtotal == D("2000.00")    # 1000 × 2
    assert b_bb.room_subtotal == D("2800.00")    # 1400 × 2
    assert b_ro.meal_plan == "Room only" and b_bb.meal_plan == "Breakfast"
    db.close()


def test_legacy_booking_with_no_selections_uses_the_default_unchanged(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{
        "id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe", "meal_plan": "Room only"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    # Byte-for-byte the pre-Phase-2 figures.
    assert booking.room_subtotal == D("2000.00") and booking.total_amount == D("2240.00")
    rooms = _booking_rooms(env, booking)
    assert rooms[0].rate_plan_id is None and rooms[0].rate_plan_code == "DEFAULT"
    assert rooms[0].rate_is_refundable is None       # default records nothing
    assert rooms[0].price_per_night == D("1000.00")
    db.close()


def test_a_room_with_plans_booked_with_null_plan_falls_to_default(env):
    """``room_selections`` with rate_plan_id null → the room's implicit default,
    even when the room DOES have explicit plans (the client declined them)."""
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    _plan(env, rid, code="BB", price_per_night="2000")
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": None}]),
        "guests": [_guest()]})
    db.commit()
    assert booking.room_subtotal == D("2000.00")     # room base 1000, not plan 2000
    assert _booking_rooms(env, booking)[0].rate_plan_code == "DEFAULT"
    db.close()


def test_booking_rejects_an_inactive_plan(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, is_active=False)
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
            "guests": [_guest()]})
    db.close()


def test_booking_rejects_an_expired_plan(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, valid_to=dt.date.today())
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
            "guests": [_guest()]})
    db.close()


def test_booking_rejects_a_plan_from_another_room(env):
    c = _customer(env)
    a, b = _id(), _id()
    hid, _rids = _hotel(env, rooms=[
        {"id": a, "price": 1000, "inventory": 5, "name": "Deluxe"},
        {"id": b, "price": 1200, "inventory": 5, "name": "Premium"}])
    plan_on_b = _plan(env, b, code="BB")
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, a, room_selections=[{"room_id": a, "rate_plan_id": plan_on_b}]),
            "guests": [_guest()]})
    db.close()


def test_booking_rejects_an_unknown_room_in_selections(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid, room_selections=[{"room_id": 999999, "rate_plan_id": None}]),
            "guests": [_guest()]})
    db.close()


def test_booking_rejects_a_plan_that_forbids_the_party_size(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{
        "id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe", "max_guests": 4}])
    pid = _plan(env, rid, max_guests=1)
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
            "guests": [_guest(is_contact=True), _guest(is_contact=False, first_name="Bob")]})
    db.close()


def test_booking_honours_a_plan_minimum_occupancy(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, min_guests=3)
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
            "guests": [_guest()]})     # only one guest, plan needs 3
    db.close()


def test_plans_share_the_rooms_inventory_cap(env):
    """Two plans on one room do NOT double the stock: asking for more rooms than
    the room's inventory is refused regardless of how the plans are split."""
    c = _customer(env)
    rid = _id()
    hid, _rids = _hotel(env, rooms=[{"id": rid, "price": 1000, "inventory": 2, "name": "Deluxe"}])
    ro = _plan(env, rid, code="RO", price_per_night="1000")
    bb = _plan(env, rid, code="BB", price_per_night="1400")
    db = env.db()
    # 3 rooms of one physical type across two plans — exceeds the room's 2 stock.
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid, rooms_count=3, room_selections=[
                {"room_id": rid, "rate_plan_id": ro},
                {"room_id": rid, "rate_plan_id": bb},
                {"room_id": rid, "rate_plan_id": ro}]),
            "guests": [_guest()]})
    db.close()


def test_mixed_plans_across_rooms_price_and_group_distinctly(env):
    c = _customer(env)
    rid = _id()
    hid, _rids = _hotel(env, rooms=[{"id": rid, "price": 1000, "inventory": 5, "name": "Deluxe"}])
    ro = _plan(env, rid, code="RO", name="Room Only", meal_plan="Room only", price_per_night="1000")
    bb = _plan(env, rid, code="BB", name="Breakfast", meal_plan="Breakfast", price_per_night="1500")
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, rooms_count=2, room_selections=[
            {"room_id": rid, "rate_plan_id": ro},
            {"room_id": rid, "rate_plan_id": bb}]),
        "guests": [_guest()]})
    db.commit()
    # (1000 + 1500) × 2 nights = 5000 room subtotal.
    assert booking.room_subtotal == D("5000.00")
    rooms = _booking_rooms(env, booking)
    assert {r.rate_plan_code for r in rooms} == {"RO", "BB"}
    db.close()


# ======================================================================= #
# 3. Immutability of the booked snapshot + cancellation
# ======================================================================= #
def test_editing_a_plan_after_booking_never_rewrites_the_snapshot(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, code="BB", name="Breakfast", meal_plan="Breakfast",
                price_per_night="2000", is_refundable=True, free_cancellation_until_hours=48)
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
        "guests": [_guest()]})
    db.commit()
    before = _booking_rooms(env, booking)[0]
    snap_before = dict(before.rate_snapshot)
    # Now mutate the live plan hard: new price, meal, refundability, deactivate.
    db = env.db()
    plan = db.get(CustomerHotelRatePlan, pid)
    plan.price_per_night = D("9999")
    plan.meal_plan = "Half board"
    plan.is_refundable = False
    plan.name = "Renamed"
    plan.is_active = False
    db.commit(); db.close()
    after = _booking_rooms(env, booking)[0]
    assert after.rate_price_per_night == D("2000.00")       # frozen
    assert after.rate_meal_plan == "Breakfast"
    assert after.rate_plan_name == "Breakfast"
    assert after.rate_is_refundable is True
    assert after.rate_snapshot == snap_before
    assert after.price_per_night == D("2000.00")


def test_cancellation_reads_the_frozen_rate_terms(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, code="FLEX", name="Flexible", meal_plan="Breakfast",
                price_per_night="2500", is_refundable=True, free_cancellation_until_hours=24,
                cancellation_policy="Free until 24h before check-in")
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
        "guests": [_guest()]})
    db.commit()
    _pay(env, booking, status="captured")
    db = env.db()
    booking = db.get(CustomerHotelBooking, booking.customer_hotel_booking_id)
    bookings.cancel(db, booking)
    db.commit(); db.close()
    # After cancellation the booked room still carries the exact terms the guest
    # accepted — what the cancellation desk reads to judge the refund.
    r0 = _booking_rooms(env, booking)[0]
    assert r0.rate_is_refundable is True
    assert r0.rate_cancellation_policy == "Free until 24h before check-in"
    assert r0.rate_free_cancellation_deadline is not None
    # And the refund request opened as before — unchanged by rate plans.
    db = env.db()
    reqs = db.scalars(select(CustomerCancellationRequest)).all()
    assert len(reqs) == 1 and reqs[0].product == "hotel" and reqs[0].status == "requested"
    db.close()


# ======================================================================= #
# 4. Schema / response serialisation
# ======================================================================= #
def test_stay_input_requires_selection_count_to_match_rooms_count():
    from pydantic import ValidationError
    base = {"hotel_id": 1, "room_id": 2, "check_in": TOMORROW.isoformat(),
            "check_out": LATER.isoformat(), "rooms_count": 2, "adults": 2, "children": 0,
            "child_ages": []}
    # Two rooms asked for but one selection → rejected.
    bad = {**base, "room_selections": [{"room_id": 2, "rate_plan_id": None}]}
    with pytest.raises(ValidationError):
        HotelBookingCreate.model_validate({"stay": bad, "guests": [_guest()]})
    # Matching count → accepted.
    good = {**base, "room_selections": [
        {"room_id": 2, "rate_plan_id": 5}, {"room_id": 2, "rate_plan_id": None}]}
    m = HotelBookingCreate.model_validate({"stay": good, "guests": [_guest()]})
    assert len(m.stay.room_selections) == 2
    assert m.stay.room_selections[0].rate_plan_id == 5
    assert m.stay.room_selections[1].rate_plan_id is None


def test_booking_response_serialises_the_rate_snapshot(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, code="BB", name="Breakfast", meal_plan="Breakfast",
                price_per_night="2000", is_refundable=True, free_cancellation_until_hours=48,
                cancellation_policy="Free 48h")
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
        "guests": [_guest()]})
    db.commit()
    db.refresh(booking)
    out = HotelBookingResponse.model_validate(booking)
    assert len(out.rooms) == 1
    r0 = out.rooms[0]
    assert r0.rate_plan_id == pid and r0.rate_plan_code == "BB"
    assert r0.rate_plan_name == "Breakfast" and r0.rate_is_refundable is True
    assert r0.rate_price_per_night == D("2000.00") and r0.rate_currency == "INR"
    assert r0.rate_cancellation_policy == "Free 48h"
    assert r0.rate_free_cancellation_deadline is not None
    db.close()


def test_default_booking_response_leaves_rate_fields_null(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    db.refresh(booking)
    out = HotelBookingResponse.model_validate(booking)
    r0 = out.rooms[0]
    # Implicit default → no plan row (rate_plan_id null) and nothing asserted
    # about refundability (null), but the snapshot still records the nightly
    # price and currency it was booked at, so the desk sees the real figure.
    assert r0.rate_plan_id is None
    assert r0.rate_plan_code == "DEFAULT"
    assert r0.rate_is_refundable is None
    assert r0.rate_price_per_night == D("1000.00")
    assert r0.rate_currency == "INR"
    db.close()


# ======================================================================= #
# 5. Acceptance — cancellation desk immutability + no-destructive-delete
# ======================================================================= #
def test_cancellation_desk_shows_the_frozen_snapshot_after_plan_edit_and_deactivation(env):
    """ACCEPTANCE (cancellation desk, end-to-end): the desk judges a booking by
    the terms frozen AT BOOKING TIME, even after the source plan is edited AND
    deactivated through the real admin service. The desk reads the booked-room
    snapshot (``_hotel_rate_terms``), never the current catalogue."""
    from app.services import catalogue_hotel_admin_service as cat
    from app.services import customer_cancellation_admin_service as desk

    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    pid = _plan(env, rid, code="FLEX", name="Flexible Stay", meal_plan="Breakfast",
                price_per_night="2500", is_refundable=True, free_cancellation_until_hours=24,
                cancellation_policy="Free until 24h before check-in")
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid, room_selections=[{"room_id": rid, "rate_plan_id": pid}]),
        "guests": [_guest()]})
    db.commit()
    db.close()

    # Desk view BEFORE any plan change — the booked terms.
    db = env.db()
    b = db.get(CustomerHotelBooking, booking.customer_hotel_booking_id)
    terms_before = desk._hotel_rate_terms(b)
    db.close()
    assert len(terms_before) == 1
    t = terms_before[0]
    assert t["rate_plan_code"] == "FLEX" and t["rate_plan_name"] == "Flexible Stay"
    assert t["meal_plan"] == "Breakfast" and t["is_refundable"] is True
    assert t["cancellation_policy"] == "Free until 24h before check-in"
    assert t["free_cancellation_deadline"] is not None
    assert t["price_per_night"] == D("2500.00") and t["currency"] == "INR"

    # Admin edits AND deactivates the source plan via the REAL admin service.
    db = env.db()
    out = cat.update_rate_plan(db, hid, rid, pid, {
        "name": "Totally Different", "meal_plan": "Half board", "price_per_night": D("9999.00"),
        "is_refundable": False, "cancellation_policy": "Non-refundable", "is_active": False})
    db.commit()
    db.close()
    assert out is not None and out[0]["is_active"] is False

    # Desk view AFTER — byte-for-byte the frozen snapshot, not the edited catalogue.
    db = env.db()
    b = db.get(CustomerHotelBooking, booking.customer_hotel_booking_id)
    terms_after = desk._hotel_rate_terms(b)
    # No automatic refund was issued by any of this.
    assert db.scalars(select(CustomerRefundAttempt)).all() == []
    db.close()
    assert terms_after == terms_before
