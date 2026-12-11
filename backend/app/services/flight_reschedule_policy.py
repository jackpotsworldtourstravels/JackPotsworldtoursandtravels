"""Demo flight RESCHEDULE policy — Phase 3B.

WHAT THIS IS. In demo supplier mode it answers "which other flights could this
booking move to, and what would the change cost" — the server-priced
alternatives (same route, a chosen date), the change fee, and the fare
difference. It is the reschedule sibling of ``flight_cancellation_policy``, and
like it: a pure, test-covered module, configurable, separate from the booking /
payment / supplier-adapter services so demo behaviour never leaks into the live
path. A LIVE supplier prices a reissue from its own offer through its adapter.

THE MONEY RULE. A reschedule is PAYABLE, never a refund — airlines do not refund
a down-fare on a reissue (see change_request_service._quote_reschedule). So
``amount_payable = max(0, fare_difference) + change_fee`` and there is no refund.

PRICES COME FROM THE SERVER. Alternatives are the demo board's own flights for
the booking's route, priced by ``customer_pricing_service.flight_fare`` from the
board's own duration — never from anything the client sends (audit JP-01).
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.config import settings
from app.services import customer_pricing_service as pricing
from app.services import demo_flight_board as board

_Q = Decimal("0.01")
_CODE_NUM = re.compile(r"^([A-Z0-9]{2})(\d+)$")

#: Airline names for the carriers that appear on the demo board.
_AIRLINES = {
    "AI": "Air India", "6E": "IndiGo", "QP": "Akasa Air",
    "IX": "Air India Express", "GF": "Gulf Air", "UK": "Vistara", "SG": "SpiceJet",
}


def _money(v: Any) -> Decimal:
    return Decimal(str(v or 0)).quantize(_Q, rounding=ROUND_HALF_UP)


def change_fee() -> Decimal:
    """The flat demo change fee kept on a date change. Configurable."""
    return _money(getattr(settings, "flight_reschedule_change_fee", 1500))


def flight_label(flight_number: str) -> str:
    """``AI1806`` -> ``AI 1806`` for display; unknown shapes pass through."""
    m = _CODE_NUM.match(board.canonical(flight_number))
    return f"{m.group(1)} {m.group(2)}" if m else str(flight_number or "")


def airline_of(flight_number: str) -> str:
    m = _CODE_NUM.match(board.canonical(flight_number))
    return _AIRLINES.get(m.group(1), "") if m else ""


def _duration_label(minutes: int | None) -> str | None:
    if not minutes or minutes <= 0:
        return None
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes % 60 else f"{minutes // 60}h"


def _route_flights(destination: str) -> list[str]:
    """The demo board flights for HYD -> ``destination``, in departure order."""
    dest = (destination or "").upper()
    rows = [(fn, row[1]) for fn, row in board.BOARD.items() if row[0] == dest]
    rows.sort(key=lambda r: r[1])  # by departure time
    return [fn for fn, _ in rows]


def eligibility(booking: Any, *, today: dt.date | None = None) -> tuple[bool, str | None]:
    """Whether this booking can be rescheduled online in demo mode."""
    status = str(getattr(booking, "status", "") or "").lower()
    if status in ("cancelled", "completed"):
        return False, f"This booking is {status} and cannot be rescheduled."
    if str(getattr(booking, "journey_type", "one_way") or "one_way") != "one_way":
        return False, ("Online rescheduling is available for one-way bookings. For a round-trip or "
                       "multi-city change, please contact support.")
    if (getattr(booking, "origin_code", "") or "").upper() != board._ORIGIN:
        return False, "No alternative flights are available for this route in demo mode."
    if not _route_flights(getattr(booking, "destination_code", "")):
        return False, "No alternative flights are available for this route in demo mode."
    td = getattr(booking, "travel_date", None)
    today = today or dt.date.today()
    if isinstance(td, dt.datetime):
        td = td.date()
    if td is not None and td < today:
        return False, "The travel date has passed, so this booking can no longer be rescheduled online."
    return True, None


def _quote_one(flight_number: str, new_date: dt.date, original_base: Decimal, fee: Decimal) -> dict:
    on_board, minutes = board.lookup(flight_number)
    base, taxes = pricing.flight_fare(flight_number, minutes)
    base = _money(base)
    diff = (base - original_base).quantize(_Q)
    payable = (max(diff, Decimal("0")) + fee).quantize(_Q)
    row = board.BOARD.get(board.canonical(flight_number))
    dep, arr = (row[1], row[2]) if row else (None, None)
    return {
        "flight_number": flight_label(flight_number),
        "flight_key": board.canonical(flight_number),
        "airline": airline_of(flight_number),
        "travel_date": new_date.isoformat(),
        "departure": dep,
        "arrival": arr,
        "duration_label": _duration_label(minutes),
        "base_fare": float(base),
        "taxes": float(_money(taxes)),
        "fare_difference": float(diff),
        "change_fee": float(fee),
        "amount_payable": float(payable),
    }


def alternatives(booking: Any, new_date: dt.date, *, today: dt.date | None = None) -> dict:
    """Priced alternative flights on the booking's route for ``new_date``."""
    ok, reason = eligibility(booking, today=today)
    fee = change_fee()
    currency = getattr(booking, "currency", "INR") or "INR"
    if not ok:
        return {"eligible": False, "reason": reason, "change_fee": float(fee),
                "currency": currency, "new_travel_date": new_date.isoformat(), "options": []}
    original_base = _money(getattr(booking, "base_fare", 0))
    original_fn = board.canonical(getattr(booking, "flight_number", "") or "")
    options = []
    for fn in _route_flights(getattr(booking, "destination_code", "")):
        # The exact same flight on the same date is not a reschedule.
        if fn == original_fn and _same_date(getattr(booking, "travel_date", None), new_date):
            continue
        options.append(_quote_one(fn, new_date, original_base, fee))
    return {"eligible": True, "reason": None, "change_fee": float(fee), "currency": currency,
            "new_travel_date": new_date.isoformat(), "options": options}


def _same_date(a: Any, b: dt.date) -> bool:
    if isinstance(a, dt.datetime):
        a = a.date()
    return a == b


def quote(booking: Any, new_flight_number: str, new_date: dt.date, *, today: dt.date | None = None) -> dict:
    """Validate a chosen alternative and price it server-side. Raises
    ``ValueError`` with a customer-safe message when the choice is not allowed."""
    ok, reason = eligibility(booking, today=today)
    if not ok:
        raise ValueError(reason or "This booking cannot be rescheduled.")
    today = today or dt.date.today()
    if new_date < today:
        raise ValueError("Choose a travel date in the future.")
    fn = board.canonical(new_flight_number)
    if fn not in _route_flights(getattr(booking, "destination_code", "")):
        raise ValueError("That flight is not available for this route.")
    if fn == board.canonical(getattr(booking, "flight_number", "") or "") and _same_date(getattr(booking, "travel_date", None), new_date):
        raise ValueError("That is the flight you are already booked on. Choose a different flight or date.")
    original_base = _money(getattr(booking, "base_fare", 0))
    return _quote_one(fn, new_date, original_base, change_fee())
