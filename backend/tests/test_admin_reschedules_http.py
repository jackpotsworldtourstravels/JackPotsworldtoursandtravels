"""Admin B2C reschedule endpoints — /api/admin/reschedules (Phase 3C).

List / detail / approve / reject over HTTP, the RBAC that gates them, and the
fact that approving APPLIES the date change to the booking. Isolated SQLite +
TestClient, the same harness shape test_phase13 uses; no network, no real DB.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData, create_engine
from sqlalchemy.orm import sessionmaker

from app.auth.rbac import P
from app.auth.security import create_access_token
from app.database.session import get_db
from app.models_customer import (
    Customer,
    CustomerBooking,
    CustomerBookingSegment,
    CustomerRescheduleRequest,
)
from app.models_v2 import User, UserRole, UserStatus
from app.routers import admin_reschedules
from app.services import activity_service
from tests._v2_harness import _sqlite_default

RS = "/api/admin/reschedules"
_MODELS = (Customer, CustomerBooking, CustomerBookingSegment, CustomerRescheduleRequest, User)
_N = {"n": 94000}


def _id():
    _N["n"] += 1
    return _N["n"]


class Env:
    def __init__(self, engine):
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)
        app = FastAPI()
        app.include_router(admin_reschedules.router)
        app.dependency_overrides[get_db] = self._db
        self.client = TestClient(app, raise_server_exceptions=False)

    def _db(self):
        s = self.Session()
        try:
            yield s
        finally:
            s.close()

    def db(self):
        return self.Session()


@pytest.fixture()
def env(monkeypatch):
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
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
        t.create(engine)
    e = Env(engine)
    monkeypatch.setattr(activity_service, "log_activity", lambda *a, **k: None)
    yield e
    engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


def _admin(env, role=UserRole.ADMIN, perms=(P.B2C_CUSTOMERS_VIEW, P.CUSTOMER_VIEW)):
    db = env.db()
    u = User(user_id=_id(), full_name="Desk", email=f"d{_N['n']}@tt-qa.com", password_hash="x",
             role=role, status=UserStatus.ACTIVE, permissions=list(perms), created_at=dt.datetime.now(dt.timezone.utc))
    db.add(u)
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(u.user_id)}"}


def _seed(env, *, status="requested"):
    db = env.db()
    cid = _id()
    db.add(Customer(customer_id=cid, customer_code=f"C{cid}", full_name="Trav Eller",
                    email=f"t{cid}@x.test", mobile="9000000000"))
    bid = _id()
    db.add(CustomerBooking(
        customer_booking_id=bid, booking_ref="JPB900001", customer_id=cid, product_type="flight",
        status="pending", journey_type="one_way", airline="Akasa Air", flight_number="QP 1405",
        origin_code="HYD", destination_code="DEL", travel_date=dt.date(2026, 12, 20),
        departure_time="06:00", arrival_time="08:15", duration_label="2h 15m", cabin_class="economy",
        base_fare=5100, taxes=920, seat_charges=1000, baggage_total=0, meal_total=0, service_total=0,
        discount=0, total_amount=7020, currency="INR"))
    db.add(CustomerBookingSegment(
        customer_booking_segment_id=_id(), customer_booking_id=bid, segment_index=0,
        airline="Akasa Air", flight_number="QP 1405", origin_code="HYD", destination_code="DEL",
        travel_date=dt.date(2026, 12, 20), departure_time="06:00", arrival_time="08:15"))
    db.add(CustomerRescheduleRequest(
        reschedule_id=_id(), reschedule_ref="RSH-20261127-000900", customer_id=cid, product="flight",
        booking_ref="JPB900001", status=status, original_flight_number="QP 1405",
        original_travel_date=dt.date(2026, 12, 20), new_flight_number="AI 1806",
        new_travel_date=dt.date(2026, 12, 25), new_base_fare=4550, fare_difference=-550,
        change_fee=1500, amount_payable=1500))
    db.commit()
    return "RSH-20261127-000900", "JPB900001", bid


def test_list_and_detail(env):
    h = _admin(env)
    _seed(env)
    r = env.client.get(RS, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1 and body["items"][0]["reschedule_ref"] == "RSH-20261127-000900"
    d = env.client.get(f"{RS}/RSH-20261127-000900", headers=h)
    assert d.status_code == 200
    assert d.json()["original_flight_number"] == "QP 1405" and d.json()["new_flight_number"] == "AI 1806"


def test_status_filter_and_search(env):
    h = _admin(env)
    _seed(env)
    assert env.client.get(RS, headers=h, params={"status": "approved"}).json()["total"] == 0
    assert env.client.get(RS, headers=h, params={"status": "requested"}).json()["total"] == 1
    assert env.client.get(RS, headers=h, params={"search": "JPB900001"}).json()["total"] == 1
    assert env.client.get(RS, headers=h, params={"search": "nope"}).json()["total"] == 0


def test_approve_applies_the_date_change(env):
    h = _admin(env)
    ref, bref, bid = _seed(env)
    r = env.client.patch(f"{RS}/{ref}", headers=h, json={"action": "approve", "admin_notes": "ok"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    db = env.db()
    moved = db.get(CustomerBooking, bid)
    assert moved.travel_date == dt.date(2026, 12, 25)
    assert moved.flight_number == "AI 1806"
    assert float(moved.base_fare) == 4550.0


def test_reject_leaves_booking(env):
    h = _admin(env)
    ref, bref, bid = _seed(env)
    assert env.client.patch(f"{RS}/{ref}", headers=h, json={"action": "reject"}).json()["status"] == "rejected"
    assert env.db().get(CustomerBooking, bid).travel_date == dt.date(2026, 12, 20)


def test_decide_from_terminal_is_400(env):
    h = _admin(env)
    ref, *_ = _seed(env, status="approved")
    assert env.client.patch(f"{RS}/{ref}", headers=h, json={"action": "approve"}).status_code == 400


def test_unknown_request_is_404(env):
    h = _admin(env)
    assert env.client.get(f"{RS}/RSH-does-not-exist", headers=h).status_code == 404


def test_rbac_permissioned_admin_allowed_others_denied(env):
    _seed(env)
    # A super admin passes the B2C domain gate but still needs the view capability.
    superh = _admin(env, role=UserRole.SUPER_ADMIN, perms=(P.CUSTOMER_VIEW,))
    assert env.client.get(RS, headers=superh).status_code == 200
    # A B2B merchant has no B2C scope -> refused at the domain gate.
    merchant = _admin(env, role=UserRole.MERCHANT_ADMIN, perms=())
    assert env.client.get(RS, headers=merchant).status_code == 403
    # An admin with neither the B2C scope nor the view capability -> refused.
    noperm = _admin(env, role=UserRole.ADMIN, perms=())
    assert env.client.get(RS, headers=noperm).status_code == 403
