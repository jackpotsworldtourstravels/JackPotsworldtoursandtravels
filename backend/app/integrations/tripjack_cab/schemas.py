"""The TripJack Cabs wire shapes we send and the ones we parse back.

Transcribed from ``TripJack-Cabs-API-Documentation-v2.pdf`` (version 2.0,
2026-02-20). Every response is wrapped the same way — ``{success, message,
data}`` — so unlike the TBO hotel surface there is only one envelope to peel.

REQUEST BUILDERS return business fields only; the client attaches the
``apiKey`` header. RESPONSE PARSERS read only what we use and raise
``TripJackAPIError`` when ``success`` is false, rather than fabricating a
result from a partial body.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from app.integrations.tripjack_cab.exceptions import TripJackAPIError

TRIP_TYPES = ("oneway", "roundtrip")
JOURNEY_TYPES = ("airport_transfer", "outstation", "local")
AMENDMENT_CANCELLATION = "CANCELLATION"


def _unwrap(payload: Mapping[str, Any]) -> Any:
    """``{success, message, data}`` -> ``data``, or raise on a refusal."""
    if not isinstance(payload, Mapping):
        raise TripJackAPIError("Empty or non-JSON response.")
    if payload.get("success") is not True:
        err = payload.get("error") or {}
        detail = err.get("message") or payload.get("message") or "TripJack request refused"
        raise TripJackAPIError(detail, code=err.get("code"))
    return payload.get("data") or {}


# --------------------------------------------------------------------------- #
# Location DTOs — shared by quotes, booking and embedded booking
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LocationAddress:
    sub_locality: str | None = None
    city: str | None = None
    country: str | None = None
    postal_code: str | None = None

    def to_body(self) -> dict:
        out: dict[str, Any] = {"city": self.city, "country": self.country}
        if self.sub_locality:
            out["subLocality"] = self.sub_locality
        if self.postal_code:
            out["postalCode"] = self.postal_code
        return out


@dataclass(frozen=True)
class LocationDto:
    display_address: str
    lat: str
    long: str
    address: LocationAddress
    type: str = "location"

    def to_body(self) -> dict:
        return {
            "type": self.type, "displayAddress": self.display_address,
            "lat": self.lat, "long": self.long, "address": self.address.to_body(),
        }


# --------------------------------------------------------------------------- #
# Location Search (/cabs/v1/google-places) + Get Lat Long (/cabs/v1/get-lat-long)
# --------------------------------------------------------------------------- #
def location_search_body(query: str) -> dict:
    return {"origin": {"input": query}}


@dataclass(frozen=True)
class PlaceOption:
    place_id: str
    display_label: str
    name: str
    order: int


def parse_places(payload: Mapping[str, Any]) -> tuple[PlaceOption, ...]:
    data = _unwrap(payload)
    places = data.get("places") or []
    return tuple(
        PlaceOption(
            place_id=p.get("id") or p.get("value") or "",
            display_label=p.get("displayLabel") or p.get("name") or "",
            name=p.get("name") or "",
            order=int(p.get("order") or 0),
        )
        for p in places
    )


def lat_long_body(place_id: str) -> dict:
    return {"origin": {"placeId": place_id}}


@dataclass(frozen=True)
class LatLong:
    lat: float
    lng: float
    city: str | None
    country: str | None
    postal_code: str | None


def parse_lat_long(payload: Mapping[str, Any]) -> LatLong:
    data = _unwrap(payload)
    loc = data.get("location") or {}
    addr = data.get("address") or {}
    return LatLong(
        lat=float(loc.get("lat") or 0), lng=float(loc.get("lng") or 0),
        city=addr.get("city"), country=addr.get("country"), postal_code=addr.get("postalCode"),
    )


# --------------------------------------------------------------------------- #
# Quotes (/cabs/v2/quotes)
# --------------------------------------------------------------------------- #
def quotes_body(
    *, origin: LocationDto, destination: LocationDto, trip_type: str, journey_type: str,
    pickup_date: str, return_date: str | None, passengers: int,
    duration_in_minutes: int | None = None, distance_in_km: float | None = None,
) -> dict:
    if trip_type not in TRIP_TYPES:
        raise ValueError(f"tripType must be one of {TRIP_TYPES}")
    if journey_type not in JOURNEY_TYPES:
        raise ValueError(f"journeyType must be one of {JOURNEY_TYPES}")
    body: dict[str, Any] = {
        "origin": origin.to_body(), "destination": destination.to_body(),
        "tripType": trip_type, "journeyType": journey_type,
        "pickupDate": pickup_date, "passengers": passengers,
    }
    if return_date:
        body["returnDate"] = return_date
    if duration_in_minutes is not None:
        body["durationInMinutes"] = duration_in_minutes
    if distance_in_km is not None:
        body["distanceInKm"] = distance_in_km
    return body


@dataclass(frozen=True)
class FareBreakup:
    onward_fare: float
    backward_fare: float
    total_fare: float
    onward_tax: float
    backward_tax: float
    total_tax: float


@dataclass(frozen=True)
class CabQuote:
    """One bookable fare — ``vendorId`` + ``quotationId`` + ``quoteChildId``
    together are what a Booking call must echo back."""

    vendor_id: int
    vehicle_category_id: str
    vehicle_type_id: str
    quotation_id: str
    quote_child_id: str
    fare: FareBreakup
    pax_count: int
    luggage_count: int
    benefits: tuple[Any, ...] = field(default_factory=tuple)
    policies: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VehicleGroup:
    vehicle_type: str
    vehicle_category: str
    label: str | None
    model_name: str | None
    pax_capacity: int
    luggage_capacity: int
    vehicle_images: tuple[str, ...]
    quotes: tuple[CabQuote, ...]


@dataclass(frozen=True)
class QuotesResult:
    journey_info: Mapping[str, Any]
    route_details: Mapping[str, Any]
    groups: tuple[VehicleGroup, ...]


def _fare_breakup(raw: Mapping[str, Any]) -> FareBreakup:
    return FareBreakup(
        onward_fare=float(raw.get("onwardFare") or 0), backward_fare=float(raw.get("backwardFare") or 0),
        total_fare=float(raw.get("totalFare") or 0), onward_tax=float(raw.get("onwardTax") or 0),
        backward_tax=float(raw.get("backwardTax") or 0), total_tax=float(raw.get("totalTax") or 0),
    )


def parse_quotes(payload: Mapping[str, Any]) -> QuotesResult:
    data = _unwrap(payload)
    groups = []
    for g in data.get("quotesInfo") or []:
        quotes = tuple(
            CabQuote(
                vendor_id=int(q.get("vendorId") or 0),
                vehicle_category_id=str(q.get("vehicleCategoryId") or ""),
                vehicle_type_id=str(q.get("vehicleTypeId") or ""),
                quotation_id=str(q.get("quotationId") or ""),
                quote_child_id=str(q.get("quoteChildId") or ""),
                fare=_fare_breakup(q.get("fareBreakup") or {}),
                pax_count=int(q.get("paxCount") or 0),
                luggage_count=int(q.get("luggageCount") or 0),
                benefits=tuple(q.get("benefits") or ()),
                policies=q.get("policies") or {},
            )
            for q in (g.get("quotes") or [])
        )
        groups.append(VehicleGroup(
            vehicle_type=g.get("vehicleType") or "", vehicle_category=g.get("vehicleCategory") or "",
            label=g.get("label"), model_name=g.get("modelName"),
            pax_capacity=int(g.get("paxCapacity") or 0), luggage_capacity=int(g.get("luggageCapacity") or 0),
            vehicle_images=tuple(g.get("vehicleImages") or ()), quotes=quotes,
        ))
    return QuotesResult(
        journey_info=data.get("journeyInfo") or {}, route_details=data.get("routeDetails") or {},
        groups=tuple(groups),
    )


# --------------------------------------------------------------------------- #
# Booking (/cabs/v2/booking)
# --------------------------------------------------------------------------- #
def booking_body(
    *, journey_info: Mapping[str, Any], route_detail: Mapping[str, Any], quote: CabQuote,
    pricing_info: Mapping[str, Any], passenger: Mapping[str, Any],
    service_request: str = "", consent: str = "yes",
    agent_email: str, agent_phone: str, agent_id: int | str,
) -> dict:
    return {
        "journeyInfo": dict(journey_info), "routeDetail": dict(route_detail), "addons": [],
        "quotationInfo": {
            "vehicleType": quote.vehicle_type_id, "vehicleCategory": quote.vehicle_category_id,
            "quoteId": quote.quotation_id, "childQuoteId": quote.quote_child_id,
            "paxCount": quote.pax_count, "luggageCount": quote.luggage_count, "vendorId": quote.vendor_id,
        },
        "pricingInfo": dict(pricing_info),
        "passengerDetail": dict(passenger),
        "serviceRequest": service_request, "consent": consent,
        "agentEmail": agent_email, "agentPhone": agent_phone, "agentId": agent_id, "vendorId": quote.vendor_id,
    }


@dataclass(frozen=True)
class CabBooking:
    booking_id: str
    status: str
    total_price: float
    currency: str
    payment_status: str
    tracking_link: str | None
    ride_status: str | None
    amendment_allowed: bool
    raw: Mapping[str, Any]


def parse_booking(payload: Mapping[str, Any]) -> CabBooking:
    data = _unwrap(payload)
    return CabBooking(
        booking_id=str(data.get("id") or ""), status=str(data.get("status") or ""),
        total_price=float(data.get("totalPrice") or 0), currency=str(data.get("currency") or "INR"),
        payment_status=str(data.get("paymentStatus") or ""), tracking_link=data.get("trackingLink"),
        ride_status=data.get("rideStatus"), amendment_allowed=bool(data.get("amendmentAllowed")),
        raw=data,
    )


# --------------------------------------------------------------------------- #
# Get Booking Details (/cabs/v1/booking/details)
# --------------------------------------------------------------------------- #
def parse_booking_details(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    data = _unwrap(payload)
    rows = data if isinstance(data, Sequence) else (data,)
    return tuple(rows)


# --------------------------------------------------------------------------- #
# Payment (/cabs/v1/payment/create) — debits the agent's TripJack wallet
# --------------------------------------------------------------------------- #
def payment_body(
    *, amount: float, pay_user_id: str, booking_id: str,
    payment_medium: str = "WALLET", op_type: str = "DEBIT",
    product: str = "CAB", transaction_type: str = "PAID_FOR_ORDER",
) -> dict:
    return {
        "amount": amount, "payUserId": pay_user_id, "paymentMedium": payment_medium,
        "bookingId": booking_id, "opType": op_type, "product": product, "transactionType": transaction_type,
    }


# --------------------------------------------------------------------------- #
# Amendment (/cabs/v1/amendment) — cancellation only, per the docs
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class AmendmentQuote:
    booking_id: str
    amend_type: str
    description: str
    tj_amendment_charge: float
    tj_management_fee: float
    refund_amount: float
    amount_payable: float
    raw: Mapping[str, Any]


def parse_amendment(payload: Mapping[str, Any]) -> AmendmentQuote:
    data = _unwrap(payload)
    row = data.get("amendment") or data
    return AmendmentQuote(
        booking_id=str(row.get("bookingId") or ""), amend_type=str(row.get("amendType") or ""),
        description=str(row.get("description") or ""),
        tj_amendment_charge=float(row.get("tjAmendmentCharge") or 0),
        tj_management_fee=float(row.get("tjManagementFee") or 0),
        refund_amount=float(row.get("refundAmount") or 0),
        amount_payable=float(row.get("amountPayable") or 0),
        raw=row,
    )


def amendment_cancel_body(booking_id: str) -> dict:
    return {"bookingId": booking_id, "amendmentType": AMENDMENT_CANCELLATION}
