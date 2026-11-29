"""Price Drop Protection (Phase 5 Product B) — service layer.

HONESTY FIRST. A price drop is recognised ONLY when a genuinely comparable fare
is found at a lower price through the existing supplier. The platform never
fabricates a drop: if the supplier is unavailable, the comparison returns
"inconclusive" and no claim is created. Every comparison stores its evidence
so the drop can be audited.

MONEY. The purchase fee is configurable and fixed. The benefit is paid through
the EXISTING refund maker-checker (``customer_refund_service.initiate_benefit_refund``),
not a second payout system. The benefit is capped by: (1) the configured max,
(2) the actual price difference, (3) the remaining eligible captured amount on
the booking's payment. Integer minor units throughout.

DEMO vs LIVE. Under the demo supplier a protection is a demo purchase
(``purchase_mode='demo'``): no real payment is taken and no live fare is queried.
Live comparison requires a live supplier + gateway (gated by capability).

EXPIRY is DERIVED: a protection past ``expires_at`` is expired. ``settle_if_expired``
is callable, not a daemon.
"""
from __future__ import annotations

import datetime as dt
import hashlib
from decimal import Decimal
from typing import Any, Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import (
    Customer,
    CustomerBookingPayment,
    CustomerHotelBookingPayment,
    CustomerPackageBookingPayment,
    CustomerPaymentStatus,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
)
from app.services import flight_products_service as products
from app.services import customer_booking_admin_service as _booking_admin

PRODUCT = "price_drop"
LABEL = "Price Drop Protection"
TERMS_VERSION = "pdp-2026-11-v1"
SEQUENCE = "seq_price_drop_number"
CLAIM_SEQUENCE = "seq_price_drop_claim_number"

DEFAULT_SETTINGS: dict[str, Any] = {
    "purchase_fee_minor": 29900,       # INR 299.00
    "currency": "INR",
    "monitoring_window_hours": 72,
    "max_benefit_minor": 500000,       # INR 5,000.00
    "benefit_mode": "percentage",      # "percentage" or "fixed"
    "benefit_percentage": 100,         # % of the actual drop (capped by max_benefit)
    "benefit_fixed_minor": 0,          # used when benefit_mode == "fixed"
    "min_drop_minor": 100,             # ignore drops below INR 1.00
}

_ACTIVE = "active"

# Fare comparison dimension keys — all 12 must pass for a "comparable" outcome.
_MANDATORY_DIMENSIONS = (
    "origin", "destination", "departure_date", "journey_type",
    "adults", "children", "infants", "cabin", "currency",
)
_ROUNDTRIP_DIMENSIONS = ("return_date",)
_CONDITIONS_DIMENSIONS = (
    "fare_family", "baggage_allowance",
    "cancellation_conditions", "change_conditions",
)
_TOTAL_DIMENSIONS = ("taxes_minor", "fees_minor", "total_minor")
_ALL_DIMENSIONS = _MANDATORY_DIMENSIONS + _ROUNDTRIP_DIMENSIONS + _CONDITIONS_DIMENSIONS + _TOTAL_DIMENSIONS


class PriceDropError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 400,
                 extra: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.extra = extra or {}


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _aware(d: dt.datetime | None) -> dt.datetime | None:
    if d is None:
        return None
    return d if d.tzinfo is not None else d.replace(tzinfo=dt.timezone.utc)


# ---------------------------------------------------------------------------
# Configuration and capability
# ---------------------------------------------------------------------------
def settings(db: Session) -> dict[str, Any]:
    cfg = products.get_config(db, PRODUCT)
    s = dict(DEFAULT_SETTINGS)
    if cfg and cfg.settings:
        s.update(cfg.settings)
    return s


def capability(db: Session) -> dict[str, Any]:
    return products.capability(db, PRODUCT, label=LABEL)


def next_reference(db: Session) -> str:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        n = db.scalar(select(func.nextval(SEQUENCE)))
    else:
        n = (db.scalar(select(func.count()).select_from(CustomerPriceDropProtection)) or 0) + 1
    return f"JPD-{_now():%Y%m%d}-{int(n):06d}"


def next_claim_reference(db: Session) -> str:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        n = db.scalar(select(func.nextval(CLAIM_SEQUENCE)))
    else:
        n = (db.scalar(select(func.count()).select_from(CustomerPriceDropClaim)) or 0) + 1
    return f"JPC-{_now():%Y%m%d}-{int(n):06d}"


# ---------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------
def is_eligible(db: Session, customer: Customer, booking_ref: str) -> dict[str, Any]:
    """Check whether a booking qualifies for Price Drop Protection.

    Returns ``{"eligible": True/False, "reason": ..., "quote": ...}``.
    """
    cap = capability(db)
    if not cap["available"]:
        return {"eligible": False, "reason": cap["message"]}

    from app.services import customer_booking_admin_service as booking_svc
    product, booking, payments = booking_svc.booking_payment_rows(db, booking_ref)
    if booking is None:
        return {"eligible": False, "reason": "Booking not found."}

    captured = [
        p for p in payments
        if str(getattr(p.status, "value", p.status)) == CustomerPaymentStatus.CAPTURED.value
    ]
    if not captured:
        return {"eligible": False, "reason": "No captured payment on this booking."}

    existing = db.scalar(
        select(CustomerPriceDropProtection).where(
            CustomerPriceDropProtection.customer_id == customer.customer_id,
            CustomerPriceDropProtection.booking_ref == booking_ref,
            CustomerPriceDropProtection.purchase_status.in_(("pending", _ACTIVE)),
        )
    )
    if existing is not None:
        return {"eligible": False, "reason": "An active protection already exists for this booking.",
                "existing_protection_ref": existing.protection_ref}

    s = settings(db)
    q = quote(db)
    return {"eligible": True, "reason": "Eligible for Price Drop Protection.", "quote": q}


# ---------------------------------------------------------------------------
# Quote
# ---------------------------------------------------------------------------
def quote(db: Session) -> dict[str, Any]:
    s = settings(db)
    cap = capability(db)
    return {
        "product": PRODUCT,
        "label": LABEL,
        "available": cap["available"],
        "mode": cap["mode"],
        "message": cap["message"],
        "purchase_fee_minor": int(s["purchase_fee_minor"]),
        "currency": s["currency"],
        "monitoring_window_hours": int(s["monitoring_window_hours"]),
        "max_benefit_minor": int(s["max_benefit_minor"]),
        "benefit_mode": s["benefit_mode"],
        "benefit_percentage": int(s.get("benefit_percentage", 100)),
        "benefit_fixed_minor": int(s.get("benefit_fixed_minor", 0)),
        "min_drop_minor": int(s.get("min_drop_minor", 100)),
        "terms_version": TERMS_VERSION,
        "terms": terms(db),
    }


def terms(db: Session) -> list[str]:
    s = settings(db)
    fee = s["purchase_fee_minor"] / 100
    max_b = s["max_benefit_minor"] / 100
    return [
        f"Price Drop Protection — if the fare drops after you book, we pay the difference (up to ₹{max_b:,.0f}).",
        f"The protection fee is ₹{fee:,.0f}, paid once at purchase.",
        f"We monitor the fare for {int(s['monitoring_window_hours'])} hours after purchase.",
        f"Only equivalent fares are compared: same route, dates, passengers, cabin class, and conditions.",
        "The benefit is capped by the actual drop, the configured maximum, and your payment's refundable balance.",
        "If no qualifying drop is found, the protection expires and the fee is not refunded.",
        "This is not a fare guarantee — it is a cash-back benefit for verified price drops.",
    ]


# ---------------------------------------------------------------------------
# Fare snapshot
# ---------------------------------------------------------------------------
def _fare_conditions_hash(params: dict[str, Any]) -> str:
    parts = [
        params.get("fare_family") or "",
        params.get("baggage_allowance") or "",
        params.get("cancellation_conditions") or "",
        params.get("change_conditions") or "",
        params.get("cabin") or "",
    ]
    return hashlib.sha256("|".join(str(x) for x in parts).encode("utf-8")).hexdigest()


def _original_fare_snapshot(params: dict[str, Any]) -> dict[str, Any]:
    snap: dict[str, Any] = {
        "original_fare_minor": int(params["fare_minor"]),
        "original_route": f"{params.get('from', '')}-{params.get('to', '')}",
        "original_travel_date": _parse_date(params.get("date")),
        "original_journey_type": params.get("trip_type", "one_way"),
        "original_cabin": params.get("cabin"),
        "original_adults": int(params.get("adults", 1) or 1),
        "original_children": int(params.get("children", 0) or 0),
        "original_infants": int(params.get("infants", 0) or 0),
        "original_fare_conditions_hash": _fare_conditions_hash(params),
        "original_return_date": _parse_date(params.get("return_date")),
        "original_fare_family": params.get("fare_family") or None,
        "original_baggage_allowance": params.get("baggage_allowance") or None,
        "original_cancellation_conditions": params.get("cancellation_conditions") or None,
        "original_change_conditions": params.get("change_conditions") or None,
    }
    if params.get("taxes_minor") is not None:
        snap["original_taxes_minor"] = int(params["taxes_minor"])
    if params.get("fees_minor") is not None:
        snap["original_fees_minor"] = int(params["fees_minor"])
    if params.get("total_minor") is not None:
        snap["original_total_minor"] = int(params["total_minor"])
    return snap


# ---------------------------------------------------------------------------
# Protection lifecycle
# ---------------------------------------------------------------------------
def create(
    db: Session,
    customer: Customer,
    booking_ref: str,
    params: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> CustomerPriceDropProtection:
    """Purchase Price Drop Protection on a booking. Idempotent."""
    cap = capability(db)
    if not cap["available"]:
        raise PriceDropError("unavailable", cap["message"], 409)

    try:
        fare_minor = int(params["fare_minor"])
    except (KeyError, TypeError, ValueError):
        raise PriceDropError("invalid_fare", "The fare to protect is missing or invalid.")
    if fare_minor <= 0:
        raise PriceDropError("invalid_fare", "The fare to protect must be positive.")
    if not params.get("from") or not params.get("to"):
        raise PriceDropError("invalid_route", "A route (from and to) is required.")

    if idempotency_key:
        prior = db.scalar(
            select(CustomerPriceDropProtection).where(
                CustomerPriceDropProtection.customer_id == customer.customer_id,
                CustomerPriceDropProtection.idempotency_key == idempotency_key,
            )
        )
        if prior is not None:
            return prior

    existing = db.scalar(
        select(CustomerPriceDropProtection).where(
            CustomerPriceDropProtection.customer_id == customer.customer_id,
            CustomerPriceDropProtection.booking_ref == booking_ref,
            CustomerPriceDropProtection.purchase_status.in_(("pending", _ACTIVE)),
        )
    )
    if existing is not None:
        return existing

    s = settings(db)
    now = _now()
    mode = cap["mode"]
    snapshot = _original_fare_snapshot(params)

    prot = CustomerPriceDropProtection(
        protection_ref=next_reference(db),
        customer_id=customer.customer_id,
        booking_ref=booking_ref,
        product=params.get("product", "flight"),
        purchase_mode=mode,
        purchase_fee_minor=int(s["purchase_fee_minor"]),
        currency=s["currency"],
        purchase_status=_ACTIVE if mode == "demo" else "pending",
        max_benefit_minor=int(s["max_benefit_minor"]),
        monitoring_window_hours=int(s["monitoring_window_hours"]),
        terms_version=TERMS_VERSION,
        idempotency_key=idempotency_key,
        expires_at=now + dt.timedelta(hours=int(s["monitoring_window_hours"])),
        **snapshot,
    )
    db.add(prot)
    try:
        db.flush()
        # Event A: protection activated — same txn, rolled back if caller rolls back
        from app.services import price_drop_notification_service as _pd_notif
        _pd_notif.notify_protection_activated(db, prot, customer.customer_id)
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(CustomerPriceDropProtection).where(
                CustomerPriceDropProtection.customer_id == customer.customer_id,
                CustomerPriceDropProtection.booking_ref == booking_ref,
                CustomerPriceDropProtection.purchase_status.in_(("pending", _ACTIVE)),
            )
        )
        if existing is not None:
            return existing
        raise
    return prot


def get_owned(db: Session, customer: Customer, protection_ref: str) -> Optional[CustomerPriceDropProtection]:
    return db.scalar(
        select(CustomerPriceDropProtection).where(
            CustomerPriceDropProtection.protection_ref == protection_ref,
            CustomerPriceDropProtection.customer_id == customer.customer_id,
        )
    )


def list_for(db: Session, customer: Customer) -> list[CustomerPriceDropProtection]:
    return list(
        db.scalars(
            select(CustomerPriceDropProtection)
            .where(CustomerPriceDropProtection.customer_id == customer.customer_id)
            .order_by(CustomerPriceDropProtection.created_at.desc())
        ).all()
    )


def is_expired(prot: CustomerPriceDropProtection, now: dt.datetime | None = None) -> bool:
    now = now or _now()
    exp = _aware(prot.expires_at)
    return prot.purchase_status == _ACTIVE and exp is not None and now >= exp


def settle_if_expired(db: Session, prot: CustomerPriceDropProtection,
                      now: dt.datetime | None = None) -> CustomerPriceDropProtection:
    if is_expired(prot, now):
        prot.purchase_status = "expired"
        db.flush()
    return prot


def cancel(db: Session, customer: Customer, prot: CustomerPriceDropProtection) -> CustomerPriceDropProtection:
    if prot is None:
        raise PriceDropError("not_found", "No such protection on your account.", 404)
    prot = _lock_row(db, prot)
    if prot.purchase_status == "cancelled":
        return prot
    settle_if_expired(db, prot)
    if prot.purchase_status not in (_ACTIVE, "pending"):
        raise PriceDropError("not_cancellable", f"This protection is {prot.purchase_status} and cannot be cancelled.", 409)
    prot.purchase_status = "cancelled"
    db.flush()
    return prot


# ---------------------------------------------------------------------------
# Fare comparison engine
# ---------------------------------------------------------------------------
class ComparisonResult:
    """The outcome of comparing an original fare snapshot against a new fare quote.

    ``outcome`` is one of:
      - ``comparable``     — all 12 dimensions verified equivalent
      - ``not_comparable`` — at least one dimension explicitly mismatches
      - ``inconclusive``   — no mismatches but mandatory evidence is missing

    ``equivalent`` is a backward-compatible property: ``outcome == "comparable"``.
    """
    __slots__ = (
        "outcome", "drop_detected", "rejection_reasons",
        "original_fare_minor", "comparison_fare_minor",
        "drop_amount_minor", "benefit_minor",
        "evidence", "comparison_fare_conditions_hash",
    )

    def __init__(self) -> None:
        self.outcome: str = "inconclusive"
        self.drop_detected: bool = False
        self.rejection_reasons: list[str] = []
        self.original_fare_minor: int = 0
        self.comparison_fare_minor: int = 0
        self.drop_amount_minor: int = 0
        self.benefit_minor: int = 0
        self.evidence: dict[str, Any] = {}
        self.comparison_fare_conditions_hash: str = ""

    @property
    def equivalent(self) -> bool:
        return self.outcome == "comparable"


def compare_fares(
    db: Session,
    protection: CustomerPriceDropProtection,
    new_fare: dict[str, Any],
) -> ComparisonResult:
    """Compare an original fare snapshot against a new fare from the supplier.

    ``new_fare`` must carry at minimum::

        {"fare_minor": int, "origin": str, "destination": str,
         "departure_date": str, "journey_type": str, "adults": int,
         "children": int, "infants": int, "cabin": str, "currency": str}

    Optional keys: ``return_date``, ``fare_family``, ``baggage_allowance``,
    ``cancellation_conditions``, ``change_conditions``, ``taxes_minor``,
    ``fees_minor``, ``total_minor``.

    Returns a ``ComparisonResult`` with explicit ``outcome``:
    ``comparable``, ``not_comparable``, or ``inconclusive``.

    The benefit is computed WITHOUT the payment-remaining cap; that cap is
    applied at claim time from DB records (see ``create_claim``).
    """
    result = ComparisonResult()
    result.original_fare_minor = int(protection.original_fare_minor)

    try:
        result.comparison_fare_minor = int(new_fare["fare_minor"])
    except (KeyError, TypeError, ValueError):
        result.outcome = "not_comparable"
        result.rejection_reasons.append("missing_fare")
        result.evidence = {"outcome": "not_comparable", "error": "new_fare is missing 'fare_minor'"}
        return result
    if result.comparison_fare_minor < 0:
        result.outcome = "not_comparable"
        result.rejection_reasons.append("negative_fare")
        result.evidence = {"outcome": "not_comparable", "error": "new_fare has negative fare_minor"}
        return result

    # ── Equivalence checks (all 12 dimensions) ────────────────────────
    outcome, reasons = _check_equivalence(protection, new_fare)
    if outcome != "comparable":
        result.outcome = outcome
        result.rejection_reasons = reasons
        result.evidence = {
            "outcome": outcome,
            "equivalence": outcome,
            "mismatches": [r for r in reasons if not r.startswith("missing_")],
            "inconclusive": [r for r in reasons if r.startswith("missing_")],
            "original": _snapshot_evidence(protection),
            "comparison": _fare_evidence(new_fare),
        }
        return result

    result.outcome = "comparable"
    result.comparison_fare_conditions_hash = _fare_conditions_hash(new_fare)

    # ── Drop detection (total_minor preferred over headline fare) ──────
    s = settings(db)
    orig_total = getattr(protection, "original_total_minor", None)
    new_total = new_fare.get("total_minor")
    use_total = orig_total is not None and new_total is not None

    if use_total:
        orig_amt = int(orig_total)
        comp_amt = int(new_total)
    else:
        orig_amt = result.original_fare_minor
        comp_amt = result.comparison_fare_minor

    if comp_amt >= orig_amt:
        result.evidence = {
            "outcome": "comparable",
            "equivalence": "passed",
            "drop": "none",
            "metric": "total_minor" if use_total else "fare_minor",
            "original_amount": orig_amt,
            "comparison_amount": comp_amt,
        }
        # Headline fare lower but total not lower = NOT a qualifying drop.
        if use_total and result.comparison_fare_minor < result.original_fare_minor:
            result.evidence["headline_fare_lower"] = True
            result.evidence["reason"] = (
                "Headline fare dropped but total payable did not — not a qualifying drop."
            )
        return result

    raw_drop = orig_amt - comp_amt
    min_drop = int(s.get("min_drop_minor", 100))
    if raw_drop < min_drop:
        result.rejection_reasons.append("below_minimum_drop")
        result.evidence = {
            "outcome": "comparable",
            "equivalence": "passed",
            "drop": raw_drop,
            "metric": "total_minor" if use_total else "fare_minor",
            "min_drop_minor": min_drop,
            "reason": f"Drop of {raw_drop} is below minimum threshold {min_drop}.",
        }
        return result

    result.drop_detected = True
    result.drop_amount_minor = raw_drop

    # ── Benefit calculation (without payment-remaining cap) ────────────
    benefit = _calculate_benefit(db, protection, raw_drop)
    result.benefit_minor = benefit

    result.evidence = {
        "outcome": "comparable",
        "equivalence": "passed",
        "drop": "detected",
        "metric": "total_minor" if use_total else "fare_minor",
        "original_amount": orig_amt,
        "comparison_amount": comp_amt,
        "drop_amount_minor": raw_drop,
        "benefit_minor": benefit,
        "original": _snapshot_evidence(protection),
        "comparison": _fare_evidence(new_fare),
    }
    return result


def _check_equivalence(
    protection: CustomerPriceDropProtection,
    new_fare: dict[str, Any],
) -> tuple[str, list[str]]:
    """Validate all 12 fare dimensions.

    Returns ``(outcome, reasons)`` where *outcome* is one of ``comparable``,
    ``not_comparable``, ``inconclusive``, and *reasons* lists every mismatch or
    missing-evidence tag.  Missing mandatory evidence **never silently passes**.
    """
    mismatches: list[str] = []
    inconclusive: list[str] = []

    # 1. Origin / Destination ──────────────────────────────────────────
    route = (protection.original_route or "").upper()
    orig_parts = route.split("-") if route else ["", ""]
    orig_origin = orig_parts[0] if len(orig_parts) > 0 else ""
    orig_dest = orig_parts[1] if len(orig_parts) > 1 else ""
    new_origin = str(new_fare.get("origin") or "").strip().upper()
    new_dest = str(new_fare.get("destination") or "").strip().upper()
    if not new_origin or not new_dest:
        inconclusive.append("missing_route")
    elif new_origin != orig_origin or new_dest != orig_dest:
        mismatches.append("route_mismatch")

    # 2. Departure date ────────────────────────────────────────────────
    orig_date = protection.original_travel_date
    new_date = _parse_date(new_fare.get("departure_date"))
    if orig_date and not new_date:
        inconclusive.append("missing_departure_date")
    elif orig_date and new_date and orig_date != new_date:
        mismatches.append("departure_date_mismatch")

    # 3. Return date (round-trip only) ─────────────────────────────────
    orig_jt = (protection.original_journey_type or "one_way").lower()
    if orig_jt == "round_trip":
        orig_return = getattr(protection, "original_return_date", None)
        new_return = _parse_date(new_fare.get("return_date"))
        if orig_return and not new_return:
            inconclusive.append("missing_return_date")
        elif orig_return and new_return and orig_return != new_return:
            mismatches.append("return_date_mismatch")
        elif not orig_return and not new_return:
            inconclusive.append("missing_return_date")

    # 4. Journey type ──────────────────────────────────────────────────
    new_jt = str(new_fare.get("journey_type") or "").strip().lower()
    if not new_jt:
        inconclusive.append("missing_journey_type")
    elif orig_jt != new_jt:
        mismatches.append("journey_type_mismatch")

    # 5. Passenger counts ──────────────────────────────────────────────
    if int(protection.original_adults) != int(new_fare.get("adults", 0) or 0):
        mismatches.append("adults_mismatch")
    if int(protection.original_children) != int(new_fare.get("children", 0) or 0):
        mismatches.append("children_mismatch")
    if int(protection.original_infants) != int(new_fare.get("infants", 0) or 0):
        mismatches.append("infants_mismatch")

    # 6. Cabin class ───────────────────────────────────────────────────
    orig_cabin = (protection.original_cabin or "").strip().lower()
    new_cabin = str(new_fare.get("cabin") or "").strip().lower()
    if orig_cabin and not new_cabin:
        inconclusive.append("missing_cabin")
    elif orig_cabin and new_cabin and orig_cabin != new_cabin:
        mismatches.append("cabin_mismatch")

    # 7. Fare family / conditions ──────────────────────────────────────
    orig_family = getattr(protection, "original_fare_family", None) or ""
    new_family = str(new_fare.get("fare_family") or "").strip()
    if orig_family and not new_family:
        inconclusive.append("missing_fare_family")
    elif orig_family and new_family and orig_family.strip().lower() != new_family.lower():
        mismatches.append("fare_family_mismatch")
    orig_hash = protection.original_fare_conditions_hash
    if orig_hash:
        new_hash = _fare_conditions_hash(new_fare)
        if new_hash != orig_hash:
            if "fare_family_mismatch" not in mismatches:
                mismatches.append("fare_conditions_mismatch")

    # 8. Baggage allowance ─────────────────────────────────────────────
    orig_bag = getattr(protection, "original_baggage_allowance", None) or ""
    new_bag = str(new_fare.get("baggage_allowance") or "").strip()
    if orig_bag and not new_bag:
        inconclusive.append("missing_baggage")
    elif orig_bag and new_bag and orig_bag.strip() != new_bag:
        mismatches.append("baggage_mismatch")

    # 9. Cancellation conditions ───────────────────────────────────────
    orig_cancel = getattr(protection, "original_cancellation_conditions", None) or ""
    new_cancel = str(new_fare.get("cancellation_conditions") or "").strip()
    if orig_cancel and not new_cancel:
        inconclusive.append("missing_cancellation_conditions")
    elif orig_cancel and new_cancel and orig_cancel.strip() != new_cancel:
        mismatches.append("cancellation_conditions_mismatch")

    # 10. Change conditions ────────────────────────────────────────────
    orig_change = getattr(protection, "original_change_conditions", None) or ""
    new_change = str(new_fare.get("change_conditions") or "").strip()
    if orig_change and not new_change:
        inconclusive.append("missing_change_conditions")
    elif orig_change and new_change and orig_change.strip() != new_change:
        mismatches.append("change_conditions_mismatch")

    # 11. Currency ─────────────────────────────────────────────────────
    orig_currency = (protection.currency or "INR").upper()
    new_currency = str(new_fare.get("currency") or "").strip().upper()
    if not new_currency:
        inconclusive.append("missing_currency")
    elif new_currency != orig_currency:
        mismatches.append("currency_mismatch")

    # 12. Total payable (taxes + fees included) ────────────────────────
    orig_total = getattr(protection, "original_total_minor", None)
    new_total = new_fare.get("total_minor")
    if orig_total is not None and new_total is None:
        inconclusive.append("missing_total")

    # ── Determine outcome ─────────────────────────────────────────────
    if mismatches:
        return "not_comparable", mismatches + inconclusive
    if inconclusive:
        return "inconclusive", inconclusive
    return "comparable", []


def _snapshot_evidence(prot: CustomerPriceDropProtection) -> dict[str, Any]:
    d: dict[str, Any] = {
        "fare_minor": int(prot.original_fare_minor),
        "route": prot.original_route,
        "travel_date": str(prot.original_travel_date) if prot.original_travel_date else None,
        "journey_type": prot.original_journey_type,
        "cabin": prot.original_cabin,
        "adults": prot.original_adults,
        "children": prot.original_children,
        "infants": prot.original_infants,
        "conditions_hash": prot.original_fare_conditions_hash,
    }
    for attr in ("original_return_date", "original_fare_family",
                 "original_baggage_allowance", "original_cancellation_conditions",
                 "original_change_conditions", "original_taxes_minor",
                 "original_fees_minor", "original_total_minor"):
        val = getattr(prot, attr, None)
        if val is not None:
            key = attr.replace("original_", "", 1)
            d[key] = str(val) if isinstance(val, __import__("datetime").date) else val
    return d


def _fare_evidence(fare: dict[str, Any]) -> dict[str, Any]:
    return {k: fare.get(k) for k in list(_ALL_DIMENSIONS) + ["fare_minor"]}


# ---------------------------------------------------------------------------
# Benefit calculation
# ---------------------------------------------------------------------------
def _calculate_benefit(
    db: Session,
    protection: CustomerPriceDropProtection,
    drop_minor: int,
) -> int:
    """Calculate the benefit in minor units, applying configured caps.

    Does NOT cap by payment remaining — that is applied at claim time from DB
    records so the customer can never supply or override it.
    """
    s = settings(db)
    mode = s.get("benefit_mode", "percentage")
    if mode == "fixed":
        raw = int(s.get("benefit_fixed_minor", 0))
    else:
        pct = int(s.get("benefit_percentage", 100))
        raw = (drop_minor * pct) // 100

    benefit = min(raw, drop_minor)
    max_benefit = int(protection.max_benefit_minor)
    benefit = min(benefit, max_benefit)
    benefit = max(benefit, 0)
    return benefit


def calculate_benefit(
    db: Session,
    protection: CustomerPriceDropProtection,
    drop_minor: int,
) -> int:
    """Public entry for benefit calculation — same caps, testable in isolation.

    The payment-remaining cap is NOT applied here; it is applied at claim
    time via ``create_claim`` using DB-sourced records.
    """
    return _calculate_benefit(db, protection, drop_minor)


# ---------------------------------------------------------------------------
# Monitor run recording (audit trail only — no scheduler)
# ---------------------------------------------------------------------------
def record_monitor_run(
    db: Session,
    protection: CustomerPriceDropProtection,
    *,
    supplier_queried: str | None = None,
    fare_found_minor: int | None = None,
    fare_equivalent: bool = False,
    drop_detected: bool = False,
    status: str = "completed",
    error_detail: str | None = None,
) -> CustomerPriceDropMonitorRun:
    """Record one monitoring pass for audit. Does not schedule the next."""
    run = CustomerPriceDropMonitorRun(
        protection_id=protection.protection_id,
        status=status,
        supplier_queried=supplier_queried,
        fare_found_minor=fare_found_minor,
        fare_equivalent=fare_equivalent,
        drop_detected=drop_detected,
        error_detail=error_detail,
        completed_at=_now() if status in ("completed", "failed") else None,
    )
    db.add(run)
    db.flush()
    return run


# ---------------------------------------------------------------------------
# Claim creation from a comparison result (NOT the payout — that's Increment 1)
# ---------------------------------------------------------------------------
def create_claim(
    db: Session,
    protection: CustomerPriceDropProtection,
    customer: Customer,
    comparison: ComparisonResult,
    *,
    monitor_run: CustomerPriceDropMonitorRun | None = None,
) -> CustomerPriceDropClaim:
    """Create a price-drop claim from a successful comparison.

    The claim records the evidence and benefit; the PAYOUT is initiated later via
    ``customer_refund_service.initiate_benefit_refund`` (Increment 1).
    Idempotent: a second call while an active claim exists returns that claim.

    DEMO GUARD. A demo-mode protection produces a ``demo_confirmed`` claim that
    the refund service will refuse to pay out.

    PAYMENT REMAINING CAP. The benefit stored on the claim is capped by the
    DB-sourced remaining refundable amount on the booking's captured payment.
    The customer never supplies this value.
    """
    if not comparison.equivalent or not comparison.drop_detected:
        raise PriceDropError(
            "no_qualifying_drop",
            "No qualifying price drop was detected.",
            409,
        )
    if comparison.benefit_minor <= 0:
        raise PriceDropError(
            "zero_benefit",
            "The calculated benefit is zero — no claim can be created.",
            409,
        )

    prot = _lock_row(db, protection)
    settle_if_expired(db, prot)
    if prot.purchase_status not in (_ACTIVE, "claimed"):
        raise PriceDropError(
            "wrong_state",
            f"Protection is {prot.purchase_status!r} — cannot create a claim.",
            409,
        )

    existing = db.scalar(
        select(CustomerPriceDropClaim).where(
            CustomerPriceDropClaim.protection_id == prot.protection_id,
            CustomerPriceDropClaim.status.notin_(("rejected", "expired", "benefit_paid")),
        )
    )
    if existing is not None:
        return existing

    # ── Payment remaining cap (DB-sourced, never caller-supplied) ─────
    benefit = comparison.benefit_minor
    remaining = _resolve_payment_remaining_minor(db, prot)
    if remaining is not None and remaining >= 0:
        benefit = min(benefit, remaining)
    benefit = max(benefit, 0)

    is_demo = prot.purchase_mode == "demo"
    now = _now()
    cl = CustomerPriceDropClaim(
        claim_ref=next_claim_reference(db),
        protection_id=prot.protection_id,
        customer_id=customer.customer_id,
        status="demo_confirmed" if is_demo else "confirmed",
        comparison_fare_minor=comparison.comparison_fare_minor,
        drop_amount_minor=comparison.drop_amount_minor,
        benefit_minor=benefit,
        comparison_evidence=comparison.evidence if isinstance(comparison.evidence, dict) else None,
        comparison_at=now,
        comparison_route=comparison.evidence.get("comparison", {}).get("origin", "") + "-" + comparison.evidence.get("comparison", {}).get("destination", "") if isinstance(comparison.evidence, dict) else None,
        comparison_travel_date=_parse_date(
            comparison.evidence.get("comparison", {}).get("departure_date")
            if isinstance(comparison.evidence, dict) else None
        ),
        comparison_journey_type=comparison.evidence.get("comparison", {}).get("journey_type") if isinstance(comparison.evidence, dict) else None,
        comparison_cabin=comparison.evidence.get("comparison", {}).get("cabin") if isinstance(comparison.evidence, dict) else None,
        comparison_adults=comparison.evidence.get("comparison", {}).get("adults") if isinstance(comparison.evidence, dict) else None,
        comparison_children=comparison.evidence.get("comparison", {}).get("children") if isinstance(comparison.evidence, dict) else None,
        comparison_infants=comparison.evidence.get("comparison", {}).get("infants") if isinstance(comparison.evidence, dict) else None,
        comparison_fare_conditions_hash=comparison.comparison_fare_conditions_hash,
        monitor_run_id=monitor_run.run_id if monitor_run else None,
    )
    db.add(cl)

    if prot.purchase_status == _ACTIVE:
        prot.purchase_status = "claimed"

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(CustomerPriceDropClaim).where(
                CustomerPriceDropClaim.protection_id == prot.protection_id,
                CustomerPriceDropClaim.status.notin_(("rejected", "expired", "benefit_paid")),
            )
        )
        if existing is not None:
            return existing
        raise
    return cl


# ---------------------------------------------------------------------------
# Demo comparison — deterministic, never calls a supplier
# ---------------------------------------------------------------------------
def demo_compare(
    db: Session,
    protection: CustomerPriceDropProtection,
    *,
    simulated_fare_minor: int | None = None,
) -> ComparisonResult:
    """A demo comparison for testing the flow end to end.

    If ``simulated_fare_minor`` is given, it is treated as the fare from a
    hypothetical supplier query. It is NEVER fabricated from the original — the
    caller must supply it. Without it, the demo returns "no drop" (the original
    fare is unchanged).

    DEMO MODE ONLY. Never creates a real refund, never calls a real supplier.
    """
    cap = capability(db)
    if cap["mode"] != "demo":
        raise PriceDropError(
            "not_demo",
            "demo_compare is only available in demo mode.",
            409,
        )

    fare = int(simulated_fare_minor) if simulated_fare_minor is not None else int(protection.original_fare_minor)

    new_fare: dict[str, Any] = {
        "fare_minor": fare,
        "origin": (protection.original_route or "").split("-")[0] if protection.original_route else "",
        "destination": (protection.original_route or "").split("-")[1] if protection.original_route and "-" in protection.original_route else "",
        "departure_date": str(protection.original_travel_date) if protection.original_travel_date else None,
        "journey_type": protection.original_journey_type or "one_way",
        "adults": protection.original_adults,
        "children": protection.original_children,
        "infants": protection.original_infants,
        "cabin": protection.original_cabin,
        "currency": protection.currency,
    }
    for attr, key in (
        ("original_return_date", "return_date"),
        ("original_fare_family", "fare_family"),
        ("original_baggage_allowance", "baggage_allowance"),
        ("original_cancellation_conditions", "cancellation_conditions"),
        ("original_change_conditions", "change_conditions"),
    ):
        val = getattr(protection, attr, None)
        if val is not None:
            new_fare[key] = str(val) if hasattr(val, "isoformat") else val
    for attr, key in (
        ("original_taxes_minor", "taxes_minor"),
        ("original_fees_minor", "fees_minor"),
        ("original_total_minor", "total_minor"),
    ):
        val = getattr(protection, attr, None)
        if val is not None:
            if simulated_fare_minor is not None:
                ratio = fare / max(int(protection.original_fare_minor), 1)
                new_fare[key] = int(int(val) * ratio)
            else:
                new_fare[key] = int(val)
    return compare_fares(db, protection, new_fare)


# ---------------------------------------------------------------------------
# Live comparison stub — requires a live supplier
# ---------------------------------------------------------------------------
def live_compare(
    db: Session,
    protection: CustomerPriceDropProtection,
    supplier_fare: dict[str, Any],
) -> ComparisonResult:
    """Compare against a fare obtained from a live supplier.

    The caller is responsible for obtaining the supplier fare via the existing
    ``flight_supplier_service`` — this function only validates the comparison.
    """
    cap = capability(db)
    if cap["mode"] != "live":
        raise PriceDropError(
            "not_live",
            "Live comparison requires a live supplier and payment environment.",
            409,
        )

    if not supplier_fare:
        raise PriceDropError("missing_fare", "No supplier fare provided for comparison.", 400)

    return compare_fares(db, protection, supplier_fare)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
_PAYMENT_PK: dict[str, str] = {
    "customer_booking_payments": "customer_booking_payment_id",
    "customer_hotel_booking_payments": "customer_hotel_booking_payment_id",
    "customer_package_booking_payments": "customer_package_booking_payment_id",
}


def _resolve_payment_remaining_minor(
    db: Session, protection: CustomerPriceDropProtection,
) -> int | None:
    """DB-sourced remaining refundable on the booking's captured payment.

    Returns ``None`` when no captured payment exists (caller decides how to
    handle). Otherwise captured_minor minus committed (succeeded + processing)
    refund attempts.
    """
    product, booking, payments = _booking_admin.booking_payment_rows(
        db, protection.booking_ref,
    )
    if booking is None:
        return None
    captured = [
        p for p in payments
        if str(getattr(p.status, "value", p.status)) == CustomerPaymentStatus.CAPTURED.value
    ]
    if not captured:
        return 0
    row = captured[0]
    table = type(row).__tablename__
    pk_attr = _PAYMENT_PK.get(table)
    if pk_attr is None:
        return None
    row_id = int(getattr(row, pk_attr))
    captured_minor = int(Decimal(str(row.amount)) * 100)
    committed = int(
        db.execute(
            select(func.coalesce(func.sum(CustomerRefundAttempt.amount_minor), 0)).where(
                CustomerRefundAttempt.payment_table == table,
                CustomerRefundAttempt.payment_row_id == row_id,
                CustomerRefundAttempt.status.in_(("succeeded", "processing")),
            )
        ).scalar() or 0
    )
    return max(captured_minor - committed, 0)


def _lock_row(db: Session, prot: CustomerPriceDropProtection) -> CustomerPriceDropProtection:
    if getattr(prot, "protection_id", None) is None:
        return prot
    locked = db.scalar(
        select(CustomerPriceDropProtection)
        .where(CustomerPriceDropProtection.protection_id == prot.protection_id)
        .with_for_update()
    )
    return locked if locked is not None else prot


def _parse_date(value: Any) -> dt.date | None:
    if value in (None, ""):
        return None
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None
