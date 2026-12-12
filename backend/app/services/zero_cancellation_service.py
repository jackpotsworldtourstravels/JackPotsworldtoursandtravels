"""Zero Cancellation — Phase 5 Product C: protection purchase & activation.

INCREMENT 3A — the purchase/activation service layer ONLY. No claims, no
cancellation requests, no refunds, no payout, no routers, no UI, no notifications.

MONEY DISCIPLINE (design R1.2 / R1.8). The premium is recorded ON the protection
row (``purchase_fee_minor`` + ``fee_*`` columns), NEVER as a
``CustomerBookingPayment``. This service never creates a payment row, never calls a
payment provider, and never creates a ``CustomerRefundAttempt``.

COMMERCIAL VALUES ARE NOT INVENTED. Every rate / cap / deadline / basis comes from
the admin ``FlightProductConfig`` settings for ``zero_cancellation``. If a required
value is unset or invalid the service FAILS CLOSED with a configuration error — it
never substitutes a default. Zero Cancellation stays disabled by default and is NOT
in ``flight_products_service.IMPLEMENTED``, so the public capability surface still
reports it unavailable until the full product is built and approved; this service is
the thing being built, so it gates on the config switch + validity, not on ``built``.

DEMO vs LIVE. In demo a purchase is recorded as a demo purchase (``purchase_mode=
'demo'``) and the protection is activated; NO real money moves. In live there is NO
approved premium-capture implementation, so the service REFUSES with a clear
``live_premium_unavailable`` result and creates no record — it never pretends a
payment happened, never activates on a mere provider order, and never calls a
provider. A future live-premium adapter plugs in where ``_charge_premium_live`` is
noted below.

COVERAGE SNAPSHOT. At purchase the configured coverage terms are frozen onto the
protection (``coverage_snapshot`` JSONB + the rate/cap columns), so a later config
change can never silently alter an already-purchased protection's terms.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import (
    CustomerPaymentStatus,
    CustomerZeroCancellationProtection,
)
from app.services import customer_booking_admin_service as booking_svc
from app.services import flight_products_service as products
from app.services.payments.base import to_minor

PRODUCT_CODE = "zero_cancellation"
SEQUENCE = "seq_zero_cancellation_number"

#: The only booking-value bases a config may choose. The design (§15) leaves the
#: exact basis a [BUSINESS] decision, so the admin MUST pick one explicitly; the
#: service invents none.
VALID_BASES = ("base_fare", "fare_plus_taxes", "total_amount")
#: A protection may only be bought against a confirmed (paid) flight booking.
ELIGIBLE_BOOKING_STATUSES = ("confirmed",)
#: Purchase states that count as "live cover" for the one-active guard.
ACTIVE_STATUSES = ("pending", "active")
#: Required commercial settings. All [BUSINESS] — unset means FAIL CLOSED.
REQUIRED_SETTINGS = (
    "protection_rate_pct", "benefit_rate_pct", "max_benefit_minor",
    "eligible_value_basis", "coverage_window_hours", "covered_reasons",
)


class ZeroCancellationError(Exception):
    """A refused ZC action. ``code`` is stable for branching; ``http_status`` is
    what a future router would answer; ``str(exc)`` is customer/staff-safe."""

    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _aware(value: Optional[dt.datetime]) -> Optional[dt.datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)


# ---------------------------------------------------------------------------
# Configuration (fail-closed; no invented commercial values)
# ---------------------------------------------------------------------------
def _num(value: Any, key: str) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception:
        raise ZeroCancellationError("config_invalid", f"Zero Cancellation setting {key!r} is not a number.", 409)


def _int(value: Any, key: str) -> int:
    try:
        d = Decimal(str(value))
        if d != d.to_integral_value():
            raise ValueError
        return int(d)
    except Exception:
        raise ZeroCancellationError("config_invalid", f"Zero Cancellation setting {key!r} must be an integer.", 409)


def settings(db: Session) -> dict[str, Any]:
    """Raw configured settings (no commercial defaults merged)."""
    cfg = products.get_config(db, PRODUCT_CODE)
    return dict((cfg.settings or {}) if cfg else {})


def validate_config(db: Session) -> dict[str, Any]:
    """Return a fully-validated config, or raise. This is the fail-closed gate:
    the product must be enabled AND every required commercial value present and
    sane. Nothing is defaulted."""
    cfg = products.get_config(db, PRODUCT_CODE)
    if cfg is None or not cfg.enabled:
        raise ZeroCancellationError("config_disabled", "Zero Cancellation is not enabled.", 409)
    s = dict(cfg.settings or {})
    if not s:
        raise ZeroCancellationError("config_missing", "Zero Cancellation has no configured settings.", 409)

    missing = [k for k in REQUIRED_SETTINGS if s.get(k) is None]
    if missing:
        raise ZeroCancellationError(
            "config_incomplete",
            "Zero Cancellation is missing required settings: " + ", ".join(sorted(missing))
            + ". Set them before the product can be offered.", 409,
        )

    out: dict[str, Any] = {}
    pr = _num(s["protection_rate_pct"], "protection_rate_pct")
    if not (Decimal(0) < pr <= Decimal(100)):
        raise ZeroCancellationError("config_invalid", "protection_rate_pct must be between 0 and 100.", 409)
    out["protection_rate_pct"] = pr

    br = _num(s["benefit_rate_pct"], "benefit_rate_pct")
    if not (Decimal(0) < br <= Decimal(100)):
        raise ZeroCancellationError("config_invalid", "benefit_rate_pct must be between 0 and 100.", 409)
    out["benefit_rate_pct"] = br

    mb = _int(s["max_benefit_minor"], "max_benefit_minor")
    if mb < 0:
        raise ZeroCancellationError("config_invalid", "max_benefit_minor must be >= 0.", 409)
    out["max_benefit_minor"] = mb

    basis = s["eligible_value_basis"]
    if basis not in VALID_BASES:
        raise ZeroCancellationError(
            "config_invalid", f"eligible_value_basis must be one of {VALID_BASES}.", 409)
    out["eligible_value_basis"] = basis

    cw = _int(s["coverage_window_hours"], "coverage_window_hours")
    if cw <= 0:
        raise ZeroCancellationError("config_invalid", "coverage_window_hours must be > 0.", 409)
    out["coverage_window_hours"] = cw

    reasons = s["covered_reasons"]
    if not isinstance(reasons, (list, tuple)) or not reasons:
        raise ZeroCancellationError(
            "config_invalid", "covered_reasons must be a non-empty list (coverage is never 'all reasons').", 409)
    out["covered_reasons"] = list(reasons)

    # ── optional settings (validated only if present) ────────────────────────
    out["excluded_reasons"] = list(s.get("excluded_reasons") or [])
    for opt in ("min_booking_value_minor", "max_booking_value_minor", "cancellation_deadline_hours"):
        if s.get(opt) is not None:
            v = _int(s[opt], opt)
            if v < 0:
                raise ZeroCancellationError("config_invalid", f"{opt} must be >= 0.", 409)
            out[opt] = v
    if out.get("min_booking_value_minor") is not None and out.get("max_booking_value_minor") is not None:
        if out["max_booking_value_minor"] < out["min_booking_value_minor"]:
            raise ZeroCancellationError(
                "config_invalid", "max_booking_value_minor must be >= min_booking_value_minor.", 409)
    for opt in ("covers_taxes", "covers_fees"):
        if s.get(opt) is not None:
            out[opt] = bool(s[opt])
    out["currency"] = s.get("currency")
    return out


# ---------------------------------------------------------------------------
# Booking eligibility (reads only existing booking data)
# ---------------------------------------------------------------------------
def _resolve_eligible_booking(db: Session, customer, booking_ref: str):
    product, booking = booking_svc.find_booking(db, booking_ref)
    if booking is None:
        raise ZeroCancellationError("not_found", "No such booking.", 404)
    if getattr(booking, "customer_id", None) != customer.customer_id:
        # Do not leak another customer's booking: same 404 as absent.
        raise ZeroCancellationError("not_found", "No such booking.", 404)
    if product != "flight" or getattr(booking, "product_type", "") != "flight":
        raise ZeroCancellationError(
            "unsupported_product", "Zero Cancellation covers flight bookings only.", 409)
    status = str(getattr(booking.status, "value", booking.status))
    if status not in ELIGIBLE_BOOKING_STATUSES:
        raise ZeroCancellationError(
            "invalid_booking_status",
            f"Zero Cancellation can only be bought on a confirmed booking (this one is {status!r}).", 409)
    return product, booking


def _has_captured_payment(db: Session, booking_ref: str) -> bool:
    _p, _b, pays = booking_svc.booking_payment_rows(db, booking_ref)
    return any(
        str(getattr(p.status, "value", p.status)) == CustomerPaymentStatus.CAPTURED.value
        for p in pays
    )


def _eligible_value_minor(booking, basis: str, currency: str) -> int:
    if basis == "base_fare":
        amount = booking.base_fare
    elif basis == "fare_plus_taxes":
        amount = (booking.base_fare or 0) + (booking.taxes or 0)
    else:  # total_amount
        amount = booking.total_amount
    d = Decimal(str(amount or 0))
    if d <= 0:
        raise ZeroCancellationError(
            "invalid_booking_value",
            "The booking's eligible value is zero or missing, so a percentage fee cannot be computed.", 409)
    return to_minor(d, currency)


def _fee_minor(eligible_value_minor: int, rate_pct: Decimal) -> int:
    """Premium = eligible value × rate%, in minor units.

    ROUNDING: ROUND_HALF_UP to the nearest whole minor unit (paise). This is the
    documented rule for the premium; the benefit (a later increment) is floored
    instead, so rounding there can only reduce a payout.
    """
    fee = (Decimal(eligible_value_minor) * rate_pct / Decimal(100)).quantize(
        Decimal(1), rounding=ROUND_HALF_UP)
    return int(fee)


# ---------------------------------------------------------------------------
# Reference allocation (sequence on PostgreSQL; count fallback on SQLite)
# ---------------------------------------------------------------------------
def next_reference(db: Session) -> str:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        n = db.scalar(select(func.nextval(SEQUENCE)))
    else:
        n = (db.scalar(select(func.count()).select_from(CustomerZeroCancellationProtection)) or 0) + 1
    return f"JZC-{_now():%Y%m%d}-{int(n):06d}"


# ---------------------------------------------------------------------------
# Quote / eligibility (no write)
# ---------------------------------------------------------------------------
def quote(db: Session, customer, booking_ref: str) -> dict[str, Any]:
    cfg = validate_config(db)
    _product, booking = _resolve_eligible_booking(db, customer, booking_ref)
    if not _has_captured_payment(db, booking_ref):
        raise ZeroCancellationError(
            "no_captured_payment",
            "This booking has no captured payment, so there is nothing to protect.", 409)
    currency = (booking.currency or "INR").upper()
    ev = _eligible_value_minor(booking, cfg["eligible_value_basis"], currency)
    _enforce_value_band(cfg, ev)
    fee = _fee_minor(ev, cfg["protection_rate_pct"])
    return {
        "product": "flight",
        "booking_ref": booking_ref,
        "currency": currency,
        "eligible_value_basis": cfg["eligible_value_basis"],
        "eligible_value_minor": ev,
        "fee_minor": fee,
        "protection_rate_pct": str(cfg["protection_rate_pct"]),
        "benefit_rate_pct": str(cfg["benefit_rate_pct"]),
        "max_benefit_minor": cfg["max_benefit_minor"],
        "coverage_window_hours": cfg["coverage_window_hours"],
        "covered_reasons": cfg["covered_reasons"],
        "excluded_reasons": cfg["excluded_reasons"],
        "mode": products.mode(),
    }


def _enforce_value_band(cfg: dict[str, Any], eligible_value_minor: int) -> None:
    lo = cfg.get("min_booking_value_minor")
    hi = cfg.get("max_booking_value_minor")
    if lo is not None and eligible_value_minor < lo:
        raise ZeroCancellationError(
            "below_min_value", "This booking's value is below the Zero Cancellation minimum.", 409)
    if hi is not None and eligible_value_minor > hi:
        raise ZeroCancellationError(
            "above_max_value", "This booking's value is above the Zero Cancellation maximum.", 409)


def is_eligible(db: Session, customer, booking_ref: str) -> dict[str, Any]:
    try:
        q = quote(db, customer, booking_ref)
    except ZeroCancellationError as exc:
        return {"eligible": False, "code": exc.code, "reason": str(exc)}
    active = _active_protection(db, customer.customer_id, booking_ref)
    if active is not None:
        return {"eligible": False, "code": "already_protected",
                "reason": "This booking already has active Zero Cancellation protection."}
    return {"eligible": True, "quote": q}


# ---------------------------------------------------------------------------
# Purchase & activation
# ---------------------------------------------------------------------------
def _active_protection(db: Session, customer_id: int, booking_ref: str):
    return db.scalar(
        select(CustomerZeroCancellationProtection).where(
            CustomerZeroCancellationProtection.customer_id == customer_id,
            CustomerZeroCancellationProtection.booking_ref == booking_ref,
            CustomerZeroCancellationProtection.purchase_status.in_(ACTIVE_STATUSES),
        )
    )


def _coverage_snapshot(cfg: dict[str, Any], eligible_value_minor: int, currency: str,
                       terms_version: Optional[str], now: dt.datetime) -> dict[str, Any]:
    """The immutable terms frozen at purchase (so later config edits never change
    an existing protection)."""
    snap = {
        "terms_version": terms_version,
        "eligible_value_basis": cfg["eligible_value_basis"],
        "original_booking_value_minor": eligible_value_minor,
        "currency": currency,
        "protection_rate_pct": str(cfg["protection_rate_pct"]),
        "benefit_rate_pct": str(cfg["benefit_rate_pct"]),
        "max_benefit_minor": cfg["max_benefit_minor"],
        "coverage_window_hours": cfg["coverage_window_hours"],
        "covered_reasons": cfg["covered_reasons"],
        "excluded_reasons": cfg["excluded_reasons"],
        "captured_at": now.isoformat(),
    }
    for opt in ("covers_taxes", "covers_fees", "cancellation_deadline_hours",
                "min_booking_value_minor", "max_booking_value_minor"):
        if cfg.get(opt) is not None:
            snap[opt] = cfg[opt]
    return snap


def represents_real_premium(prot: CustomerZeroCancellationProtection) -> bool:
    """TRUE only when this protection represents REAL money collected.

    The one correct test for "a real premium was captured": a LIVE purchase that
    carries a capture timestamp. A demo purchase NEVER qualifies (``purchase_mode
    == 'demo'`` and, by construction, ``fee_paid_at IS NULL``). Any future revenue,
    reconciliation or premium-refund consumer MUST use this predicate (or the
    equivalent ``purchase_mode = 'live' AND fee_paid_at IS NOT NULL`` filter) and
    MUST NOT read a non-null ``fee_paid_at`` alone — demo rows must never enter a
    real money calculation. (No such consumer exists yet; this encodes the rule
    for the increments that add them.)"""
    return prot.purchase_mode == "live" and prot.fee_paid_at is not None


def _activate(prot: CustomerZeroCancellationProtection, cfg: dict[str, Any], now: dt.datetime) -> None:
    """Explicit activation transition. A pending, non-expired purchase may activate;
    a LIVE purchase may activate ONLY once a real capture timestamp is present, so
    a live protection can never activate on a mere provider order. A DEMO purchase
    activates without any ``fee_paid_at`` — demo success is represented by
    ``purchase_mode='demo'`` + ``purchase_status='active'``, never by pretending a
    payment occurred. Guards against activating a failed/expired/cancelled row."""
    if prot.purchase_status != "pending":
        raise ZeroCancellationError(
            "invalid_transition",
            f"Only a pending purchase can be activated (this one is {prot.purchase_status!r}).", 409)
    if prot.purchase_mode != "demo" and prot.fee_paid_at is None:
        raise ZeroCancellationError(
            "not_payable",
            "A live protection cannot be activated until a real premium capture is recorded.", 409)
    expires_at = now + dt.timedelta(hours=int(cfg["coverage_window_hours"]))
    if now >= expires_at:
        raise ZeroCancellationError("already_expired", "Coverage window is not positive.", 409)
    prot.purchase_status = "active"
    prot.activated_at = now
    prot.expires_at = expires_at


def create(db: Session, customer, booking_ref: str, *,
           accepted_terms_version: Optional[str] = None,
           idempotency_key: Optional[str] = None) -> dict[str, Any]:
    """Purchase (and, in demo, activate) Zero Cancellation on an eligible flight
    booking. Idempotent. Demo records a demo purchase and activates; live refuses
    (no premium-capture implementation) and creates nothing."""
    cfg = validate_config(db)
    _product, booking = _resolve_eligible_booking(db, customer, booking_ref)
    currency = (booking.currency or "INR").upper()

    # Idempotent: a repeat with the same key returns the original purchase.
    if idempotency_key:
        prior = db.scalar(
            select(CustomerZeroCancellationProtection).where(
                CustomerZeroCancellationProtection.customer_id == customer.customer_id,
                CustomerZeroCancellationProtection.idempotency_key == idempotency_key,
            )
        )
        if prior is not None:
            return _result(prior, "existing")

    # Settle any stale (expired) protection first so the one-active guard reflects
    # reality, then return an existing live protection rather than making a second.
    _settle_booking_expiry(db, customer.customer_id, booking_ref)
    existing = _active_protection(db, customer.customer_id, booking_ref)
    if existing is not None:
        return _result(existing, "existing")

    if not _has_captured_payment(db, booking_ref):
        raise ZeroCancellationError(
            "no_captured_payment",
            "This booking has no captured payment, so there is nothing to protect.", 409)

    ev = _eligible_value_minor(booking, cfg["eligible_value_basis"], currency)
    _enforce_value_band(cfg, ev)
    fee = _fee_minor(ev, cfg["protection_rate_pct"])
    mode = products.mode()

    if mode != "demo":
        # LIVE BOUNDARY. No approved premium-capture implementation exists. Refuse
        # honestly: take no money, call no provider, create no record. A future
        # live-premium adapter would be invoked here (``_charge_premium_live``) and
        # only on a confirmed capture would a protection be recorded + activated.
        raise ZeroCancellationError(
            "live_premium_unavailable",
            "Live Zero Cancellation premium collection is not implemented, so a live purchase "
            "cannot be completed. No payment was taken and no protection was created.", 503)

    now = _now()
    prot = CustomerZeroCancellationProtection(
        protection_ref=next_reference(db),
        customer_id=customer.customer_id,
        booking_ref=booking_ref,
        product="flight",
        purchase_mode="demo",
        purchase_fee_minor=fee,
        currency=currency,
        purchase_status="pending",          # recorded, then activated below
        fee_provider="demo",                # demo marker; NOT a real provider
        fee_provider_order_id=None,
        # fee_paid_at stays NULL for demo: no real money moved, so there is no
        # capture timestamp. Demo success is represented by purchase_mode='demo' +
        # purchase_status='active'. A non-null fee_paid_at means a REAL capture only
        # (see represents_real_premium); nothing may read it as proof of payment
        # without also checking purchase_mode='live'.
        fee_paid_at=None,
        idempotency_key=idempotency_key,
        terms_version=accepted_terms_version,
        protection_rate_pct=cfg["protection_rate_pct"],
        benefit_rate_pct=cfg["benefit_rate_pct"],
        max_benefit_minor=cfg["max_benefit_minor"],
        original_booking_value_minor=ev,
        coverage_snapshot=_coverage_snapshot(cfg, ev, currency, accepted_terms_version, now),
    )
    _activate(prot, cfg, now)
    db.add(prot)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent create won the unique index (uq_zc_idem / uq_zc_one_active).
        db.rollback()
        if idempotency_key:
            w = db.scalar(
                select(CustomerZeroCancellationProtection).where(
                    CustomerZeroCancellationProtection.customer_id == customer.customer_id,
                    CustomerZeroCancellationProtection.idempotency_key == idempotency_key,
                )
            )
            if w is not None:
                return _result(w, "existing")
        w = _active_protection(db, customer.customer_id, booking_ref)
        if w is not None:
            return _result(w, "existing")
        raise ZeroCancellationError(
            "conflict", "A concurrent Zero Cancellation purchase changed this booking; try again.", 409)
    return _result(prot, "created")


def get_owned(db: Session, customer, protection_ref: str) -> Optional[CustomerZeroCancellationProtection]:
    return db.scalar(
        select(CustomerZeroCancellationProtection).where(
            CustomerZeroCancellationProtection.protection_ref == protection_ref,
            CustomerZeroCancellationProtection.customer_id == customer.customer_id,
        )
    )


def cancel(db: Session, customer, protection_ref: str) -> dict[str, Any]:
    """Cancel a protection before any claim (3A: no claims exist yet). Only a
    pending/active, non-expired protection may be cancelled."""
    prot = get_owned(db, customer, protection_ref)
    if prot is None:
        raise ZeroCancellationError("not_found", "No such protection.", 404)
    settle_expiry(db, prot)
    if prot.purchase_status not in ACTIVE_STATUSES:
        raise ZeroCancellationError(
            "not_cancellable",
            f"A protection in status {prot.purchase_status!r} cannot be cancelled.", 409)
    prot.purchase_status = "cancelled"
    db.flush()
    return _result(prot, "cancelled")


# ---------------------------------------------------------------------------
# Expiry (deterministic, UTC; no scheduler)
# ---------------------------------------------------------------------------
def is_expired(prot: CustomerZeroCancellationProtection, now: Optional[dt.datetime] = None) -> bool:
    now = now or _now()
    exp = _aware(prot.expires_at)
    return exp is not None and now >= exp


def settle_expiry(db: Session, prot: CustomerZeroCancellationProtection) -> CustomerZeroCancellationProtection:
    """If an active/pending protection is past its window, record it expired. Never
    extends and never reactivates."""
    if prot.purchase_status in ACTIVE_STATUSES and is_expired(prot):
        prot.purchase_status = "expired"
        db.flush()
    return prot


def _settle_booking_expiry(db: Session, customer_id: int, booking_ref: str) -> None:
    now = _now()
    for p in db.scalars(
        select(CustomerZeroCancellationProtection).where(
            CustomerZeroCancellationProtection.customer_id == customer_id,
            CustomerZeroCancellationProtection.booking_ref == booking_ref,
            CustomerZeroCancellationProtection.purchase_status.in_(ACTIVE_STATUSES),
        )
    ).all():
        if is_expired(p, now):
            p.purchase_status = "expired"
    db.flush()


def process_expiries(db: Session, *, limit: int = 500) -> dict[str, int]:
    """Callable sweep (no daemon): mark every active/pending protection past its
    window as expired. Safe to run repeatedly; idempotent."""
    now = _now()
    rows = db.scalars(
        select(CustomerZeroCancellationProtection).where(
            CustomerZeroCancellationProtection.purchase_status.in_(ACTIVE_STATUSES),
            CustomerZeroCancellationProtection.expires_at.isnot(None),
            CustomerZeroCancellationProtection.expires_at <= now,
        ).limit(limit)
    ).all()
    for p in rows:
        p.purchase_status = "expired"
    db.flush()
    return {"expired": len(rows)}


# ---------------------------------------------------------------------------
def _result(prot: CustomerZeroCancellationProtection, outcome: str) -> dict[str, Any]:
    return {
        "outcome": outcome,                       # created | existing | cancelled
        "protection_ref": prot.protection_ref,
        "booking_ref": prot.booking_ref,
        "purchase_status": prot.purchase_status,
        "purchase_mode": prot.purchase_mode,
        "demo": prot.purchase_mode == "demo",
        "fee_minor": int(prot.purchase_fee_minor),
        "currency": prot.currency,
        "activated_at": prot.activated_at,
        "expires_at": prot.expires_at,
        "protection": prot,
    }
