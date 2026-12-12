"""Customer Fare Alerts — demo monitoring engine (Phase 5 Product E, Phase 4).

A CALLABLE monitoring pass (no always-on worker) in the Product B mould: an
external cron hits an authenticated admin endpoint which calls
``run_monitoring_pass``. DEMO-ONLY and FAIL-CLOSED:

* Prices come ONLY from the server-authoritative demo pricer
  (``customer_fare_alert_service._price_minor`` over ``demo_flight_board``) — the
  SAME function that captured the baseline, so a baseline and its observations are
  priced identically. A client never supplies a price; a route/flight the server
  cannot price is recorded as unavailable, never assigned a synthetic fare.
* The immutable ``baseline_*`` columns are NEVER written here.
* A non-comparable or failed check records an observation with a reason and
  triggers NOTHING.
* Live mode is refused (no supplier). v1 is demo-only.

CONCURRENCY: due alerts are claimed with ``SELECT ... FOR UPDATE SKIP LOCKED`` so
two workers never process the same alert; a unique ``(alert_id, batch_ref)`` index
backstops duplicate observations; ``uq_fat_one_per_observation`` backstops duplicate
triggers; the outbox's ``(idempotency_key, channel)`` unique backstops duplicate
events. One alert's failure never stops the batch, and a failed check never leaves
an alert locked (each check commits/rolls back its own unit; schedule always moves).

TRIGGER LIFECYCLE (design R1.1-4, followed exactly):
* target hit (comparable <= target): ONE ``target_hit`` trigger, auto-PAUSE, enqueue
  one event. Auto-pause prevents repeats.
* price drop: only when the comparable price is strictly BELOW the last NOTIFIED
  price (baseline on the first notification), subject to a >= 24 h per-alert throttle
  across channels; the alert stays active.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import time
from typing import Any, Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import (
    Customer,
    CustomerEventNotification,
    CustomerFareAlert,
    CustomerFareAlertObservation,
    CustomerFareAlertTrigger,
)
from app.services import customer_fare_alert_service as fa
from app.services import flight_products_service as products

logger = logging.getLogger(__name__)

DEFAULT_BATCH_SIZE = 50
MAX_BATCH_SIZE = 500
DEFAULT_CHECK_INTERVAL_MIN = 360     # active alerts: every 6 h
FLEX_CHECK_INTERVAL_MIN = 720        # flexible-date alerts fan out: every 12 h
THROTTLE_HOURS = 24                  # >= 24 h between notifications, per alert
_ACTIVE, _PAUSED, _EXPIRED, _DELETED = "active", "paused", "expired", "deleted"
_IN_APP = "in_app"
_UNSET = object()


# ── time helpers ─────────────────────────────────────────────────────────────
def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _aware(d: dt.datetime | None) -> dt.datetime | None:
    if d is None:
        return None
    return d if d.tzinfo is not None else d.replace(tzinfo=dt.timezone.utc)


def _is_postgres(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


# ── config / eligibility ─────────────────────────────────────────────────────
def monitoring_enabled(db: Session) -> bool:
    """Monitoring runs only when the product is enabled (capability available).
    A ``monitoring_enabled: false`` setting can additionally hold it off."""
    cap = fa.capability(db)
    if not cap.get("available"):
        return False
    return bool(fa.settings(db).get("monitoring_enabled", True))


def _check_interval_minutes(db: Session, alert: CustomerFareAlert) -> int:
    s = fa.settings(db)
    if alert.flexible_dates:
        return int(s.get("flex_check_interval_minutes", FLEX_CHECK_INTERVAL_MIN))
    return int(s.get("check_interval_minutes", DEFAULT_CHECK_INTERVAL_MIN))


def _throttle_hours(db: Session) -> int:
    return int(fa.settings(db).get("throttle_hours", THROTTLE_HOURS))


def _batch_ref() -> str:
    ts = _now().strftime("%Y%m%d%H%M%S")
    h = hashlib.md5(f"fa-mon-{ts}-{time.monotonic_ns()}".encode()).hexdigest()[:8]
    return f"FAMON-{ts}-{h}"


# ── due selection (claim with SKIP LOCKED) ───────────────────────────────────
def find_due_alerts(
    db: Session, *, batch_size: int = DEFAULT_BATCH_SIZE,
    now: dt.datetime | None = None, lock: bool = True,
) -> list[CustomerFareAlert]:
    """Active alerts due for a check (``next_check_at`` null or <= now). Paused,
    triggered, expired and deleted alerts are excluded. Uses
    ``FOR UPDATE SKIP LOCKED`` on PostgreSQL so overlapping workers take disjoint
    sets."""
    now = now or _now()
    stmt = (
        select(CustomerFareAlert)
        .where(
            CustomerFareAlert.status == _ACTIVE,
            (
                (CustomerFareAlert.next_check_at == None)  # noqa: E711
                | (CustomerFareAlert.next_check_at <= now)
            ),
        )
        .order_by(CustomerFareAlert.next_check_at.asc().nullsfirst())
        .limit(max(1, min(int(batch_size), MAX_BATCH_SIZE)))
    )
    if lock and _is_postgres(db):
        stmt = stmt.with_for_update(skip_locked=True)
    return list(db.scalars(stmt).all())


def _search_key(alert: CustomerFareAlert) -> tuple:
    """Alerts sharing this key are priced with ONE demo search (the control
    against excessive supplier requests in live)."""
    return (
        alert.origin_code, alert.destination_code, alert.journey_type,
        alert.departure_date, alert.return_date, alert.cabin_class,
        alert.track_mode, (alert.flight_id or alert.baseline_flight_id),
        alert.adults, alert.children, alert.infants, alert.currency,
    )


# ── demo fare retrieval (server-authoritative; fail-closed) ──────────────────
class FareUnavailable(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _retrieve_demo_fare(db: Session, alert: CustomerFareAlert) -> dict[str, Any]:
    """The current demo fare for an alert, priced SERVER-SIDE by the same trusted
    pricer that set the baseline. Raises ``FareUnavailable`` (fail closed) when the
    server cannot price the flight/route or the mode is not demo. Demo has no fare
    family / refundability / baggage, so those are None (N/A), never fabricated."""
    if products.mode() != "demo":
        raise FareUnavailable("live_unavailable",
                              "A live supplier is required and is not available.")
    if alert.track_mode == "exact":
        flight = alert.flight_id or alert.baseline_flight_id
        price = fa._price_minor(flight, alert.cabin_class) if flight else None
        chosen = flight
        if price is None:
            raise FareUnavailable("flight_unavailable",
                                  "That flight is not on the current schedule.")
    else:
        priced = [(fa._price_minor(fn, alert.cabin_class), fn)
                  for fn in fa._board_candidates(alert.origin_code, alert.destination_code)]
        priced = [(p, fn) for p, fn in priced if p is not None and p > 0]
        if not priced:
            raise FareUnavailable("route_unavailable",
                                  "No demo schedule is available for this route.")
        price, chosen = min(priced, key=lambda t: t[0])
    return {
        "price_minor": int(price), "currency": alert.currency, "flight_id": chosen,
        "cabin": alert.cabin_class, "fare_family": None, "refundable": None,
        "baggage": None, "supplier": "demo", "mode": "demo",
    }


# ── strict like-for-like comparison (against the immutable baseline) ─────────
def compare(alert: CustomerFareAlert, fare: dict[str, Any]) -> tuple[bool, Optional[str]]:
    """Return (comparable, reason). An observation is comparable ONLY when it is a
    like-for-like match of the alert's baseline/criteria. Any mismatch or missing
    required attribute fails closed (comparable=False, reason set). The baseline is
    never read for mutation here."""
    if fare.get("price_minor") is None:
        return False, "missing_price"
    # currency — never compare across currencies
    if str(fare.get("currency") or "").upper() != str(alert.currency or "").upper():
        return False, "currency_mismatch"
    # cabin
    if str(fare.get("cabin") or "").lower() != str(alert.cabin_class or "").lower():
        return False, "cabin_mismatch"
    # exact-flight identity
    if alert.track_mode == "exact":
        want = alert.flight_id or alert.baseline_flight_id
        if str(fare.get("flight_id") or "") != str(want or ""):
            return False, "exact_flight_mismatch"
    # passenger composition (only when the fare carries one to compare)
    for attr in ("adults", "children", "infants"):
        if attr in fare and int(fare[attr]) != int(getattr(alert, attr)):
            return False, "passenger_mismatch"
    if "child_ages" in fare and list(fare["child_ages"] or []) != list(alert.child_ages or []):
        return False, "child_age_mismatch"
    # fare family / refundability / baggage: compared ONLY against a baseline that
    # has them. If the baseline has one and the observation lacks it -> missing;
    # if both present and differ -> mismatch. Demo has None on both sides (match).
    for b_attr, f_key, miss, bad in (
        ("baseline_fare_family", "fare_family", "missing_fare_family", "fare_family_mismatch"),
        ("baseline_baggage", "baggage", "missing_baggage", "baggage_mismatch"),
    ):
        base = getattr(alert, b_attr)
        if base is not None:
            obs = fare.get(f_key)
            if obs is None:
                return False, miss
            if str(obs) != str(base):
                return False, bad
    if alert.baseline_refundable is not None:
        obs = fare.get("refundable")
        if obs is None:
            return False, "missing_refundability"
        if bool(obs) != bool(alert.baseline_refundable):
            return False, "refundability_mismatch"
    return True, None


# ── observation persistence (never overwrites prior rows) ────────────────────
def _record_observation(
    db: Session, alert: CustomerFareAlert, *, batch_ref: str, status: str,
    fare: dict[str, Any] | None, comparable: bool, reason: str | None,
    drop_detected: bool = False, now: dt.datetime | None = None,
) -> CustomerFareAlertObservation:
    obs = CustomerFareAlertObservation(
        alert_id=alert.alert_id, batch_ref=batch_ref, status=status,
        supplier=(fare or {}).get("supplier", "demo"), mode=alert.mode,
        flight_id=(fare or {}).get("flight_id"),
        observed_price_minor=(fare or {}).get("price_minor"),
        currency=(fare or {}).get("currency"),
        cabin_class=(fare or {}).get("cabin"),
        fare_family=(fare or {}).get("fare_family"),
        refundable=(fare or {}).get("refundable"),
        baggage=(fare or {}).get("baggage"),
        comparable=comparable, drop_detected=drop_detected,
        error_detail=reason,
        observed_at=now or _now(),
    )
    db.add(obs)
    db.flush()
    return obs


# ── trigger lifecycle (R1.1-4) ───────────────────────────────────────────────
def _last_delivered_price(db: Session, alert: CustomerFareAlert) -> Optional[int]:
    """The price a new low must beat: the trigger price of the most recent trigger
    whose notification was AUTHORITATIVELY DELIVERED — i.e. its email/SMS outbox row
    reached ``status='sent'`` (Phase 5 correction). An enqueued, SUPPRESSED (demo) or
    FAILED event does NOT count, so a low is compared against the last price the
    customer was actually told about, not merely one that was queued. ``None`` when
    nothing has been delivered yet (the caller then falls back to the baseline)."""
    triggers = db.scalars(
        select(CustomerFareAlertTrigger)
        .where(CustomerFareAlertTrigger.alert_id == alert.alert_id)
        .order_by(CustomerFareAlertTrigger.triggered_at.desc())
    ).all()
    for t in triggers:
        prefix = f"fa-{alert.alert_ref}-{t.observation_id}-{t.kind}"
        delivered = db.scalar(
            select(CustomerEventNotification.event_notification_id).where(
                CustomerEventNotification.event_ref == alert.alert_ref,
                CustomerEventNotification.status == "sent",
                CustomerEventNotification.idempotency_key.like(prefix + "%"),
            )
        )
        if delivered is not None:
            return int(t.trigger_price_minor)
    return None


def _within_throttle(db: Session, alert: CustomerFareAlert, now: dt.datetime) -> bool:
    last = _aware(alert.last_notified_at)
    if last is None:
        return False
    return (now - last) < dt.timedelta(hours=_throttle_hours(db))


def _evaluate_and_trigger(
    db: Session, alert: CustomerFareAlert, observation: CustomerFareAlertObservation,
    observed_price: int, now: dt.datetime,
) -> Optional[CustomerFareAlertTrigger]:
    """Apply R1.1-4 to a COMPARABLE observation. Returns the trigger if one fired.
    Never touches the baseline."""
    target = int(alert.target_price_minor)
    kind: Optional[str] = None
    if observed_price <= target:
        kind = "target_hit"
    else:
        # New-low basis: the last AUTHORITATIVELY DELIVERED price (not merely enqueued
        # or suppressed), falling back to the immutable baseline (Phase 5 correction).
        reference = _last_delivered_price(db, alert)
        if reference is None:
            reference = alert.baseline_price_minor
        if reference is not None and observed_price < int(reference):
            kind = "price_drop"

    if kind is None:
        return None

    # A price drop (not a target hit) respects the per-alert throttle WINDOW — the
    # customer was already notified (in-app) within the window.
    if kind == "price_drop" and _within_throttle(db, alert, now):
        observation.drop_detected = True   # a genuine low occurred; notification throttled
        db.flush()
        return None

    previous_delivered = _last_delivered_price(db, alert) if kind == "price_drop" else None

    trigger = CustomerFareAlertTrigger(
        alert_id=alert.alert_id, observation_id=observation.observation_id,
        kind=kind, trigger_price_minor=observed_price,
        target_price_minor=target, currency=alert.currency,
        notified=False, triggered_at=now,
    )
    try:
        # A SAVEPOINT so the uq_fat_one_per_observation backstop (a trigger already
        # exists for this (alert, observation)) rolls back ONLY this insert.
        with db.begin_nested():
            db.add(trigger)
    except IntegrityError:
        return None

    # Dispatch through the EXISTING notification infrastructure: in-app history
    # (always kept) + email/SMS via the shared outbox (demo rows are suppressed by
    # process_outbox — never sent). last_notified_at marks that the customer was
    # notified in-app NOW (the throttle window); the last-notified PRICE is advanced
    # only on authoritative external delivery, read back via _last_delivered_price.
    from app.services import customer_fare_alert_notification_service as notif
    is_demo = (alert.mode == "demo")
    if kind == "target_hit":
        notif.notify_target_hit(db, alert, observation, is_demo)
    else:
        notif.notify_new_low(db, alert, observation, previous_delivered, is_demo)
    trigger.notified = True                 # the customer was notified (in-app)
    observation.drop_detected = True
    alert.last_notified_at = now
    if kind == "target_hit":
        alert.status = _PAUSED              # goal met — auto-pause (R1.1-4)
    db.flush()
    return trigger


# ── one alert check ──────────────────────────────────────────────────────────
class CheckResult:
    __slots__ = ("alert_ref", "outcome", "reason", "observation", "trigger")

    def __init__(self, alert_ref: str) -> None:
        self.alert_ref = alert_ref
        self.outcome = "pending"
        self.reason: Optional[str] = None
        self.observation: Optional[CustomerFareAlertObservation] = None
        self.trigger: Optional[CustomerFareAlertTrigger] = None


def check_alert(
    db: Session, alert: CustomerFareAlert, *, batch_ref: str,
    now: dt.datetime | None = None, fare: Any = _UNSET,
    fare_error: tuple[str, str] | None = None,
) -> CheckResult:
    """Check one alert and persist exactly one observation. The caller controls the
    transaction boundary (no commit here). ``fare`` may be injected for tests; by
    default it is retrieved server-side. The alert's schedule always advances so a
    failed check never leaves it stuck."""
    now = now or _now()
    res = CheckResult(alert.alert_ref)

    # expiry / eligibility first (a non-active alert is skipped, not priced)
    exp = _aware(alert.expires_at)
    if exp is not None and now >= exp and alert.status == _ACTIVE:
        alert.status = _EXPIRED
    if alert.status != _ACTIVE:
        res.outcome = "skipped"
        res.reason = f"status={alert.status}"
        res.observation = _record_observation(
            db, alert, batch_ref=batch_ref, status="skipped", fare=None,
            comparable=False, reason=res.reason, now=now)
        _advance_schedule(db, alert, now)
        return res

    # retrieve the demo fare (fail closed)
    if fare is _UNSET:
        try:
            fare = _retrieve_demo_fare(db, alert)
        except FareUnavailable as exc:
            fare, fare_error = None, (exc.reason, str(exc))
    if fare is None:
        reason = (fare_error or ("unavailable", "fare unavailable"))[0]
        res.outcome = "unavailable"
        res.reason = reason
        res.observation = _record_observation(
            db, alert, batch_ref=batch_ref, status="not_found", fare=None,
            comparable=False, reason=reason, now=now)
        _advance_schedule(db, alert, now)
        return res

    # compare like-for-like
    comparable, reason = compare(alert, fare)
    observed = int(fare["price_minor"])
    res.observation = _record_observation(
        db, alert, batch_ref=batch_ref, status="observed", fare=fare,
        comparable=comparable, reason=reason, now=now)

    if not comparable:
        res.outcome = "not_comparable"
        res.reason = reason
        _advance_schedule(db, alert, now)
        return res

    # comparable: update the last comparable price (NOT the baseline) and evaluate
    alert.last_price_minor = observed
    trigger = _evaluate_and_trigger(db, alert, res.observation, observed, now)
    res.trigger = trigger
    if trigger is not None:
        res.outcome = f"triggered_{trigger.kind}"
    elif observed < (alert.baseline_price_minor or observed):
        res.outcome = "drop_throttled_or_not_new_low"
    else:
        res.outcome = "no_drop"
    _advance_schedule(db, alert, now)
    return res


def _advance_schedule(db: Session, alert: CustomerFareAlert, now: dt.datetime) -> None:
    alert.last_checked_at = now
    # A paused (target-hit) alert is no longer due; others get their next cadence.
    if alert.status == _ACTIVE:
        alert.next_check_at = now + dt.timedelta(minutes=_check_interval_minutes(db, alert))
    db.flush()


# ── batch pass (the cron entry point) ────────────────────────────────────────
class BatchResult:
    __slots__ = (
        "batch_ref", "enabled", "considered", "observed", "comparable",
        "not_comparable", "unavailable", "skipped", "triggers", "target_hits",
        "price_drops", "errors", "results",
    )

    def __init__(self, batch_ref: str) -> None:
        self.batch_ref = batch_ref
        self.enabled = True
        self.considered = 0
        self.observed = 0
        self.comparable = 0
        self.not_comparable = 0
        self.unavailable = 0
        self.skipped = 0
        self.triggers = 0
        self.target_hits = 0
        self.price_drops = 0
        self.errors: list[str] = []
        self.results: list[CheckResult] = []

    def as_dict(self) -> dict[str, Any]:
        return {
            "batch_ref": self.batch_ref, "enabled": self.enabled,
            "considered": self.considered, "observed": self.observed,
            "comparable": self.comparable, "not_comparable": self.not_comparable,
            "unavailable": self.unavailable, "skipped": self.skipped,
            "triggers": self.triggers, "target_hits": self.target_hits,
            "price_drops": self.price_drops, "errors": self.errors[:10],
        }


def run_monitoring_pass(
    db: Session, *, batch_size: int = DEFAULT_BATCH_SIZE,
    now: dt.datetime | None = None,
    fare_source: Callable[[Session, CustomerFareAlert], dict[str, Any]] | None = None,
) -> BatchResult:
    """One bounded monitoring pass: find due alerts, GROUP identical criteria to one
    demo price, check each, persist observations and triggers. Idempotent and
    concurrency-safe (SKIP LOCKED). One alert's failure never stops the batch."""
    now = now or _now()
    batch = BatchResult(_batch_ref())

    if not monitoring_enabled(db):
        batch.enabled = False
        return batch

    retrieve = fare_source or _retrieve_demo_fare
    alerts = find_due_alerts(db, batch_size=batch_size, now=now)
    batch.considered = len(alerts)

    # group by identical criteria -> price once per group (the supplier-call control)
    fare_cache: dict[tuple, Any] = {}
    for alert in alerts:
        key = _search_key(alert)
        if key not in fare_cache:
            try:
                fare_cache[key] = (retrieve(db, alert), None)
            except FareUnavailable as exc:
                fare_cache[key] = (None, (exc.reason, str(exc)))
            except Exception as exc:  # noqa: BLE001
                fare_cache[key] = (None, ("error", _sanitize(str(exc))))
        fare, ferr = fare_cache[key]
        try:
            # Each alert in its own SAVEPOINT: a failure rolls back ONLY this
            # alert's partial work, never the alerts already processed in the pass.
            with db.begin_nested():
                res = check_alert(db, alert, batch_ref=batch.batch_ref, now=now,
                                  fare=fare, fare_error=ferr)
            batch.results.append(res)
            _tally(batch, res)
        except Exception as exc:  # noqa: BLE001 — one failure must not stop the batch
            batch.errors.append(f"{alert.alert_ref}: {_sanitize(str(exc))}")
            logger.exception("fare-alert monitor check failed for %s", alert.alert_ref)
    return batch


def _tally(batch: BatchResult, res: CheckResult) -> None:
    if res.outcome == "skipped":
        batch.skipped += 1
    elif res.outcome == "unavailable":
        batch.unavailable += 1
    elif res.outcome == "not_comparable":
        batch.observed += 1
        batch.not_comparable += 1
    else:
        batch.observed += 1
        batch.comparable += 1
    if res.trigger is not None:
        batch.triggers += 1
        if res.trigger.kind == "target_hit":
            batch.target_hits += 1
        else:
            batch.price_drops += 1


def _sanitize(msg: str | None) -> str:
    if not msg:
        return ""
    import re
    return re.sub(r"(key|token|password|secret|auth)[=:]\S+", r"\1=***", msg,
                  flags=re.IGNORECASE)[:300]
