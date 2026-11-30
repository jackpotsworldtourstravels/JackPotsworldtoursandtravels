"""Phase 2.1 — structured property & room attributes.

Two layers, both against the SQLite ARRAY shim (the same device
``test_admin_catalogue_packages_hotels_http`` uses; it proves the APPLICATION
logic — serialization, validation, persistence, audit — not PostgreSQL ARRAY
semantics, which the migration test covers on real Postgres):

  * CUSTOMER serialization — the search result and detail now carry
    property_type/house_rules/booking_preferences/highlights, and the
    results row aggregates room_views/room_amenities from the rooms.
  * ADMIN — property and room attributes save, reject unsupported values with
    a 422 (storing nothing), stay editable on a supplier-synced hotel (the sync
    does not own them), are audited, and need ``catalog.manage``.
"""
from __future__ import annotations

import decimal
import json
import os
import tempfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData, create_engine, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import sessionmaker

from app.auth.rbac import P
from app.auth.security import create_access_token
from app.database.session import get_db
from app.models_customer import (
    Base, CustomerAdminAuditLog, CustomerDestination, CustomerHotel, CustomerHotelRatePlan,
    CustomerHotelRoom, CustomerLocation,
)
from app.models_v2 import User, UserRole, UserStatus
from app.routers import admin_catalogue_hotels
from app.schemas.customer_hotel_booking import HotelDetail, HotelSearchResult
from app.services import activity_service
from app.services import customer_hotel_catalog_service as catalog

D = decimal.Decimal
HT = "/api/admin/catalogue/hotels"
_N = {"n": 900000}


def _id():
    _N["n"] += 1
    return _N["n"]


class Env:
    def __init__(self, engine):
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)
        self.activity = []
        app = FastAPI()
        app.include_router(admin_catalogue_hotels.router)

        def _db():
            s = self.Session()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _db
        self.client = TestClient(app, raise_server_exceptions=bool(os.environ.get("RAISE_SERVER")))

    def db(self):
        return self.Session()


@pytest.fixture()
def env(monkeypatch):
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
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (
        CustomerAdminAuditLog, CustomerDestination, CustomerLocation, CustomerHotel, CustomerHotelRoom,
        CustomerHotelRatePlan)])
    md = MetaData()
    users = User.__table__.to_metadata(md)
    for con in list(users.constraints):
        if isinstance(con, (ForeignKeyConstraint, CheckConstraint)):
            users.constraints.discard(con)
    for idx in list(users.indexes):
        users.indexes.discard(idx)
    for col in users.columns:
        col.foreign_keys.clear()
        col.server_default = None
        if not col.primary_key:
            col.nullable = True
    users.create(engine)
    e = Env(engine)
    monkeypatch.setattr(activity_service, "log_activity",
                        lambda db, user_id, action, ip=None, **kw: e.activity.append({"user_id": user_id, "action": action, **kw}))
    yield e
    engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


def _user(env, role, perms=None, name="Admin"):
    db = env.db()
    u = User(user_id=_id(), full_name=name, email=f"u{_N['n']}@tt-qa.com", password_hash="x", role=role,
             status=UserStatus.ACTIVE, permissions=perms or [])
    db.add(u)
    db.commit()
    out = {"headers": {"Authorization": f"Bearer {create_access_token(u.user_id)}"}, "id": u.user_id}
    db.close()
    return out


@pytest.fixture()
def admin(env):
    return _user(env, UserRole.ADMIN, [P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE], "Ada Admin")


def _hotel(env, *, source="seed", property_type=None, house_rules=None,
           booking_preferences=None, highlights=None, rooms=None):
    db = env.db()
    h = CustomerHotel(
        customer_hotel_id=_id(), name="Attr Hotel", star_rating=4, location="Calangute, Goa",
        price_per_night=D("0"), amenities=["Free Wi-Fi"], images=[], is_active=True, source=source,
        property_type=property_type, house_rules=house_rules or [],
        booking_preferences=booking_preferences or [], highlights=highlights or [],
    )
    db.add(h)
    db.flush()
    for i, rm in enumerate(rooms or []):
        db.add(CustomerHotelRoom(
            customer_hotel_room_id=_id(), hotel_id=h.customer_hotel_id, code=f"r{i}",
            name=rm.get("name", "Room"), base_price_per_night=D(str(rm.get("price", "4000"))),
            meal_plan=rm.get("meal_plan", "Room only"), perks=[], total_inventory=5, max_guests=2,
            is_active=rm.get("is_active", True), room_view=rm.get("room_view"),
            room_amenities=rm.get("room_amenities") or [],
        ))
    db.commit()
    hid = h.customer_hotel_id
    db.close()
    return hid


def _audit(env, action):
    db = env.db()
    rows = [r for r in db.scalars(select(CustomerAdminAuditLog)).all() if r.action == action]
    db.close()
    return rows


# ====================================================== customer serialization
def test_search_result_serialises_structured_attributes_and_aggregates_rooms(env):
    hid = _hotel(
        env, property_type="Villa", house_rules=["Pets allowed", "Self check-in"],
        booking_preferences=["Instant Book"],
        rooms=[
            {"room_view": "Sea", "room_amenities": ["TV", "Bathtub"]},
            {"room_view": "Garden", "room_amenities": ["TV", "Minibar"]},
            # inactive room must NOT contribute to the aggregated facets
            {"room_view": "Pool", "room_amenities": ["Jacuzzi"], "is_active": False},
        ],
    )
    db = env.db()
    hotel = next(h for h in catalog.list_hotels(db) if h.customer_hotel_id == hid)
    row = HotelSearchResult.model_validate(hotel)
    db.close()
    assert row.property_type == "Villa"
    assert row.house_rules == ["Pets allowed", "Self check-in"]
    assert row.booking_preferences == ["Instant Book"]
    # aggregated across ACTIVE rooms only, de-duplicated, order preserved
    assert row.room_views == ["Sea", "Garden"]
    assert row.room_amenities == ["TV", "Bathtub", "Minibar"]


def test_detail_serialises_highlights_and_room_attributes(env):
    hid = _hotel(
        env, property_type="Resort", highlights=["Private beach access", "Rooftop pool"],
        house_rules=["Alcohol allowed"],
        rooms=[{"room_view": "Sea", "room_amenities": ["TV", "Balcony"]}],
    )
    db = env.db()
    detail = HotelDetail.model_validate(catalog.get_hotel(db, hid))
    db.close()
    assert detail.property_type == "Resort"
    assert detail.highlights == ["Private beach access", "Rooftop pool"]
    assert detail.house_rules == ["Alcohol allowed"]
    assert detail.rooms[0].room_view == "Sea"
    assert detail.rooms[0].room_amenities == ["TV", "Balcony"]


def test_empty_attributes_serialise_as_none_and_empty_lists(env):
    """A property that predates Phase 2.1 (no values) must serialise cleanly."""
    hid = _hotel(env, rooms=[{"name": "Standard"}])
    db = env.db()
    row = HotelSearchResult.model_validate(next(h for h in catalog.list_hotels(db) if h.customer_hotel_id == hid))
    detail = HotelDetail.model_validate(catalog.get_hotel(db, hid))
    db.close()
    assert row.property_type is None and row.house_rules == [] and row.booking_preferences == []
    assert row.room_views == [] and row.room_amenities == []
    assert detail.highlights == [] and detail.rooms[0].room_view is None and detail.rooms[0].room_amenities == []


# ====================================================== admin: property attrs
def test_admin_sets_property_attributes_and_they_persist_and_audit(env, admin):
    hid = _hotel(env)
    r = env.client.patch(f"{HT}/{hid}", headers=admin["headers"], json={
        "property_type": "Villa",
        "house_rules": ["Pets allowed", "Alcohol allowed"],
        "booking_preferences": ["Instant Book", "Star Host"],
        "highlights": ["Private beach access"],
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["property_type"] == "Villa"
    assert body["house_rules"] == ["Pets allowed", "Alcohol allowed"]
    assert body["booking_preferences"] == ["Instant Book", "Star Host"]
    assert body["highlights"] == ["Private beach access"]
    db = env.db()
    h = db.get(CustomerHotel, hid)
    assert h.property_type == "Villa" and "Pets allowed" in h.house_rules and h.highlights == ["Private beach access"]
    db.close()
    # the changed-field list names the new columns, so the audit records them
    assert _audit(env, "catalogue.update")


def test_admin_canonicalises_case_insensitively(env, admin):
    hid = _hotel(env)
    r = env.client.patch(f"{HT}/{hid}", headers=admin["headers"],
                         json={"property_type": "villa", "house_rules": ["pets allowed"]})
    assert r.status_code == 200, r.text
    assert r.json()["property_type"] == "Villa"
    assert r.json()["house_rules"] == ["Pets allowed"]


@pytest.mark.parametrize("bad", [
    {"property_type": "Castle"},
    {"house_rules": ["No pets at all"]},
    {"booking_preferences": ["Concierge"]},
])
def test_admin_rejects_unsupported_property_values_and_stores_nothing(env, admin, bad):
    hid = _hotel(env)
    r = env.client.patch(f"{HT}/{hid}", headers=admin["headers"], json=bad)
    assert r.status_code == 422, r.text
    db = env.db()
    h = db.get(CustomerHotel, hid)
    assert h.property_type is None and h.house_rules == [] and h.booking_preferences == []
    db.close()


# ====================================================== admin: room attrs
def test_admin_room_create_and_update_with_view_and_amenities(env, admin):
    hid = _hotel(env)
    created = env.client.post(f"{HT}/{hid}/rooms", headers=admin["headers"], json={
        "code": "DLX", "name": "Deluxe", "base_price_per_night": "4500.00",
        "room_view": "Sea", "room_amenities": ["TV", "Bathtub"],
    })
    assert created.status_code == 201, created.text
    assert created.json()["room_view"] == "Sea" and created.json()["room_amenities"] == ["TV", "Bathtub"]
    rid = created.json()["id"]
    up = env.client.patch(f"{HT}/{hid}/rooms/{rid}", headers=admin["headers"],
                         json={"room_view": "Pool", "room_amenities": ["Jacuzzi"]})
    assert up.status_code == 200, up.text
    db = env.db()
    rm = db.get(CustomerHotelRoom, rid)
    assert rm.room_view == "Pool" and rm.room_amenities == ["Jacuzzi"]
    db.close()


@pytest.mark.parametrize("bad", [{"room_view": "Mountain"}, {"room_amenities": ["Helipad"]}])
def test_admin_rejects_unsupported_room_values(env, admin, bad):
    hid = _hotel(env)
    body = {"code": "STD", "name": "Standard", "base_price_per_night": "3000.00", **bad}
    r = env.client.post(f"{HT}/{hid}/rooms", headers=admin["headers"], json=body)
    assert r.status_code == 422, r.text
    db = env.db()
    assert db.scalars(select(CustomerHotelRoom)).all() == []
    db.close()


# ====================================================== sync-owned + RBAC
def test_structured_attributes_editable_on_a_supplier_synced_hotel(env, admin):
    """The sync does NOT own these columns, so they stay editable; a column the
    sync DOES own (name) is still refused with 409."""
    hid = _hotel(env, source="hotelbeds")
    ok = env.client.patch(f"{HT}/{hid}", headers=admin["headers"], json={"property_type": "Apartment"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["property_type"] == "Apartment"
    blocked = env.client.patch(f"{HT}/{hid}", headers=admin["headers"], json={"name": "Renamed"})
    assert blocked.status_code == 409, blocked.text


def test_structured_attribute_edit_requires_catalog_manage(env):
    hid = _hotel(env)
    viewer = _user(env, UserRole.MANAGER, [], "No Perms")
    r = env.client.patch(f"{HT}/{hid}", headers=viewer["headers"], json={"property_type": "Villa"})
    assert r.status_code == 403, r.text
    db = env.db()
    assert db.get(CustomerHotel, hid).property_type is None
    db.close()
