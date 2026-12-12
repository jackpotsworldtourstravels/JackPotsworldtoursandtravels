"""Curated For You — themed collections over the ACTUAL hotel catalogue (Feature 4).

A read-only DEMO recommendation layer. It never books, prices or writes anything;
it reads the active ``customer_hotels`` and sorts their real ids into six themed
collections using TRANSPARENT heuristics that are explained, per collection, in the
``logic`` field the API returns. The heuristics only ever read attributes the
catalogue already records (city, star rating, nightly rate, amenities, highlights,
property type), and relative bands (budget/luxury) are computed from the catalogue's
own price range — so the recommendation is honest demo logic, not a hidden model
and not a factual claim about any property.

A collection is only returned when at least one real hotel matches it; the caller
decides whether to show an empty state. Order within a collection is by guest
rating then id, so the strongest match leads.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models_customer import CustomerHotel
from app.services import customer_hotel_catalog_service as catalog


def _hay(h) -> str:
    """A lowercase haystack of the text fields a keyword rule reads."""
    parts: list[str] = [h.name or "", h.location or "", h.city or "", h.property_type or ""]
    parts += list(h.amenities or [])
    parts += list(h.highlights or [])
    return " | ".join(p.lower() for p in parts)


def _price(h) -> float:
    try:
        return float(h.price_per_night or 0)
    except (TypeError, ValueError):
        return 0.0


def _rating(h) -> float:
    try:
        return float(h.guest_rating or 0)
    except (TypeError, ValueError):
        return 0.0


# Keyword sets for the text-matched themes (matched against :func:`_hay`).
_BEACH_WORDS = ("beach", "beachfront", "sea-view", "sea view", "seaside", "coast", "shore", "ocean")
_FAMILY_WORDS = ("family", "kids", "kid ", "children", "connecting", "play area", "cot", "crib")
_WEEKEND_WORDS = ("weekend", "getaway", "retreat", "hill-station", "hill station", "villa", "lakeside")


def _bands(hotels: list) -> tuple[float, float]:
    """(budget_ceiling, luxury_floor) derived from the catalogue's own price range.

    Budget = the lowest 25% of the range; luxury = the top 30%. Relative to whatever
    is actually in the catalogue, so the bands stay sensible as it grows.
    """
    prices = [_price(h) for h in hotels if _price(h) > 0]
    if not prices:
        return (0.0, 0.0)
    lo, hi = min(prices), max(prices)
    span = hi - lo
    return (lo + span * 0.25, lo + span * 0.70)


def curate(hotels: list) -> list[dict]:
    """Sort hotels into the six themed collections. Pure and side-effect free.

    Returns an ordered list of ``{key, label, description, logic, hotels}`` dicts,
    omitting any collection no hotel matched. ``hotels`` holds the real catalogue
    objects (ordered by rating then id) for the caller to serialise.
    """
    budget_ceiling, luxury_floor = _bands(hotels)

    def match_beachfront(h) -> bool:
        return any(w in _hay(h) for w in _BEACH_WORDS)

    def match_luxury(h) -> bool:
        return (h.star_rating or 0) >= 5 or _price(h) >= luxury_floor

    def match_family(h) -> bool:
        return any(w in _hay(h) for w in _FAMILY_WORDS)

    def match_weekend(h) -> bool:
        return any(w in _hay(h) for w in _WEEKEND_WORDS) or (h.property_type in ("Homestay", "Villa"))

    def match_budget(h) -> bool:
        return _price(h) <= budget_ceiling or (h.star_rating or 0) <= 3

    specs = [
        ("beachfront", "Beachfront stays",
         "Stays on or beside a beach.",
         "Demo logic: destinations and properties whose location, amenities or highlights mention a beach or the sea.",
         match_beachfront),
        ("luxury", "Luxury escapes",
         "Five-star addresses and our most indulgent stays.",
         "Demo logic: 5-star properties, or those whose nightly rate is in the top 30% of the catalogue's range.",
         match_luxury),
        ("family", "Family-friendly stays",
         "Room to spread out, with something for the kids.",
         "Demo logic: properties whose amenities or highlights mention family rooms, connecting rooms or a kids' area.",
         match_family),
        ("weekend", "Weekend getaways",
         "Short breaks within easy reach.",
         "Demo logic: hill, lakeside and villa/homestay stays, or those tagged as a weekend getaway.",
         match_weekend),
        ("budget", "Budget-friendly stays",
         "Great value for the nightly rate.",
         "Demo logic: nightly rate in the lowest 25% of the catalogue's range, or 3-star and under.",
         match_budget),
    ]

    out: list[dict] = []
    for key, label, desc, logic, pred in specs:
        matched = [h for h in hotels if pred(h)]
        matched.sort(key=lambda h: (-_rating(h), h.customer_hotel_id))
        if matched:
            out.append({"key": key, "label": label, "description": desc,
                        "logic": logic, "hotels": matched})

    popular = _popular_destinations(hotels)
    if popular:
        out.append(popular)
    return out


def _popular_destinations(hotels: list) -> dict | None:
    """Top-rated stays from the catalogue's most-featured destinations.

    Cities are ranked by how many active properties they hold (then by their best
    rating); the top three cities each contribute their two highest-rated hotels.
    This is a demo stand-in for "popular" — it reads nothing but the catalogue.
    """
    by_city: dict[str, list] = {}
    for h in hotels:
        if h.city:
            by_city.setdefault(h.city, []).append(h)
    if not by_city:
        return None

    def best_rating(rows) -> float:
        return max((_rating(h) for h in rows), default=0.0)

    ranked_cities = sorted(by_city.items(), key=lambda kv: (-len(kv[1]), -best_rating(kv[1]), kv[0]))
    picked: list = []
    for _city, rows in ranked_cities[:3]:
        rows = sorted(rows, key=lambda h: (-_rating(h), h.customer_hotel_id))
        picked.extend(rows[:2])
    if not picked:
        return None
    return {
        "key": "popular",
        "label": "Popular destinations",
        "description": "Top-rated stays in our most-featured destinations.",
        "logic": "Demo logic: the three destinations with the most properties, each represented by its two highest-rated stays.",
        "hotels": picked,
    }


def build(db: Session) -> list[dict]:
    """Fetch the active catalogue and return its curated collections.

    Uses :func:`search_hotels` with no filters so each row carries the same H3
    geography (nearest airport) and eager-loaded rooms the results grid gets, and
    a curated card renders identically to a search card.
    """
    hotels = catalog.search_hotels(db)
    return curate(hotels)
