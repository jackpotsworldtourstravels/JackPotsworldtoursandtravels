"""Gallery Videos service (Demo Pack Feature 2).

Query paths need PostgreSQL (shares the ``customer_hotels`` join + its own table);
gated on ``HOTEL_INVENTORY_PG_URL`` under the PHASE13 disposable DB, skips cleanly
without one — same convention as the other hotel service tests.
"""
from __future__ import annotations

import os
import time

import pytest

from app.models_customer import CustomerHotel, HotelVideo
from app.services import customer_hotel_video_service as svc


URL = os.environ.get("HOTEL_INVENTORY_PG_URL")
pg = pytest.mark.skipif(not URL, reason="HOTEL_INVENTORY_PG_URL not set (needs PostgreSQL)")

if URL:
    from sqlalchemy import create_engine, delete
    from sqlalchemy.orm import sessionmaker

    _ENGINE = create_engine(URL, future=True)
    _Session = sessionmaker(bind=_ENGINE, expire_on_commit=False)
    _BASE = 8_300_000_000 + (int(time.time()) % 1_000_000)
    _CITY = f"VidTest City {_BASE}"


def _vid(vid, city, title, active=True, order=0):
    return HotelVideo(video_id=vid, city=city, title=title,
                      video_url="assets/videos/demo/x.webm", poster_url="assets/videos/demo/x.jpg",
                      duration_seconds=5, is_demo=True, is_active=active, sort_order=order)


@pg
def test_list_for_city_active_in_order():
    s = _Session()
    try:
        s.add_all([
            _vid(_BASE + 2, _CITY, "Second", order=2),
            _vid(_BASE + 1, _CITY, "First", order=1),
            _vid(_BASE + 3, _CITY, "Hidden", active=False, order=3),
        ])
        s.commit()
        rows = svc.list_for_city(s, _CITY)
        assert [r.title for r in rows] == ["First", "Second"]
        assert all(r.is_demo for r in rows), "every seeded clip is demo footage"
        assert svc.list_for_city(s, None) == []
        assert svc.list_for_city(s, "Nowhere") == []
    finally:
        s.execute(delete(HotelVideo).where(HotelVideo.city == _CITY))
        s.commit(); s.close()


@pg
def test_list_for_hotel_resolves_city_and_404s_unknown():
    s = _Session()
    hid = _BASE + 700
    try:
        s.add(CustomerHotel(customer_hotel_id=hid, name="VidTest Inn", location=f"Area, {_CITY}",
                            star_rating=4, price_per_night=1000, amenities=[], images=[],
                            is_active=True, source="seed", city=_CITY))
        s.add(_vid(_BASE + 10, _CITY, "Walkthrough", order=1))
        s.commit()
        hotel, rows = svc.list_for_hotel(s, hid)
        assert hotel is not None and hotel.city == _CITY
        assert [r.title for r in rows] == ["Walkthrough"]
        assert svc.list_for_hotel(s, _BASE + 999) == (None, [])
    finally:
        s.execute(delete(HotelVideo).where(HotelVideo.city == _CITY))
        s.execute(delete(CustomerHotel).where(CustomerHotel.customer_hotel_id == hid))
        s.commit(); s.close()


@pg
def test_seeded_demo_videos_present_for_catalogue_cities():
    """The migration seeded the two demo clips for the real sample cities."""
    s = _Session()
    try:
        hyd = svc.list_for_city(s, "Hyderabad")
        blr = svc.list_for_city(s, "Bengaluru")
        assert len(hyd) >= 2 and len(blr) >= 2
        # Local, same-origin asset paths only — never a third-party URL.
        for r in hyd + blr:
            assert r.video_url.startswith("assets/videos/demo/")
            assert r.is_demo is True
    finally:
        s.close()
