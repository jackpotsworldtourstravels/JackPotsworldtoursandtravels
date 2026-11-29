"""Customer Special Fares endpoints over HTTP — /api/customer/special-fares.

Isolated SQLite + TestClient. Auth is overridden to a stub customer (the auth
layer itself is tested elsewhere); these tests pin the endpoint contract: honest
category listing, per-passenger eligibility, server-authoritative quotes, and
fail-closed errors. No real supplier/payment.
"""
from __future__ import annotations

import datetime as dt

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Base, CustomerBooking, CustomerBookingPassenger, FlightProductConfig
from app.routers import customer_special_fares as rtr


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[
        FlightProductConfig.__table__, CustomerBooking.__table__, CustomerBookingPassenger.__table__,
    ])
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    s = Session()
    s.add(FlightProductConfig(product_code="special_fares", enabled=True, settings={"categories": {
        "student": {"enabled": True, "min_age": 12, "max_age": 30, "demo_discount_pct": 15},
        "senior": {"enabled": True, "min_age": 60, "demo_discount_pct": 20},
        "corporate": {"enabled": True},
        "promotional": {"enabled": True, "demo_discount_pct": 10},
    }}))
    s.commit()
    s.close()

    def _db():
        g = Session()
        try:
            yield g
        finally:
            g.close()

    app = FastAPI()
    app.include_router(rtr.router)
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_customer] = lambda: object()
    yield TestClient(app, raise_server_exceptions=False)
    engine.dispose()


def _dob(age):
    return (dt.date.today() - dt.timedelta(days=age * 365 + 10)).isoformat()


def test_categories_lists_available_only(client):
    r = client.get("/api/customer/special-fares/categories")
    assert r.status_code == 200
    body = r.json()
    avail = {c["category"] for c in body["categories"] if c["available"]}
    assert avail == {"student", "senior", "promotional"}      # corporate unsupported in demo
    assert body["mode"] == "demo"


def test_eligibility_eligible(client):
    r = client.post("/api/customer/special-fares/eligibility",
                    json={"category": "senior", "passenger": {"date_of_birth": _dob(65)}})
    assert r.status_code == 200 and r.json()["eligible"] is True


def test_eligibility_ineligible(client):
    r = client.post("/api/customer/special-fares/eligibility",
                    json={"category": "senior", "passenger": {"date_of_birth": _dob(40)}})
    assert r.status_code == 200 and r.json()["eligible"] is False


def test_eligibility_unknown_category(client):
    r = client.post("/api/customer/special-fares/eligibility",
                    json={"category": "armed_forces", "passenger": {"date_of_birth": _dob(40)}})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "unknown_category"


def test_quote_ok(client):
    r = client.post("/api/customer/special-fares/quote",
                    json={"category": "senior", "passenger": {"date_of_birth": _dob(65)},
                          "regular_price_minor": 100000})
    assert r.status_code == 200
    body = r.json()
    assert body["special_price_minor"] == 80000 and body["demo"] is True


def test_quote_ineligible_409(client):
    r = client.post("/api/customer/special-fares/quote",
                    json={"category": "student", "passenger": {"date_of_birth": _dob(50)},
                          "regular_price_minor": 100000})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_eligible"


def test_quote_corporate_no_special_fare(client):
    r = client.post("/api/customer/special-fares/quote",
                    json={"category": "corporate", "passenger": {"date_of_birth": _dob(40)},
                          "regular_price_minor": 100000})
    assert r.status_code == 409 and r.json()["detail"]["code"] in ("not_eligible", "no_special_fare")
