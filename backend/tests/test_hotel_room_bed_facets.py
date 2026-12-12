"""Hotels depth (Phase 3) — Room Type & Bed Type SEARCH facets.

The filter rail already defines a "Room type" and a "Bed type" facet but they
were disabled because ``HotelSearchResult`` did not carry the data. These tests
prove the search result now aggregates both from the property's ACTIVE rooms,
derived from the EXISTING ``name``/``bed_type`` columns (no migration), exactly
as ``room_views`` is — de-duplicated, cheapest-room-first, inactive rooms and
rooms with no bed type excluded, and empty on a property that predates them.
"""
from __future__ import annotations

import decimal
import json
import os
import tempfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import sessionmaker

from app.models_customer import Base, CustomerHotel, CustomerHotelRoom
from app.schemas.customer_hotel_booking import HotelSearchResult

D = decimal.Decimal
_N = {"n": 970000}


def _id():
    _N["n"] += 1
    return _N["n"]


@pytest.fixture()
def Session(monkeypatch):
    def _bind(self, dialect):
        if dialect.name == "sqlite":
            return lambda v: None if v is None else json.dumps(list(v))
        return None

    def _result(self, dialect, coltype):
        if dialect.name == "sqlite":
            return lambda v: None if v is None else json.loads(v)
        return None

    monkeypatch.setattr(ARRAY, "bind_processor", _bind)
    monkeypatch.setattr(ARRAY, "result_processor", _result)
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[CustomerHotel.__table__, CustomerHotelRoom.__table__])
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


def _hotel(session, rooms):
    db = session()
    h = CustomerHotel(
        customer_hotel_id=_id(), name="Facet Hotel", star_rating=4, location="Calangute, Goa",
        price_per_night=D("0"), amenities=[], images=[], is_active=True, source="seed",
    )
    db.add(h)
    db.flush()
    for r in rooms:
        db.add(CustomerHotelRoom(
            customer_hotel_room_id=_id(), hotel_id=h.customer_hotel_id, code=r["code"],
            name=r["name"], base_price_per_night=D(str(r["price"])), meal_plan="Room only",
            perks=[], total_inventory=5, max_guests=2, bed_type=r.get("bed_type"),
            is_active=r.get("is_active", True),
        ))
    db.commit()
    hid = h.customer_hotel_id
    db.close()
    return hid


def _row(session, hid):
    db = session()
    h = db.get(CustomerHotel, hid)
    row = HotelSearchResult.model_validate(h)
    db.close()
    return row


def test_room_and_bed_types_aggregate_active_rooms_cheapest_first(Session):
    hid = _hotel(Session, [
        {"code": "dlx", "name": "Deluxe Room", "price": 4000, "bed_type": "King Bed"},
        {"code": "ste", "name": "Suite", "price": 9000, "bed_type": "King Bed"},   # dup bed
        {"code": "std", "name": "Standard", "price": 2000, "bed_type": "Twin Beds",
         "is_active": False},                                                      # inactive: excluded
    ])
    row = _row(Session, hid)
    # cheapest active first (rooms ordered by price): Deluxe (4000) then Suite (9000)
    assert row.room_types == ["Deluxe Room", "Suite"]
    # King de-duplicated; Twin excluded because its room is inactive
    assert row.bed_types == ["King Bed"]


def test_room_with_no_bed_type_contributes_nothing(Session):
    hid = _hotel(Session, [
        {"code": "a", "name": "Garden Room", "price": 3000, "bed_type": None},
        {"code": "b", "name": "Pool Room", "price": 5000, "bed_type": "Queen Bed"},
    ])
    row = _row(Session, hid)
    assert row.room_types == ["Garden Room", "Pool Room"]
    assert row.bed_types == ["Queen Bed"]


def test_property_with_no_rooms_serialises_empty(Session):
    hid = _hotel(Session, [])
    row = _row(Session, hid)
    assert row.room_types == [] and row.bed_types == []
