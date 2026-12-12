"""Map TripJack's own shapes onto the customer-facing cab contract.

The fleet path (``customer_cab_pricing_service``) prices every car itself from
the database rate card and a fixed Telangana/Andhra Pradesh gazetteer. TripJack
is the opposite: it is a vendor marketplace, so THE VENDOR SETS THE FARE and
the location is anywhere Google Places knows about. This module never invents
a price or a distance — it only reshapes what TripJack already returned into
the same field names the frontend's fleet results use (``fare.total``,
``car.name`` ...), so the UI can render either supplier with one card
component, each tagged ``"provider"``.

``quote_key`` — (vendor_id, quotation_id, quote_child_id) — is what the
customer's choice carries forward; booking creation re-fetches quotes and
matches by this key, exactly like the fleet path re-prices from the rate card
rather than trusting a client-sent fare (see ``customer_cab_booking_service``).
"""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from app.integrations.tripjack_cab import schemas

PROVIDER = "tripjack"


def quote_key(quote: schemas.CabQuote) -> tuple[int, str, str]:
    return quote.vendor_id, quote.quotation_id, quote.quote_child_id


def _distance_km(journey_info: dict) -> float:
    raw = str(journey_info.get("distance") or "0").strip()
    digits = "".join(c for c in raw if c.isdigit() or c == ".")
    try:
        return float(digits) if digits else 0.0
    except ValueError:
        return 0.0


def quote_card(quote: schemas.CabQuote, group: schemas.VehicleGroup) -> dict:
    """One TripJack quote as a car-result card — the same shape
    ``customer_cab_pricing_service.search()`` produces for a fleet car."""
    fare = quote.fare
    total = round(fare.total_fare, 2)
    tax = round(fare.onward_tax + fare.backward_tax, 2)
    subtotal = round(total - tax, 2)
    gst_pct = round((tax / subtotal * 100), 2) if subtotal else 0.0
    pol = quote.policies or {}
    return {
        "provider": PROVIDER,
        "vendor_id": quote.vendor_id,
        "quote_key": {
            "vendor_id": quote.vendor_id, "quotation_id": quote.quotation_id,
            "quote_child_id": quote.quote_child_id,
        },
        "code": f"tripjack:{quote.vehicle_type_id}:{quote.vehicle_category_id}",
        "name": group.model_name or group.label or quote.vehicle_type_id,
        "category": (quote.vehicle_category_id or "").lower(),
        "seats": quote.pax_count or group.pax_capacity,
        "luggage": quote.luggage_count or group.luggage_capacity,
        "fare": {
            "subtotal": subtotal, "gst_pct": gst_pct, "gst": tax, "discount": 0,
            "total": total, "currency": "INR", "coupon_code": None,
        },
        "inclusions": list(pol.get("inclusions") or []),
        "exclusions": list(pol.get("exclusions") or []),
        "cancellation_policy": pol.get("cancellationPolicy") or [],
        "amendment_policy": pol.get("amendmentPolicy"),
    }


def search_envelope(result: schemas.QuotesResult) -> dict:
    """The TripJack analogue of ``customer_cab_pricing_service.search()``'s
    return value: ``{trip, results}``, tagged with ``provider``."""
    results = []
    for group in result.groups:
        for q in group.quotes:
            results.append(quote_card(q, group))
    ji = result.journey_info
    return {
        "provider": PROVIDER,
        "trip": {
            "journey_type": ji.get("journeyType"), "trip_type": ji.get("tripType"),
            "pickup_at": ji.get("pickupDateTime"), "return_at": ji.get("returnDateTime"),
            "distance_km": _distance_km(ji), "duration_min": ji.get("duration"),
        },
        "results": results,
    }


def find_quote(result: schemas.QuotesResult, key: tuple[int, str, str]) -> tuple[schemas.CabQuote, schemas.VehicleGroup] | None:
    """Re-match a customer's choice against a FRESH quotes call. Never trust a
    client-sent fare — this is how the fleet path re-prices from the rate
    card, just against a live supplier instead of a database row."""
    for group in result.groups:
        for q in group.quotes:
            if quote_key(q) == key:
                return q, group
    return None


def _d(v: float) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"))


def booking_snapshot(quote: schemas.CabQuote, group: schemas.VehicleGroup, result: schemas.QuotesResult) -> dict[str, Any]:
    """The fields ``customer_cab_booking_service`` needs to write a
    ``CustomerCabBooking`` row FOR THIS SUPPLIER — shaped to satisfy the same
    DB check constraints the fleet path's snapshot does
    (``subtotal = base_fare + ...``, ``total_amount = subtotal + gst - discount``).
    Every non-tax rupee of the vendor's fare is folded into ``base_fare``;
    TripJack gives us no further breakdown to split it by.
    """
    fare = quote.fare
    base_fare = _d(fare.onward_fare + fare.backward_fare)
    gst = _d(fare.onward_tax + fare.backward_tax)
    zero = Decimal("0.00")
    subtotal = base_fare
    total = subtotal + gst
    gst_pct = (gst / subtotal * 100).quantize(Decimal("0.01")) if subtotal else zero
    km = Decimal(str(_distance_km(dict(result.journey_info))))
    return {
        "model_code": f"tripjack:{quote.vehicle_type_id}:{quote.vehicle_category_id}",
        "model_name": group.model_name or group.label or quote.vehicle_type_id,
        "category": (quote.vehicle_category_id or "standard").lower(),
        "seats": quote.pax_count or group.pax_capacity or 4,
        "distance_km": km, "billable_km": km,
        "duration_min": int(result.journey_info.get("duration") or 0) or None,
        "base_fare": base_fare, "km_charge": zero, "driver_allowance": zero,
        "night_charge": zero, "toll_charge": zero, "airport_fee": zero,
        "subtotal": subtotal, "gst_pct": gst_pct, "gst": gst,
        "discount": zero, "total_amount": total, "currency": "INR", "coupon_code": None,
        "pricing_version": None,
        "fare_breakdown": {
            "provider": PROVIDER, "vendor_id": quote.vendor_id,
            "vehicle_type_id": quote.vehicle_type_id, "vehicle_category_id": quote.vehicle_category_id,
            "quotation_id": quote.quotation_id, "quote_child_id": quote.quote_child_id,
            "fare": {"onward_fare": fare.onward_fare, "backward_fare": fare.backward_fare,
                      "onward_tax": fare.onward_tax, "backward_tax": fare.backward_tax,
                      "total_fare": fare.total_fare},
            "inclusions": list((quote.policies or {}).get("inclusions") or []),
            "exclusions": list((quote.policies or {}).get("exclusions") or []),
            # 0113 — frozen verbatim from the quotes call that matched this
            # booking, so a later booking-creation step (possibly minutes or
            # hours after this quote) can build the SAME journeyInfo/routeDetail
            # TripJack's Booking API expects, without reconstructing it from our
            # own stored columns and risking a mismatch with what was quoted.
            "journey_info": dict(result.journey_info or {}),
            "route_detail": dict(result.route_details or {}),
        },
        "cancellation_policy": {
            "provider": PROVIDER,
            "rules": (quote.policies or {}).get("cancellationPolicy") or [],
            "amendment_policy": (quote.policies or {}).get("amendmentPolicy"),
        },
    }
