"""Customer Fare Alerts — service layer (Phase 5 Product E, Phase 3).

WATCH-ONLY, DEMO-ONLY, FAIL-CLOSED. A Fare Alert observes prices and will notify;
it never reserves a fare, guarantees availability, holds a price, moves money or
books anything. All business logic lives here; the router does HTTP validation
and response shaping only.

TRUSTED BASELINE (the security spine). The "drop-from" baseline is NEVER taken
from a client-supplied price, fare family, refundability, baggage or supplier
reference. It is computed SERVER-SIDE from the flight's identity via
``customer_pricing_service.flight_fare`` (which reads the duration from the
server's own ``demo_flight_board`` and refuses a flight that is not on the
schedule — audit JP-01). If the server cannot price the watched flight/route it
FAILS CLOSED and refuses to create the alert rather than storing a fabricated or
incomplete baseline. A live-supplier baseline needs a real supplier call and is
blocked in v1 (demo-only); the capability gate keeps ``mode`` at ``demo``.

OWNERSHIP is enforced in every query (``customer_id`` is part of the WHERE), so a
guessable ``alert_ref`` can never reach another customer's record. Lifecycle
transitions re-read the row ``FOR UPDATE`` so concurrent pause/resume/edit/delete
serialize at the database; the partial-unique ``uq_fa_one_active`` index is the
final race backstop behind the service's own duplicate check.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import (
    Customer,
    CustomerEventNotification,
    CustomerFareAlert,
    CustomerFareAlertObservation,
    CustomerFareAlertTrigger,
    CustomerNotification,
)
from app.services import flight_products_service as products

PRODUCT = "fare_alerts"
LABEL = "Fare Alerts"
TERMS_VERSION = "fa-2026-11-v1"
SEQUENCE = "seq_fare_alert_number"

_ACTIVE = "active"
_PAUSED = "paused"
_TRIGGERED = "triggered"
_EXPIRED = "expired"
_DELETED = "deleted"

JOURNEY_TYPES = ("one_way", "round_trip")
TRACK_MODES = ("exact", "comparable")
_MAX_CHILD_AGE = 17
_MAX_PAX = 9  # a sane upper bound; not a priced business limit

#: Only used when the admin has written no config row. No live commercial limit
#: is invented here — caps are enforced ONLY when present in config (Phase 3
#: brief: "enforce configured limits only where those limits already exist").
DEFAULT_SETTINGS: dict[str, Any] = {
    "currency": "INR",
    # "max_active_alerts": <int>  -> enforced only if an admin sets it
    # "create_rate_limit": ...    -> operational, not enforced here
}


class FareAlertError(ValueError):
    """A fare-alert operation that cannot proceed; carries a customer-safe message
    and the HTTP status the router should return."""

    def __init__(self, code: str, message: str, status_code: int = 400,
                 extra: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.extra = extra or {}


# ── helpers ──────────────────────────────────────────────────────────────────
def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def capability(db: Session) -> dict[str, Any]:
    return products.capability(db, PRODUCT, label=LABEL)


def settings(db: Session) -> dict[str, Any]:
    cfg = products.get_config(db, PRODUCT)
    s = dict(DEFAULT_SETTINGS)
    if cfg and cfg.settings:
        s.update(cfg.settings)
    return s


def next_reference(db: Session) -> str:
    """``JFA-20261129-000001`` — date-stamped + sequence-backed on PostgreSQL; a
    count-based fallback on SQLite (tests), which has no sequences. A rare
    count-based collision is caught by ``uq_fa_ref`` and retried by the caller."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        n = db.scalar(select(func.nextval(SEQUENCE)))
    else:
        n = (db.scalar(select(func.count()).select_from(CustomerFareAlert)) or 0) + 1
    return f"JFA-{_now():%Y%m%d}-{int(n):06d}"


def _parse_date(value: Any) -> Optional[dt.date]:
    if value in (None, ""):
        return None
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def _lock_row(db: Session, alert: CustomerFareAlert) -> CustomerFareAlert:
    """Re-read the alert under ``SELECT ... FOR UPDATE`` so a lifecycle transition
    serializes against a concurrent one. On SQLite the clause is simply not
    emitted (harmless). Returns the identity-mapped instance."""
    if getattr(alert, "alert_id", None) is None:
        return alert
    locked = db.scalar(
        select(CustomerFareAlert)
        .where(CustomerFareAlert.alert_id == alert.alert_id)
        .with_for_update()
    )
    return locked if locked is not None else alert


# ── validation ───────────────────────────────────────────────────────────────
def _validate_create(params: dict[str, Any], *, default_currency: str) -> dict[str, Any]:
    """Validate and normalise a create request into trusted server-side values.
    Never reads a price or any fare attribute from the client."""
    origin = str(params.get("origin") or params.get("from") or "").strip().upper()
    destination = str(params.get("destination") or params.get("to") or "").strip().upper()
    if not origin or not destination:
        raise FareAlertError("invalid_route", "Both an origin and a destination are required.")
    if origin == destination:
        raise FareAlertError("invalid_route", "Origin and destination must differ.")

    journey_type = str(params.get("journey_type") or "one_way").strip().lower()
    if journey_type not in JOURNEY_TYPES:
        raise FareAlertError("invalid_journey_type", "Journey type must be one_way or round_trip.")

    departure_date = _parse_date(params.get("departure_date") or params.get("date"))
    if departure_date is None:
        raise FareAlertError("invalid_dates", "A valid departure date is required.")
    if departure_date < _now().date():
        raise FareAlertError("invalid_dates", "The departure date cannot be in the past.")

    return_date = _parse_date(params.get("return_date"))
    if journey_type == "round_trip":
        if return_date is None:
            raise FareAlertError("invalid_dates", "A return date is required for a round trip.")
        if return_date < departure_date:
            raise FareAlertError("invalid_dates", "The return date cannot be before departure.")
    else:
        return_date = None  # a one-way alert never carries a return date

    cabin_class = str(params.get("cabin_class") or params.get("cabin") or "").strip().lower()
    if not cabin_class:
        raise FareAlertError("invalid_cabin", "A cabin class is required.")

    try:
        adults = int(params.get("adults", 1))
        children = int(params.get("children", 0))
        infants = int(params.get("infants", 0))
    except (TypeError, ValueError):
        raise FareAlertError("invalid_pax", "Passenger counts must be whole numbers.")
    if adults < 1:
        raise FareAlertError("invalid_pax", "At least one adult is required.")
    if children < 0 or infants < 0:
        raise FareAlertError("invalid_pax", "Passenger counts cannot be negative.")
    if infants > adults:
        raise FareAlertError("invalid_pax", "There cannot be more infants than adults.")
    if adults + children + infants > _MAX_PAX:
        raise FareAlertError("invalid_pax", f"A maximum of {_MAX_PAX} passengers is supported.")

    child_ages = params.get("child_ages")
    if child_ages in (None, ""):
        child_ages = []
    if not isinstance(child_ages, (list, tuple)):
        raise FareAlertError("invalid_child_ages", "Child ages must be a list of ages.")
    child_ages = list(child_ages)
    if len(child_ages) != children:
        raise FareAlertError(
            "invalid_child_ages",
            "A child age is required for each child passenger.",
        )
    norm_ages: list[int] = []
    for age in child_ages:
        try:
            a = int(age)
        except (TypeError, ValueError):
            raise FareAlertError("invalid_child_ages", "Each child age must be a whole number.")
        if a < 0 or a > _MAX_CHILD_AGE:
            raise FareAlertError("invalid_child_ages", f"A child age must be between 0 and {_MAX_CHILD_AGE}.")
        norm_ages.append(a)

    track_mode = str(params.get("track_mode") or "comparable").strip().lower()
    if track_mode not in TRACK_MODES:
        raise FareAlertError("invalid_track_mode", "Track mode must be exact or comparable.")
    flight_id = params.get("flight_id") or params.get("flight_number")
    flight_id = str(flight_id).strip() if flight_id else None
    if track_mode == "exact" and not flight_id:
        raise FareAlertError("invalid_flight", "An exact-flight alert needs a flight to watch.")

    try:
        target_price_minor = int(params.get("target_price_minor"))
    except (TypeError, ValueError):
        raise FareAlertError("invalid_target", "A target price is required.")
    if target_price_minor <= 0:
        raise FareAlertError("invalid_target", "The target price must be positive.")

    currency = str(params.get("currency") or default_currency or "INR").strip().upper()
    if len(currency) != 3:
        raise FareAlertError("invalid_currency", "Currency must be a 3-letter code.")

    return {
        "origin": origin,
        "destination": destination,
        "journey_type": journey_type,
        "departure_date": departure_date,
        "return_date": return_date,
        "flexible_dates": bool(params.get("flexible_dates", False)),
        "adults": adults,
        "children": children,
        "infants": infants,
        "child_ages": norm_ages,
        "cabin_class": cabin_class,
        "track_mode": track_mode,
        "flight_id": flight_id,
        "target_price_minor": target_price_minor,
        "currency": currency,
    }


# ── trusted baseline capture (server-authoritative, demo-only, fail-closed) ──
def _board_candidates(origin: str, destination: str) -> list[str]:
    """Flight numbers the SERVER's demo schedule offers on this route. The demo
    board departs a single origin; a route it does not serve yields no candidates
    (and the caller fails closed)."""
    from app.services import demo_flight_board as board
    o = (origin or "").upper()
    d = (destination or "").upper()
    if o != board._ORIGIN:
        return []
    return [fn for fn, (dest, _dep, _arr) in board.BOARD.items() if dest == d]


def _price_minor(flight_number: str, cabin: str) -> Optional[int]:
    """Server-computed per-passenger fare (base + taxes, cabin-adjusted) in minor
    units, or None when the server cannot price the flight. NEVER trusts a client
    price: the amount is derived from the flight number via the server schedule."""
    from app.services import customer_pricing_service as pricing
    try:
        base, taxes = pricing.flight_fare(flight_number, None)
        factor = pricing.cabin_multiplier(cabin)
    except Exception:  # noqa: BLE001 -- PricingError (not on schedule) or similar
        return None
    try:
        per_pax = (base + taxes) * factor
        return int(round(float(per_pax) * 100))
    except (TypeError, ValueError):
        return None


def _capture_baseline(db: Session, v: dict[str, Any], *, mode: str) -> dict[str, Any]:
    """Capture the immutable, trusted baseline for a new alert.

    DEMO ONLY. The price and the watched flight come from the SERVER schedule, not
    the client. In demo there are no fare families / refundability / baggage, so
    those baseline attributes are null (they are N/A in demo, not "incomplete").
    Raises ``baseline_unavailable`` (422) and creates NOTHING if the server cannot
    price the flight/route, or in live mode (a real supplier is required)."""
    if mode != "demo":
        raise FareAlertError(
            "baseline_unavailable",
            "A trusted price to watch needs a live supplier, which is not available yet. "
            "Fare Alerts is demonstration-only for now.",
            422,
        )
    from app.services import demo_flight_board as board

    if v["track_mode"] == "exact":
        fn = board.canonical(v["flight_id"] or "")
        known, _dur = board.lookup(fn)
        if not known:
            raise FareAlertError(
                "baseline_unavailable",
                "That flight is not on the current schedule, so there is no price to watch.",
                422,
            )
        price = _price_minor(fn, v["cabin_class"])
        chosen = fn
    else:  # comparable: the cheapest flight the server schedule offers on the route
        priced = [(_price_minor(fn, v["cabin_class"]), fn) for fn in _board_candidates(v["origin"], v["destination"])]
        priced = [(p, fn) for p, fn in priced if p is not None and p > 0]
        if not priced:
            raise FareAlertError(
                "baseline_unavailable",
                "We have no schedule to watch for this route yet.",
                422,
            )
        price, chosen = min(priced, key=lambda t: t[0])

    if not price or price <= 0:
        raise FareAlertError(
            "baseline_unavailable",
            "We could not compute a price to watch for this flight.",
            422,
        )
    return {
        "baseline_price_minor": int(price),
        "baseline_fare_family": None,     # N/A in demo
        "baseline_refundable": None,      # N/A in demo
        "baseline_baggage": None,         # N/A in demo
        "baseline_included": None,        # N/A in demo
        "baseline_flight_id": chosen,
        "baseline_captured_at": _now(),
    }


# ── duplicate / lookup ───────────────────────────────────────────────────────
def _active_for_criteria(
    db: Session, customer_id: int, v: dict[str, Any], *, exclude_id: int | None = None
) -> Optional[CustomerFareAlert]:
    """The customer's ACTIVE alert on identical criteria, if any — the PRIMARY
    one-active guard (the partial-unique index is the DB backstop). Handles the
    NULL ``return_date`` (one-way) case explicitly, which a unique index cannot."""
    q = select(CustomerFareAlert).where(
        CustomerFareAlert.customer_id == customer_id,
        CustomerFareAlert.status == _ACTIVE,
        CustomerFareAlert.origin_code == v["origin"],
        CustomerFareAlert.destination_code == v["destination"],
        CustomerFareAlert.journey_type == v["journey_type"],
        CustomerFareAlert.departure_date == v["departure_date"],
        CustomerFareAlert.cabin_class == v["cabin_class"],
        CustomerFareAlert.adults == v["adults"],
        CustomerFareAlert.children == v["children"],
        CustomerFareAlert.infants == v["infants"],
        CustomerFareAlert.track_mode == v["track_mode"],
    )
    if v["return_date"] is None:
        q = q.where(CustomerFareAlert.return_date.is_(None))
    else:
        q = q.where(CustomerFareAlert.return_date == v["return_date"])
    if exclude_id is not None:
        q = q.where(CustomerFareAlert.alert_id != exclude_id)
    return db.scalar(q)


def _criteria_of(alert: CustomerFareAlert) -> dict[str, Any]:
    return {
        "origin": alert.origin_code,
        "destination": alert.destination_code,
        "journey_type": alert.journey_type,
        "departure_date": alert.departure_date,
        "return_date": alert.return_date,
        "cabin_class": alert.cabin_class,
        "adults": alert.adults,
        "children": alert.children,
        "infants": alert.infants,
        "track_mode": alert.track_mode,
    }


# ── create ───────────────────────────────────────────────────────────────────
def create(
    db: Session,
    customer: Customer,
    params: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> CustomerFareAlert:
    """Create a fare alert. Idempotent by ``idempotency_key`` and by the one-active
    criteria identity: a repeat, a double-click or a concurrent request reuses the
    live alert rather than creating a second. Captures a TRUSTED baseline or
    refuses (never a fabricated one)."""
    cap = capability(db)
    if not cap["available"]:
        raise FareAlertError("unavailable", cap["message"], 409)

    v = _validate_create(params, default_currency=settings(db).get("currency", "INR"))

    if idempotency_key:
        prior = db.scalar(
            select(CustomerFareAlert).where(
                CustomerFareAlert.customer_id == customer.customer_id,
                CustomerFareAlert.idempotency_key == idempotency_key,
            )
        )
        if prior is not None:
            return prior

    existing = _active_for_criteria(db, customer.customer_id, v)
    if existing is not None:
        return existing  # one active alert per identical criteria

    # Optional cap — enforced ONLY if an admin configured one.
    cap_limit = settings(db).get("max_active_alerts")
    if cap_limit is not None:
        active_count = db.scalar(
            select(func.count()).select_from(CustomerFareAlert).where(
                CustomerFareAlert.customer_id == customer.customer_id,
                CustomerFareAlert.status == _ACTIVE,
            )
        ) or 0
        if active_count >= int(cap_limit):
            raise FareAlertError(
                "limit_reached",
                f"You have reached the maximum of {int(cap_limit)} active alerts.",
                409,
            )

    baseline = _capture_baseline(db, v, mode=cap["mode"])

    now = _now()
    alert = CustomerFareAlert(
        alert_ref=next_reference(db),
        customer_id=customer.customer_id,
        origin_code=v["origin"],
        destination_code=v["destination"],
        journey_type=v["journey_type"],
        departure_date=v["departure_date"],
        return_date=v["return_date"],
        flexible_dates=v["flexible_dates"],
        adults=v["adults"],
        children=v["children"],
        infants=v["infants"],
        child_ages=v["child_ages"],
        cabin_class=v["cabin_class"],
        track_mode=v["track_mode"],
        flight_id=v["flight_id"],
        target_price_minor=v["target_price_minor"],
        currency=v["currency"],
        baseline_price_minor=baseline["baseline_price_minor"],
        baseline_fare_family=baseline["baseline_fare_family"],
        baseline_refundable=baseline["baseline_refundable"],
        baseline_baggage=baseline["baseline_baggage"],
        baseline_included=baseline["baseline_included"],
        baseline_flight_id=baseline["baseline_flight_id"],
        baseline_captured_at=baseline["baseline_captured_at"],
        status=_ACTIVE,
        mode=cap["mode"],
        next_check_at=now,          # due for its first check once monitoring runs
        terms_version=TERMS_VERSION,
        idempotency_key=idempotency_key,
    )
    db.add(alert)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        again = _active_for_criteria(db, customer.customer_id, v)
        if again is not None:
            return again
        if idempotency_key:
            prior = db.scalar(
                select(CustomerFareAlert).where(
                    CustomerFareAlert.customer_id == customer.customer_id,
                    CustomerFareAlert.idempotency_key == idempotency_key,
                )
            )
            if prior is not None:
                return prior
        raise
    return alert


# ── reads (ownership-scoped) ─────────────────────────────────────────────────
def get_owned(db: Session, customer: Customer, alert_ref: str) -> Optional[CustomerFareAlert]:
    return db.scalar(
        select(CustomerFareAlert).where(
            CustomerFareAlert.alert_ref == alert_ref,
            CustomerFareAlert.customer_id == customer.customer_id,
        )
    )


def list_for(
    db: Session, customer: Customer, *, status: str | None = None,
    limit: int = 20, offset: int = 0,
) -> tuple[list[CustomerFareAlert], int]:
    base = select(CustomerFareAlert).where(
        CustomerFareAlert.customer_id == customer.customer_id
    )
    if status:
        base = base.where(CustomerFareAlert.status == status)
    total = db.scalar(
        select(func.count()).select_from(base.subquery())
    ) or 0
    rows = db.scalars(
        base.order_by(CustomerFareAlert.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return list(rows), int(total)


def history_for(
    db: Session, customer: Customer, alert: CustomerFareAlert, *,
    limit: int = 50, offset: int = 0,
) -> tuple[list[CustomerFareAlertObservation], int]:
    """Observations for an OWNED alert (ownership is proven by the caller passing
    an alert fetched via ``get_owned``). Paginated, newest first."""
    base = select(CustomerFareAlertObservation).where(
        CustomerFareAlertObservation.alert_id == alert.alert_id
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(CustomerFareAlertObservation.observed_at.desc())
        .limit(limit).offset(offset)
    ).all()
    return list(rows), int(total)


def notifications_for(
    db: Session, customer: Customer, alert: CustomerFareAlert, *,
    limit: int = 50, offset: int = 0,
) -> list[dict[str, Any]]:
    """Notifications belonging to THIS customer and THIS alert, from the reused
    outbox (``CustomerEventNotification``) and in-app (``CustomerNotification``).
    Scoped by ``customer_id`` AND the alert reference; no new notification store.
    Phase 3 sends nothing, so this is normally empty but is forward-compatible
    with the ``fa-{alert_ref}-...`` keying Phase 5 will use."""
    out: list[dict[str, Any]] = []
    events = db.scalars(
        select(CustomerEventNotification).where(
            CustomerEventNotification.customer_id == customer.customer_id,
            CustomerEventNotification.event_ref == alert.alert_ref,
        ).order_by(CustomerEventNotification.created_at.desc()).limit(limit).offset(offset)
    ).all()
    for e in events:
        out.append({
            "source": "event",
            "event_type": e.event_type,
            "channel": e.channel,
            "status": e.status,
            "is_demo": bool(e.is_demo),
            "created_at": e.created_at,
            "sent_at": e.sent_at,
        })
    inapp = db.scalars(
        select(CustomerNotification).where(
            CustomerNotification.customer_id == customer.customer_id,
            CustomerNotification.related_ref == alert.alert_ref,
        ).order_by(CustomerNotification.created_at.desc()).limit(limit).offset(offset)
    ).all()
    for n in inapp:
        out.append({
            "source": "in_app",
            "notification_type": n.notification_type,
            "title": n.title,
            "message": n.message,
            "is_read": bool(n.is_read),
            "created_at": n.created_at,
        })
    return out


# ── edit / lifecycle ─────────────────────────────────────────────────────────
#: Fields a customer may change in place. Criteria that change the priced basis or
#: the one-active key (route/dates/pax/cabin/track/flight) are intentionally NOT
#: here: changing them would either mutate the immutable baseline (forbidden) or
#: require re-pricing a new basis — the clean path is a NEW alert (fresh trusted
#: baseline). Baseline fields are server-only and never client-writable.
EDITABLE_FIELDS = ("target_price_minor", "flexible_dates")
_IMMUTABLE_FIELDS = frozenset({
    "baseline_price_minor", "baseline_fare_family", "baseline_refundable",
    "baseline_baggage", "baseline_included", "baseline_flight_id",
    "baseline_captured_at", "origin", "origin_code", "destination",
    "destination_code", "journey_type", "departure_date", "return_date",
    "adults", "children", "infants", "child_ages", "cabin_class", "track_mode",
    "flight_id", "currency", "mode", "status", "alert_ref", "customer_id",
})


def edit(
    db: Session, customer: Customer, alert: CustomerFareAlert, changes: dict[str, Any]
) -> CustomerFareAlert:
    if alert is None:
        raise FareAlertError("not_found", "No such fare alert on your account.", 404)
    alert = _lock_row(db, alert)
    if alert.status == _DELETED:
        raise FareAlertError("not_editable", "This alert has been deleted.", 409)

    changes = {k: v for k, v in (changes or {}).items() if v is not None}
    for key in changes:
        if key in _IMMUTABLE_FIELDS:
            raise FareAlertError(
                "field_not_editable",
                f"'{key}' cannot be edited; create a new alert to change the flight, route, "
                "dates, party, cabin or tracking.",
                422,
            )
        if key not in EDITABLE_FIELDS:
            raise FareAlertError("field_not_editable", f"'{key}' is not an editable field.", 422)

    if "target_price_minor" in changes:
        try:
            tgt = int(changes["target_price_minor"])
        except (TypeError, ValueError):
            raise FareAlertError("invalid_target", "The target price must be a whole number.")
        if tgt <= 0:
            raise FareAlertError("invalid_target", "The target price must be positive.")
        alert.target_price_minor = tgt
    if "flexible_dates" in changes:
        alert.flexible_dates = bool(changes["flexible_dates"])

    # R1.1-4: editing is the "reset and watch again" path — clear trigger state,
    # resume, and reschedule the next check. A paused duplicate cannot arise here
    # because no one-active-key field is editable.
    if alert.status in (_PAUSED, _TRIGGERED):
        alert.status = _ACTIVE
    alert.last_notified_at = None
    alert.next_check_at = _now()
    db.flush()
    return alert


def pause(db: Session, customer: Customer, alert: CustomerFareAlert) -> CustomerFareAlert:
    if alert is None:
        raise FareAlertError("not_found", "No such fare alert on your account.", 404)
    alert = _lock_row(db, alert)
    if alert.status == _PAUSED:
        return alert  # idempotent
    if alert.status in (_DELETED, _EXPIRED):
        raise FareAlertError("not_pausable", f"A {alert.status} alert cannot be paused.", 409)
    alert.status = _PAUSED
    db.flush()
    return alert


def resume(db: Session, customer: Customer, alert: CustomerFareAlert) -> CustomerFareAlert:
    if alert is None:
        raise FareAlertError("not_found", "No such fare alert on your account.", 404)
    alert = _lock_row(db, alert)
    if alert.status == _ACTIVE:
        return alert  # idempotent
    if alert.status in (_DELETED, _EXPIRED):
        raise FareAlertError("not_resumable", f"A {alert.status} alert cannot be resumed.", 409)

    # R1.1-3: resuming must refuse if an ACTIVE duplicate already exists.
    dup = _active_for_criteria(db, customer.customer_id, _criteria_of(alert), exclude_id=alert.alert_id)
    if dup is not None:
        raise FareAlertError(
            "active_duplicate_exists",
            "An active alert for these criteria already exists; edit or delete it first.",
            409,
            extra={"existing_alert_ref": dup.alert_ref},
        )
    alert.status = _ACTIVE
    alert.next_check_at = _now()
    try:
        db.flush()
    except IntegrityError:
        # The partial-unique index is the race backstop behind the check above.
        db.rollback()
        raise FareAlertError(
            "active_duplicate_exists",
            "An active alert for these criteria already exists; edit or delete it first.",
            409,
        )
    return alert


def delete(db: Session, customer: Customer, alert: CustomerFareAlert) -> CustomerFareAlert:
    """Soft-delete (design §8.1): the row becomes ``deleted`` and is purged later
    by a retention sweep. Observations and triggers are PRESERVED (the FKs are
    RESTRICT) — historical evidence is never hard-deleted here. Idempotent."""
    if alert is None:
        raise FareAlertError("not_found", "No such fare alert on your account.", 404)
    alert = _lock_row(db, alert)
    if alert.status == _DELETED:
        return alert  # idempotent
    alert.status = _DELETED
    db.flush()
    return alert
