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
