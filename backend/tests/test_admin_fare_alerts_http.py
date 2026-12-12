"""Admin Fare Alerts monitor endpoint over HTTP — Phase 5 Product E, Phase 4.

Bare app wired with the real admin router. Covers RBAC (b2c.flight_products.manage
only), the bounded run summary, the audit record, and an end-to-end target-hit
through the REAL demo engine. NO real supplier/payment/notification.
"""
from __future__ import annotations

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
    Base, Customer, CustomerAdminAuditLog, CustomerEventNotification,
    CustomerFareAlert, CustomerFareAlertObservation, CustomerFareAlertTrigger,
    CustomerNotification, CustomerNotificationPreferences, FlightProductConfig,
)
from app.routers import admin_fare_alerts
from app.services import customer_fare_alert_service as fa
from app.services import flight_products_service as products

MANAGE = P.B2C_FLIGHT_PRODUCTS_MANAGE
VIEW = P.B2C_FLIGHT_PRODUCTS_VIEW


class Harness:
    def __init__(self, app, SessionLocal):
        self.app = app
        self.SessionLocal = SessionLocal
        self.client = TestClient(app, raise_server_exceptions=True)

    def as_admin(self, scopes):
        admin = types.SimpleNamespace(user_id=1, email="a@example.test",
                                      full_name="Admin", role=None, permissions=list(scopes))
        self.app.dependency_overrides[deps.get_current_user] = lambda: admin
        return admin

    def enable(self):
        with self.SessionLocal() as s:
            products.set_config(s, "fare_alerts", enabled=True)
            s.commit()

    def make_alert(self, target):
        with self.SessionLocal() as s:
            cid = 8001
            s.merge(Customer(customer_id=cid, customer_code="fac", full_name="T",
                             email="fac@example.test", mobile="9000080001"))
            s.flush()
            c = s.get(Customer, cid)
            a = fa.create(s, c, {
                "origin": "HYD", "destination": "DEL", "journey_type": "one_way",
                "departure_date": "2099-03-15", "cabin_class": "economy", "adults": 1,
                "track_mode": "exact", "flight_id": "6E707", "target_price_minor": target,
            })
            ref = a.alert_ref
            s.commit()
            return ref


@pytest.fixture()
def h():
    # A FILE-based SQLite (per-connection, like the Price Lock harness) so the
    # audit readiness check's own connection never disturbs the request session's
    # transaction — an in-memory StaticPool shares one connection and would.
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[
        Customer.__table__, FlightProductConfig.__table__,
        CustomerFareAlert.__table__, CustomerFareAlertObservation.__table__,
        CustomerFareAlertTrigger.__table__, CustomerEventNotification.__table__,
        CustomerNotification.__table__, CustomerNotificationPreferences.__table__,
        CustomerAdminAuditLog.__table__,
    ])
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    def _get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(admin_fare_alerts.router)
    app.dependency_overrides[get_db] = _get_db
    try:
        yield Harness(app, SessionLocal)
    finally:
        engine.dispose()
        os.unlink(path)


def test_monitor_requires_manage_scope(h):
    h.as_admin([VIEW])  # view only, not manage
    assert h.client.post("/api/admin/fare-alerts/monitor").status_code == 403


def test_monitor_runs_with_manage(h):
    h.as_admin([MANAGE])
    h.enable()
    r = h.client.post("/api/admin/fare-alerts/monitor")
    assert r.status_code == 200
    assert "batch_ref" in r.json() and r.json()["enabled"] is True


def test_monitor_bounded_param(h):
    h.as_admin([MANAGE])
    h.enable()
    assert h.client.post("/api/admin/fare-alerts/monitor?max_alerts=999").status_code == 422


def test_monitor_target_hit_end_to_end_and_audited(h):
    h.as_admin([MANAGE])
    h.enable()
    ref = h.make_alert(target=99999999)  # target above the demo fare -> target hit
    r = h.client.post("/api/admin/fare-alerts/monitor")
    assert r.status_code == 200
    body = r.json()
    assert body["target_hits"] == 1 and body["triggers"] == 1
    with h.SessionLocal() as s:
        a = s.query(CustomerFareAlert).filter_by(alert_ref=ref).one()
        assert a.status == "paused"  # auto-paused
        assert s.query(CustomerFareAlertTrigger).filter_by(alert_id=a.alert_id).count() == 1
        assert s.query(CustomerFareAlertObservation).filter_by(alert_id=a.alert_id).count() == 1
        audits = s.query(CustomerAdminAuditLog).all()
        assert any(x.action == "fare_alert.monitor_run" for x in audits)
