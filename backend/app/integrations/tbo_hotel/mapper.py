"""Translate TBO hotel payloads into ours, and never invent a value.

Two directions, mirroring the flight mapper:

  * OUT: TBO Search options -> a normalised hotel/room shape the app can render,
    plus ``supplier_*`` fields carrying TBO's own references (HotelCode,
    BookingCode) and price untouched.

  * IN: our room/guest inputs -> the ``HotelRoomsDetails`` array that Book wants.

THE ONE RULE: what TBO does not state we show as unknown (``None``), never a
default. ``BookingCode`` is the handle that threads Search -> PreBook -> Book;
``NetAmount`` from PreBook is the authoritative price Book must echo.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.integrations.tbo_hotel.schemas import TBOHotelOption, TBOHotelRoom

SUPPLIER = "tbo"

#: PaxType — Adult / Child (Age mandatory, <= 12).
PAX_ADULT = 1
PAX_CHILD = 2


def _num(value: Any) -> float | None:
    """Coerce a numeric-ish value to float, or None — never raises, never guesses."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def room_to_dict(room: TBOHotelRoom) -> dict:
    """One TBO room rate into our normalised room shape."""
    total = room.total_fare
    return {
        "booking_code": room.booking_code,
        "name": list(room.name),
        "mealPlan": room.meal_type,
        "refundable": room.is_refundable,
        "baseFare": room.base_price,
        "taxes": room.total_tax,
        "total": total,
        "cancelPolicies": [dict(c) for c in room.cancel_policies],
        # ---- supplier references ---------------------------------------- #
        "supplier": SUPPLIER,
        "supplier_booking_code": room.booking_code,
        "supplier_total_amount": total,
    }


def option_to_hotel(option: TBOHotelOption) -> dict:
    """One TBO hotel option (a HotelCode + its rooms) into our hotel shape.

    The descriptive content (name, images, address, rating) is NOT in the
    Search response — it comes from the static-content HotelDetails call, keyed
    by ``supplier_hotel_code``. We carry the code and leave the content fields
    ``None`` rather than inventing them here.
    """
    return {
        "supplier": SUPPLIER,
        "supplier_hotel_code": option.hotel_code,
        "currency": option.currency,
        "name": None,
        "location": None,
        "rooms": [room_to_dict(r) for r in option.rooms],
    }


def options_to_hotels(options: Sequence[TBOHotelOption]) -> list[dict]:
    return [option_to_hotel(o) for o in options]


# --------------------------------------------------------------------------- #
# Static content (TBO Holidays HotelDetails) + the site's search-result shape
# --------------------------------------------------------------------------- #

#: TBO Holidays states a star rating as a word; map to the integer the site's
#: results card reads. Unknown -> 0 (shown as "unrated"), never guessed up.
_RATING_WORDS = {
    "onestar": 1, "twostar": 2, "threestar": 3, "fourstar": 4, "fivestar": 5,
    "all": 0, "": 0,
}


def _rating_to_int(value: Any) -> int:
    if isinstance(value, (int, float)):
        return int(value) if 0 <= int(value) <= 5 else 0
    return _RATING_WORDS.get(str(value or "").strip().lower(), 0)


def static_content(payload: Mapping[str, Any]) -> dict[str, dict]:
    """TBO Holidays ``/Hoteldetails`` into ``{hotel_code: content}``.

    Content carries the descriptive fields Search does NOT — name, rating,
    address, images, amenities, coordinates — read defensively: anything TBO
    omits stays absent rather than being fabricated. ``images`` is the list of
    URLs TBO returns; an empty list means the caller shows its own fallback.
    """
    details = payload.get("HotelDetails")
    if isinstance(details, Mapping):
        details = [details]
    out: dict[str, dict] = {}
    for h in details or []:
        if not isinstance(h, Mapping):
            continue
        code = h.get("HotelCode")
        if code is None:
            continue
        images = h.get("Images")
        if isinstance(images, str):
            images = [images]
        facilities = h.get("HotelFacilities") or h.get("Facilities") or []
        if isinstance(facilities, str):
            facilities = [f.strip() for f in facilities.split(",") if f.strip()]
        out[str(code)] = {
            "name": h.get("HotelName"),
            "stars": _rating_to_int(h.get("HotelRating")),
            "address": h.get("Address"),
            "city": h.get("CityName"),
            "country": h.get("CountryName"),
            "description": h.get("Description"),
            "images": [u for u in (images or []) if isinstance(u, str)],
            "amenities": [str(f) for f in facilities][:12],
            "latitude": _num(h.get("Latitude")),
            "longitude": _num(h.get("Longitude")),
            "guest_rating": _num(h.get("TripAdvisorRating") or h.get("GuestRating")),
        }
    return out


def option_to_search_result(
    option: TBOHotelOption,
    content: Mapping[str, Any] | None,
    *,
    nights: int = 1,
    provider: str = SUPPLIER,
) -> dict:
    """A TBO Search option + its static content -> the site's results-card shape.

    This is the shape ``normaliseHotel()`` reads (``id, name, image, stars,
    location, pricePerNight, amenities, ...``), so a supplier result renders
    through the SAME grid/card/details path as a catalogue property — no
    frontend fork. Descriptive fields come only from ``content``; price and
    room data come only from TBO's own numbers. Nothing is invented: a missing
    name stays the hotel code, missing images stay empty (fallback shown).
    """
    content = content or {}
    rooms = [room_to_dict(r) for r in option.rooms]
    totals = [r["total"] for r in rooms if r.get("total") is not None]
    nights = max(1, int(nights or 1))
    cheapest = min(totals) if totals else None
    per_night = round(cheapest / nights, 2) if cheapest is not None else None
    meal_plans = sorted({r["mealPlan"] for r in rooms if r.get("mealPlan")})
    refundable_any = any(r.get("refundable") is True for r in rooms)
    images = list(content.get("images") or [])
    location = content.get("address") or content.get("city")
    return {
        "id": f"{provider}:{option.hotel_code}",
        "name": content.get("name") or (f"Hotel {option.hotel_code}" if option.hotel_code else "Hotel"),
        # image is a legacy single-key; the results card prefers provider_images.
        "image": images[0] if images else None,
        "stars": int(content.get("stars") or 0),
        "guest_rating": content.get("guest_rating"),
        "location": location,
        "distanceKm": None,
        "pricePerNight": per_night,
        "amenities": list(content.get("amenities") or []),
        "cancellation_policy": "Free cancellation available" if refundable_any else "Non-refundable",
        "meal_plans": meal_plans,
        "free_cancellation": refundable_any,
        # Provider identity + imagery, forwarded verbatim. ``source`` is the
        # supplier so the frontend's HotelPhoto trusts provider imagery; an
        # empty ``provider_images`` falls through to the professional fallback.
        "source": provider,
        "provider_images": [{"url": u, "source": provider} for u in images],
        "currency": option.currency,
        "rooms": rooms,
        "supplier": provider,
        "supplier_hotel_code": option.hotel_code,
        "provider": provider,
        "mock": provider == "mock",
    }


# --------------------------------------------------------------------------- #
# Booking direction
# --------------------------------------------------------------------------- #

_PAX_TYPE_MAP = {"adult": PAX_ADULT, "adt": PAX_ADULT, "": PAX_ADULT, "child": PAX_CHILD, "chd": PAX_CHILD}


def _pax_type(value: Any) -> int:
    if isinstance(value, int):
        return value if value in (PAX_ADULT, PAX_CHILD) else PAX_ADULT
    return _PAX_TYPE_MAP.get((str(value) or "").strip().lower(), PAX_ADULT)


def _passenger(guest: Mapping[str, Any], *, is_lead: bool) -> dict:
    """One guest -> a TBO ``HotelPassenger``. Lead carries Phoneno + Email."""
    pax_type = _pax_type(guest.get("pax_type") or guest.get("type") or guest.get("PaxType"))
    entry: dict[str, Any] = {
        "Title": guest.get("title") or guest.get("Title"),
        "FirstName": guest.get("first_name") or guest.get("FirstName"),
        "MiddleName": guest.get("middle_name") or guest.get("MiddleName"),
        "LastName": guest.get("last_name") or guest.get("LastName"),
        "PaxType": pax_type,
        "LeadPassenger": bool(is_lead),
        "PassportNo": guest.get("passport_no") or guest.get("PassportNo"),
        "PAN": guest.get("pan") or guest.get("PAN"),
    }
    if pax_type == PAX_CHILD:
        age = guest.get("age") or guest.get("Age")
        entry["Age"] = int(age) if age is not None else None
    if is_lead:
        entry["Phoneno"] = guest.get("mobile") or guest.get("phoneno") or guest.get("Phoneno")
        entry["Email"] = guest.get("email") or guest.get("Email")
    return {k: v for k, v in entry.items() if v is not None}


def rooms_to_book(rooms_guests: Sequence[Sequence[Mapping[str, Any]]]) -> list[dict]:
    """Our per-room guest lists -> ``HotelRoomsDetails`` for Book.

    ``rooms_guests`` is one list of guests per room. The first guest of each
    room is its lead (unless one is flagged). Exactly one guest per room carries
    the contact details, as TBO requires.
    """
    out: list[dict] = []
    for guests in rooms_guests:
        lead_marked = any(g.get("is_lead") or g.get("LeadPassenger") for g in guests)
        passengers = [
            _passenger(g, is_lead=bool(g.get("is_lead") or g.get("LeadPassenger")) or (not lead_marked and i == 0))
            for i, g in enumerate(guests)
        ]
        out.append({"HotelPassenger": passengers})
    return out
