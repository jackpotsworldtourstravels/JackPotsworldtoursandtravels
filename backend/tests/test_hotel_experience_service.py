"""Activities & Experiences (Demo Pack Feature 1).

``group()`` is pure and always runs. The query paths (``list_for_city`` /
``list_for_hotel``) need PostgreSQL because ``hotel_experiences`` uses an ARRAY
column SQLite cannot create, so they are gated on ``HOTEL_INVENTORY_PG_URL`` and
skip cleanly without one — the same convention as test_hotel_search_service.py.
"""
from __future__ import annotations

import os
import time

import pytest

from app.models_customer import CustomerHotel, HotelExperience
from app.services import customer_hotel_experience_service as svc


# --------------------------------------------------------------------------- #
# group() — pure, in-memory, no DB
# --------------------------------------------------------------------------- #
def _exp(eid, category, name):
    return HotelExperience(experience_id=eid, city="Testville", category=category,
                           name=name, description="d", highlights=[], is_demo=True,
                           is_active=True, sort_order=0)


def test_group_buckets_in_canonical_order_and_skips_empty_categories():
    rows = [
        _exp(1, "family", "Zoo"),
        _exp(2, "sightseeing", "Walk"),
        _exp(3, "spa", "Massage"),
        _exp(4, "sightseeing", "Fort"),
    ]
    groups = svc.group(rows)
    # Only the three categories present, in CATEGORY_LABELS order (sightseeing, spa, family).
    assert [g["category"] for g in groups] == ["sightseeing", "spa", "family"]
    # Labels come from the canonical map.
    assert groups[0]["label"] == "Sightseeing Tours"
    # Order within a bucket is preserved.
    assert [e.name for e in groups[0]["experiences"]] == ["Walk", "Fort"]


def test_group_of_nothing_is_empty():
    assert svc.group([]) == []


# --------------------------------------------------------------------------- #
# list_for_city / list_for_hotel against a real PostgreSQL
# --------------------------------------------------------------------------- #
URL = os.environ.get("HOTEL_INVENTORY_PG_URL")
pg = pytest.mark.skipif(not URL, reason="HOTEL_INVENTORY_PG_URL not set (needs PostgreSQL)")

if URL:
    from sqlalchemy import create_engine, delete
    from sqlalchemy.orm import sessionmaker

    _ENGINE = create_engine(URL, future=True)
    _Session = sessionmaker(bind=_ENGINE, expire_on_commit=False)
    _BASE = 8_200_000_000 + (int(time.time()) % 1_000_000)
    _CITY = f"ExpTest City {_BASE}"


@pg
def test_list_for_city_returns_active_rows_in_order():
    s = _Session()
    try:
        s.add_all([
            HotelExperience(experience_id=_BASE + 2, city=_CITY, category="city",
                            name="Second", description="d", is_demo=True, is_active=True, sort_order=2),
            HotelExperience(experience_id=_BASE + 1, city=_CITY, category="sightseeing",
                            name="First", description="d", is_demo=True, is_active=True, sort_order=1),
            HotelExperience(experience_id=_BASE + 3, city=_CITY, category="spa",
                            name="Hidden", description="d", is_demo=True, is_active=False, sort_order=3),
        ])
        s.commit()
        rows = svc.list_for_city(s, _CITY)
        # Active only (Hidden excluded), ordered by sort_order.
        assert [r.name for r in rows] == ["First", "Second"]
        # A blank / unknown city is an empty state, not an error.
        assert svc.list_for_city(s, None) == []
        assert svc.list_for_city(s, "Nowhere At All") == []
    finally:
        s.execute(delete(HotelExperience).where(HotelExperience.city == _CITY))
        s.commit()
        s.close()


@pg
def test_list_for_hotel_resolves_city_and_404s_unknown():
    s = _Session()
    hid = _BASE + 500
    try:
        s.add(CustomerHotel(customer_hotel_id=hid, name="ExpTest Inn",
                            location=f"Area, {_CITY}", star_rating=4, price_per_night=1000,
                            amenities=[], images=[], is_active=True, source="seed", city=_CITY))
        s.add(HotelExperience(experience_id=_BASE + 10, city=_CITY, category="adventure",
                              name="Zipline", description="d", is_demo=True, is_active=True, sort_order=1))
        s.commit()
        hotel, rows = svc.list_for_hotel(s, hid)
        assert hotel is not None and hotel.city == _CITY
        assert [r.name for r in rows] == ["Zipline"]
        # Unknown hotel id → (None, []) so the router answers 404, not an empty list.
        assert svc.list_for_hotel(s, _BASE + 999) == (None, [])
    finally:
        s.execute(delete(HotelExperience).where(HotelExperience.city == _CITY))
        s.execute(delete(CustomerHotel).where(CustomerHotel.customer_hotel_id == hid))
        s.commit()
        s.close()
