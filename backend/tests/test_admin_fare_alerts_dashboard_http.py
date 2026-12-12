"""Admin Fare Alerts dashboard / controls over HTTP — Product E, Phase 6.

File-based SQLite (per-connection, so the audit readiness check never disturbs the
request transaction). Covers aggregation, search/filter/sort/pagination, detail,
histories, audited pause/resume, config validation, RBAC enforcement, sensitive-
field exclusion and demo/live separation. NO real supplier/payment/notification.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import deps
from app.auth.rbac import P
from app.database.session import get_db
from app.models_customer import (
    Base, Customer, CustomerAdminAuditLog, CustomerEventNotification, CustomerFareAlert,
    CustomerFareAlertObservation, CustomerFareAlertTrigger, CustomerNotification,
    CustomerNotificationPreferences, FlightProductConfig,
)
from app.routers import admin_fare_alerts
from app.services import customer_fare_alert_service as fa
from app.services import flight_products_service as products

MANAGE = P.B2C_FLIGHT_PRODUCTS_MANAGE
VIEW = P.B2C_FLIGHT_PRODUCTS_VIEW
FUTURE = "2099-03-15"


class Harness:
    def __init__(self, app, SessionLocal):
        self.app, self.SessionLocal = app, SessionLocal
        self.client = TestClient(app, raise_server_exceptions=True)

    def admin(self, scopes):
        a = types.SimpleNamespace(user_id=1, email="a@example.test", full_name="Admin",
                                  role=None, permissions=list(scopes))
        self.app.dependency_overrides[deps.get_current_user] = lambda: a
        return a

    def enable(self):
        with self.SessionLocal() as s:
            products.set_config(s, "fare_alerts", enabled=True)
            s.commit()

    def mk_alert(self, cid, dest="DEL", target=250000, status=None):
        with self.SessionLocal() as s:
            s.merge(Customer(customer_id=cid, customer_code=f"CUS{cid}", full_name=f"Cust {cid}",
                             email=f"c{cid}@example.test", mobile=f"90000{cid:05d}"))
            s.flush()
            c = s.get(Customer, cid)
            a = fa.create(s, c, {"origin": "HYD", "destination": dest, "journey_type": "one_way",
                                 "departure_date": FUTURE, "cabin_class": "economy", "adults": 1,
                                 "track_mode": "exact", "flight_id": "6E707",
                                 "target_price_minor": target})
            if status:
                a.status = status
            ref = a.alert_ref
            s.commit()
            return ref


@pytest.fixture()
def h():
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[
        Customer.__table__, FlightProductConfig.__table__, CustomerFareAlert.__table__,
        CustomerFareAlertObservation.__table__, CustomerFareAlertTrigger.__table__,
        CustomerEventNotification.__table__, CustomerNotification.__table__,
        CustomerNotificationPreferences.__table__, CustomerAdminAuditLog.__table__,
    ])
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    def _get_db():
        d = SessionLocal()
        try:
            yield d
        finally:
            d.close()

    app = FastAPI()
    app.include_router(admin_fare_alerts.router)
    app.dependency_overrides[get_db] = _get_db
    try:
        yield Harness(app, SessionLocal)
    finally:
        engine.dispose()
        os.unlink(path)


# ── RBAC / unauthorized ───────────────────────────────────────────────────────
def test_dashboard_requires_view(h):
    h.admin([])  # no scope
    assert h.client.get("/api/admin/fare-alerts/dashboard").status_code == 403


def test_view_scope_can_read_not_mutate(h):
    h.admin([VIEW]); h.enable()
    ref = h.mk_alert(5001)
    assert h.client.get("/api/admin/fare-alerts/dashboard").status_code == 200
    assert h.client.get("/api/admin/fare-alerts/alerts").status_code == 200
    # pause needs manage
    assert h.client.post(f"/api/admin/fare-alerts/alerts/{ref}/pause").status_code == 403
    assert h.client.put("/api/admin/fare-alerts/config", json={"enabled": True}).status_code == 403


# ── dashboard ─────────────────────────────────────────────────────────────────
def test_empty_dashboard(h):
    h.admin([VIEW])
    b = h.client.get("/api/admin/fare-alerts/dashboard").json()
    assert b["alerts"]["total"] == 0 and b["notifications"]["total"] == 0
    assert b["monitoring"]["checks_completed"] == 0


def test_dashboard_aggregates_and_demo_split(h):
    h.admin([MANAGE]); h.enable()
    ref = h.mk_alert(5002, target=99999999)  # target above market -> target hit on monitor
    h.client.post("/api/admin/fare-alerts/monitor")  # generates observation + trigger + demo notif
    b = h.client.get("/api/admin/fare-alerts/dashboard").json()
    assert b["alerts"]["total"] >= 1
    assert b["monitoring"]["checks_completed"] >= 1
    assert b["triggers"]["target_hit"] >= 1
    # demo notifications are suppressed, never "delivered"
    assert b["notifications"]["suppressed"] >= 1 and b["notifications"]["delivered"] == 0
    assert b["notifications"]["demo"] >= 1
    assert b["mode"] == "demo"


# ── search / filter / sort / pagination ──────────────────────────────────────
def test_search_filter_paginate(h):
    h.admin([VIEW]); h.enable()
    h.mk_alert(5101, dest="DEL"); h.mk_alert(5102, dest="BOM"); h.mk_alert(5103, dest="CCU")
    r = h.client.get("/api/admin/fare-alerts/alerts?page_size=2").json()
    assert r["total"] == 3 and len(r["items"]) == 2 and r["page_size"] == 2
    # filter by destination
    r2 = h.client.get("/api/admin/fare-alerts/alerts?destination=BOM").json()
    assert r2["total"] == 1 and r2["items"][0]["destination"] == "BOM"
    # search by ref
    ref = r["items"][0]["alert_ref"]
    r3 = h.client.get(f"/api/admin/fare-alerts/alerts?q={ref}").json()
    assert r3["total"] == 1
    # status filter
    assert h.client.get("/api/admin/fare-alerts/alerts?status=paused").json()["total"] == 0
    # sort supported
    assert h.client.get("/api/admin/fare-alerts/alerts?sort=target_price_minor&descending=false").status_code == 200


def test_search_excludes_identity_documents(h):
    h.admin([VIEW]); h.enable()
    h.mk_alert(5110)
    item = h.client.get("/api/admin/fare-alerts/alerts").json()["items"][0]
    # safe customer display only; no email/mobile/documents
    assert "customer_name" in item and "email" not in item and "mobile" not in item


# ── detail + histories ────────────────────────────────────────────────────────
def test_detail_and_histories(h):
    h.admin([MANAGE]); h.enable()
    ref = h.mk_alert(5201, target=99999999)
    h.client.post("/api/admin/fare-alerts/monitor")
    d = h.client.get(f"/api/admin/fare-alerts/alerts/{ref}").json()
    assert d["alert_ref"] == ref and "baseline" in d and d["baseline"]["price_minor"] is not None
    assert h.client.get(f"/api/admin/fare-alerts/alerts/{ref}/observations").json()["total"] >= 1
    assert h.client.get(f"/api/admin/fare-alerts/alerts/{ref}/triggers").json()["total"] >= 1
    nots = h.client.get(f"/api/admin/fare-alerts/alerts/{ref}/notifications").json()
    assert nots["total"] >= 1
    # sensitive fields excluded, delivery status present
    for it in nots["items"]:
        assert "recipient" not in it and "body" not in it
        assert it["status"] in ("queued", "sent", "failed", "suppressed")


def test_detail_404(h):
    h.admin([VIEW])
    assert h.client.get("/api/admin/fare-alerts/alerts/NOPE").status_code == 404


# ── audited pause / resume ────────────────────────────────────────────────────
def test_pause_audited(h):
    h.admin([MANAGE]); h.enable()
    ref = h.mk_alert(5301)
    r = h.client.post(f"/api/admin/fare-alerts/alerts/{ref}/pause", json={"reason": "abuse"})
    assert r.status_code == 200 and r.json()["status"] == "paused"
    with h.SessionLocal() as s:
        audits = s.query(CustomerAdminAuditLog).all()
        assert any(a.action == "fare_alert.pause" and a.reason == "abuse" for a in audits)


def test_resume_duplicate_conflict(h):
    h.admin([MANAGE]); h.enable()
    ref = h.mk_alert(5401, dest="DEL")
    h.client.post(f"/api/admin/fare-alerts/alerts/{ref}/pause")
    # a new active alert on identical criteria for the same customer
    h.mk_alert(5401, dest="DEL")
    r = h.client.post(f"/api/admin/fare-alerts/alerts/{ref}/resume")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "active_duplicate_exists"


# ── configuration ─────────────────────────────────────────────────────────────
def test_config_get_and_validate(h):
    h.admin([MANAGE])
    cfg = h.client.get("/api/admin/fare-alerts/config").json()
    assert cfg["product"] == "fare_alerts" and cfg["live_configurable"] is False
    # valid update
    ok = h.client.put("/api/admin/fare-alerts/config",
                      json={"enabled": True, "settings": {"check_interval_minutes": 120}})
    assert ok.status_code == 200 and ok.json()["enabled"] is True
    # invalid value rejected server-side
    bad = h.client.put("/api/admin/fare-alerts/config",
                       json={"settings": {"check_interval_minutes": -1}})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "invalid_setting"
    # unknown setting rejected (no invented fields)
    unk = h.client.put("/api/admin/fare-alerts/config", json={"settings": {"made_up": 1}})
    assert unk.status_code == 422


def test_config_audited(h):
    h.admin([MANAGE])
    h.client.put("/api/admin/fare-alerts/config", json={"enabled": True})
    with h.SessionLocal() as s:
        assert any(a.action == "fare_alert.config_update" for a in s.query(CustomerAdminAuditLog).all())


def test_monitor_requires_manage(h):
    h.admin([VIEW])
    assert h.client.post("/api/admin/fare-alerts/monitor").status_code == 403
