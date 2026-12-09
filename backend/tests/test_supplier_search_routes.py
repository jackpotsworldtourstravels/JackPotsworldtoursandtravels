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
# Selected-offer routes: fare rules, revalidation, ancillaries (SSR)
# --------------------------------------------------------------------------- #

HANDLE = "TRACE123|RESULT7"


def test_offer_routes_are_404_under_demo(client, monkeypatch):
    # These are live-supplier features; the demo provider serves no offer to ask
    # about, so each refuses cleanly (404) before touching any client.
    monkeypatch.setattr(app.config.settings, "flight_supplier", "demo")
    for path in ("/api/customer/flights/fare-rules",
                 "/api/customer/flights/revalidate",
                 "/api/customer/flights/ancillaries"):
        r = client.get(path, params={"offer_id": HANDLE})
        assert r.status_code == 404, path


def test_fare_rules_tbo_passthrough(client, monkeypatch):
    from app.services import flight_supplier_service as fss
    monkeypatch.setattr(app.config.settings, "flight_supplier", "tbo")
    monkeypatch.setattr(fss, "fare_rules", lambda oid: {"FareRuleDetail": "No changes within 24h."})
    r = client.get("/api/customer/flights/fare-rules", params={"offer_id": HANDLE})
    assert r.status_code == 200 and "FareRuleDetail" in r.json()


def test_revalidate_tbo_returns_quote_fields(client, monkeypatch):
    from app.services import tbo_flight_booking_service as tbo
    monkeypatch.setattr(app.config.settings, "flight_supplier", "tbo")
    opt = tbo.TBOFareOption(
        offer_handle=HANDLE, currency="INR", base_fare=5000.0, taxes=500.0, total=5500.0,
        is_lcc=True, is_refundable=True, is_price_changed=False,
        passport_required_at_book=False, passport_required_at_ticket=False,
        pan_required_at_book=True, gst_mandatory=False, last_ticket_date="2026-12-01T00:00:00",
    )
    monkeypatch.setattr(tbo, "fare_quote", lambda oid, shown_amount=None: opt)
    body = client.get("/api/customer/flights/revalidate", params={"offer_id": HANDLE}).json()
    assert body["total"] == 5500.0 and body["is_lcc"] is True
    assert body["pan_required_at_book"] is True


def test_revalidate_tbo_price_change_is_409(client, monkeypatch):
    from app.integrations.tbo.exceptions import TBOPriceChanged
    from app.services import tbo_flight_booking_service as tbo
    monkeypatch.setattr(app.config.settings, "flight_supplier", "tbo")

    def _boom(oid, shown_amount=None):
        raise TBOPriceChanged(oid, "5500", "6200", "INR")

    monkeypatch.setattr(tbo, "fare_quote", _boom)
    r = client.get("/api/customer/flights/revalidate",
                   params={"offer_id": HANDLE, "shown_amount": "5500"})
    assert r.status_code == 409


def test_ancillaries_tbo_returns_groups(client, monkeypatch):
    from app.services import flight_supplier_service as fss
    monkeypatch.setattr(app.config.settings, "flight_supplier", "tbo")
    monkeypatch.setattr(fss, "seat_map",
                        lambda oid: {"seats": [{"Code": "12A"}], "meals": [], "baggage": [],
                                     "unsupported": ["meals", "baggage"]})
    body = client.get("/api/customer/flights/ancillaries", params={"offer_id": HANDLE}).json()
    assert body["seats"] and set(body["unsupported"]) == {"meals", "baggage"}


# -- end-to-end through the MOCK client (no monkeypatching of the services, so
#    the client factory + mock booking-path methods are what answer) ----------
MOCK_HANDLE = "MOCK-TRACE-abc123|MOCK-3"


def test_revalidate_runs_end_to_end_under_mock(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    body = client.get("/api/customer/flights/revalidate", params={"offer_id": MOCK_HANDLE}).json()
    assert body["currency"] == "INR" and isinstance(body["total"], (int, float))
    assert body["offer_id"] == MOCK_HANDLE


def test_fare_rules_runs_end_to_end_under_mock(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    body = client.get("/api/customer/flights/fare-rules", params={"offer_id": MOCK_HANDLE}).json()
    assert "FareRules" in body and body["FareRules"][0]["FareRuleDetail"]


def test_ancillaries_runs_end_to_end_under_mock(client, monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    body = client.get("/api/customer/flights/ancillaries", params={"offer_id": MOCK_HANDLE}).json()
    assert body["seats"] and body["meals"] and body["baggage"]
    # SeatDynamic -> one segment -> rows -> seats carry a Code and availability.
    seats = body["seats"][0]["SegmentSeat"][0]["RowSeats"][0]["Seats"]
    assert seats[0]["Code"] and "AvailablityType" in seats[0]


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
