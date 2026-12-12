"""H3.1/H3.2 hotel search: the bbox validator, the nearest-airport enrichment, and
(against a real PostgreSQL) the ``search_hotels`` query itself.

The bbox and enrichment tests are pure and always run. The ``search_hotels`` query
test needs PostgreSQL because ``customer_hotels`` uses ARRAY columns SQLite cannot
create; it is gated on ``HOTEL_INVENTORY_PG_URL`` exactly like
``test_hotel_inventory_postgres.py`` and skips cleanly without one.
"""
from __future__ import annotations

import os
import time

import pytest
from fastapi import HTTPException

from app.routers.customer_hotel_bookings import _parse_bbox
from app.models_customer import CustomerHotel
from app.services import customer_hotel_catalog_service as catalog


# --------------------------------------------------------------------------- #
# bbox validation (pure)
# --------------------------------------------------------------------------- #
def test_parse_bbox_accepts_a_well_formed_viewport():
    assert _parse_bbox("78.0,17.0,78.7,17.6") == (78.0, 17.0, 78.7, 17.6)


def test_parse_bbox_blank_is_none():
    assert _parse_bbox(None) is None
    assert _parse_bbox("") is None


@pytest.mark.parametrize("bad", [
    "1,2,3",                 # too few
    "1,2,3,4,5",             # too many
    "a,2,3,4",               # not a number
    "0,0,0,10",              # min_lng == max_lng (not below)
    "0,10,10,5",             # min_lat > max_lat
    "200,0,201,10",          # longitude out of range
    "0,-91,10,91",           # latitude out of range
])
def test_parse_bbox_rejects_malformed(bad):
    with pytest.raises(HTTPException) as ei:
        _parse_bbox(bad)
    assert ei.value.status_code == 422


# --------------------------------------------------------------------------- #
# nearest-airport enrichment (pure, in-memory ORM instances — no DB)
# --------------------------------------------------------------------------- #
def test_attach_nearest_airport_sets_or_clears_per_coordinate():
    with_co = CustomerHotel(customer_hotel_id=1, name="Taj Palace",
                            location="Banjara Hills, Hyderabad",
                            latitude=17.4126, longitude=78.4448)
    without = CustomerHotel(customer_hotel_id=2, name="Mystery Inn",
                            location="Somewhere", latitude=None, longitude=None)
    catalog._attach_nearest_airport([with_co, without])
    assert with_co.nearest_airport is not None
    assert with_co.nearest_airport["code"] == "HYD"
    assert without.nearest_airport is None


# --------------------------------------------------------------------------- #
# search_hotels against a real PostgreSQL
# --------------------------------------------------------------------------- #
URL = os.environ.get("HOTEL_INVENTORY_PG_URL")
pg = pytest.mark.skipif(not URL, reason="HOTEL_INVENTORY_PG_URL not set (needs PostgreSQL)")

if URL:
    from sqlalchemy import create_engine, delete
    from sqlalchemy.orm import sessionmaker

    _ENGINE = create_engine(URL, future=True)
    _Session = sessionmaker(bind=_ENGINE, expire_on_commit=False)
    _BASE = 8_100_000_000 + (int(time.time()) % 1_000_000)


def _mk(sid, name, location, price, lat, lng, city):
    return CustomerHotel(
        customer_hotel_id=sid, name=name, location=location, star_rating=4,
        price_per_night=price, amenities=[], images=[], is_active=True,
        source="seed", latitude=lat, longitude=lng, city=city,
    )


@pg
def test_search_hotels_filters_sorts_paginates_and_enriches():
    s = _Session()
    ids = [_BASE + i for i in range(3)]
    try:
        taj = _mk(ids[0], "H3Test Taj", "Banjara Hills, Hyderabad", 12500, 17.4126, 78.4448, "Hyderabad")
        novo = _mk(ids[1], "H3Test Novotel", "Outer Ring Road, Bengaluru", 7300, 12.9560, 77.7010, "Bengaluru")
        ghost = _mk(ids[2], "H3Test NoCoords", "Unknown", 5000, None, None, None)
        s.add_all([taj, novo, ghost]); s.commit()

        # q matches name/location/city
        got = [h for h in catalog.search_hotels(s, q="H3Test Taj") if h.customer_hotel_id in ids]
        assert [h.customer_hotel_id for h in got] == [ids[0]]

        # bbox around Hyderabad keeps the Hyd hotel, drops Bengaluru AND the no-coord row
        box = (78.0, 17.0, 78.7, 17.6)
        got = [h for h in catalog.search_hotels(s, bbox=box) if h.customer_hotel_id in ids]
        assert [h.customer_hotel_id for h in got] == [ids[0]]

        # pagination
        page = catalog.search_hotels(s, q="H3Test", sort="price_desc", limit=1)
        page = [h for h in page if h.customer_hotel_id in ids]
        assert len(page) == 1 and page[0].customer_hotel_id == ids[0]  # Taj is dearest

        # enrichment: coords -> airport, no coords -> None
        allrows = {h.customer_hotel_id: h for h in catalog.search_hotels(s, q="H3Test")}
        assert allrows[ids[0]].nearest_airport["code"] == "HYD"
        assert allrows[ids[1]].nearest_airport["code"] == "BLR"
        assert allrows[ids[2]].nearest_airport is None
    finally:
        s.execute(delete(CustomerHotel).where(CustomerHotel.customer_hotel_id.in_(ids)))
        s.commit()
        s.close()
