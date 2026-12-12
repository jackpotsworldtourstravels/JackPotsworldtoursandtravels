"""Characterization tests for ``customer_hotel_pricing_service.quote`` (Phase H1, P3).

These PIN the hotel pricing math exactly as it is at commit ce999d8 — before any
GST or other pricing-adjacent change — so a later edit that moves a rupee is
caught. They are deliberately arithmetic and specific; nothing here is an
aspiration, every number is what the service returns today.

What the money model is (read off the service, not invented):
  * The browser names the stay (rooms, nights, add-on codes, a coupon) and NEVER
    a price. ``quote`` recomputes every figure from the room rows and the config.
  * supplier_subtotal = Σ(room.base_price_per_night) × nights   (per room booked)
  * markup (customer_markup_service, service="hotel") turns supplier_subtotal into
    the SELLING subtotal; a festival discount comes off the selling price; the
    result is the CHARGED room_subtotal. Inert config ⇒ room_subtotal == supplier.
  * TAX IS 12% OF THE SUPPLIER BASE, not the selling price and not the total — the
    markup is our margin, not a taxable fare.
  * total = room_subtotal + taxes + add-ons − coupon discount.
  * The fare lines always sum to the total (the money-safety invariant below).

Pure-function level: ``quote`` reads room attributes and three config tables
(markup / festival / coupon); it does not resolve rooms from the catalogue (the
booking service does). So rooms here are constructed in memory and only the
config tables are created.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base, CustomerCoupon, CustomerHotelRoom, FestivalDiscount, SupplierMarkup,
)
from app.services import customer_hotel_pricing_service as pricing
from app.services.customer_markup_service import PRIMARY_SUPPLIER

D = Decimal


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[
        CustomerCoupon.__table__, SupplierMarkup.__table__, FestivalDiscount.__table__,
    ])
    s = sessionmaker(bind=engine)()
    try:
        yield s
    finally:
        s.close()


def _room(room_id: int, price, name="Deluxe Room", meal="Room only") -> CustomerHotelRoom:
    """An in-memory room carrying only what ``quote`` reads."""
    return CustomerHotelRoom(
        customer_hotel_room_id=room_id, name=name,
        base_price_per_night=D(str(price)), meal_plan=meal,
    )


def _markup(db, pct):
    db.add(SupplierMarkup(supplier=PRIMARY_SUPPLIER, service="hotel",
                          markup_percent=D(str(pct)), is_active=True))
    db.flush()


def _festival(db, *, pct=None, flat=None, name="Hotel Week"):
    today = dt.date.today()
    db.add(FestivalDiscount(
        name=name,
        discount_type="percent" if pct is not None else "flat",
        discount_value=D(str(pct if pct is not None else flat)),
        applicable_type="hotel",
        start_date=today - dt.timedelta(days=1), end_date=today + dt.timedelta(days=1),
        is_active=True, show_on_website=True,
    ))
    db.flush()


def _coupon(db, **kw):
    defaults = dict(code="STAY10", title="Stay 10", discount_type="percent",
                    discount_value=D("10"), min_amount=D("0"), times_used=0,
                    show_on_website=True, is_active=True, product_type="hotel")
    defaults.update(kw)
    db.add(CustomerCoupon(**defaults))
    db.flush()


def _lines_sum(q) -> Decimal:
    return sum((l["amount"] for l in q["lines"]), D("0"))


# --------------------------------------------------------------- the invariant
def _assert_total_invariant(q):
    """The one that must never break: the fare lines add up to the total, and
    total == room_subtotal + taxes + add-ons − discount."""
    assert _lines_sum(q) == q["total_amount"]
    assert q["total_amount"] == (
        q["room_subtotal"] + q["taxes"] + q["addon_total"] - q["discount"]
    )


# --------------------------------------------------------------- single room
def test_single_room_tax_is_12pct_of_supplier_base(db):
    # 1000 × 2 nights = 2000 supplier; inert config ⇒ charged == supplier.
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1)
    assert q["currency"] == "INR" and q["nights"] == 2
    assert q["room_subtotal"] == D("2000.00")
    assert q["taxes"] == D("240.00")              # 12% of 2000
    assert q["addon_total"] == D("0") and q["discount"] == D("0")
    assert q["total_amount"] == D("2240.00")
    assert q["coupon_code"] is None and q["coupon_error"] is None
    _assert_total_invariant(q)


# --------------------------------------------------------------- many rooms
def test_multiple_rooms_same_type(db):
    r = _room(1, 1000)
    q = pricing.quote(db, room=r, nights=2, rooms_count=2, rooms=[r, r])
    # (1000+1000) × 2 = 4000 supplier.
    assert q["room_subtotal"] == D("4000.00")
    assert q["taxes"] == D("480.00")
    assert q["total_amount"] == D("4480.00")
    assert any("2 rooms" in l["label"] for l in q["lines"])
    _assert_total_invariant(q)


def test_mixed_room_types_are_priced_individually(db):
    a, b = _room(1, 1000, name="Deluxe"), _room(2, 1500, name="Premium")
    q = pricing.quote(db, room=a, nights=2, rooms_count=2, rooms=[a, b])
    # (1000+1500) × 2 = 5000 supplier.
    assert q["room_subtotal"] == D("5000.00")
    assert q["taxes"] == D("600.00")
    assert q["total_amount"] == D("5600.00")
    labels = [l["label"] for l in q["lines"]]
    assert any("Deluxe" in l for l in labels) and any("Premium" in l for l in labels)
    _assert_total_invariant(q)


# --------------------------------------------------------------- add-ons
def test_addon_is_billed_once_per_booking(db):
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1,
                      addon_selections=[{"code": "breakfast"}])
    assert q["addon_total"] == D("750.00")        # catalogue breakfast price
    assert q["total_amount"] == D("2990.00")      # 2000 + 240 + 750
    _assert_total_invariant(q)


def test_duplicate_addon_code_counts_once(db):
    q = pricing.quote(db, room=_room(1, 1000), nights=1, rooms_count=1,
                      addon_selections=[{"code": "breakfast"}, {"code": "breakfast"}])
    assert q["addon_total"] == D("750.00")
    _assert_total_invariant(q)


def test_unknown_addon_is_refused(db):
    with pytest.raises(pricing.HotelPricingError):
        pricing.quote(db, room=_room(1, 1000), nights=1, rooms_count=1,
                      addon_selections=[{"code": "nonsuch"}])


# --------------------------------------------------------------- coupons
def test_valid_percent_coupon_discounts_the_room_subtotal(db):
    _coupon(db, code="STAY10", discount_value=D("10"))   # 10% of room_subtotal
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1, coupon_code="STAY10")
    assert q["discount"] == D("200.00")           # 10% of 2000
    assert q["coupon_code"] == "STAY10" and q["coupon_error"] is None
    assert q["total_amount"] == D("2040.00")      # 2000 + 240 − 200
    assert any(l["amount"] == D("-200.00") for l in q["lines"])
    _assert_total_invariant(q)


def test_invalid_coupon_is_reported_not_raised(db):
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1, coupon_code="NOPE")
    assert q["coupon_error"] is not None
    assert q["discount"] == D("0") and q["coupon_code"] is None
    assert q["total_amount"] == D("2240.00")      # unchanged
    _assert_total_invariant(q)


def test_coupon_below_min_amount_is_reported(db):
    _coupon(db, code="BIG", min_amount=D("9999"))
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1, coupon_code="BIG")
    assert q["coupon_error"] is not None and q["discount"] == D("0")


# --------------------------------------------------------------- markup / festival
def test_markup_raises_charged_subtotal_but_not_tax(db):
    _markup(db, 10)   # +10%
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1)
    # supplier 2000 → selling 2200 (charged); tax stays 12% of the SUPPLIER base.
    assert q["room_subtotal"] == D("2200.00")
    assert q["taxes"] == D("240.00")              # NOT 12% of 2200
    assert q["total_amount"] == D("2440.00")      # 2200 + 240
    _assert_total_invariant(q)


def test_festival_discount_comes_off_selling_not_tax(db):
    _festival(db, pct=10)
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1)
    # supplier 2000, no markup → selling 2000 → −10% festival → 1800 charged.
    assert q["room_subtotal"] == D("1800.00")
    assert q["festival_discount"] == D("200.00")
    assert q["taxes"] == D("240.00")              # still 12% of supplier 2000
    assert q["total_amount"] == D("2040.00")      # 1800 + 240
    assert any(l["amount"] == D("-200.00") for l in q["lines"])
    _assert_total_invariant(q)


def test_markup_and_festival_together(db):
    _markup(db, 10)
    _festival(db, pct=10)
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1)
    # 2000 → +10% → 2200 selling → −10% → 1980 charged; tax 12% of 2000 = 240.
    assert q["room_subtotal"] == D("1980.00")
    assert q["festival_discount"] == D("220.00")
    assert q["taxes"] == D("240.00")
    assert q["total_amount"] == D("2220.00")
    _assert_total_invariant(q)


def test_everything_at_once_still_sums(db):
    _markup(db, 10)
    _festival(db, pct=10)
    _coupon(db, code="STAY10", discount_value=D("10"))
    q = pricing.quote(db, room=_room(1, 1000), nights=2, rooms_count=1,
                      addon_selections=[{"code": "breakfast"}], coupon_code="STAY10")
    # room_subtotal 1980; coupon 10% of 1980 = 198; tax 240; addon 750.
    assert q["room_subtotal"] == D("1980.00")
    assert q["discount"] == D("198.00")
    assert q["addon_total"] == D("750.00")
    assert q["total_amount"] == D("1980.00") + D("240.00") + D("750.00") - D("198.00")
    _assert_total_invariant(q)


# --------------------------------------------------------------- edges
def test_a_stay_needs_at_least_one_room(db):
    with pytest.raises(pricing.HotelPricingError):
        pricing.quote(db, room=_room(1, 1000), nights=1, rooms_count=0, rooms=[])


def test_nights_between_is_at_least_one():
    d = dt.date(2026, 12, 1)
    assert pricing.nights_between(d, d) == 1            # same-day floors to 1 night
    assert pricing.nights_between(d, d + dt.timedelta(days=3)) == 3
