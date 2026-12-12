"""TBO SSR (seats, meals, extra baggage), read the way TBO actually sends it.

Written against the REAL UAT capture
``backend/tbo_cert_logs/sample/20261205T122939_005_SSR_response.json`` rather
than against our own mock, because the two differed in ways that broke the
customer flow:

  * Each group starts with a PLACEHOLDER entry — ``NoSeat`` (``RowNo "0"``),
    ``NoMeal``, ``NoBaggage`` — that is not a purchasable item.
  * ``Description`` is an integer enum (``2`` in every UAT entry), NOT text. The
    human label for a meal is ``AirlineDescription``; baggage has only
    ``Weight``. What the ``Description`` values mean is not documented in the
    pages read, so it is never shown and never interpreted here.
  * Prices are in ``Price`` (not ``Amount``); seat availability is
    ``AvailablityType`` (TBO's spelling), where ``1`` is the only open value seen
    (UAT: 174 seats at 1, 15 at 3, the placeholder at 0).
  * ``SeatDynamic[seg].SegmentSeat[seg].RowSeats[row].Seats[seat]``;
    ``MealDynamic`` and ``Baggage`` are ``[segment][item]``.

The raw TBO objects are kept VERBATIM: TBO expects the selected SSR object to be
echoed back in the LCC Ticket request, so nothing here rewrites one.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

#: Placeholder codes TBO puts first in each SSR group. Not purchasable.
PLACEHOLDER_CODES = frozenset({"NoSeat", "NoMeal", "NoBaggage"})
#: ``AvailablityType`` value for a seat that can be selected.
SEAT_OPEN = 1


def _group(raw: Mapping[str, Any] | None, *keys: str) -> list:
    """The first present group under any of ``keys`` (raw TBO keys or the
    ``{seats, meals, baggage}`` shape our ancillaries route returns)."""
    raw = raw or {}
    for k in keys:
        if raw.get(k):
            return list(raw[k])
    return []


def _flatten(segments: Iterable) -> list[dict]:
    out: list[dict] = []
    for seg in segments or []:
        for item in (seg if isinstance(seg, list) else [seg]):
            if isinstance(item, Mapping):
                out.append(dict(item))
    return out


def is_placeholder(item: Mapping[str, Any]) -> bool:
    return str(item.get("Code") or "") in PLACEHOLDER_CODES


def seats(raw: Mapping[str, Any] | None) -> list[dict]:
    """Every real seat (placeholders and row 0 removed), verbatim."""
    out: list[dict] = []
    for sd in _group(raw, "SeatDynamic", "seats"):
        for ss in (sd or {}).get("SegmentSeat") or []:
            for rs in (ss or {}).get("RowSeats") or []:
                for s in (rs or {}).get("Seats") or []:
                    if not isinstance(s, Mapping) or is_placeholder(s):
                        continue
                    try:
                        if int(str(s.get("RowNo") or "0")) <= 0:
                            continue
                    except ValueError:
                        continue
                    out.append(dict(s))
    return out


def meals(raw: Mapping[str, Any] | None) -> list[dict]:
    return [m for m in _flatten(_group(raw, "MealDynamic", "meals")) if not is_placeholder(m)]


def baggage(raw: Mapping[str, Any] | None) -> list[dict]:
    return [b for b in _flatten(_group(raw, "Baggage", "baggage")) if not is_placeholder(b)]


def seat_is_open(seat: Mapping[str, Any]) -> bool:
    try:
        return int(seat.get("AvailablityType")) == SEAT_OPEN
    except (TypeError, ValueError):
        return False


def price(item: Mapping[str, Any]) -> float:
    try:
        return float(item.get("Price") or 0)
    except (TypeError, ValueError):
        return 0.0


def meal_label(meal: Mapping[str, Any]) -> str:
    """``AirlineDescription`` (TBO wraps some in literal quotes), else the code."""
    text = str(meal.get("AirlineDescription") or "").strip().strip('"').strip()
    return text or str(meal.get("Code") or "Meal")


def baggage_label(bag: Mapping[str, Any]) -> str:
    weight = bag.get("Weight")
    try:
        w = float(weight)
    except (TypeError, ValueError):
        w = 0
    if w > 0:
        return f"{int(w) if w == int(w) else w} kg extra baggage"
    return str(bag.get("Code") or "Extra baggage")


def find(items: Iterable[Mapping[str, Any]], code: str) -> dict | None:
    """The first item with this ``Code`` (codes repeat per segment; the first
    segment's entry is used — see the multi-segment gap in the QA report)."""
    for it in items:
        if str(it.get("Code")) == str(code):
            return dict(it)
    return None
