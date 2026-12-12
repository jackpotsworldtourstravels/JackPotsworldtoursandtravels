"""The one switch between the demo flight provider and a real supplier.

    Frontend -> our API -> THIS -> (demo | TBO adapter) -> supplier

``FLIGHT_SUPPLIER`` decides, and defaults to ``demo``. A fresh checkout, and
the checkout the site runs on today, therefore behaves EXACTLY as before: the
demo path is untouched, the TBO path is dormant, and nothing here
reads a supplier credential unless ``FLIGHT_SUPPLIER`` names that supplier on
purpose.

TBO (TekTravels) is the CHOSEN sole supplier. Its adapter lives under
``integrations/tbo``; it is wired for SEARCH here. The booking path
(revalidate = FareQuote, then Book/Ticket) is adapter-complete but its wiring
into ``supplier_guard`` — and the retirement of the demo path — is staged for
after live sandbox verification, so that until then selecting ``tbo`` fails
CLOSED at checkout rather than serving an unverified booking flow.

WHAT THIS MODULE DOES NOT DO: it does not price a demo flight, generate a seat
map's seeded occupancy, or quote a booking. Those live in
``customer_pricing_service`` and ``customer_catalog_service`` and are called,
not reimplemented — "do not duplicate flight business logic". This module only
routes a request to the provider in force.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

from app.config import settings
from app.integrations.tbo import mapper as tbo_mapper
from app.integrations.tbo.client import TBOFlightClient
from app.integrations.tbo.exceptions import TBOPriceChanged

logger = logging.getLogger(__name__)

DEMO = "demo"
TBO = "tbo"
#: A credential-free, network-free supplier that returns results in TBO's own
#: adapter shape, for local/CI end-to-end verification before TBO goes live.
#: Clearly labelled everywhere; never a real sale. See integrations/tbo/mock.py.
MOCK = "mock"


def active_provider() -> str:
    """The provider in force, lower-cased. Anything unset/unknown is ``demo``.

    Defence in depth: even if settings are mutated after startup, ``mock`` is
    REFUSED on a deployed host (the Settings validator already rejects it at
    boot). We raise rather than silently fall back, so a deployed runtime can
    never serve credential-free mock inventory.
    """
    value = (settings.flight_supplier or DEMO).strip().lower()
    if value == MOCK and getattr(settings, "deployed", False):
        raise RuntimeError(
            "FLIGHT_SUPPLIER=mock is not permitted on a deployed host "
            "(the mock supplier is credential-free, for local/CI only)."
        )
    return value if value in (DEMO, TBO, MOCK) else DEMO


def tbo_available() -> bool:
    """True only when TBO is selected AND its credentials are present."""
    return active_provider() == TBO and TBOFlightClient.is_configured()


def active_flight_client():
    """The booking-path client for the provider in force.

    Under ``FLIGHT_SUPPLIER=mock`` this is the credential-free
    :class:`MockTBOFlightClient`, so the full selection flow (FareRule,
    FareQuote, SSR) can be exercised end to end with no TBO account — the same
    stand-in the search path already uses. Under ``tbo`` it is the real
    :class:`TBOFlightClient` (which raises ``TBONotConfigured`` without
    credentials). ``demo`` never reaches here (callers gate on the provider).
    """
    if active_provider() == MOCK:
        from app.integrations.tbo.mock import MockTBOFlightClient
        return MockTBOFlightClient()
    return TBOFlightClient()


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #

def search_flights(params: Mapping[str, Any]) -> dict:
    """Search for flights with the active provider.

    Returns an envelope ``{provider, currency, results}``. ``results`` is a list
    of internal flight objects (the shape the app already renders). ``currency``
    is the supplier's own currency for the first result, surfaced so callers can
    see it WITHOUT assuming INR — the whole point of the currency check.

    Demo mode is served client-side today (the frontend reads its sample set and
    never calls this route), so here it returns an explicit empty envelope with
    a note rather than duplicating the sample data on the server.
    """
    provider = active_provider()
    if provider == DEMO:
        return {
            "provider": DEMO,
            "currency": None,
            "results": [],
            "note": "demo flights are served client-side from sample data",
        }

    if provider == MOCK:
        from app.integrations.tbo.mock import MockTBOFlightClient

        return _search_tbo(params, client=MockTBOFlightClient(), provider_label=MOCK)

    return _search_tbo(params)


def _search_tbo(
    params: Mapping[str, Any],
    *,
    client: "TBOFlightClient | None" = None,
    provider_label: str = TBO,
) -> dict:
    """Search with TBO (or the mock): Authenticate (cached) -> Search -> map.

    Returns ``{provider, currency, results}`` plus ``trace_id`` — a TBO search
    session identifier the booking path needs alongside each result's offer handle, and which expires in ~15 min.

    ``client`` lets the mock provider reuse this exact path with a credential-free
    stand-in; ``provider_label`` stamps the envelope ("tbo" or "mock"). When
    mock, each result is marked so the UI can label it and nothing is ever
    mistaken for a real supplier offer.
    """
    client = client or TBOFlightClient()  # raises TBONotConfigured if unset
    origin = params.get("from") or params.get("origin")
    destination = params.get("to") or params.get("destination")
    date = params.get("date") or params.get("departure_date")
    if not (origin and destination and date):
        raise ValueError("search requires 'from', 'to' and 'date'")

    # Optional, supplier-supported filters from the query. Only the clearly
    # documented ones are forwarded; anything absent is left to TBO's default.
    def _truthy(v) -> bool:
        return str(v).strip().lower() in ("1", "true", "yes", "on")

    direct_only = _truthy(params.get("direct") or params.get("nonstop") or params.get("non_stop"))
    pref_raw = params.get("preferred_airlines") or params.get("airlines")
    preferred = [a.strip().upper() for a in str(pref_raw).split(",") if a.strip()] if pref_raw else None

    resp = client.search(
        segments=[{
            "origin": origin, "destination": destination, "departure_date": date,
            "cabin": params.get("cabin") or params.get("cabin_class"),
        }],
        adults=int(params.get("adults") or 1),
        children=int(params.get("children") or 0),
        infants=int(params.get("infants") or 0),
        direct_only=direct_only,
        preferred_airlines=preferred,
    )
    results = tbo_mapper.results_to_flights(resp.results, resp.trace_id)
    if provider_label == MOCK:
        for r in results:
            r["supplier"] = MOCK
            r["mock"] = True
    return {
        "provider": provider_label,
        "currency": results[0]["currency"] if results else None,
        "results": results,
        "trace_id": resp.trace_id,
    }


# --------------------------------------------------------------------------- #
# Offer revalidation — never book on stale search data
# --------------------------------------------------------------------------- #

def revalidate_offer(
    offer_id: str,
    *,
    shown_amount: str | None = None,
) -> "object":
    """Re-price an offer immediately before booking (TBO FareQuote).

    See :func:`revalidate_offer_tbo`. Never book on stale search data.
    """
    return revalidate_offer_tbo(offer_id, shown_amount=shown_amount)


def revalidate_offer_tbo(
    offer_id: str,
    *,
    shown_amount: str | None = None,
    client: TBOFlightClient | None = None,
) -> "object":
    """Re-price a TBO offer immediately before booking, via FareQuote.

    The ``offer_id`` is the ``"<TraceId>|<ResultIndex>"`` handle the mapper
    produced. FareQuote re-prices against live inventory; if the OfferedFare no
    longer matches what the customer was shown, raise :class:`TBOPriceChanged`
    so the booking path never charges a price the customer did not see. Returns
    the fresh :class:`TBOFareQuote` otherwise.
    """
    trace_id, result_index = tbo_mapper.parse_offer_handle(offer_id)
    client = client or active_flight_client()
    quote = client.fare_quote(trace_id, result_index)
    if shown_amount is not None and quote.fare.offered_fare is not None:
        if _norm_amount(shown_amount) != _norm_amount(quote.fare.offered_fare):
            raise TBOPriceChanged(
                offer_id, str(shown_amount), str(quote.fare.offered_fare),
                quote.fare.currency or "",
            )
    return quote


def _norm_amount(value: str) -> str:
    from decimal import Decimal, InvalidOperation
    try:
        return str(Decimal(str(value)).normalize())
    except (InvalidOperation, ValueError):
        return str(value)


# --------------------------------------------------------------------------- #
# Seat map
# --------------------------------------------------------------------------- #

def seat_map(offer_id: str) -> dict:
    """Seat map / ancillaries for an offer via TBO SSR (seats, meals, baggage).

    The demo path never reaches here (its seat map is client-side).
    """
    from app.services import tbo_flight_booking_service as tbo
    return tbo.ancillaries(offer_id, client=active_flight_client())


#: SSR answers cached per offer handle for a few minutes. /bookings/quote is
#: re-read on every seat or add-on change, and a TBO TraceId lives ~15 minutes,
#: so one SSR call per offer per window is enough. Process-local; bounded.
_SSR_TTL_SECONDS = 300
_SSR_MAX = 256
_ssr_cache: dict[str, tuple[float, dict]] = {}


def is_supplier_offer(flight_key: str | None) -> bool:
    """True when ``flight_key`` is a live-supplier offer handle under an active
    live provider (tbo or mock). A demo flight key never is."""
    return bool(flight_key) and "|" in str(flight_key) and active_provider() in (TBO, MOCK)


def cached_ssr(offer_id: str) -> dict:
    """``seat_map(offer_id)`` with a short TTL cache (see above)."""
    import time

    now = time.monotonic()
    hit = _ssr_cache.get(offer_id)
    if hit and now - hit[0] < _SSR_TTL_SECONDS:
        return hit[1]
    data = seat_map(offer_id)
    if len(_ssr_cache) >= _SSR_MAX:
        _ssr_cache.clear()
    _ssr_cache[offer_id] = (now, data)
    return data


def fare_rules(offer_id: str) -> dict:
    """FareRule for an offer, under the active supplier (item 2).

    Returns the supplier's rules verbatim (never our own promise).
    """
    if active_provider() in (TBO, MOCK):
        from app.services import tbo_flight_booking_service as tbo
        return tbo.fare_rules(offer_id, client=active_flight_client())
    raise ValueError(f"fare rules are not available for supplier {active_provider()!r}")
