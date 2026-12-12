"""Canonical vocabularies for structured hotel attributes — Phase 2.1.

ONE SOURCE OF TRUTH, SHARED THREE WAYS. The Pydantic response/request schemas
(``customer_hotel_booking.py``, ``catalogue_admin.py``), the admin catalogue
service (``catalogue_hotel_admin_service.py``) and the DB CHECK constraints in
migration ``0105`` all read the same tuples below, so a value the database
accepts is exactly a value the API accepts, and nothing can drift between them.

STORED AS DISPLAY STRINGS, NOT CODES. The existing ``amenities``/``perks``
arrays already store what the card shows ("Pool", "Free Wi-Fi"); these follow
that convention, so the results grid, the filter rail (``hotel-filters.js``)
and the details page render them with no code→label table. ``clean_*`` is
case-insensitive on input and returns the canonical casing, so "sea" from an
API client is stored as "Sea".

VALIDATION IS ADDITIVE AND NEVER INVENTS. An empty/absent value stays empty —
a property with no recorded type is not forced to be a "Hotel". Only a value
that is present AND not in the vocabulary is rejected.
"""
from __future__ import annotations

#: A property is exactly one of these (scalar column ``property_type``).
PROPERTY_TYPES: tuple[str, ...] = ("Hotel", "Apartment", "Villa", "Resort", "Homestay")

#: A property may carry any subset (array column ``house_rules``).
HOUSE_RULES: tuple[str, ...] = (
    "Self check-in",
    "Smoking allowed",
    "All-male groups allowed",
    "Unmarried couples allowed",
    "Alcohol allowed",
    "Pets allowed",
)

#: A property may carry any subset (array column ``booking_preferences``).
BOOKING_PREFERENCES: tuple[str, ...] = (
    "Caretaker",
    "Instant Book",
    "Entire property",
    "Star Host",
)

#: A room has exactly one (scalar column ``room_view``).
ROOM_VIEWS: tuple[str, ...] = ("Garden", "City", "Sea", "Pool")

#: A room may carry any subset (array column ``room_amenities``). Deliberately
#: SEPARATE from property-level ``amenities`` — a bathtub is a fact about a room,
#: not the building.
ROOM_AMENITIES: tuple[str, ...] = (
    "Air conditioning",
    "TV",
    "Minibar",
    "Balcony",
    "Bathtub",
    "Jacuzzi",
    "Kitchenette",
    "Fireplace",
    "Private pool",
    "Coffee maker",
    "Safe",
    "Workspace",
)


class HotelAttributeError(ValueError):
    """A structured-attribute value is not in its vocabulary."""


def _index(vocab: tuple[str, ...]) -> dict[str, str]:
    return {v.lower(): v for v in vocab}


def clean_scalar(value, vocab: tuple[str, ...], *, field: str) -> str | None:
    """Canonicalise one value against ``vocab``; ``None``/blank stays ``None``.

    Raises :class:`HotelAttributeError` for a non-blank value the vocabulary
    does not contain.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    canon = _index(vocab).get(text.lower())
    if canon is None:
        raise HotelAttributeError(
            f"{field}: {value!r} is not a supported value. "
            f"Choose one of: {', '.join(vocab)}."
        )
    return canon


def clean_list(values, vocab: tuple[str, ...], *, field: str) -> list[str]:
    """Canonicalise a list against ``vocab``, de-duplicated, order preserved.

    ``None``/empty returns ``[]``. Raises :class:`HotelAttributeError` on the
    first value the vocabulary does not contain, so an admin typo is a named
    422 rather than a silently dropped choice.
    """
    if not values:
        return []
    index = _index(vocab)
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        canon = index.get(text.lower())
        if canon is None:
            raise HotelAttributeError(
                f"{field}: {value!r} is not a supported value. "
                f"Choose from: {', '.join(vocab)}."
            )
        if canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out
