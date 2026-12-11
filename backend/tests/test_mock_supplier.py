"""The MOCK flight + hotel supplier, and supplier-API logging.

Nothing here touches a network, a credential or a real database: the mock
providers are credential-free by design, and the one persistence test uses an
in-memory SQLite table of its own. What is pinned:

  * FLIGHT_SUPPLIER=mock / HOTEL_SUPPLIER=mock return results through the SAME
    adapter mapper the live TBO path uses — shape, determinism, currency.
  * Mock results are clearly MARKED (provider="mock", per-row ``mock=True``) so
    nothing is mistaken for real supplier inventory.
  * Validation still bites (a flight needs a route; a hotel search needs a
    destination), and the catalogue/demo defaults are untouched.
  * The static-content mapper invents nothing: a hotel with no content keeps its
    code as a name and shows no images.
  * supplier_log_service writes a sanitized row when handed a session, and
    emits a log line (no credential) otherwise.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.config
from app.integrations.tbo_hotel import mapper as hmap
from app.services import flight_supplier_service as fss
from app.services import hotel_supplier_service as hss
from app.services import supplier_log_service


# --------------------------------------------------------------------------- #
# Flights
# --------------------------------------------------------------------------- #

def test_mock_selection_flow_round_trips_search_to_ssr(monkeypatch):
    """End to end under the mock: a search result's offer handle re-prices
    (FareQuote) and returns seats/meals/baggage (SSR) through the same services
    the live TBO path uses — no credentials, no network."""
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    env = fss.search_flights({"from": "HYD", "to": "DEL", "date": "2026-12-20", "adults": 1})
    assert env["provider"] == "mock" and env["results"]
    handle = env["results"][0]["flight_key"]
    assert "|" in handle                                    # a real offer handle

    quote = fss.revalidate_offer(handle)                    # FareQuote via the mock
    assert quote.fare.offered_fare is not None and quote.fare.currency == "INR"

    ssr = fss.seat_map(handle)                              # SSR via the mock
    assert ssr["seats"] and ssr["meals"] and ssr["baggage"]
    seats = ssr["seats"][0]["SegmentSeat"][0]["RowSeats"][0]["Seats"]
    assert seats and seats[0]["Code"]

    rules = fss.fare_rules(handle)
    assert rules["FareRules"][0]["FareRuleDetail"]


def test_flight_active_provider_recognises_mock(monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    assert fss.active_provider() == "mock"
    monkeypatch.setattr(app.config.settings, "flight_supplier", "nonsense")
    assert fss.active_provider() == "demo"  # unknown -> safe default


def test_flight_mock_search_maps_through_the_real_adapter(monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    env = fss.search_flights({"from": "HYD", "to": "DEL", "date": "2026-12-20", "adults": "2"})
    assert env["provider"] == "mock" and env["currency"] == "INR"
    assert len(env["results"]) == 6
    row = env["results"][0]
    # The shape the results grid reads, produced by the real tbo mapper.
    for key in ("flightNumber", "airline", "origin", "destination", "departure",
                "arrival", "durationMinutes", "stops", "total", "currency"):
        assert key in row
    assert row["origin"]["city"] == "Hyderabad" and row["destination"]["city"] == "Delhi"
    assert row["total"] and row["currency"] == "INR"
    # Clearly marked as mock on every row.
    assert all(r["mock"] is True and r["supplier"] == "mock" for r in env["results"])
    # A mix of non-stop and connecting options, like a real board.
    assert {r["stops"] for r in env["results"]} >= {0, 1}


def test_flight_mock_is_deterministic(monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    a = fss.search_flights({"from": "HYD", "to": "DEL", "date": "2026-12-20"})
    b = fss.search_flights({"from": "HYD", "to": "DEL", "date": "2026-12-20"})
    assert [r["flightNumber"] for r in a["results"]] == [r["flightNumber"] for r in b["results"]]
    # A different route yields a different board.
    c = fss.search_flights({"from": "BOM", "to": "GOI", "date": "2026-12-20"})
    assert [r["total"] for r in a["results"]] != [r["total"] for r in c["results"]]


def test_flight_mock_requires_a_route(monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    with pytest.raises(ValueError):
        fss.search_flights({"from": "HYD"})  # no destination/date


def test_flight_demo_default_is_untouched(monkeypatch):
    monkeypatch.setattr(app.config.settings, "flight_supplier", "demo")
    env = fss.search_flights({"from": "HYD", "to": "DEL", "date": "2026-12-20"})
    assert env["provider"] == "demo" and env["results"] == []


# --------------------------------------------------------------------------- #
# Hotels
# --------------------------------------------------------------------------- #

def test_hotel_active_provider_recognises_mock(monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    assert hss.active_provider() == "mock"
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "nonsense")
    assert hss.active_provider() == "catalogue"


def test_hotel_catalogue_default_returns_empty_envelope(monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "catalogue")
    env = hss.search_site_hotels({"destination": "Hyderabad"})
    assert env["provider"] == "catalogue" and env["results"] == []


def test_hotel_mock_search_shape_and_marking(monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    env = hss.search_site_hotels({
        "destination": "Hyderabad", "check_in": "2026-12-20",
        "check_out": "2026-12-22", "adults": "2", "rooms": "1",
    })
    assert env["provider"] == "mock" and env["currency"] == "INR"
    assert len(env["results"]) == 6
    h = env["results"][0]
    for key in ("id", "name", "stars", "location", "pricePerNight", "amenities",
                "meal_plans", "free_cancellation", "rooms", "source"):
        assert key in h
    assert h["source"] == "mock" and h["mock"] is True
    assert "Hyderabad" in h["location"]
    assert h["pricePerNight"] and h["pricePerNight"] > 0
    assert 1 <= h["stars"] <= 5
    assert len(h["rooms"]) >= 2 and h["rooms"][0]["booking_code"]
    # Per-night price = cheapest room total / nights (2 nights here).
    cheapest = min(r["total"] for r in h["rooms"])
    assert h["pricePerNight"] == round(cheapest / 2, 2)


def test_hotel_mock_invents_no_images(monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    env = hss.search_site_hotels({
        "destination": "Goa", "check_in": "2026-12-20", "check_out": "2026-12-21",
    })
    # No fabricated photos of real hotels — the UI shows its own fallback.
    assert all(h["provider_images"] == [] and h["image"] is None for h in env["results"])


def test_hotel_mock_requires_a_destination(monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    with pytest.raises(ValueError):
        hss.search_site_hotels({"check_in": "2026-12-20", "check_out": "2026-12-22"})


# --------------------------------------------------------------------------- #
# Static-content mapper — invents nothing
# --------------------------------------------------------------------------- #

def test_static_content_parses_and_maps():
    payload = {"HotelDetails": [{
        "HotelCode": "H1", "HotelName": "Seaside Grand", "HotelRating": "FourStar",
        "Address": "1 Beach Rd, Panaji", "CityName": "Goa",
        "Images": ["https://img/1.jpg", "https://img/2.jpg"],
        "HotelFacilities": ["Pool", "Wi-Fi"],
    }]}
    content = hmap.static_content(payload)
    assert content["H1"]["name"] == "Seaside Grand"
    assert content["H1"]["stars"] == 4
    assert content["H1"]["images"] == ["https://img/1.jpg", "https://img/2.jpg"]
    assert content["H1"]["amenities"] == ["Pool", "Wi-Fi"]


def test_result_mapping_without_content_falls_back_not_invents():
    # Build a TBO hotel option from raw, with NO static content for it.
    raw = {"HotelResult": [{
        "HotelCode": "9001", "Currency": "INR",
        "Rooms": [{"BookingCode": "BC-1", "Name": ["Deluxe"], "MealType": "Breakfast",
                   "IsRefundable": True, "TotalFare": 6000.0, "TotalTax": 600.0,
                   "BasePrice": 5400.0, "NetAmount": 6000.0, "CancelPolicies": []}],
    }]}
    from app.integrations.tbo_hotel import schemas as hsch

    option = hsch.parse_search(raw)[0]
    result = hmap.option_to_search_result(option, None, nights=1, provider="tbo")
    # Missing content -> name is the code (never a fabricated hotel name), no images.
    assert result["name"] == "Hotel 9001"
    assert result["provider_images"] == [] and result["amenities"] == []
    # Price and rooms still come from TBO's own numbers.
    assert result["pricePerNight"] == 6000.0 and result["free_cancellation"] is True


# --------------------------------------------------------------------------- #
# Supplier-API logging
# --------------------------------------------------------------------------- #

def _log_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    from app.models_supplier_log import Base as LogBase, SupplierApiCall

    LogBase.metadata.create_all(engine)
    return sessionmaker(bind=engine)(), SupplierApiCall


def test_supplier_log_writes_a_sanitized_row_when_given_a_session(monkeypatch):
    session, SupplierApiCall = _log_session()
    # Even if a caller hands over a string containing the TBO password, it is
    # stripped before storage.
    monkeypatch.setattr(app.config.settings, "tbo_password", "s3cret")
    supplier_log_service.record(
        supplier="tbo", operation="/Search", status="200", duration_ms=42,
        correlation_id="trace-1", detail="failed with s3cret in the body", db=session,
    )
    rows = session.execute(select(SupplierApiCall)).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.supplier == "tbo" and row.operation == "/Search" and row.status == "200"
    assert row.duration_ms == 42 and row.correlation_id == "trace-1"
    assert "s3cret" not in (row.detail or "")  # sanitized


def test_supplier_log_without_session_is_log_only_in_tests(monkeypatch):
    # Not deployed + no session -> no DB write attempted (and so no stray
    # connection). The call must simply return without raising.
    monkeypatch.setattr(app.config.settings, "deployed", False)
    supplier_log_service.record(supplier="mock", operation="/Search", status="200")
# --------------------------------------------------------------------------- #
# Deploy guard: the credential-free mock suppliers are forbidden when
# DEPLOYED=true -- at startup (Settings validator) AND at runtime
# (active_provider), case-insensitively and whitespace-normalised.
# --------------------------------------------------------------------------- #

def test_flight_mock_allowed_when_not_deployed(monkeypatch):
    monkeypatch.setattr(app.config.settings, "deployed", False)
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    assert fss.active_provider() == "mock"


def test_hotel_mock_allowed_when_not_deployed(monkeypatch):
    monkeypatch.setattr(app.config.settings, "deployed", False)
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    assert hss.active_provider() == "mock"


def test_flight_mock_refused_at_runtime_when_deployed(monkeypatch):
    # req 8: cannot be bypassed by mutating the provider after startup.
    monkeypatch.setattr(app.config.settings, "deployed", True)
    monkeypatch.setattr(app.config.settings, "flight_supplier", "mock")
    with pytest.raises(RuntimeError, match="FLIGHT_SUPPLIER=mock"):
        fss.active_provider()


def test_hotel_mock_refused_at_runtime_when_deployed(monkeypatch):
    monkeypatch.setattr(app.config.settings, "deployed", True)
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    with pytest.raises(RuntimeError, match="HOTEL_SUPPLIER=mock"):
        hss.active_provider()


def test_startup_rejects_flight_mock_when_deployed():
    with pytest.raises(ValidationError):
        app.config.Settings(_env_file=None, deployed=True, flight_supplier="mock")


def test_startup_rejects_hotel_mock_when_deployed():
    with pytest.raises(ValidationError):
        app.config.Settings(_env_file=None, deployed=True, hotel_supplier="mock")


def test_startup_allows_real_providers_when_deployed():
    s = app.config.Settings(_env_file=None, deployed=True)
    assert s.flight_supplier == "demo" and s.hotel_supplier == "catalogue"
    # real providers boot cleanly on a deployed host (no raise)
    app.config.Settings(_env_file=None, deployed=True, flight_supplier="tbo",
                        hotel_supplier="tbo")


def test_non_deployed_mock_settings_construct_ok():
    s = app.config.Settings(_env_file=None, deployed=False,
                            flight_supplier="mock", hotel_supplier="mock")
    assert s.flight_supplier == "mock" and s.hotel_supplier == "mock"


# --- case-insensitive / whitespace normalisation -------------------------- #

def test_startup_rejects_uppercase_mock_when_deployed():
    with pytest.raises(ValidationError):
        app.config.Settings(_env_file=None, deployed=True, flight_supplier="MOCK")


def test_startup_rejects_whitespace_mock_when_deployed():
    with pytest.raises(ValidationError):
        app.config.Settings(_env_file=None, deployed=True, hotel_supplier="  mock  ")


def test_runtime_rejects_mixedcase_mock_when_deployed(monkeypatch):
    monkeypatch.setattr(app.config.settings, "deployed", True)
    monkeypatch.setattr(app.config.settings, "flight_supplier", "MoCk")
    with pytest.raises(RuntimeError, match="FLIGHT_SUPPLIER=mock"):
        fss.active_provider()


def test_runtime_rejects_whitespace_mock_when_deployed(monkeypatch):
    monkeypatch.setattr(app.config.settings, "deployed", True)
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "  mock ")
    with pytest.raises(RuntimeError, match="HOTEL_SUPPLIER=mock"):
        hss.active_provider()
