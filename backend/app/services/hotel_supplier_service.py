"""The one switch between the catalogue hotel product and a real supplier.

    Frontend -> our API -> THIS -> (catalogue DB | TBO adapter) -> rooms

This is the hotel analogue of ``flight_supplier_service`` — and it did not exist
before TBO, because hotels have never been supplier-driven. ``HOTEL_SUPPLIER``
decides, and defaults to ``catalogue``:

  * ``catalogue`` (the default) is the DATABASE catalogue the site runs on
    today — ``customer_hotel_*`` tables, served by ``customer_hotel_catalog_service``
    and priced by ``customer_hotel_pricing_service``. Selecting it here changes
    NOTHING: this module returns an explicit "served from the catalogue" envelope
    rather than duplicating that logic, exactly as the flight switch does for demo.

  * ``tbo`` activates the live hotel adapter under ``integrations/tbo_hotel``,
    and ONLY then are TBO credentials read.

WHAT THIS MODULE DOES NOT DO: it does not price a catalogue room or read the
catalogue tables. It only routes a request to the provider in force and, for
TBO, normalises the answer through the adapter's mapper.

STAGING NOTE. Re-platforming hotels from the catalogue to a live supplier is a
DESIGN DECISION the user must make — keep the catalogue as a fallback, or cut
over fully. Until that decision and live sandbox verification, this switch stays
on ``catalogue`` and the TBO path is adapter-complete but dormant. The catalogue
hotel product is NOT removed here.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

from app.config import settings
from app.integrations.tbo_hotel import mapper as tbo_hotel_mapper
from app.integrations.tbo_hotel.client import TBOHotelClient

logger = logging.getLogger(__name__)

CATALOGUE = "catalogue"
TBO = "tbo"
#: A credential-free, network-free supplier that returns results in TBO's own
#: adapter shape, for local/CI end-to-end verification before TBO goes live.
#: Clearly labelled everywhere; never a real booking. See tbo_hotel/mock.py.
MOCK = "mock"


def active_provider() -> str:
    """The provider in force, lower-cased. Anything unset/unknown is ``catalogue``.

    Defence in depth: ``mock`` is REFUSED on a deployed host (the Settings
    validator already rejects it at boot). We raise rather than silently fall
    back, so a deployed runtime can never serve credential-free mock inventory.
    """
    value = (settings.hotel_supplier or CATALOGUE).strip().lower()
    if value == MOCK and getattr(settings, "deployed", False):
        raise RuntimeError(
            "HOTEL_SUPPLIER=mock is not permitted on a deployed host "
            "(the mock supplier is credential-free, for local/CI only)."
        )
    return value if value in (CATALOGUE, TBO, MOCK) else CATALOGUE


def tbo_available() -> bool:
    """True only when TBO is selected AND its credentials are present."""
    return active_provider() == TBO and TBOHotelClient.is_configured()


def search_hotels(params: Mapping[str, Any], *, client: TBOHotelClient | None = None) -> dict:
    """Search for hotels with the active provider.

    Returns an envelope ``{provider, currency, results}``. For ``catalogue`` the
    results come from the existing catalogue service, so here it returns an
    explicit empty envelope with a note rather than duplicating that path. For
    ``tbo`` it runs Authenticate (cached) -> Search and maps each option.

    TBO Search needs ``hotel_codes`` (comma-separated TBO codes, batched <=100),
    ``check_in``/``check_out`` (YYYY-MM-DD), ``guest_nationality`` (lead guest
    ISO code, never hardcoded) and ``pax_rooms`` (one ``{adults, children,
    children_ages}`` per room).
    """
    provider = active_provider()
    if provider == CATALOGUE:
        return {
            "provider": CATALOGUE,
            "currency": None,
            "results": [],
            "note": "catalogue hotels are served from the database catalogue service",
        }

    # --- TBO ---
    client = client or TBOHotelClient()  # raises TBONotConfigured if unset
    hotel_codes = params.get("hotel_codes") or params.get("hotelCodes")
    check_in = params.get("check_in") or params.get("checkIn")
    check_out = params.get("check_out") or params.get("checkOut")
    nationality = params.get("guest_nationality") or params.get("nationality")
    pax_rooms = params.get("pax_rooms") or params.get("rooms")
    if not (hotel_codes and check_in and check_out and nationality and pax_rooms):
        raise ValueError(
            "TBO hotel search requires 'hotel_codes', 'check_in', 'check_out', "
            "'guest_nationality' and 'pax_rooms'"
        )

    options = client.search(
        check_in=check_in,
        check_out=check_out,
        hotel_codes=hotel_codes,
        guest_nationality=nationality,
        pax_rooms=pax_rooms,
        refundable_only=bool(params.get("refundable_only")),
        meal_type=params.get("meal_type") or "All",
    )
    results = tbo_hotel_mapper.options_to_hotels(options)
    return {
        "provider": TBO,
        "currency": results[0]["currency"] if results else None,
        "results": results,
    }


def prebook(booking_code: str, *, client: TBOHotelClient | None = None):
    """Re-price a chosen room before Book (the authoritative NetAmount).

    Only valid under ``HOTEL_SUPPLIER=tbo``; the catalogue path has no PreBook.
    """
    if active_provider() != TBO:
        raise ValueError("PreBook is only available when HOTEL_SUPPLIER=tbo")
    return (client or TBOHotelClient()).prebook(booking_code)


# --------------------------------------------------------------------------- #
# Site search — results in the shape the Hotel Results grid renders
# --------------------------------------------------------------------------- #

def _nights(check_in: str | None, check_out: str | None) -> int:
    """Nights between two YYYY-MM-DD dates; 1 if unparseable or non-positive."""
    import datetime as _dt

    try:
        a = _dt.date.fromisoformat(str(check_in)[:10])
        b = _dt.date.fromisoformat(str(check_out)[:10])
        return max(1, (b - a).days)
    except Exception:
        return 1


def _pax_rooms(params: Mapping[str, Any]) -> list[dict]:
    """``rooms``/``adults``/``children`` -> one ``{adults, children}`` per room.

    Accepts an explicit ``pax_rooms`` list, or simple counts that describe a
    single room. Never fabricates child ages — a child with no age is dropped
    to a conservative adult-only room rather than inventing one.
    """
    pax_rooms = params.get("pax_rooms") or params.get("rooms")
    if isinstance(pax_rooms, list):
        return [dict(r) for r in pax_rooms]
    adults = int(params.get("adults") or 2)
    children = int(params.get("children") or 0)
    count = int(pax_rooms or params.get("room_count") or 1)
    count = max(1, count)
    per = max(1, adults // count)
    return [{"adults": per, "children": children if i == 0 else 0} for i in range(count)]


def search_site_hotels(params: Mapping[str, Any]) -> dict:
    """Search hotels for the CUSTOMER site, in the results-card shape.

    Returns ``{provider, currency, results}`` where ``results`` are dicts the
    frontend's ``normaliseHotel()`` reads directly — so a supplier result
    renders through the SAME grid/card/details path as a catalogue property.

    ``catalogue`` returns an explicit empty envelope (the route serves catalogue
    rows from the DB instead). ``mock`` synthesizes a deterministic set of
    hotels for the destination. ``tbo`` runs the live adapter — which is
    HotelCode-keyed, so the caller must supply resolved ``hotel_codes`` (the
    city -> codes resolution is a certification-time step).
    """
    provider = active_provider()
    if provider == CATALOGUE:
        return {
            "provider": CATALOGUE,
            "currency": None,
            "results": [],
            "note": "catalogue hotels are served from the database catalogue service",
        }

    check_in = params.get("check_in") or params.get("checkIn") or params.get("checkin")
    check_out = params.get("check_out") or params.get("checkOut") or params.get("checkout")
    nights = _nights(check_in, check_out)
    destination = (
        params.get("destination") or params.get("city") or params.get("q") or params.get("location")
    )

    if provider == MOCK:
        from app.integrations.tbo_hotel.mock import MockTBOHotelClient

        if not destination:
            raise ValueError("hotel search requires a 'destination' (city)")
        client = MockTBOHotelClient()
        options = client.search(
            city=str(destination), check_in=check_in, check_out=check_out,
            pax_rooms=_pax_rooms(params),
        )
        codes = [o.hotel_code for o in options]
        content = tbo_hotel_mapper.static_content(
            client.hotel_details(codes, city=str(destination))
        ) if codes else {}
        results = [
            tbo_hotel_mapper.option_to_search_result(
                o, content.get(o.hotel_code), nights=nights, provider=MOCK
            )
            for o in options
        ]
        return {
            "provider": MOCK,
            "currency": results[0]["currency"] if results else "INR",
            "results": results,
        }

    # --- TBO (live; dormant until credentials + IP whitelist + certification) ---
    client = TBOHotelClient()  # raises TBONotConfigured if unset
    hotel_codes = params.get("hotel_codes") or params.get("hotelCodes")
    nationality = params.get("guest_nationality") or params.get("nationality")
    if not (hotel_codes and check_in and check_out and nationality):
        raise ValueError(
            "TBO hotel site-search needs resolved 'hotel_codes' (city -> codes via "
            "CityList/TBOHotelCodeList), 'check_in', 'check_out' and 'guest_nationality'"
        )
    options = client.search(
        check_in=check_in, check_out=check_out, hotel_codes=hotel_codes,
        guest_nationality=nationality, pax_rooms=_pax_rooms(params),
        refundable_only=bool(params.get("refundable_only")),
        meal_type=params.get("meal_type") or "All",
    )
    codes = [o.hotel_code for o in options]
    content = tbo_hotel_mapper.static_content(client.hotel_details(codes)) if codes else {}
    results = [
        tbo_hotel_mapper.option_to_search_result(
            o, content.get(o.hotel_code), nights=nights, provider=TBO
        )
        for o in options
    ]
    return {
        "provider": TBO,
        "currency": results[0]["currency"] if results else None,
        "results": results,
    }
