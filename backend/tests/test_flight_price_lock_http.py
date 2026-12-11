"""Phase 5 Product A — Internal Price Hold over HTTP.

Exercises the customer + admin endpoints on a bare app wired with the real routers
and the real rate limiter, over an in-memory SQLite shared across threads
(StaticPool + check_same_thread=False). A fresh Session per request (the standard
dependency pattern) keeps TestClient's worker thread from sharing the test thread's
Session. NO real supplier, payment or booking. Covers capability gating, create
idempotency/ownership, admin RBAC (b2c.flight_products.*), and the fare-changed path.
"""
from __future__ import annotations

import os
import tempfile
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import customer_deps, deps
from app.auth.rate_limit import limiter
from app.database.session import get_db
from app.models_customer import (
    Base, Customer, CustomerAdminAuditLog, CustomerAuditLog, CustomerBooking,
    CustomerNotification, CustomerPriceLock, FlightProductConfig,
)
from app.routers import admin_flight_products, customer_bookings
from app.services import flight_products_service as products
from app.services import price_lock_service as pl
from app.services import service_registry_service as registry

VIEW = "b2c.flight_products.view"
MANAGE = "b2c.flight_products.manage"

BODY = {"from": "HYD", "to": "CJB", "date": "2099-01-20", "cabin": "economy",
        "flight_number": "6E6424", "flight_key": "k1", "adults": 1, "price_minor": 500000}


class Harness:
    def __init__(self, app, SessionLocal):
        self.app = app
        self.SessionLocal = SessionLocal
        self.client = TestClient(app, raise_server_exceptions=True)

    def read(self):
        return self.SessionLocal()

    def as_customer(self, cid=6001, code="cust"):
        with self.SessionLocal() as s:
            s.merge(Customer(customer_id=cid, customer_code=code, full_name="T",
                             email=f"{code}@example.test", mobile=f"900000{cid:04d}"))
            s.commit()
        self.app.dependency_overrides[customer_deps.get_current_customer] = \
            lambda: self.SessionLocal().get(Customer, cid)
        return cid

    def as_admin(self, scopes):
        admin = types.SimpleNamespace(user_id=1, email="admin@example.test",
                                      full_name="Admin", role=None, permissions=list(scopes))
        self.app.dependency_overrides[deps.get_current_user] = lambda: admin
        return admin

    def enable(self, **settings):
        with self.SessionLocal() as s:
            products.set_config(s, "price_lock", enabled=True, settings=settings or None)
            s.commit()


@pytest.fixture()
def h(monkeypatch):
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[
        Customer.__table__, FlightProductConfig.__table__, CustomerPriceLock.__table__,
        CustomerBooking.__table__, CustomerAuditLog.__table__,
        CustomerNotification.__table__, CustomerAdminAuditLog.__table__,
    ])
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(registry, "assert_available", lambda db, code: None)
    limiter.reset()

    def _get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(customer_bookings.router)
    app.include_router(admin_flight_products.router)
    app.dependency_overrides[get_db] = _get_db

    try:
        yield Harness(app, SessionLocal)
    finally:
        engine.dispose()
        limiter.reset()
        try:
            os.unlink(path)
        except OSError:
            pass


# --- customer ---------------------------------------------------------------
def test_quote_returns_fee_and_terms(h):
    h.enable()
    h.as_customer()
    r = h.client.post("/api/customer/flights/price-lock/quote", json=BODY)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["available"] is True and b["fee_minor"] == pl.DEFAULT_SETTINGS["fee_minor"]
    assert any("not a guaranteed fare lock" in t for t in b["terms"])


def test_create_is_409_when_product_disabled(h):
    h.as_customer()
    assert h.client.post("/api/customer/flights/price-lock", json=BODY).status_code == 409


def test_create_then_list_and_get(h):
    h.enable()
    h.as_customer()
    r = h.client.post("/api/customer/flights/price-lock", json={**BODY, "idempotency_key": "k-1"})
    assert r.status_code == 201, r.text
    ref = r.json()["lock_ref"]
    assert r.json()["status"] == "held" and r.json()["fee_mode"] == "demo"
    r2 = h.client.post("/api/customer/flights/price-lock", json={**BODY, "idempotency_key": "k-1"})
    assert r2.json()["lock_ref"] == ref
    assert h.read().query(CustomerPriceLock).count() == 1
    assert h.client.get("/api/customer/flights/price-lock").json()["locks"][0]["lock_ref"] == ref
    assert h.client.get(f"/api/customer/flights/price-lock/{ref}").json()["lock_ref"] == ref


def test_cannot_see_another_customers_hold(h):
    h.enable()
    h.as_customer(cid=6001, code="one")
    ref = h.client.post("/api/customer/flights/price-lock", json=BODY).json()["lock_ref"]
    h.as_customer(cid=6002, code="two")
    assert h.client.get(f"/api/customer/flights/price-lock/{ref}").status_code == 404


def test_cancel_marks_cancelled(h):
    h.enable()
    h.as_customer()
    ref = h.client.post("/api/customer/flights/price-lock", json=BODY).json()["lock_ref"]
    r = h.client.post(f"/api/customer/flights/price-lock/{ref}/cancel", json={"reason": "x"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert r.json()["fee_status"] == "forfeited"


def test_revalidate_reports_a_price_change(h, monkeypatch):
    h.enable()
    h.as_customer()
    ref = h.client.post("/api/customer/flights/price-lock", json=BODY).json()["lock_ref"]
    monkeypatch.setattr(pl, "_default_revalidate",
                        lambda db, lock: {"changed": True, "new_price_minor": 560000})
    r = h.client.post(f"/api/customer/flights/price-lock/{ref}/revalidate")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["changed"] is True and b["new_price_minor"] == 560000
    assert b["held_price_minor"] == 500000


# --- admin RBAC -------------------------------------------------------------
def test_admin_list_requires_scope(h):
    h.as_admin([])
    assert h.client.get("/api/admin/flight-products").status_code == 403
    h.as_admin([VIEW])
    r = h.client.get("/api/admin/flight-products")
    assert r.status_code == 200
    assert {p["product"] for p in r.json()["products"]} == set(products.PRODUCTS)


def test_admin_enable_requires_manage_then_customer_can_create(h):
    h.as_admin([VIEW])
    assert h.client.put("/api/admin/flight-products/price_lock", json={"enabled": True}).status_code == 403
    h.as_admin([MANAGE])
    r = h.client.put("/api/admin/flight-products/price_lock",
                     json={"enabled": True, "settings": {"fee_minor": 29900}})
    assert r.status_code == 200 and r.json()["enabled"] is True
    assert r.json()["settings"]["fee_minor"] == 29900
    h.as_customer()
    created = h.client.post("/api/customer/flights/price-lock", json=BODY)
    assert created.status_code == 201 and created.json()["fee_minor"] == 29900


def test_admin_rejects_unknown_product(h):
    h.as_admin([MANAGE])
    assert h.client.put("/api/admin/flight-products/nope", json={"enabled": True}).status_code == 400


# --- admin holds desk -------------------------------------------------------
def test_admin_holds_list_requires_scope(h):
    h.as_admin([])
    assert h.client.get("/api/admin/flight-products/price-lock/holds").status_code == 403


def test_admin_holds_list_shows_holds_and_counts(h):
    h.enable()
    h.as_customer(cid=7001, code="hc1")
    r1 = h.client.post("/api/customer/flights/price-lock", json=BODY)
    ref = r1.json()["lock_ref"]
    # a second, then release it, so two buckets are populated
    h.as_customer(cid=7002, code="hc2")
    ref2 = h.client.post("/api/customer/flights/price-lock", json={**BODY, "to": "GOI"}).json()["lock_ref"]
    h.client.post(f"/api/customer/flights/price-lock/{ref2}/cancel", json={"reason": "x"})

    h.as_admin([VIEW])
    r = h.client.get("/api/admin/flight-products/price-lock/holds")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"]["active"] == 1 and body["counts"]["cancelled"] == 1
    refs = {row["lock_ref"] for row in body["items"]}
    assert ref in refs and ref2 in refs
    # bucket filter uses derived status
    active = h.client.get("/api/admin/flight-products/price-lock/holds", params={"status": "active"}).json()
    assert [row["lock_ref"] for row in active["items"]] == [ref]
    # free-text search by customer code
    found = h.client.get("/api/admin/flight-products/price-lock/holds", params={"q": "hc2"}).json()
    assert [row["lock_ref"] for row in found["items"]] == [ref2]


def test_admin_hold_detail_includes_audit_trail(h):
    h.enable()
    h.as_customer(cid=7003, code="hc3")
    ref = h.client.post("/api/customer/flights/price-lock", json=BODY).json()["lock_ref"]
    h.as_admin([VIEW])
    r = h.client.get(f"/api/admin/flight-products/price-lock/holds/{ref}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["lock_ref"] == ref and body["customer"]["customer_code"] == "hc3"
    assert any("created" in (a["action"] or "").lower() for a in body["audit"])
    assert h.client.get("/api/admin/flight-products/price-lock/holds/JPL-nope").status_code == 404


def test_admin_config_audit_lists_changes(h):
    h.as_admin([MANAGE])
    h.client.put("/api/admin/flight-products/price_lock", json={"enabled": True, "settings": {"fee_minor": 25000}})
    h.as_admin([VIEW])
    r = h.client.get("/api/admin/flight-products/config-audit")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert items and items[0]["product"] == "price_lock" and items[0]["enabled"] is True
