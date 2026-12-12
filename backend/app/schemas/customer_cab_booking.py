"""Request schemas for the customer cab flow (Stage 2).

Same rule as every other customer booking schema: REQUESTS NEVER CARRY MONEY.
The client names places by code, a time, a party size and a car; the server
prices it in ``customer_cab_pricing_service``. There is no field for a fare,
a distance or a coordinate, so a client cannot send one and no handler can
accidentally read one (an unknown field such as ``"total"`` is ignored).
"""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field

from app.schemas.customer_package_booking import (
    PackageCheckoutRequest,
    PackageCheckoutResponse,
    PackageReconcileRequest,
    PackageReconcileResponse,
)

TRIP_TYPE_PATTERN = r"^(oneway|round|rental|airport)$"


class CabTripCriteria(BaseModel):
    """A trip as the search form describes it."""

    trip_type: str = Field(pattern=TRIP_TYPE_PATTERN)
    pickup_code: str = Field(min_length=1, max_length=40)
    #: Required except for a local rental.
    drop_code: str | None = Field(default=None, max_length=40)
    #: ``2026-12-20T09:00`` — a naive time is read as IST.
    pickup_at: dt.datetime
    #: Round trips only.
    return_date: dt.date | None = None
    #: Rentals only; defaults to ``8h80`` as the frontend did.
    rental_package_code: str | None = Field(default=None, max_length=20)
    passengers: int = Field(default=1, ge=1, le=7)


class CabQuoteRequest(CabTripCriteria):
    model_code: str = Field(min_length=1, max_length=40)
    coupon_code: str | None = Field(default=None, max_length=40)


class CabCouponValidateRequest(CabTripCriteria):
    model_code: str = Field(min_length=1, max_length=40)
    coupon_code: str = Field(min_length=1, max_length=40)


class CabBookingCreate(CabQuoteRequest):
    """A booking. Contact details default to the signed-in customer's own."""

    contact_name: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = Field(default=None, max_length=30)
    contact_email: str | None = Field(default=None, max_length=255)
    #: Optional free-text detail (house number, gate) beside the chosen place.
    pickup_address: str | None = Field(default=None, max_length=400)
    drop_address: str | None = Field(default=None, max_length=400)
    notes: str | None = Field(default=None, max_length=1000)
    #: The CLIENT's key for this submission: a double-click or a retry after a
    #: timeout carries the same value and gets the same booking back.
    idempotency_key: str = Field(min_length=8, max_length=64)


class CabCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class CabCheckoutRequest(PackageCheckoutRequest):
    """No amount, no currency, no status — see ``PackageCheckoutRequest``."""


class CabCheckoutResponse(PackageCheckoutResponse):
    """Publishable key only — see ``PackageCheckoutResponse``."""


class CabReconcileRequest(PackageReconcileRequest):
    """Corroboration only; the provider read decides."""


class CabReconcileResponse(PackageReconcileResponse):
    """Where the payment and the booking stand, after asking the provider."""


# ---------------------------------------------------------------------------
# TripJack — the second cab supplier (see cab_supplier_service.py). The
# vendor itself is only ever booked by the ADMIN side, after HDFC payment is
# captured, through the state machine in tripjack_cab_booking_lifecycle.py.
# What follows here creates the CUSTOMER'S side of that: a local, "pending"
# CustomerCabBooking row they pay for exactly like a fleet booking — the same
# two-step split that module's own docstring describes.
# ---------------------------------------------------------------------------
TJ_TRIP_TYPE_PATTERN = r"^(oneway|roundtrip)$"
TJ_JOURNEY_TYPE_PATTERN = r"^(airport_transfer|outstation|local)$"


class TripJackPlaceInput(BaseModel):
    place_id: str = Field(min_length=1, max_length=200)
    #: What the customer saw and picked — never trusted for price or
    #: coordinates; the server resolves those itself from place_id.
    display_address: str = Field(min_length=1, max_length=400)


class TripJackQuoteRequest(BaseModel):
    origin: TripJackPlaceInput
    destination: TripJackPlaceInput
    trip_type: str = Field(pattern=TJ_TRIP_TYPE_PATTERN)
    journey_type: str = Field(pattern=TJ_JOURNEY_TYPE_PATTERN)
    #: Naive value read as IST, same convention as the fleet path.
    pickup_at: dt.datetime
    return_at: dt.datetime | None = None
    passengers: int = Field(default=1, ge=1, le=10)


def tripjack_quote_criteria(payload: dict) -> dict:
    """``TripJackQuoteRequest`` -> the ``criteria`` dict
    ``cab_supplier_service.search``/``reprice`` take: origin/destination
    resolved to full :class:`LocationDto` instances via TripJack's own
    get-lat-long lookup (never a client-sent coordinate), everything else
    passed through. Shared by the quotes route so a search and the booking
    review that follows it build the exact same criteria from the same
    client payload."""
    from app.services import cab_supplier_service as cab_supplier

    pickup_at: dt.datetime = payload["pickup_at"]
    return_at: dt.datetime | None = payload.get("return_at")
    origin = cab_supplier.resolve_location(payload["origin"]["place_id"], payload["origin"]["display_address"])
    destination = cab_supplier.resolve_location(
        payload["destination"]["place_id"], payload["destination"]["display_address"]
    )
    return {
        "origin": origin, "destination": destination,
        "trip_type": payload["trip_type"], "journey_type": payload["journey_type"],
        "pickup_date": pickup_at.strftime("%Y-%m-%d %H:%M"),
        "return_date": return_at.strftime("%Y-%m-%d %H:%M") if return_at else None,
        "passengers": payload.get("passengers", 1),
    }


class TripJackBookingCreate(BaseModel):
    """The quote the customer picked, plus their contact details. NO fare
    field anywhere — the server re-fetches and re-matches the quote through
    ``cab_supplier_service.reprice`` before trusting any of it, exactly like
    ``tripjack_quote_criteria`` does for a plain re-quote."""

    origin: TripJackPlaceInput
    destination: TripJackPlaceInput
    trip_type: str = Field(pattern=TJ_TRIP_TYPE_PATTERN)
    journey_type: str = Field(pattern=TJ_JOURNEY_TYPE_PATTERN)
    pickup_at: dt.datetime
    return_at: dt.datetime | None = None
    passengers: int = Field(default=1, ge=1, le=10)
    #: Identifies exactly which vehicle group + quote the customer chose,
    #: matched against a FRESH quotes call — never trusted as a price.
    vendor_id: int
    #: 120, not 80: TripJack's own opaque tokens are stored only inside the
    #: JSON fare_breakdown (no fixed DB column width to respect either way),
    #: so the more permissive bound is strictly safer — it can only accept a
    #: genuine longer token that a tighter bound would wrongly reject; it
    #: never truncates or silently loses one, since Field(max_length=...)
    #: on a plain str rejects an over-long value outright rather than
    #: cutting it down.
    quotation_id: str = Field(min_length=1, max_length=120)
    quote_child_id: str = Field(min_length=1, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = Field(default=None, max_length=30)
    contact_email: str | None = Field(default=None, max_length=255)
    #: No separate drop_address field: create_tripjack_booking always derives
    #: the stored drop_address from the destination place's own
    #: display_address (it does not read a customer-typed override for the
    #: drop point, unlike pickup_address) — checked directly in the current
    #: service implementation, not assumed. Adding an input field the
    #: service would silently ignore would be misleading, so it stays out.
    pickup_address: str | None = Field(default=None, max_length=400)
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=64)
