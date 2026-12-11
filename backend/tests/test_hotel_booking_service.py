"""Characterization tests for ``customer_hotel_booking_service`` (Phase H1, P3).

Exercises the REAL booking flow end to end against a throw-away SQLite database:
``quote_stay`` / ``create_booking`` / ``cancel`` with a persisted catalogue
(hotel + rooms), the pricing config tables and the live Postgres-sequence
allocators (run under a ``nextval`` shim). These PIN behaviour at commit ce999d8:

  * every rupee is computed server-side from the room rows — the request body
    carries no price, and injecting one changes nothing;
  * the quote and the booking it is turned into agree to the rupee;
  * idempotency, duplicate handling, inventory caps, unavailable rooms and bad
    dates behave exactly as they do today;
  * occupancy (adults/children/child ages) does NOT move the price — a hotel
    room is priced per room, not per guest;
  * cancelling a PAID booking opens the maker-checker refund request wired in
    ce999d8 (HP-05/HA-14) and moves no money.

No external channel is reachable; ``customer_audit_service.log`` is captured in
memory. Nothing here touches PostgreSQL, ``.env`` or ``dev.db``.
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
from app.schemas.customer_hotel_booking import (
    GstInput, HotelBookingCreate, HotelBookingResponse,
)
from app.services import customer_audit_service
from app.services import customer_hotel_booking_service as bookings
from app.services import customer_pricing_service as coupon_pricing
from tests._v2_harness import _sqlite_default

D = Decimal
VALID_GSTIN = "29ABCDE1234F1Z5"
_N = {"n": 700000}
TOMORROW = dt.date.today() + dt.timedelta(days=1)
LATER = dt.date.today() + dt.timedelta(days=3)   # 2 nights

_MODELS = (
    Customer, CustomerAuditLog, CustomerHotel, CustomerHotelRoom, CustomerHotelBooking,
    CustomerHotelBookingRoom, CustomerHotelBookingGuest, CustomerHotelBookingAddon,
    CustomerHotelBookingPayment, CustomerCancellationRequest, CustomerRefundAttempt,
    SupplierMarkup, FestivalDiscount, CustomerCoupon,
    # H2 Phase 1 safety: confirm_booking notifies the customer and queues the
    # confirmation message, so the confirmation-path tests need these tables too.
    CustomerNotification, CustomerBookingNotification,
    # H2 Phase 1 — date inventory + reservation ledger (create_booking now holds
    # inventory, so these tables must exist for the existing flow tests too).
    CustomerHotelRoomInventory, CustomerHotelBookingReservation,
    # H2 Phase 2 — rate plans (a booking resolves/snapshots the chosen plan).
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
    # Teach SQLite to round-trip PostgreSQL ARRAY columns as JSON text.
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
    id, price, inventory, name. Returns (hotel_id, [room_id,...])."""
    db = env.db()
    hid = _id()
    db.add(CustomerHotel(customer_hotel_id=hid, name="Grand Test", location="Abids, Hyderabad",
                         star_rating=3, image_key="hotel", amenities=[], is_active=True))
    rids = []
    for r in rooms:
        rid = r["id"]
        db.add(CustomerHotelRoom(
            customer_hotel_room_id=rid, hotel_id=hid, code=f"R{rid}", name=r["name"],
            base_price_per_night=D(str(r["price"])), meal_plan="Room only", max_guests=3,
            perks=[], total_inventory=r["inventory"], is_active=True,
        ))
        rids.append(rid)
    db.commit()
    db.close()
    return hid, rids


def _stay(hid, rid, *, rooms_count=1, adults=2, children=0, child_ages=None, room_ids=None,
          check_in=TOMORROW, check_out=LATER):
    return {
        "hotel_id": hid, "room_id": rid, "check_in": check_in, "check_out": check_out,
        "rooms_count": rooms_count, "adults": adults, "children": children,
        "child_ages": child_ages or [], "room_ids": room_ids or [],
    }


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


# --------------------------------------------------------------- pricing server-side
def test_create_prices_server_side_and_persists(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid), "guests": [_guest()],
    })
    db.commit()
    # 1000 × 2 nights = 2000 room, 12% tax = 240, total 2240.
    assert booking.status == "pending"
    assert booking.room_subtotal == D("2000.00")
    assert booking.taxes == D("240.00")
    assert booking.total_amount == D("2240.00")
    assert booking.nights == 2 and booking.rooms_count == 1
    assert booking.booking_ref.startswith("JPH")
    # Children rows / guests / rooms persisted.
    assert db.scalar(select(CustomerHotelBookingRoom).where(
        CustomerHotelBookingRoom.hotel_booking_id == booking.customer_hotel_booking_id)) is not None
    assert db.scalar(select(CustomerHotelBookingGuest).where(
        CustomerHotelBookingGuest.hotel_booking_id == booking.customer_hotel_booking_id)) is not None
    db.close()


def test_quote_and_create_agree_to_the_rupee(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1234, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    q = bookings.quote_stay(db, _stay(hid, rid), [], None)
    booking = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    assert q["total_amount"] == booking.total_amount
    assert q["room_subtotal"] == booking.room_subtotal
    assert q["taxes"] == booking.taxes
    db.close()


def test_a_price_in_the_request_body_is_ignored(env):
    """The request carries no price; even a smuggled one changes nothing."""
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    payload = {
        "stay": {**_stay(hid, rid), "total_amount": 1, "amount": 1, "price": 1},
        "guests": [_guest()],
        "total_amount": 1, "amount": 1, "room_subtotal": 1, "taxes": 0,
    }
    booking = bookings.create_booking(db, c, payload)
    db.commit()
    assert booking.total_amount == D("2240.00")   # server price, not the "1" sent
    db.close()


def test_occupancy_and_child_ages_do_not_change_the_price(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    solo = bookings.quote_stay(db, _stay(hid, rid, adults=1, children=0), [], None)
    full = bookings.quote_stay(
        db, _stay(hid, rid, adults=3, children=2, child_ages=[4, 9]), [], None)
    assert solo["total_amount"] == full["total_amount"]   # per-room, not per-guest
    db.close()


# --------------------------------------------------------------- idempotency / duplicates
def test_same_idempotency_key_returns_one_booking(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    p = {"stay": _stay(hid, rid), "guests": [_guest()], "idempotency_key": "dedupe-key-123"}
    b1 = bookings.create_booking(db, c, p); db.commit()
    b2 = bookings.create_booking(db, c, p); db.commit()
    assert b1.customer_hotel_booking_id == b2.customer_hotel_booking_id
    assert db.scalar(select(__import__("sqlalchemy").func.count()).select_from(CustomerHotelBooking)) == 1
    db.close()


def test_no_key_makes_distinct_bookings(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    b1 = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]}); db.commit()
    b2 = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]}); db.commit()
    assert b1.customer_hotel_booking_id != b2.customer_hotel_booking_id
    db.close()


# --------------------------------------------------------------- inventory / availability / dates
def test_inventory_cap_is_enforced(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 2, "name": "Deluxe"}])
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid, rooms_count=3, room_ids=[rid, rid, rid]),
            "guests": [_guest()],
        })
    db.close()


def test_mixed_room_inventory_is_counted_per_type(env):
    c = _customer(env)
    did, pid = _id(), _id()
    hid, _rids = _hotel(env, rooms=[
        {"id": did, "price": 1000, "inventory": 5, "name": "Deluxe"},
        {"id": pid, "price": 1500, "inventory": 2, "name": "Premium"},
    ])
    db = env.db()
    # 2 Deluxe + 1 Premium: three rooms, but Premium's 2-stock is not exceeded.
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, did, rooms_count=3, room_ids=[did, did, pid]),
        "guests": [_guest()],
    })
    db.commit()
    assert booking.rooms_count == 3
    db.close()


def test_unavailable_room_is_refused(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, 999999),   # no such room at this hotel
            "guests": [_guest()],
        })
    db.close()


def test_checkout_must_be_after_checkin(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.quote_stay(db, _stay(hid, rid, check_in=TOMORROW, check_out=TOMORROW), [], None)
    db.close()


# --------------------------------------------------------------- coupons on create
def test_coupon_redemption_is_recorded_on_create(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    db.add(CustomerCoupon(code="STAY10", title="Stay 10", discount_type="percent",
                          discount_value=D("10"), min_amount=D("0"), times_used=0,
                          usage_limit=5, show_on_website=True, is_active=True, product_type="hotel"))
    db.commit()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid), "guests": [_guest()], "coupon_code": "STAY10"})
    db.commit()
    assert booking.discount == D("200.00") and booking.coupon_code == "STAY10"
    used = db.scalar(select(CustomerCoupon.times_used).where(CustomerCoupon.code == "STAY10"))
    assert used == 1
    db.close()


# --------------------------------------------------------------- cancel + refund request (P1 link)
def test_cancel_paid_booking_opens_a_refund_request_and_moves_no_money(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    _pay(env, booking, status="captured")
    db = env.db()
    booking = db.get(CustomerHotelBooking, booking.customer_hotel_booking_id)
    bookings.cancel(db, booking)
    db.commit()
    reqs = db.scalars(select(CustomerCancellationRequest)).all()
    assert len(reqs) == 1 and reqs[0].product == "hotel" and reqs[0].status == "requested"
    assert reqs[0].refund_amount is None
    assert db.scalars(select(CustomerRefundAttempt)).all() == []   # no money moved
    assert db.get(CustomerHotelBooking, booking.customer_hotel_booking_id).status == "cancelled"
    db.close()


def test_cancel_unpaid_booking_opens_no_refund_request(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    bookings.cancel(db, booking)
    db.commit()
    assert db.scalars(select(CustomerCancellationRequest)).all() == []
    db.close()


def test_cancel_twice_is_refused(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    bookings.cancel(db, booking); db.commit()
    with pytest.raises(bookings.HotelBookingError):
        bookings.cancel(db, booking)
    db.close()


# --------------------------------------------------------------- guest validation
def test_a_booking_needs_exactly_one_contact(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {
            "stay": _stay(hid, rid),
            "guests": [_guest(is_contact=True), _guest(is_contact=True)],
        })
    db.close()


# =========================================================================
# GST business-invoice capture (P2 / HB-04)
# =========================================================================
from pydantic import ValidationError   # noqa: E402

_GST = {"gst_number": VALID_GSTIN, "company_name": "Acme Travels Pvt Ltd",
        "company_address": "4th Floor, MG Road, Hyderabad",
        "company_email": "accounts@acme.example", "company_contact": "9876543210"}


def test_gstin_schema_validates_and_normalises():
    # Reused flight GstInput: 15-char rule, upper-cased, company name required.
    assert GstInput(gst_number="29abcde1234f1z5", company_name="Acme").gst_number == VALID_GSTIN
    with pytest.raises(ValidationError):
        GstInput(gst_number="NOTAGSTIN123456", company_name="X")
    with pytest.raises(ValidationError):
        GstInput(gst_number=VALID_GSTIN, company_name="")


def test_hotel_booking_create_accepts_optional_gst():
    hid, rid = 1, 2
    base = {"stay": _stay(hid, rid), "guests": [_guest()]}
    assert HotelBookingCreate.model_validate(base).gst is None            # omitted → None
    with_gst = HotelBookingCreate.model_validate({**base, "gst": _GST})
    assert with_gst.gst is not None and with_gst.gst.gst_number == VALID_GSTIN


def test_create_persists_gst_against_the_booking(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid), "guests": [_guest()], "gst": _GST})
    db.commit()
    assert booking.gst_number == VALID_GSTIN
    assert booking.gst_company_name == "Acme Travels Pvt Ltd"
    assert booking.gst_company_address == "4th Floor, MG Road, Hyderabad"
    assert booking.gst_company_email == "accounts@acme.example"
    assert booking.gst_company_contact == "9876543210"
    # The ``gst`` model property surfaces the nested block for the response.
    assert booking.gst == {
        "gst_number": VALID_GSTIN, "company_name": "Acme Travels Pvt Ltd",
        "company_address": "4th Floor, MG Road, Hyderabad",
        "company_email": "accounts@acme.example", "company_contact": "9876543210"}
    db.close()


def test_create_lowercase_gstin_is_stored_uppercase(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid), "guests": [_guest()],
        "gst": {"gst_number": "29abcde1234f1z5", "company_name": "Acme"}})
    db.commit()
    assert booking.gst_number == VALID_GSTIN
    db.close()


def test_no_gst_leaves_columns_null_and_block_none(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    assert booking.gst_number is None and booking.gst is None   # backward compatible
    db.close()


def test_gst_does_not_change_the_price(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    without = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    with_gst = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid), "guests": [_guest()], "gst": _GST})
    db.commit()
    # Capturing GST records the invoice party; it changes no figure on the stay.
    assert with_gst.total_amount == without.total_amount == D("2240.00")
    assert with_gst.taxes == without.taxes == D("240.00")
    db.close()


def test_hotel_booking_response_serialises_the_gst_block(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    booking = bookings.create_booking(db, c, {
        "stay": _stay(hid, rid), "guests": [_guest()], "gst": _GST})
    db.commit()
    out = HotelBookingResponse.model_validate(booking)
    assert out.gst is not None and out.gst.gst_number == VALID_GSTIN
    assert out.gst.company_name == "Acme Travels Pvt Ltd"
    # And a personal booking serialises gst as None.
    plain = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    assert HotelBookingResponse.model_validate(plain).gst is None
    db.close()
