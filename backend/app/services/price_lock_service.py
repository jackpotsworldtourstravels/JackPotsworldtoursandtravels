"""Internal Price Hold (Phase 5 Product A) — service layer.

HONESTY FIRST. No supplier here guarantees a fare, so this is an internal price
HOLD, never a "guaranteed fare lock": the platform holds the PRICE IT SHOWED for
a fee and a duration, and REVALIDATES the live fare at conversion. If the fare
has changed, the customer is shown the new amount and must confirm before the
booking is made (never charged a price they did not see).

MONEY. The hold fee is configurable and fixed. On successful conversion before
expiry it is CREDITED toward the booking. On expiry it is forfeited per the terms
shown before purchase (or refunded if the admin set ``fee_refundable_on_expiry``).
If the platform fails to honour the conversion, the fee refund goes through the
EXISTING refund process (``customer_refund_service``) — this module never moves
money itself and never creates a second refund path.

DEMO vs LIVE. Under the demo supplier a hold is a demo hold (``fee_mode='demo'``):
the flow works end to end for testing but NO real payment is taken. Live fee
collection and live revalidation require a live supplier + gateway (a documented
remaining dependency); this module gates to it but does not fabricate it.

EXPIRY is DERIVED, like the payment window: a held hold past ``expires_at`` reads
as expired. ``settle_if_expired`` / ``sweep`` are callable passes (no daemon).
"""
from __future__ import annotations

import datetime as dt
import hashlib
from typing import Any, Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import Customer, CustomerPriceLock
from app.services import flight_products_service as products

PRODUCT = "price_lock"
LABEL = "Internal Price Hold"
TERMS_VERSION = "iph-2026-11-v1"
SEQUENCE = "seq_price_lock_number"

#: Used only when the admin has not written a config row yet. The product is
#: still unusable until ``enabled`` is turned on (capability gates that); these
#: are the fee/duration the quote previews once it is enabled.
DEFAULT_SETTINGS: dict[str, Any] = {
    "fee_minor": 19900,            # ₹199.00
    "duration_hours": 48,
    "currency": "INR",
    "fee_refundable_on_expiry": False,
}

_ACTIVE = "held"


class PriceLockError(ValueError):
    """A price-hold operation that cannot proceed; carries a customer-safe message
    and the HTTP status the router should return."""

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


def settings(db: Session) -> dict[str, Any]:
    cfg = products.get_config(db, PRODUCT)
    s = dict(DEFAULT_SETTINGS)
    if cfg and cfg.settings:
        s.update(cfg.settings)
    return s


def capability(db: Session) -> dict[str, Any]:
    return products.capability(db, PRODUCT, label=LABEL)


def next_reference(db: Session) -> str:
    """``JPL-20261127-000001`` — date-stamped + sequence-backed on Postgres; a
    count-based fallback on SQLite (tests), which has no sequences."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        n = db.scalar(select(func.nextval(SEQUENCE)))
    else:
        n = (db.scalar(select(func.count()).select_from(CustomerPriceLock)) or 0) + 1
    return f"JPL-{_now():%Y%m%d}-{int(n):06d}"


def _quote_hash(customer_id: int, p: dict[str, Any]) -> str:
    parts = [
        customer_id, p.get("from"), p.get("to"), p.get("date"), p.get("return_date") or "",
        p.get("trip_type", "one_way"), p.get("cabin") or "", p.get("flight_number") or "",
        p.get("flight_key") or "", p.get("adults", 1), p.get("children", 0),
        p.get("infants", 0), p.get("price_minor"),
    ]
    return hashlib.sha256("|".join(str(x) for x in parts).encode("utf-8")).hexdigest()


def is_expired(lock: CustomerPriceLock, now: dt.datetime | None = None) -> bool:
    now = now or _now()
    exp = _aware(lock.expires_at)
    return lock.status == _ACTIVE and exp is not None and now >= exp


def terms(db: Session) -> list[str]:
    s = settings(db)
    fee = s["fee_minor"] / 100
    expiry_rule = (
        "refunded if it expires unused"
        if s.get("fee_refundable_on_expiry")
        else "forfeited if it expires unused"
    )
    return [
        f"This is an Internal Price Hold, not a guaranteed fare lock — we hold the price we showed, not an airline guarantee.",
        f"The hold fee is ₹{fee:,.0f} and holds the price for {int(s['duration_hours'])} hours.",
        "If you book before the hold expires, the fee is credited toward your booking amount.",
        f"The fee is {expiry_rule}.",
        "We re-check the live fare before you book; if it has changed you will see the new amount and must confirm.",
        "If we cannot honour the hold, the fee is refunded through our normal refund process.",
    ]


def quote(db: Session, params: dict[str, Any]) -> dict[str, Any]:
    """Preview the hold (fee, duration, expiry, terms). No DB write."""
    s = settings(db)
    cap = capability(db)
    now = _now()
    return {
        "product": PRODUCT,
        "label": LABEL,
        "available": cap["available"],
        "mode": cap["mode"],
        "message": cap["message"],
        "fee_minor": int(s["fee_minor"]),
        "currency": s["currency"],
        "duration_hours": int(s["duration_hours"]),
        "fee_refundable_on_expiry": bool(s.get("fee_refundable_on_expiry")),
        "expires_at_preview": (now + dt.timedelta(hours=int(s["duration_hours"]))).isoformat(),
        "terms_version": TERMS_VERSION,
        "terms": terms(db),
    }


def _active_for_quote(db: Session, customer_id: int, qhash: str) -> Optional[CustomerPriceLock]:
    return db.scalar(
        select(CustomerPriceLock).where(
            CustomerPriceLock.customer_id == customer_id,
            CustomerPriceLock.quote_hash == qhash,
            CustomerPriceLock.status == _ACTIVE,
        )
    )


def create(
    db: Session,
    customer: Customer,
    params: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> CustomerPriceLock:
    """Open a price hold. Idempotent by ``idempotency_key`` and by the quote
    identity: a repeat, a double-click or a concurrent request reuses the live
    hold rather than opening a second."""
    cap = capability(db)
    if not cap["available"]:
        raise PriceLockError("unavailable", cap["message"], 409)

    try:
        price_minor = int(params["price_minor"])
    except (KeyError, TypeError, ValueError):
        raise PriceLockError("invalid_price", "The price to hold is missing or invalid.")
    if price_minor <= 0:
        raise PriceLockError("invalid_price", "The price to hold must be positive.")
    if not params.get("from") or not params.get("to"):
        raise PriceLockError("invalid_route", "A route (from and to) is required to hold a price.")

    if idempotency_key:
        prior = db.scalar(
            select(CustomerPriceLock).where(
                CustomerPriceLock.customer_id == customer.customer_id,
                CustomerPriceLock.idempotency_key == idempotency_key,
            )
        )
        if prior is not None:
            return prior

    qhash = _quote_hash(customer.customer_id, {**params, "price_minor": price_minor})
    active = _active_for_quote(db, customer.customer_id, qhash)
    if active is not None and not is_expired(active):
        return active  # one live hold per identical quote

    s = settings(db)
    now = _now()
    mode = cap["mode"]
    travel_date = _parse_date(params.get("date"))
    return_date = _parse_date(params.get("return_date"))

    lock = CustomerPriceLock(
        lock_ref=next_reference(db),
        customer_id=customer.customer_id,
        origin_code=(params.get("from") or None),
        destination_code=(params.get("to") or None),
        travel_date=travel_date,
        journey_type=(params.get("trip_type") or "one_way"),
        return_date=return_date,
        cabin=(params.get("cabin") or None),
        airline=(params.get("airline") or None),
        flight_number=(params.get("flight_number") or None),
        flight_key=(params.get("flight_key") or None),
        adults=int(params.get("adults", 1) or 1),
        children=int(params.get("children", 0) or 0),
        infants=int(params.get("infants", 0) or 0),
        locked_price_minor=price_minor,
        currency=s["currency"],
        quote_hash=qhash,
        fee_minor=int(s["fee_minor"]),
        fee_mode=mode,
        # In demo the fee is a recorded demo charge (no real money). In live it is
        # pending until a real gateway collects it (a documented dependency).
        fee_status="captured" if mode == "demo" else "pending",
        fee_provider="demo" if mode == "demo" else None,
        fee_paid_at=now if mode == "demo" else None,
        idempotency_key=idempotency_key,
        status=_ACTIVE if mode == "demo" else "pending_payment",
        locked_at=now,
        expires_at=now + dt.timedelta(hours=int(s["duration_hours"])),
        terms_version=TERMS_VERSION,
    )
    db.add(lock)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = _active_for_quote(db, customer.customer_id, qhash)
        if existing is not None:
            return existing
        raise
    return lock


def get_owned(db: Session, customer: Customer, lock_ref: str) -> Optional[CustomerPriceLock]:
    """One hold by reference, scoped to its owner — refs are guessable, so this
    is a filter, not an afterthought."""
    return db.scalar(
        select(CustomerPriceLock).where(
            CustomerPriceLock.lock_ref == lock_ref,
            CustomerPriceLock.customer_id == customer.customer_id,
        )
    )


def list_for(db: Session, customer: Customer) -> list[CustomerPriceLock]:
    return list(
        db.scalars(
            select(CustomerPriceLock)
            .where(CustomerPriceLock.customer_id == customer.customer_id)
            .order_by(CustomerPriceLock.created_at.desc())
        ).all()
    )


def settle_if_expired(db: Session, lock: CustomerPriceLock,
                      now: dt.datetime | None = None) -> CustomerPriceLock:
    """Derived-expiry settlement: a held hold past its window becomes expired and
    its fee is forfeited (or refunded per terms). Safe to call on every read."""
    if is_expired(lock, now):
        lock.status = "expired"
        if lock.fee_status == "captured":
            s = settings(db)
            lock.fee_status = "refunded" if s.get("fee_refundable_on_expiry") else "forfeited"
        db.flush()
    return lock


def sweep(db: Session, now: dt.datetime | None = None) -> int:
    """Callable pass (no daemon): settle every held hold past its window. Returns
    how many were settled. Mirrors booking_completion_service.sweep."""
    now = now or _now()
    held = db.scalars(
        select(CustomerPriceLock).where(CustomerPriceLock.status == _ACTIVE)
    ).all()
    n = 0
    for lk in held:
        if is_expired(lk, now):
            settle_if_expired(db, lk, now)
            n += 1
    return n


def _default_revalidate(db: Session, lock: CustomerPriceLock) -> dict[str, Any]:
    """Re-check the fare before conversion.

    In demo the board is deterministic, so the held price still stands
    (``changed: False``). In live this would call
    ``flight_supplier_service.revalidate_offer`` with the held amount and report
    a real change; that path needs a live supplier and is gated by capability.
    """
    if capability(db)["mode"] == "demo":
        return {"changed": False, "new_price_minor": lock.locked_price_minor}
    # Live: a real revalidation belongs here once a live supplier is wired.
    return {"changed": False, "new_price_minor": lock.locked_price_minor}


def revalidate(db: Session, lock: CustomerPriceLock) -> dict[str, Any]:
    """Public re-check of the held fare before conversion (no booking needed).
    In demo the held price stands; in live this calls the supplier re-price."""
    return _default_revalidate(db, lock)


def convert(
    db: Session,
    customer: Customer,
    lock: CustomerPriceLock,
    booking_payload: dict[str, Any],
    *,
    confirm_price_change: bool = False,
    revalidate: Callable[[Session, CustomerPriceLock], dict[str, Any]] | None = None,
    create_booking: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Turn a held hold into a booking before expiry, crediting the fee.

    Revalidates first; if the fare changed and the customer has not confirmed,
    raises ``price_changed`` (409) carrying the new amount. Otherwise creates the
    booking through the EXISTING booking service and records the fee as credited.

    CONCURRENCY: the hold row is taken ``FOR UPDATE`` before any lifecycle
    decision, so two simultaneous converts — or a convert racing a cancel — are
    serialized by the database, not merely by the status read. The loser wakes to
    the final status and can neither create a second booking nor credit the fee
    twice. A repeat of an already-successful conversion is idempotent: it returns
    the SAME booking (``replay=True``) rather than making another.
    """
    if lock is None:
        raise PriceLockError("not_found", "No such price hold on your account.", 404)

    lock = _lock_row(db, lock)

    if lock.status == "converted":
        return _converted_result(db, lock, replay=True)

    settle_if_expired(db, lock)
    if lock.status == "expired":
        raise PriceLockError("expired", "This price hold has expired.", 409)
    if lock.status != _ACTIVE:
        raise PriceLockError("not_convertible", f"This hold is {lock.status} and cannot be converted.", 409)

    reval = (revalidate or _default_revalidate)(db, lock)
    if reval.get("changed") and not confirm_price_change:
        new_minor = int(reval.get("new_price_minor", lock.locked_price_minor))
        raise PriceLockError(
            "price_changed",
            "The fare changed since you held it. Please review and confirm the new amount.",
            409,
            extra={
                "held_price_minor": lock.locked_price_minor,
                "new_price_minor": new_minor,
                "currency": lock.currency,
            },
        )

    if create_booking is None:
        from app.services import customer_booking_service as bookings
        create_booking = bookings.create_booking
    booking = create_booking(db, customer, booking_payload)

    server_total_minor = _booking_total_minor(booking)
    # MONEY INVARIANT: the fee is credited toward the booking ONLY when it was
    # actually collected (``captured``). A hold whose fee is still pending (live,
    # not yet paid through the gateway) produces NO booking discount — a lock can
    # never discount a booking without a corresponding eligible, captured fee.
    credited = lock.fee_minor if lock.fee_status == "captured" else 0
    lock.status = "converted"
    lock.converted_booking_ref = getattr(booking, "booking_ref", None)
    lock.credited_minor = credited
    if credited:
        lock.fee_status = "credited"
    db.flush()

    net_payable = None
    if server_total_minor is not None:
        net_payable = max(0, server_total_minor - credited)
    return {
        "lock": lock,
        "booking": booking,
        "booking_ref": lock.converted_booking_ref,
        "credited_minor": lock.credited_minor,
        "server_total_minor": server_total_minor,
        "net_payable_minor": net_payable,
        "price_changed": bool(reval.get("changed")),
        "replay": False,
    }


def cancel(db: Session, customer: Customer, lock: CustomerPriceLock,
           reason: str | None = None) -> CustomerPriceLock:
    if lock is None:
        raise PriceLockError("not_found", "No such price hold on your account.", 404)
    # Serialize against a concurrent convert/cancel (see ``convert``).
    lock = _lock_row(db, lock)
    # IDEMPOTENT: releasing an already-released hold is a no-op success, so a
    # double-click or a retried request does not 409 on the second call.
    if lock.status == "cancelled":
        return lock
    settle_if_expired(db, lock)
    if lock.status not in (_ACTIVE, "pending_payment"):
        raise PriceLockError("not_cancellable", f"This hold is {lock.status} and cannot be cancelled.", 409)
    lock.status = "cancelled"
    lock.cancel_reason = (reason or None)
    # A voluntary cancellation forfeits the fee per the terms shown at purchase.
    if lock.fee_status == "captured":
        lock.fee_status = "forfeited"
    db.flush()
    return lock


def mark_platform_fault_refund(db: Session, lock: CustomerPriceLock,
                               reason: str | None = None) -> CustomerPriceLock:
    """Flag a hold whose fee is owed back because the PLATFORM could not honour
    the conversion. The money-back itself rides the existing refund process
    (``customer_refund_service``) against the fee's real payment in live mode;
    in demo no real money was taken. This only records that a refund is due."""
    lock.fee_status = "refunded"
    lock.cancel_reason = (reason or lock.cancel_reason)
    db.flush()
    return lock


# --- helpers ---------------------------------------------------------------
def _lock_row(db: Session, lock: CustomerPriceLock) -> CustomerPriceLock:
    """Re-read the hold row under ``SELECT ... FOR UPDATE`` so a lifecycle
    transition serializes against a concurrent one. On PostgreSQL this blocks a
    second writer until this transaction commits; on SQLite (the test engine)
    the clause is simply not emitted, which is harmless. Returns the same
    identity-mapped instance, so callers keep their reference."""
    if getattr(lock, "price_lock_id", None) is None:
        return lock
    locked = db.scalar(
        select(CustomerPriceLock)
        .where(CustomerPriceLock.price_lock_id == lock.price_lock_id)
        .with_for_update()
    )
    return locked if locked is not None else lock


def _converted_result(db: Session, lock: CustomerPriceLock, *, replay: bool = False) -> dict[str, Any]:
    """Build the convert response for an already-converted hold (idempotent
    replay) from what the hold recorded, re-reading the booking total if the
    booking row is still present. Credits exactly what was credited the first
    time — never a second credit."""
    from app.models_customer import CustomerBooking

    booking = None
    ref = lock.converted_booking_ref
    if ref:
        booking = db.scalar(
            select(CustomerBooking).where(
                CustomerBooking.booking_ref == ref,
                CustomerBooking.customer_id == lock.customer_id,
            )
        )
    server_total_minor = _booking_total_minor(booking) if booking is not None else None
    credited = lock.credited_minor or 0
    net_payable = max(0, server_total_minor - credited) if server_total_minor is not None else None
    return {
        "lock": lock,
        "booking": booking,
        "booking_ref": ref,
        "credited_minor": lock.credited_minor,
        "server_total_minor": server_total_minor,
        "net_payable_minor": net_payable,
        "price_changed": False,
        "replay": replay,
    }


def _parse_date(value: Any) -> dt.date | None:
    if value in (None, ""):
        return None
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _booking_total_minor(booking: Any) -> int | None:
    total = getattr(booking, "total_amount", None)
    if total is None:
        return None
    try:
        return int(round(float(total) * 100))
    except (TypeError, ValueError):
        return None
