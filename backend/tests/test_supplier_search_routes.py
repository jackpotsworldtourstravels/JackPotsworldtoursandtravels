"""HTTP-level tests for the customer supplier-search routes.

    GET /api/customer/suppliers         which provider serves each product
    GET /api/customer/flights/search    flight search via the active supplier
    GET /api/customer/hotels/search     hotel search via the active supplier

Real FastAPI routing over the two customer routers; the service-availability
registry gate is stubbed (it is exercised elsewhere) and no database, supplier
or credential is touched. What is pinned:

  * /suppliers reports the active provider names (and only names).
  * mock mode returns real-shaped results, clearly marked ``provider=mock``.
  * the demo/catalogue defaults return their empty envelopes unchanged.
  * a TBO selection with no credentials fails with 503 (not a 500), and a
    missing destination is a clean 400 — the supplier failure modes are mapped
    onto HTTP, never leaked as a stack trace.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.config
from app.database.session import get_db
from app.routers import customer_bookings, customer_hotel_bookings
from app.services import customer_hotel_catalog_service as catalog


@pytest.fixture()
def client(monkeypatch):
    # The service-registry gate is tested on its own; here it is a no-op so the
    # search routes can be exercised without seeding the registry table.
    monkeypatch.setattr(
        "app.services.service_registry_service.assert_available",
        lambda db, code: None,
    )
    api = FastAPI()
    api.include_router(customer_bookings.router)
    api.include_router(customer_hotel_bookings.router)
    api.dependency_overrides[get_db] = lambda: None
    return TestClient(api)


# --------------------------------------------------------------------------- #
# /suppliers
# --------------------------------------------------------------------------- #

def test_suppliers_reports_active_providers(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "catalogue")
    body = client.get("/api/customer/suppliers").json()
    assert body == {"flights": "mock", "hotels": "catalogue"}


# --------------------------------------------------------------------------- #
# Flights
# --------------------------------------------------------------------------- #

def test_flight_search_mock_returns_marked_results(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    r = client.get("/api/customer/flights/search",
                   params={"from": "HYD", "to": "DEL", "date": "2026-12-20", "adults": 2})
    assert r.status_code == 200
    body = r.json()
    assert body["provider"] == "mock" and len(body["results"]) == 6
    assert all(row["mock"] is True for row in body["results"])


def test_flight_search_demo_is_empty_envelope(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "demo")
    body = client.get("/api/customer/flights/search",
                      params={"from": "HYD", "to": "DEL", "date": "2026-12-20"}).json()
    assert body["provider"] == "demo" and body["results"] == []


def test_flight_search_tbo_without_credentials_is_503(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "tbo")
    monkeypatch.setattr(app.config.settings, "tbo_client_id", None)
    monkeypatch.setattr(app.config.settings, "tbo_username", None)
    monkeypatch.setattr(app.config.settings, "tbo_password", None)
    monkeypatch.setattr(app.config.settings, "tbo_end_user_ip", None)
    r = client.get("/api/customer/flights/search",
                   params={"from": "HYD", "to": "DEL", "date": "2026-12-20"})
    assert r.status_code == 503


def test_flight_search_missing_route_is_400(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    r = client.get("/api/customer/flights/search", params={"from": "HYD"})
    assert r.status_code == 400


# --------------------------------------------------------------------------- #
# Hotels
# --------------------------------------------------------------------------- #

def test_hotel_search_mock_returns_marked_results(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    r = client.get("/api/customer/hotels/search",
                   params={"destination": "Hyderabad", "check_in": "2026-12-20",
                           "check_out": "2026-12-22", "adults": 2, "rooms": 1})
    assert r.status_code == 200
    body = r.json()
    assert body["provider"] == "mock" and len(body["results"]) == 6
    h = body["results"][0]
    assert h["source"] == "mock" and h["mock"] is True and h["pricePerNight"] > 0


def test_hotel_search_mock_missing_destination_is_400(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    r = client.get("/api/customer/hotels/search",
                   params={"check_in": "2026-12-20", "check_out": "2026-12-22"})
    assert r.status_code == 400


def test_hotel_search_catalogue_default_serves_catalogue_rows(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "catalogue")
    # The catalogue branch reads the DB; stub it so the route is tested without
    # a seeded hotel table (the catalogue service has its own tests).
    monkeypatch.setattr(catalog, "list_hotels", lambda db: [])
    body = client.get("/api/customer/hotels/search", params={"destination": "Goa"}).json()
    assert body["provider"] == "catalogue" and body["results"] == []
