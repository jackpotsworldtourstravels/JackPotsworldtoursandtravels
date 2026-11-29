"""Flexible-date fare calendar — Phase 4, live-supplier gated.

Queries each nearby date INDEPENDENTLY through the same supplier adapter the
single-date search uses (``flight_supplier_service.search_flights``), and reports
the lowest ACTUAL fare for each date. The rules this module exists to keep:

* It never copies one day's fare onto another day. Each date is a separate
  supplier search; a date is priced only from what that search returned.
* It never invents a price or a saving. A date the supplier returned nothing for
  is ``available: false`` with status ``no_flights``; a date whose search failed
  is ``status: error`` / ``timeout``. The cheapest date is chosen only among
  dates that actually returned a fare.
* When no live supplier is configured (demo mode, or the provider cannot do a
  date search) the whole feature is ``supported: false`` and carries the honest
  message — no empty calendar dressed up as real.

The UI turns the calendar on by itself the moment ``capability()`` reports a
configured supplier, so no code change is needed when credentials arrive.
"""
from __future__ import annotations

import datetime as dt
import time
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from app.services import flight_supplier_service as supplier

#: Shown to the customer whenever the feature is not supported. One sentence,
#: the same everywhere, so the frontend never has to invent its own wording.
GATED_MESSAGE = "Flexible-date pricing will be available when live flight fares are connected."

#: How many days either side of the chosen date the UI may ask for. A wider
#: span is more supplier calls; this caps the fan-out.
MAX_SPAN_DAYS = 7
DEFAULT_SPAN_DAYS = 3

#: Per-date search results are cached briefly so paging the calendar back and
#: forth, or re-opening it, does not re-hit the supplier for a date just seen.
#: Availability only — a booking is NEVER cached here.
CACHE_TTL_SECONDS = 120


# ---------------------------------------------------------------------------
# Capability — is a live, date-capable supplier configured?
# ---------------------------------------------------------------------------
def capability() -> dict[str, Any]:
    """``{"supported", "provider", "reason"}``.

    Supported only when a live supplier adapter is active AND configured. The
    demo provider serves a single client-side day and returns an empty envelope
    from the search route, so it can never price a date range — it is reported
    as unsupported, not as an empty calendar.
    """
    provider = supplier.active_provider()
    if supplier.duffel_available() or supplier.tbo_available():
        return {"supported": True, "provider": provider, "reason": None}
    reason = "demo_supplier" if provider == supplier.DEMO else "supplier_not_configured"
    return {"supported": False, "provider": provider, "reason": reason}


# ---------------------------------------------------------------------------
# A tiny TTL cache (availability only)
# ---------------------------------------------------------------------------
class TTLCache:
    def __init__(self, ttl: float = CACHE_TTL_SECONDS, clock: Callable[[], float] = time.monotonic):
        self._ttl = ttl
        self._clock = clock
        self._store: dict[tuple, tuple[float, Any]] = {}

    def get(self, key: tuple):
        hit = self._store.get(key)
        if hit is None:
            return None
        expires, value = hit
        if self._clock() >= expires:
            self._store.pop(key, None)
            return None
        return value

    def put(self, key: tuple, value: Any) -> None:
        self._store[key] = (self._clock() + self._ttl, value)


_DEFAULT_CACHE = TTLCache()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _num(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _price_of(flight: Mapping[str, Any]) -> Decimal | None:
    """The traveller-paid total, falling back to the base fare — the same rule
    the frontend's ``priceOf`` uses, so the calendar and the list agree."""
    return _num(flight.get("total") if flight.get("total") is not None else flight.get("fare"))


def _lowest_offer(results: list[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The cheapest offer in a single date's ACTUAL results, summarised. Returns
    ``None`` for an empty result set — never a zero-priced placeholder."""
    priced = [(p, f) for f in results if (p := _price_of(f)) is not None]
    if not priced:
        return None
    price, f = min(priced, key=lambda pf: pf[0])
    bag = f.get("baggage") or {}
    return {
        "price": float(price),
        "currency": f.get("currency"),
        "airline": f.get("airline"),
        "flight_number": f.get("flightNumber"),
        "departure": f.get("departure"),
        "arrival": f.get("arrival"),
        "duration_minutes": f.get("durationMinutes"),
        "duration_label": f.get("durationLabel"),
        "stops": f.get("stops"),
        "baggage": {"cabin": bag.get("cabin"), "checkIn": bag.get("checkIn")},
        # The supplier's own reference for this offer, preserved so selecting the
        # date can re-price exactly this itinerary rather than a guess.
        "offer_reference": f.get("flight_key") or f.get("id"),
    }


def _candidate_dates(center: dt.date, span: int, today: dt.date) -> list[dt.date]:
    """The dates to price: ``center ± span``, dropping any in the past. The
    center itself is validated by the caller; this only trims the window."""
    out = []
    for delta in range(-span, span + 1):
        d = center + dt.timedelta(days=delta)
        if d >= today:
            out.append(d)
    return out


def _passenger_key(params: Mapping[str, Any]) -> tuple:
    return (
        str(params.get("adults") or params.get("passengers") or "1"),
        str(params.get("children") or "0"),
        str(params.get("infants") or "0"),
    )


def _classify_error(exc: Exception) -> str:
    return "timeout" if "timeout" in type(exc).__name__.lower() else "error"


# ---------------------------------------------------------------------------
# The orchestration
# ---------------------------------------------------------------------------
def fare_calendar(
    params: Mapping[str, Any],
    *,
    center_date: dt.date,
    span_days: int = DEFAULT_SPAN_DAYS,
    trip_type: str = "one_way",
    return_date: dt.date | None = None,
    search_fn: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
    cache: TTLCache | None = None,
    today: dt.date | None = None,
) -> dict[str, Any]:
    """Build the fare calendar for the dates around ``center_date``.

    ``search_fn`` defaults to the real supplier search and is injectable so a
    test can drive the orchestration with a mocked supplier. Raises
    ``ValueError`` for the request-level validation the caller maps to 400.
    """
    today = today or dt.date.today()
    search_fn = search_fn or supplier.search_flights
    cache = cache if cache is not None else _DEFAULT_CACHE

    origin = params.get("from") or params.get("origin")
    destination = params.get("to") or params.get("destination")
    if not origin or not destination:
        raise ValueError("origin and destination are required")
    if center_date < today:
        raise ValueError("the departure date cannot be in the past")
    if trip_type == "round_trip" and return_date is not None and return_date < center_date:
        raise ValueError("the return date cannot be before the departure date")
    span = max(1, min(int(span_days), MAX_SPAN_DAYS))

    cap = capability()
    if not cap["supported"]:
        return {
            "supported": False,
            "provider": cap["provider"],
            "reason": cap["reason"],
            "message": GATED_MESSAGE,
            "center_date": center_date.isoformat(),
            "span_days": span,
            "trip_type": trip_type,
            "dates": [],
            "cheapest_date": None,
            "partial": False,
        }

    pax_key = _passenger_key(params)
    cabin = params.get("cabin") or params.get("cabin_class")
    provider = cap["provider"]
    entries: list[dict[str, Any]] = []
    partial = False
    currency: str | None = None

    for d in _candidate_dates(center_date, span, today):
        key = (provider, origin, destination, d.isoformat(), pax_key, str(cabin or ""))
        cached = cache.get(key)
        if cached is not None:
            entry = dict(cached)
            entry["date"] = d.isoformat()
            entries.append(entry)
            if entry.get("status") in ("error", "timeout"):
                partial = True
            if entry.get("lowest") and currency is None:
                currency = entry["lowest"].get("currency")
            continue

        day_params = dict(params)
        day_params["from"], day_params["to"] = origin, destination
        day_params["date"] = d.isoformat()
        day_params.pop("departure_date", None)

        try:
            payload = search_fn(day_params) or {}
            results = list(payload.get("results") or [])
            lowest = _lowest_offer(results)
            if lowest is None:
                entry = {"status": "no_flights", "available": False, "lowest": None}
            else:
                entry = {"status": "ok", "available": True, "lowest": lowest}
                if currency is None:
                    currency = lowest.get("currency") or payload.get("currency")
        except ValueError as exc:
            # A per-date validation problem (e.g. unsupported route) — not fatal
            # to the whole calendar; that one date is simply unpriced.
            entry = {"status": "error", "available": False, "lowest": None, "error": str(exc)}
            partial = True
        except Exception as exc:  # supplier timeout / API / transport error
            entry = {"status": _classify_error(exc), "available": False, "lowest": None}
            partial = True

        cache.put(key, dict(entry))
        entry = dict(entry)
        entry["date"] = d.isoformat()
        entries.append(entry)

    for e in entries:
        d = dt.date.fromisoformat(e["date"])
        e["weekday"] = d.strftime("%a")
        e["is_cheapest"] = False

    # Cheapest ONLY among dates that actually returned a fare. Ties -> earliest.
    priced = [e for e in entries if e.get("available") and e.get("lowest")]
    cheapest_date = None
    if priced:
        best = min(priced, key=lambda e: (e["lowest"]["price"], e["date"]))
        best["is_cheapest"] = True
        cheapest_date = best["date"]

    return {
        "supported": True,
        "provider": provider,
        "currency": currency,
        "center_date": center_date.isoformat(),
        "span_days": span,
        "trip_type": trip_type,
        "return_date": return_date.isoformat() if return_date else None,
        "dates": entries,
        "cheapest_date": cheapest_date,
        "partial": partial,
    }
