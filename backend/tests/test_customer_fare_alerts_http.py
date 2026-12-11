"""Customer Fare Alerts over HTTP — Phase 5 Product E, Phase 3.

Exercises the customer endpoints on a bare app wired with the real router, over an
in-memory SQLite shared across threads (StaticPool). A fresh Session per request
(the standard dependency pattern). NO real supplier, payment or notification.
Covers auth, capability gating, trusted-baseline fail-closed, baseline tampering,
ownership/IDOR, pagination, lifecycle transitions and the 409 duplicate path.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import customer_deps
from app.database.session import get_db
from app.models_customer import (
    Base, Customer, CustomerEventNotification, CustomerFareAlert,
    CustomerFareAlertObservation, CustomerFareAlertTrigger, CustomerNotification,
    FlightProductConfig,
)
from app.routers import customer_fare_alerts
from app.services import flight_products_service as products

BODY = {
    "origin": "HYD", "destination": "DEL", "journey_type": "one_way",
    "departure_date": "2099-03-15", "cabin_class": "economy", "adults": 1,
    "children": 0, "infants": 0, "track_mode": "exact", "flight_id": "6E707",
    "target_price_minor": 600000,
}


class Harness:
    def __init__(self, app, SessionLocal):
        self.app = app
        self.SessionLocal = SessionLocal
        self.client = TestClient(app, raise_server_exceptions=True)

    def as_customer(self, cid=7001, code="facust"):
        with self.SessionLocal() as s:
            s.merge(Customer(customer_id=cid, customer_code=code, full_name="T",
                             email=f"{code}@example.test", mobile=f"900000{cid:04d}"))
            s.commit()
        self.app.dependency_overrides[customer_deps.get_current_customer] = \
            lambda: self.SessionLocal().get(Customer, cid)
        return cid

    def enable(self, **settings):
        with self.SessionLocal() as s:
            products.set_config(s, "fare_alerts", enabled=True, settings=settings or None)
            s.commit()

    def alert_id(self, ref):
        with self.SessionLocal() as s:
            a = s.query(CustomerFareAlert).filter_by(alert_ref=ref).one()
            return a.alert_id


@pytest.fixture()
def h():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[
        Customer.__table__, FlightProductConfig.__table__,
        CustomerFareAlert.__table__, CustomerFareAlertObservation.__table__,
        CustomerFareAlertTrigger.__table__, CustomerEventNotification.__table__,
        CustomerNotification.__table__,
    ])
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    def _get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(customer_fare_alerts.router)
    app.dependency_overrides[get_db] = _get_db
    return Harness(app, SessionLocal)


# ── auth ─────────────────────────────────────────────────────────────────────
def test_unauthenticated_rejected(h):
    # No get_current_customer override -> the real dependency rejects (401/403).
    r = h.client.post("/api/customer/fare-alerts", json=BODY)
    assert r.status_code in (401, 403)


# ── capability ───────────────────────────────────────────────────────────────
def test_capability(h):
    h.as_customer()
    h.enable()
    r = h.client.get("/api/customer/fare-alerts/capability")
    assert r.status_code == 200
    assert r.json()["available"] is True and r.json()["mode"] == "demo"


# ── create ───────────────────────────────────────────────────────────────────
def test_create_ok(h):
    h.as_customer()
    h.enable()
    r = h.client.post("/api/customer/fare-alerts", json=BODY)
    assert r.status_code == 200
    body = r.json()
    assert body["alert"]["status"] == "active"
    assert body["alert"]["baseline_price_minor"] > 0
    assert body["alert"]["baseline_flight_id"] == "6E707"
    assert body["search_link"].startswith("/flights.html?")


def test_create_disabled_409(h):
    h.as_customer()  # not enabled
    r = h.client.post("/api/customer/fare-alerts", json=BODY)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "unavailable"


def test_create_bad_pax_400(h):
    h.as_customer(); h.enable()
    r = h.client.post("/api/customer/fare-alerts", json={**BODY, "adults": 1, "infants": 2})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "invalid_pax"


def test_create_unknown_flight_fails_closed_422(h):
    h.as_customer(); h.enable()
    r = h.client.post("/api/customer/fare-alerts", json={**BODY, "flight_id": "ZZ999"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "baseline_unavailable"


def test_create_baseline_tampering_forbidden_422(h):
    h.as_customer(); h.enable()
    r = h.client.post("/api/customer/fare-alerts", json={**BODY, "baseline_price_minor": 1})
    assert r.status_code == 422  # extra='forbid' rejects unknown/baseline fields


def test_idempotent_create(h):
    h.as_customer(); h.enable()
    r1 = h.client.post("/api/customer/fare-alerts", json=BODY, headers={"Idempotency-Key": "abc"})
    r2 = h.client.post("/api/customer/fare-alerts", json={**BODY, "destination": "BOM"},
                       headers={"Idempotency-Key": "abc"})
    assert r1.json()["alert"]["alert_ref"] == r2.json()["alert"]["alert_ref"]


def test_duplicate_returns_existing(h):
    h.as_customer(); h.enable()
    r1 = h.client.post("/api/customer/fare-alerts", json=BODY)
    r2 = h.client.post("/api/customer/fare-alerts", json=BODY)
    assert r1.json()["alert"]["alert_ref"] == r2.json()["alert"]["alert_ref"]


# ── ownership / IDOR ─────────────────────────────────────────────────────────
def test_detail_cross_customer_404(h):
    h.as_customer(7001)
    h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    h.as_customer(7002, code="other")  # switch identity
    assert h.client.get(f"/api/customer/fare-alerts/{ref}").status_code == 404
    assert h.client.get("/api/customer/fare-alerts").json()["total"] == 0


def test_history_cross_customer_404(h):
    h.as_customer(7001)
    h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    h.as_customer(7003, code="other3")
    assert h.client.get(f"/api/customer/fare-alerts/{ref}/history").status_code == 404


def test_list_pagination(h):
    h.as_customer(); h.enable()
    for d in ("DEL", "BOM", "CCU"):
        h.client.post("/api/customer/fare-alerts", json={**BODY, "destination": d})
    r = h.client.get("/api/customer/fare-alerts?limit=2&offset=0")
    assert r.json()["total"] == 3 and len(r.json()["alerts"]) == 2


def test_history_returns_observations(h):
    cid = h.as_customer(); h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    aid = h.alert_id(ref)
    with h.SessionLocal() as s:
        s.add(CustomerFareAlertObservation(
            observation_id=999001, alert_id=aid, status="observed", mode="demo",
            observed_price_minor=550000, currency="INR", comparable=True))
        s.commit()
    r = h.client.get(f"/api/customer/fare-alerts/{ref}/history")
    assert r.status_code == 200 and r.json()["total"] == 1
    assert r.json()["observations"][0]["observed_price_minor"] == 550000


# ── edit / lifecycle ─────────────────────────────────────────────────────────
def test_edit_target_ok(h):
    h.as_customer(); h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    r = h.client.patch(f"/api/customer/fare-alerts/{ref}", json={"target_price_minor": 400000})
    assert r.status_code == 200 and r.json()["alert"]["target_price_minor"] == 400000


def test_edit_criteria_field_forbidden_422(h):
    h.as_customer(); h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    r = h.client.patch(f"/api/customer/fare-alerts/{ref}", json={"departure_date": "2099-04-04"})
    assert r.status_code == 422  # extra='forbid' on the edit model


def test_pause_resume(h):
    h.as_customer(); h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    assert h.client.post(f"/api/customer/fare-alerts/{ref}/pause").json()["alert"]["status"] == "paused"
    assert h.client.post(f"/api/customer/fare-alerts/{ref}/pause").json()["alert"]["status"] == "paused"  # idempotent
    assert h.client.post(f"/api/customer/fare-alerts/{ref}/resume").json()["alert"]["status"] == "active"


def test_resume_duplicate_409(h):
    h.as_customer(); h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    h.client.post(f"/api/customer/fare-alerts/{ref}/pause")
    h.client.post("/api/customer/fare-alerts", json=BODY)  # new active duplicate
    r = h.client.post(f"/api/customer/fare-alerts/{ref}/resume")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "active_duplicate_exists"


def test_delete_soft(h):
    h.as_customer(); h.enable()
    ref = h.client.post("/api/customer/fare-alerts", json=BODY).json()["alert"]["alert_ref"]
    r = h.client.delete(f"/api/customer/fare-alerts/{ref}")
    assert r.status_code == 200 and r.json()["alert"]["status"] == "deleted"
    # still visible to its owner (soft), filtered by status
    assert h.client.get("/api/customer/fare-alerts?status=deleted").json()["total"] == 1
