"""The switch that turns the TripJack cab supplier on, alongside the fleet.

    Frontend -> our API -> THIS -> (TripJack live | TripJack mock) -> quotes

TripJack does NOT replace the own-fleet product (``customer_cab_pricing_service``,
``customer_cab_booking_service``): that path keeps pricing and dispatching cars
for the Telangana/Andhra Pradesh corridor it already serves, completely
unchanged by this module. TripJack is a SECOND, independent source — any
Google-Places location, vendor-priced — for routes the fleet does not cover.
A customer picks one supplier's card; nothing here merges the two into one
price list, because a vendor's fare and our rate card are not comparable
figures.

``CAB_SUPPLIER`` decides, and defaults to ``fleet`` (TripJack off):

  * ``fleet`` (the default) — the TripJack endpoints are disabled (503). This
    is what a fresh checkout serves today: nothing changes.
  * ``tripjack`` — activates the live adapter under ``integrations/tripjack_cab``,
    and ONLY then is ``TRIPJACK_CAB_API_KEY`` read.
  * ``mock`` — a credential-free, network-free supplier returning results in
    TripJack's own wire shape, for local/CI verification. Refused when
    ``DEPLOYED=true`` (enforced in ``config.py``, the same guard as the
    flight/hotel mocks).

MONEY NEVER MOVES HERE AND THE CUSTOMER'S PAYMENT PATH DOES NOT CHANGE: a
TripJack-sourced booking is still a ``pending`` row in ``customer_cab_bookings``
(see ``customer_cab_booking_service.create_tripjack_booking``) that the
customer pays for through the existing HDFC checkout, exactly like a fleet
booking. Only AFTER that payment is captured does an admin action call
``confirm_vendor_booking`` below, which is what actually creates the booking
at TripJack and debits our own TripJack wallet (the Payment API) for the
vendor's cost — a second, separate money movement, never the customer's card.
"""
from __future__ import annotations

import logging
from typing import Any

from app.config import settings
from app.integrations.tripjack_cab import mapper, mock as tripjack_mock, schemas
from app.integrations.tripjack_cab.client import TripJackCabClient
from app.integrations.tripjack_cab.exceptions import TripJackError

logger = logging.getLogger(__name__)

FLEET = "fleet"
TRIPJACK = "tripjack"
MOCK = "mock"


class CabSupplierError(ValueError):
    """A TripJack-sourced quote/booking step cannot proceed. Customer-safe."""


def active_provider() -> str:
    """The TripJack-path provider in force, lower-cased. Anything unset/unknown
    is ``fleet`` (TripJack off). See the module docstring for ``mock``'s
    deployed-host refusal, enforced in ``config.py``."""
    value = (settings.cab_supplier or FLEET).strip().lower()
    return value if value in (FLEET, TRIPJACK, MOCK) else FLEET


def tripjack_enabled() -> bool:
    return active_provider() in (TRIPJACK, MOCK)


def tripjack_live() -> bool:
    return active_provider() == TRIPJACK and TripJackCabClient.is_configured()


class _MockClient:
    """Same method names as :class:`TripJackCabClient`, backed by ``mock.py``
    and parsed through the SAME schema parsers the live client uses, so a
    caller cannot tell the difference except for ``provider`` tags in the data."""

    def search_places(self, query: str) -> tuple[schemas.PlaceOption, ...]:
        return schemas.parse_places(tripjack_mock.search_places(query))

    def get_lat_long(self, place_id: str) -> schemas.LatLong:
        return schemas.parse_lat_long(tripjack_mock.get_lat_long(place_id))

    def quotes(self, **kwargs: Any) -> schemas.QuotesResult:
        body = schemas.quotes_body(**kwargs)
        return schemas.parse_quotes(tripjack_mock.quotes(body))

    def create_booking(self, **kwargs: Any) -> schemas.CabBooking:
        body = schemas.booking_body(**kwargs)
        return schemas.parse_booking(tripjack_mock.create_booking(body))

    def create_payment(self, **kwargs: Any) -> dict:
        body = schemas.payment_body(**kwargs)
        return tripjack_mock.create_payment(body)

    def get_amendment_charges(self, booking_id: str, *, amend_type: str = "CANCELLATION") -> schemas.AmendmentQuote:
        return schemas.parse_amendment(tripjack_mock.get_amendment_charges(booking_id))

    def amendment_cancellation(self, booking_id: str) -> schemas.AmendmentQuote:
        return schemas.parse_amendment(tripjack_mock.amendment_cancellation(booking_id))


def client() -> TripJackCabClient | _MockClient:
    """The client for whichever provider is in force. Raises
    :class:`CabSupplierError` when the TripJack path is off (``fleet``)."""
    provider = active_provider()
    if provider == MOCK:
        return _MockClient()
    if provider == TRIPJACK:
        return TripJackCabClient()
    raise CabSupplierError("The TripJack cab supplier is not enabled on this deployment.")


def _wrap(fn, *args: Any, **kwargs: Any):
    try:
        return fn(*args, **kwargs)
    except TripJackError as exc:
        logger.warning("TripJack cab call failed: %s", exc)
        raise CabSupplierError("Could not reach the cab supplier. Please try again.") from exc


# ---------------------------------------------------------------------------
# Read path — locations and quotes
# ---------------------------------------------------------------------------
def search_locations(query: str) -> list[dict]:
    places = _wrap(client().search_places, query)
    return [{"place_id": p.place_id, "label": p.display_label, "name": p.name} for p in places]


def resolve_location(place_id: str, display_address: str) -> schemas.LocationDto:
    ll = _wrap(client().get_lat_long, place_id)
    return schemas.LocationDto(
        display_address=display_address, lat=str(ll.lat), long=str(ll.lng),
        address=schemas.LocationAddress(city=ll.city, country=ll.country, postal_code=ll.postal_code),
    )


def search(criteria: dict) -> dict:
    """Every vendor plan TripJack offers for this trip, priced by the vendor.
    ``criteria`` carries ``origin``/``destination`` as already-resolved
    :class:`LocationDto` instances — never raw text; the frontend resolves a
    place through :func:`search_locations` + :func:`resolve_location` first."""
    result = _wrap(client().quotes, **criteria)
    return mapper.search_envelope(result)


def reprice(criteria: dict, vendor_id: int, quotation_id: str, quote_child_id: str) -> dict:
    """Re-fetch quotes and return the booking snapshot for the chosen one.

    NEVER trusts a client-sent fare: the (vendor_id, quotation_id,
    quote_child_id) a customer picked is matched against a FRESH quotes call,
    exactly as the fleet path re-prices from the rate card rather than a
    client-sent number (see ``customer_cab_pricing_service.price_trip``).
    """
    result = _wrap(client().quotes, **criteria)
    found = mapper.find_quote(result, (vendor_id, quotation_id, quote_child_id))
    if found is None:
        raise CabSupplierError(
            "That cab plan is no longer available at the quoted price. Please search again."
        )
    quote, group = found
    return mapper.booking_snapshot(quote, group, result)


# ---------------------------------------------------------------------------
# Admin-side confirmation — AFTER the customer's HDFC payment is captured
# ---------------------------------------------------------------------------
def confirm_vendor_booking(
    *, booking_snapshot: dict, journey_info: dict, route_detail: dict, passenger: dict,
    agent_email: str, agent_phone: str, agent_id: int | str, pay_user_id: str,
) -> tuple[schemas.CabBooking, dict]:
    """Create the booking AT TripJack, then pay for it from our own wallet.

    Called once, by the admin desk, for a ``confirmed`` booking that is
    ``source_supplier == 'tripjack'`` — never automatically from the payment
    webhook (the fleet path assigns a driver the same deliberate way). Two
    TripJack writes, neither retried here: a timeout leaves the outcome
    UNKNOWN and must be resolved with ``get_booking_details`` before trying
    again, never by blindly repeating.
    """
    breakdown = booking_snapshot.get("fare_breakdown") or {}
    fare = breakdown.get("fare") or {}
    pricing_info = {
        "netAmount": f"{fare.get('onward_fare', 0) + fare.get('backward_fare', 0):.2f}",
        "addonsPrice": "0.00", "agentMarkup": 0,
        "agentMarkupSplitup": {"onwardJourneyMarkup": 0, "returnJourneyMarkup": 0},
        "grossAmount": f"{fare.get('total_fare', 0):.2f}",
    }
    quote = schemas.CabQuote(
        vendor_id=int(breakdown.get("vendor_id") or 0),
        vehicle_category_id=breakdown.get("vehicle_category_id") or booking_snapshot.get("category", ""),
        vehicle_type_id=breakdown.get("vehicle_type_id") or "",
        quotation_id=breakdown.get("quotation_id") or "", quote_child_id=breakdown.get("quote_child_id") or "",
        fare=schemas.FareBreakup(
            onward_fare=fare.get("onward_fare", 0), backward_fare=fare.get("backward_fare", 0),
            total_fare=fare.get("total_fare", 0), onward_tax=fare.get("onward_tax", 0),
            backward_tax=fare.get("backward_tax", 0), total_tax=0,
        ),
        pax_count=booking_snapshot.get("seats", 1), luggage_count=0,
    )
    booking = _wrap(
        client().create_booking,
        journey_info=journey_info, route_detail=route_detail, quote=quote,
        pricing_info=pricing_info, passenger=passenger,
        agent_email=agent_email, agent_phone=agent_phone, agent_id=agent_id,
    )
    payment = _wrap(
        client().create_payment,
        amount=float(booking.total_price), pay_user_id=pay_user_id, booking_id=booking.booking_id,
    )
    return booking, payment
