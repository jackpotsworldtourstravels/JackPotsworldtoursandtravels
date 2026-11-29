"""Phase 4 — flexible-date / fare-calendar orchestration.

Drives ``flight_fare_calendar_service`` with a MOCKED supplier (no network, no
real fares) and checks the contract the feature exists to keep:

* demo / unconfigured supplier -> ``supported: false`` with the honest message;
* each date priced only from ITS OWN returned fares (never copied across dates);
* the cheapest date is the real minimum, chosen only among dates that returned a
  fare; empty and failed dates are honest (``no_flights`` / ``error`` / ``timeout``)
  and set ``partial``;
* past dates and an earlier return date are rejected;
* a short cache avoids duplicate supplier calls and expires;
* the HTTP endpoint surfaces the gated state and, with a mocked supplier, the
  real calendar.
"""
from __future__ import annotations

import datetime as dt

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database.session import get_db
from app.routers import customer_bookings
from app.services import flight_fare_calendar_service as cal
from app.services import service_registry_service

TODAY = dt.date(2099, 1, 1)
CENTER = dt.date(2099, 1, 13)


def _offer(total, airline="Air India", ref="off", dep="05:30"):
    return {
        "total": total, "fare": total - 400, "currency": "INR", "airline": airline,
        "flightNumber": "AI1806", "departure": dep, "arrival": "07:30",
        "durationMinutes": 120, "stops": 0, "baggage": {"cabin": 1, "checkIn": 1},
        "flight_key": ref,
    }


def _mock(per_date):
    """A supplier whose each-date result is per_date(date_iso); an Exception value
    is raised to model a timeout/API error. Records the dates it was asked for."""
    seen = []

    def fn(params):
        d = params["date"]
        seen.append(d)
        v = per_date(d)
        if isinstance(v, Exception):
            raise v
        return {"currency": "INR", "results": v}

    fn.seen = seen
    return fn


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(cal, "capability", lambda: {"supported": True, "provider": "duffel", "reason": None})


# --- gating -----------------------------------------------------------------
def test_demo_is_gated_with_the_honest_message(monkeypatch):
    monkeypatch.setattr(cal.supplier, "duffel_available", lambda: False)
    monkeypatch.setattr(cal.supplier, "tbo_available", lambda: False)
    monkeypatch.setattr(cal.supplier, "active_provider", lambda: cal.supplier.DEMO)
    res = cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, today=TODAY,
                            search_fn=lambda p: {"results": [_offer(5000)]}, cache=cal.TTLCache())
    assert res["supported"] is False
    assert res["message"] == cal.GATED_MESSAGE
    assert res["reason"] == "demo_supplier"
    assert res["dates"] == []


def test_capability_true_only_for_a_configured_live_supplier(monkeypatch):
    monkeypatch.setattr(cal.supplier, "duffel_available", lambda: True)
    monkeypatch.setattr(cal.supplier, "tbo_available", lambda: False)
    monkeypatch.setattr(cal.supplier, "active_provider", lambda: "duffel")
    assert cal.capability()["supported"] is True


# --- actual fares, never copied --------------------------------------------
def test_each_date_priced_from_its_own_fares(live):
    fn = _mock(lambda d: [_offer(5000 + int(d[-2:]), ref=f"off-{d}")])
    res = cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, span_days=2,
                            today=TODAY, search_fn=fn, cache=cal.TTLCache())
    assert res["supported"] is True
    prices = [e["lowest"]["price"] for e in res["dates"]]
    assert len(set(prices)) == 5                      # 5 dates, all distinct -> no copying
    assert all(e["lowest"]["offer_reference"].startswith("off-") for e in res["dates"])  # supplier ref kept


def test_cheapest_date_is_the_actual_minimum(live):
    per = lambda d: [_offer(4200 if d == "2099-01-11" else 6000, ref=d)]
    res = cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, span_days=3,
                            today=TODAY, search_fn=_mock(per), cache=cal.TTLCache())
    assert res["cheapest_date"] == "2099-01-11"
    assert sum(1 for e in res["dates"] if e["is_cheapest"]) == 1


# --- partial / empty / errors ----------------------------------------------
def test_empty_and_failed_dates_are_honest_and_mark_partial(live):
    def per(d):
        if d == "2099-01-12":
            return []                       # supplier returned nothing
        if d == "2099-01-13":
            return TimeoutError("slow")     # a timeout
        return [_offer(5000, ref=d)]
    res = cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, span_days=1,
                            today=TODAY, search_fn=_mock(per), cache=cal.TTLCache())
    by = {e["date"]: e for e in res["dates"]}
    assert by["2099-01-12"]["status"] == "no_flights" and by["2099-01-12"]["available"] is False
    assert by["2099-01-12"]["lowest"] is None
    assert by["2099-01-13"]["status"] == "timeout" and res["partial"] is True
    assert res["cheapest_date"] == "2099-01-14"       # only the one priced date


# --- validation -------------------------------------------------------------
def test_past_departure_is_rejected(live):
    with pytest.raises(ValueError):
        cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=dt.date(2000, 1, 1),
                          today=TODAY, search_fn=_mock(lambda d: []), cache=cal.TTLCache())


def test_return_before_departure_is_rejected(live):
    with pytest.raises(ValueError):
        cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, trip_type="round_trip",
                          return_date=dt.date(2099, 1, 5), today=TODAY,
                          search_fn=_mock(lambda d: []), cache=cal.TTLCache())


def test_missing_route_is_rejected(live):
    with pytest.raises(ValueError):
        cal.fare_calendar({"from": "HYD"}, center_date=CENTER, today=TODAY,
                          search_fn=_mock(lambda d: []), cache=cal.TTLCache())


# --- caching ----------------------------------------------------------------
def test_cache_avoids_duplicate_supplier_calls(live):
    fn = _mock(lambda d: [_offer(5000)])
    c = cal.TTLCache()
    cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, span_days=2,
                      today=TODAY, search_fn=fn, cache=c)
    n = len(fn.seen)
    cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, span_days=2,
                      today=TODAY, search_fn=fn, cache=c)
    assert len(fn.seen) == n                           # second run fully cached


def test_cache_expires_after_ttl(live):
    t = [1000.0]
    c = cal.TTLCache(ttl=100, clock=lambda: t[0])
    fn = _mock(lambda d: [_offer(5000)])
    cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, span_days=1,
                      today=TODAY, search_fn=fn, cache=c)
    n = len(fn.seen)
    t[0] += 500                                        # past the TTL
    cal.fare_calendar({"from": "HYD", "to": "DEL"}, center_date=CENTER, span_days=1,
                      today=TODAY, search_fn=fn, cache=c)
    assert len(fn.seen) > n


# --- HTTP -------------------------------------------------------------------
def _client(monkeypatch):
    monkeypatch.setattr(service_registry_service, "assert_available", lambda db, code: None)
    app = FastAPI()
    app.include_router(customer_bookings.router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app, raise_server_exceptions=False)


def test_http_demo_is_gated(monkeypatch):
    monkeypatch.setattr(cal.supplier, "duffel_available", lambda: False)
    monkeypatch.setattr(cal.supplier, "tbo_available", lambda: False)
    monkeypatch.setattr(cal.supplier, "active_provider", lambda: cal.supplier.DEMO)
    r = _client(monkeypatch).get("/api/customer/flights/fare-calendar",
                                 params={"from": "HYD", "to": "DEL", "date": "2099-01-13"})
    assert r.status_code == 200
    assert r.json()["supported"] is False
    assert r.json()["message"] == cal.GATED_MESSAGE


def test_http_supported_with_mocked_supplier(monkeypatch):
    monkeypatch.setattr(cal, "capability", lambda: {"supported": True, "provider": "duffel", "reason": None})
    monkeypatch.setattr(cal, "_DEFAULT_CACHE", cal.TTLCache())
    monkeypatch.setattr(cal.supplier, "search_flights",
                        _mock(lambda d: [_offer(5000 + int(d[-2:]), ref=f"off-{d}")]))
    r = _client(monkeypatch).get("/api/customer/flights/fare-calendar",
                                 params={"from": "HYD", "to": "DEL", "date": "2099-01-13", "span": "2"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["supported"] is True and b["cheapest_date"] is not None
    assert len({e["lowest"]["price"] for e in b["dates"]}) == 5


def test_http_past_date_is_400(monkeypatch):
    monkeypatch.setattr(cal, "capability", lambda: {"supported": True, "provider": "duffel", "reason": None})
    r = _client(monkeypatch).get("/api/customer/flights/fare-calendar",
                                 params={"from": "HYD", "to": "DEL", "date": "2000-01-01"})
    assert r.status_code == 400
