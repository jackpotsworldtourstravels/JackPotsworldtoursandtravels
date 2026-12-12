"""Demo cancellation & refund POLICY for flight bookings (Phase 3).

WHAT THIS IS, AND IS NOT
------------------------
This answers "if you cancelled this flight now, what would the airline keep and
what would come back" for a booking made in **demo supplier mode**, with
configurable rules. It is deliberately a stand-in: a LIVE supplier (TBO) returns
its own cancellation charges through its adapter, and this never runs for a live
booking. Keeping the demo rules here — a pure, test-covered module, separate
from the booking, payment and supplier-adapter services — is what stops demo
behaviour leaking into the real supplier path.

IT MOVES NO MONEY. It computes an ESTIMATE and a component breakdown only. The
actual refund is executed by ``customer_refund_service`` under maker-checker,
against a *captured* payment, and can never exceed the captured amount. In demo
mode no flight payment is captured, so the estimate here is exactly that — an
estimate the customer sees before raising a cancellation request; it is never
presented as money already on its way.

THE RULES (all configurable via settings; the defaults are the demo rules):
  * Base fare — the airline keeps a cancellation charge that grows the closer to
    departure the cancellation is made (far / mid / near slabs).
  * Taxes & surcharges — refundable (statutory taxes are returned).
  * Seat, baggage, meal and other service charges — non-refundable.
  * An optional flat platform service fee, deducted from the refund.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.config import settings

_Q = Decimal("0.01")


def _money(v: Any) -> Decimal:
    return Decimal(str(v or 0)).quantize(_Q, rounding=ROUND_HALF_UP)


@dataclasses.dataclass(frozen=True)
class Rules:
    """The demo cancellation rules. Read from settings when present, else these
    defaults — so a deployment can tune them without a code change, and the
    tests can assert the defaults."""

    far_days: int = 7          # >= far_days before departure -> cheapest to cancel
    mid_days: int = 2          # mid_days..far_days
    base_pct_far: Decimal = Decimal("25")    # % of base fare kept as the charge
    base_pct_mid: Decimal = Decimal("50")
    base_pct_near: Decimal = Decimal("100")  # < mid_days: base fare forfeited
    taxes_refundable: bool = True
    seat_refundable: bool = False
    baggage_refundable: bool = False
    meal_refundable: bool = False
    service_refundable: bool = False
    service_fee: Decimal = Decimal("0")      # flat platform fee kept from the refund


def _rules() -> Rules:
    g = lambda name, default: getattr(settings, name, default)  # noqa: E731
    return Rules(
        far_days=int(g("flight_cancel_far_days", 7)),
        mid_days=int(g("flight_cancel_mid_days", 2)),
        base_pct_far=Decimal(str(g("flight_cancel_base_pct_far", 25))),
        base_pct_mid=Decimal(str(g("flight_cancel_base_pct_mid", 50))),
        base_pct_near=Decimal(str(g("flight_cancel_base_pct_near", 100))),
        taxes_refundable=bool(g("flight_cancel_taxes_refundable", True)),
        service_fee=Decimal(str(g("flight_cancel_service_fee", 0))),
    )


def _days_to_departure(travel_date: Any, today: dt.date | None) -> int | None:
    if not travel_date:
        return None
    today = today or dt.date.today()
    if isinstance(travel_date, dt.datetime):
        travel_date = travel_date.date()
    if isinstance(travel_date, str):
        try:
            travel_date = dt.date.fromisoformat(travel_date[:10])
        except ValueError:
            return None
    return (travel_date - today).days


def _base_charge_pct(days: int | None, rules: Rules) -> Decimal:
    if days is None:
        return rules.base_pct_mid        # unknown date -> the middle slab
    if days >= rules.far_days:
        return rules.base_pct_far
    if days >= rules.mid_days:
        return rules.base_pct_mid
    return rules.base_pct_near


def quote(booking: Any, *, today: dt.date | None = None) -> dict:
    """Eligibility + cancellation charge + per-component refund breakdown.

    ``booking`` is a CustomerBooking (or any object exposing the same component
    amount attributes). Returns plain JSON-able types for the API layer.
    """
    rules = _rules()
    status = str(getattr(booking, "status", "") or "").lower()
    travel_date = getattr(booking, "travel_date", None)
    days = _days_to_departure(travel_date, today)
    currency = getattr(booking, "currency", "INR") or "INR"

    eligible = True
    reason: str | None = None
    if status in ("cancelled", "completed"):
        eligible = False
        reason = f"This booking is {status} and cannot be cancelled."
    elif days is not None and days < 0:
        eligible = False
        reason = "The travel date has passed, so this booking can no longer be cancelled online."

    base = _money(getattr(booking, "base_fare", 0))
    taxes = _money(getattr(booking, "taxes", 0))
    seat = _money(getattr(booking, "seat_charges", 0))
    bag = _money(getattr(booking, "baggage_total", 0))
    meal = _money(getattr(booking, "meal_total", 0))
    service = _money(getattr(booking, "service_total", 0))
    total = _money(getattr(booking, "total_amount", 0))

    pct = _base_charge_pct(days, rules)
    base_charge = (base * pct / Decimal("100")).quantize(_Q, rounding=ROUND_HALF_UP)
    base_refund = base - base_charge

    def comp(label: str, paid: Decimal, refundable: bool, note: str | None = None) -> dict:
        back = paid if refundable else Decimal("0")
        row = {
            "label": label,
            "paid": float(paid),
            "refundable": float(back),
            "non_refundable": float(paid - back),
        }
        if note:
            row["note"] = note
        return row

    components = [
        {
            "label": "Base fare", "paid": float(base), "refundable": float(base_refund),
            "non_refundable": float(base_charge),
            # %g avoids Decimal's scientific notation (100 -> "1E+2"); 25 -> "25", 12.5 -> "12.5".
            "note": f"{float(pct):g}% cancellation charge",
        },
        comp("Taxes & surcharges", taxes, rules.taxes_refundable),
        comp("Seat charges", seat, rules.seat_refundable),
        comp("Baggage", bag, rules.baggage_refundable),
        comp("Meals", meal, rules.meal_refundable),
        comp("Other services", service, rules.service_refundable),
    ]
    components = [c for c in components if c["paid"] > 0]

    refundable_total = _money(sum((Decimal(str(c["refundable"])) for c in components), Decimal("0")))
    fee = rules.service_fee if rules.service_fee <= refundable_total else refundable_total
    refundable_total = refundable_total - fee
    cancellation_charge = total - refundable_total
    if cancellation_charge < 0:
        cancellation_charge = Decimal("0")

    return {
        "eligible": eligible,
        "reason": reason,
        "currency": currency,
        "days_to_departure": days,
        "paid_total": float(total),
        "components": components,
        "service_fee": float(fee),
        "cancellation_charge": float(cancellation_charge),
        "refundable_total": float(refundable_total),
        "non_refundable_total": float(cancellation_charge),
        "note": (
            "Demo estimate. The actual refund is processed by our team against a "
            "captured payment and the airline's own fare rules, and never exceeds "
            "the amount paid."
        ),
    }
