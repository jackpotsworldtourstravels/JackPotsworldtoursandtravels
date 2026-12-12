"""Tests for Travel Tips (Demo Pack Feature 5).

A blank/unknown destination is an empty state, not an error — checked without a
database. The query/resolve paths need PostgreSQL (``hotel_travel_tips`` and
``customer_hotels`` use ARRAY columns SQLite cannot create), so they are gated on
``HOTEL_INVENTORY_PG_URL`` and skip cleanly without one — the same convention as
test_hotel_experience_service.py.
"""
from __future__ import annotations

import os
import time

import pytest

from app.models_customer import CustomerHotel, HotelTravelTip
from app.services import customer_hotel_travel_tips_service as svc


def test_blank_or_missing_city_is_empty_state_not_error():
    # Returns before touching the database, so no session is needed.
    assert svc.get_for_city(None, None) is None
    assert svc.get_for_city(None, "   ") is None


# --------------------------------------------------------------------------- #
URL = os.environ.get("HOTEL_INVENTORY_PG_URL")
pg = pytest.mark.skipif(not URL, reason="HOTEL_INVENTORY_PG_URL not set (needs PostgreSQL)")

if URL:
    from sqlalchemy import create_engine, delete
    from sqlalchemy.orm import sessionmaker

    _ENGINE = create_engine(URL, future=True)
    _Session = sessionmaker(bind=_ENGINE, expire_on_commit=False)
    _BASE = 8_400_000_000 + (int(time.time()) % 1_000_000)
    _CITY = f"TipTest City {_BASE}"


@pg
def test_get_for_city_returns_active_row_only():
    s = _Session()
    try:
        s.add(HotelTravelTip(tip_id=_BASE + 1, city=_CITY, overview="o", best_time="b",
                             getting_around="g", nearby_attractions=["A", "B"],
                             practical=["p1"], is_demo=True, is_active=True))
        s.commit()
        tip = svc.get_for_city(s, _CITY)
        assert tip is not None and tip.nearby_attractions == ["A", "B"] and tip.is_demo is True
        # Unknown destinations are an honest empty state.
        assert svc.get_for_city(s, "Nowhere At All") is None
        # An inactive row is hidden.
        tip.is_active = False
        s.commit()
        assert svc.get_for_city(s, _CITY) is None
    finally:
        s.execute(delete(HotelTravelTip).where(HotelTravelTip.city == _CITY))
        s.commit()
        s.close()


@pg
def test_get_for_hotel_resolves_city_and_404s_unknown():
    s = _Session()
    hid = _BASE + 500
    try:
        s.add(CustomerHotel(customer_hotel_id=hid, name="TipTest Inn",
                            location=f"Area, {_CITY}", star_rating=4, price_per_night=1000,
                            amenities=[], images=[], is_active=True, source="seed", city=_CITY))
        s.add(HotelTravelTip(tip_id=_BASE + 10, city=_CITY, overview="o", best_time="b",
                             getting_around="g", nearby_attractions=["X"], practical=["y"],
                             is_demo=True, is_active=True))
        s.commit()
        hotel, tip = svc.get_for_hotel(s, hid)
        assert hotel is not None and hotel.city == _CITY
        assert tip is not None and tip.nearby_attractions == ["X"]
        # Unknown hotel id → (None, None) so the router answers 404.
        assert svc.get_for_hotel(s, _BASE + 999) == (None, None)
    finally:
        s.execute(delete(HotelTravelTip).where(HotelTravelTip.city == _CITY))
        s.execute(delete(CustomerHotel).where(CustomerHotel.customer_hotel_id == hid))
        s.commit()
        s.close()
