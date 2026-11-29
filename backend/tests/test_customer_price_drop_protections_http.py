"""Customer Price Drop Protections router — Increment 5 HTTP tests.

Covers the customer-facing REST endpoints ONLY:
  - GET  /eligibility   (requires auth, booking must exist)
  - GET  /quote         (public)
  - GET  /terms         (public)
  - POST /              (purchase — idempotent, ownership enforced)
  - GET  /              (list — ownership scoped)
  - GET  /{ref}         (get — ownership enforced)
  - POST /{ref}/cancel  (cancel — ownership enforced)

Ownership enforcement: a customer can only see/act on their own protections.
No real supplier or payment is ever called. The database is SQLite in memory.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.customer_deps import get_current_customer
from app.auth.rate_limit import limiter
from app.config import settings
from app.database.session import get_db
from app.models_customer import (
    Base,
    Customer,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerEventNotification,
    CustomerHotelBooking,
    CustomerHotelBookingPayment,
    CustomerNotification,
    CustomerNotificationPreferences,
    CustomerPackageBooking,
    CustomerPackageBookingPayment,
    CustomerPaymentStatus,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
    CustomerAdminAuditLog,
    FlightProductConfig,
)
from app.routers import customer_price_drop_protections
from app.services import flight_supplier_service as supplier
from tests.conftest import _next_id, make_booking, make_payment


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
def _tables():
    return [
        Customer.__table__, CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerRefundAttempt.__table__, CustomerAdminAuditLog.__table__,
        CustomerPriceDropProtection.__table__, CustomerPriceDropMonitorRun.__table__,
        CustomerPriceDropClaim.__table__, FlightProductConfig.__table__,
        CustomerNotification.__table__,
        CustomerNotificationPreferences.__table__,
        CustomerEventNotification.__table__,
    ]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture()
def db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=_tables())
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def customer_a(db):
    c = Customer(customer_id=_next_id(), customer_code="CUST-PD-A",
                 full_name="Alice PriceDrop", email="alice@example.test", mobile="9000000001")
    db.add(c); db.flush()
    return c


@pytest.fixture()
def customer_b(db):
    c = Customer(customer_id=_next_id(), customer_code="CUST-PD-B",
                 full_name="Bob Other", email="bob@example.test", mobile="9000000002")
    db.add(c); db.flush()
    return c


@pytest.fixture()
def booking_a(db, customer_a):
    b = make_booking(db, customer_a, ref="JPH-PD-HTTP-A1", total="10000.00", status="confirmed")
    make_payment(db, b, amount="10000.00", status=CustomerPaymentStatus.CAPTURED.value,
                 provider="trustbrick", order_id="o_A1", payment_id="p_A1")
    return b


@pytest.fixture()
def booking_b(db, customer_b):
    b = make_booking(db, customer_b, ref="JPH-PD-HTTP-B1", total="8000.00", status="confirmed")
    make_payment(db, b, amount="8000.00", status=CustomerPaymentStatus.CAPTURED.value,
                 provider="trustbrick", order_id="o_B1", payment_id="p_B1")
    return b


@pytest.fixture(autouse=True)
def _demo_mode(monkeypatch):
    monkeypatch.setattr(supplier, "active_provider", lambda: "demo")
    monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: False)


def _enable_product(db):
    cfg = FlightProductConfig(product_code="price_drop", enabled=True, settings=None)
    db.add(cfg); db.flush()
    return cfg


# ---------------------------------------------------------------------------
# Client factory — the customer identity is set per test
# ---------------------------------------------------------------------------
_current_customer = None

def _make_client(db, customer):
    global _current_customer
    _current_customer = customer
    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(customer_price_drop_protections.router)

    def _db():
        yield db
    def _cust():
        return _current_customer

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_customer] = _cust
    return TestClient(app)


# ===========================================================================
# TESTS
# ===========================================================================

class TestQuoteAndTerms:
    def test_quote_returns_settings(self, db, customer_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        r = c.get("/api/customer/price-drop-protections/quote")
        assert r.status_code == 200
        data = r.json()
        assert "fee_minor" in data or "purchase_fee_minor" in data

    def test_terms_returns_list(self, db, customer_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        r = c.get("/api/customer/price-drop-protections/terms")
        assert r.status_code == 200
        data = r.json()
        assert "terms" in data
        assert isinstance(data["terms"], list)
        assert "version" in data


class TestEligibility:
    def test_eligibility_nonexistent_booking_returns_ineligible(self, db, customer_a, booking_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        r = c.get("/api/customer/price-drop-protections/eligibility", params={"booking_ref": "NONEXISTENT"})
        assert r.status_code == 200
        assert r.json()["eligible"] is False

    def test_eligibility_valid_booking(self, db, customer_a, booking_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        r = c.get("/api/customer/price-drop-protections/eligibility",
                   params={"booking_ref": booking_a.booking_ref})
        assert r.status_code == 200


class TestPurchase:
    def test_purchase_creates_protection(self, db, customer_a, booking_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        r = c.post("/api/customer/price-drop-protections",
                    json={"booking_ref": booking_a.booking_ref, "idempotency_key": "idem-1", "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        assert r.status_code == 201
        data = r.json()
        assert "protection_ref" in data
        assert data["booking_ref"] == booking_a.booking_ref
        assert data["status"] in ("active", "pending")
        assert data["mode"] == "demo"

    def test_purchase_idempotent(self, db, customer_a, booking_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        r1 = c.post("/api/customer/price-drop-protections",
                     json={"booking_ref": booking_a.booking_ref, "idempotency_key": "idem-dup", "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        r2 = c.post("/api/customer/price-drop-protections",
                     json={"booking_ref": booking_a.booking_ref, "idempotency_key": "idem-dup", "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        assert r1.status_code == 201
        assert r2.status_code in (200, 201, 409)
        if r2.status_code in (200, 201):
            assert r1.json()["protection_ref"] == r2.json()["protection_ref"]


class TestListAndGet:
    def test_list_returns_own_protections(self, db, customer_a, customer_b, booking_a, booking_b):
        _enable_product(db)
        # Customer A purchases
        ca = _make_client(db, customer_a)
        ra = ca.post("/api/customer/price-drop-protections",
                     json={"booking_ref": booking_a.booking_ref, "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        assert ra.status_code == 201
        ref_a = ra.json()["protection_ref"]

        # Customer B purchases
        cb = _make_client(db, customer_b)
        rb = cb.post("/api/customer/price-drop-protections",
                     json={"booking_ref": booking_b.booking_ref, "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        assert rb.status_code == 201

        # Customer A sees only their own
        ca2 = _make_client(db, customer_a)
        r = ca2.get("/api/customer/price-drop-protections")
        assert r.status_code == 200
        items = r.json()["items"]
        refs = [i["protection_ref"] for i in items]
        assert ref_a in refs
        assert all(i["booking_ref"] != booking_b.booking_ref for i in items)

    def test_get_own_protection(self, db, customer_a, booking_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        rp = c.post("/api/customer/price-drop-protections",
                     json={"booking_ref": booking_a.booking_ref, "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        ref = rp.json()["protection_ref"]
        r = c.get(f"/api/customer/price-drop-protections/{ref}")
        assert r.status_code == 200
        assert r.json()["protection_ref"] == ref

    def test_get_other_customers_protection_returns_404(self, db, customer_a, customer_b, booking_a):
        _enable_product(db)
        ca = _make_client(db, customer_a)
        rp = ca.post("/api/customer/price-drop-protections",
                      json={"booking_ref": booking_a.booking_ref, "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        ref = rp.json()["protection_ref"]

        # Customer B tries to access A's protection
        cb = _make_client(db, customer_b)
        r = cb.get(f"/api/customer/price-drop-protections/{ref}")
        assert r.status_code == 404


class TestCancel:
    def test_cancel_own_protection(self, db, customer_a, booking_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        rp = c.post("/api/customer/price-drop-protections",
                     json={"booking_ref": booking_a.booking_ref, "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        ref = rp.json()["protection_ref"]
        r = c.post(f"/api/customer/price-drop-protections/{ref}/cancel")
        assert r.status_code == 200
        assert r.json()["status"] == "cancelled"

    def test_cancel_other_customers_protection_returns_404(self, db, customer_a, customer_b, booking_a):
        _enable_product(db)
        ca = _make_client(db, customer_a)
        rp = ca.post("/api/customer/price-drop-protections",
                      json={"booking_ref": booking_a.booking_ref, "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        ref = rp.json()["protection_ref"]

        cb = _make_client(db, customer_b)
        r = cb.post(f"/api/customer/price-drop-protections/{ref}/cancel")
        assert r.status_code == 404

    def test_cancel_nonexistent_returns_404(self, db, customer_a):
        c = _make_client(db, customer_a)
        r = c.post("/api/customer/price-drop-protections/FAKE-REF/cancel")
        assert r.status_code == 404


class TestDemoExclusion:
    """Demo protections do not expose real financial data."""
    def test_demo_purchase_is_labelled_demo(self, db, customer_a, booking_a):
        _enable_product(db)
        c = _make_client(db, customer_a)
        r = c.post("/api/customer/price-drop-protections",
                    json={"booking_ref": booking_a.booking_ref, "fare_minor": 1000000, "route_from": "BOM", "route_to": "DEL"})
        assert r.status_code == 201
        assert r.json()["mode"] == "demo"
