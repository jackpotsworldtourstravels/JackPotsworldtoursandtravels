"""Price Drop Monitoring Engine — Increment 3.

A CALLABLE monitoring pass suitable for a future external scheduler.
No always-on worker: a cron job, Cloud Scheduler, or admin endpoint calls
``run_monitoring_pass()`` periodically.

REUSES the Increment 2 strict fare-comparison engine (``price_drop_service``)
and existing supplier abstraction (``flight_supplier_service``).

SAFETY:
- Monitoring is DISABLED by default (requires ``monitoring_enabled`` config).
- Demo protections get ``demo_compare`` only; no live supplier call.
- Live protections get ``live_compare`` only when mode == "live".
- Never fabricates fares; never treats headline-only drops as qualifying.
- ``demo_confirmed`` claims cannot trigger real refund dispatch (Increment 2).
- Supplier timeouts/errors are recorded distinctly from genuine no-drop results.

CONCURRENCY:
- ``SELECT ... FOR UPDATE SKIP LOCKED`` prevents overlapping processing.
- Idempotent claim creation (partial unique index on active claims).
- Bounded batches with configurable timeouts.
- One protection's failure does not stop the batch.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import time
from typing import Any, Optional, Sequence

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import (
    Customer,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
)
from app.services import price_drop_service as pds
from app.services import flight_supplier_service as supplier_svc
from app.services import flight_products_service as products

logger = logging.getLogger(__name__)

DEFAULT_BATCH_SIZE = 50
DEFAULT_CHECK_INTERVAL_MINUTES = 60
DEFAULT_SUPPLIER_TIMEOUT_MS = 15000
MAX_RETRIES = 2
RETRY_BACKOFF_SECONDS = 2.0


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _aware(d: dt.datetime | None) -> dt.datetime | None:
    if d is None:
        return None
    return d if d.tzinfo is not None else d.replace(tzinfo=dt.timezone.utc)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def monitoring_enabled(db: Session) -> bool:
    """Monitoring is off unless explicitly enabled in product config."""
    cap = pds.capability(db)
    if not cap.get("available"):
        return False
    s = pds.settings(db)
    return bool(s.get("monitoring_enabled", False))


def _check_interval(prot: CustomerPriceDropProtection) -> int:
    return getattr(prot, "check_interval_minutes", None) or DEFAULT_CHECK_INTERVAL_MINUTES


# ---------------------------------------------------------------------------
# Batch reference
# ---------------------------------------------------------------------------
def _batch_ref() -> str:
    ts = _now().strftime("%Y%m%d%H%M%S")
    h = hashlib.md5(f"{ts}-{time.monotonic_ns()}".encode()).hexdigest()[:8]
    return f"MON-{ts}-{h}"


def _run_ref() -> str:
    ts = _now().strftime("%Y%m%d%H%M%S")
    h = hashlib.md5(f"run-{ts}-{time.monotonic_ns()}".encode()).hexdigest()[:8]
    return f"MR-{ts}-{h}"


# ---------------------------------------------------------------------------
# Eligibility: find protections due for their next check
# ---------------------------------------------------------------------------
def find_due_protections(
    db: Session,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    now: dt.datetime | None = None,
    lock: bool = True,
) -> list[CustomerPriceDropProtection]:
    """Find active protections that are due for a monitoring check.

    Criteria:
    1. ``purchase_status == 'active'``
    2. Not expired (``expires_at > now``)
    3. Next check is due (``next_check_at IS NULL OR next_check_at <= now``)

    Uses ``FOR UPDATE SKIP LOCKED`` to prevent overlapping processing.
    """
    now = now or _now()

    stmt = (
        select(CustomerPriceDropProtection)
        .where(
            CustomerPriceDropProtection.purchase_status == "active",
            CustomerPriceDropProtection.expires_at > now,
            (
                (CustomerPriceDropProtection.next_check_at == None)  # noqa: E711
                | (CustomerPriceDropProtection.next_check_at <= now)
            ),
        )
        .order_by(CustomerPriceDropProtection.next_check_at.asc().nullsfirst())
        .limit(batch_size)
    )

    if lock and _is_postgres(db):
        stmt = stmt.with_for_update(skip_locked=True)

    return list(db.scalars(stmt).all())


def _is_postgres(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


# ---------------------------------------------------------------------------
# Check a single protection
# ---------------------------------------------------------------------------
class MonitorCheckResult:
    __slots__ = ("outcome", "run", "comparison", "claim", "error")

    def __init__(self) -> None:
        self.outcome: str = "pending"
        self.run: CustomerPriceDropMonitorRun | None = None
        self.comparison: Any = None
        self.claim: CustomerPriceDropClaim | None = None
        self.error: str | None = None


def check_protection(
    db: Session,
    prot: CustomerPriceDropProtection,
    *,
    batch_id: int | None = None,
    now: dt.datetime | None = None,
    supplier_timeout_ms: int = DEFAULT_SUPPLIER_TIMEOUT_MS,
) -> MonitorCheckResult:
    """Check one protection for a price drop.

    Returns a ``MonitorCheckResult`` with the outcome and evidence.
    Does NOT commit — the caller controls the transaction boundary.
    """
    result = MonitorCheckResult()
    now = now or _now()

    pds.settle_if_expired(db, prot, now)
    if prot.purchase_status != "active":
        result.outcome = _status_to_outcome(prot.purchase_status)
        result.run = _record_run(db, prot, "skipped", batch_id=batch_id,
                                 outcome=result.outcome,
                                 error=f"protection is {prot.purchase_status}")
        if result.outcome == "expired":
            try:
                from app.services import price_drop_notification_service as _pd_notif
                _pd_notif.notify_monitoring_update(
                    db, prot, prot.customer_id, "expired",
                    "Your Price Drop Protection monitoring window has ended "
                    "without a qualifying fare drop.",
                )
            except Exception:
                pass
        return result

    existing_active_claim = db.scalar(
        select(CustomerPriceDropClaim).where(
            CustomerPriceDropClaim.protection_id == prot.protection_id,
            CustomerPriceDropClaim.status.notin_(["rejected", "expired", "benefit_paid"]),
        )
    )
    if existing_active_claim is not None:
        result.outcome = "already_claimed"
        result.run = _record_run(db, prot, "skipped", batch_id=batch_id,
                                 outcome="already_claimed",
                                 error="active claim exists")
        _update_timestamps(prot, now)
        return result

    cap = pds.capability(db)
    mode = cap.get("mode", "demo")

    if mode == "demo":
        return _check_demo(db, prot, batch_id=batch_id, now=now)
    elif mode == "live":
        return _check_live(db, prot, batch_id=batch_id, now=now,
                           supplier_timeout_ms=supplier_timeout_ms)
    else:
        result.outcome = "supplier_unavailable"
        result.run = _record_run(db, prot, "skipped", batch_id=batch_id,
                                 outcome="supplier_unavailable",
                                 error=f"unknown mode: {mode}")
        _update_timestamps(prot, now)
        return result


def _check_demo(
    db: Session,
    prot: CustomerPriceDropProtection,
    *,
    batch_id: int | None = None,
    now: dt.datetime | None = None,
) -> MonitorCheckResult:
    """Demo mode: use demo_compare (no supplier call, no fabrication)."""
    result = MonitorCheckResult()
    now = now or _now()
    run_start = time.monotonic()

    try:
        comparison = pds.demo_compare(db, prot)
    except pds.PriceDropError as e:
        result.outcome = "supplier_failure"
        result.error = str(e)
        result.run = _record_run(db, prot, "failed", batch_id=batch_id,
                                 outcome="supplier_failure", error=str(e))
        _update_timestamps(prot, now)
        return result

    elapsed_ms = int((time.monotonic() - run_start) * 1000)
    result.comparison = comparison

    if comparison.equivalent and comparison.drop_detected:
        result.outcome = "drop_detected"
        claim = _safe_create_claim(db, prot, comparison)
        result.claim = claim
    elif comparison.equivalent and not comparison.drop_detected:
        result.outcome = "no_drop"
    elif comparison.outcome == "inconclusive":
        result.outcome = "inconclusive"
    else:
        result.outcome = "not_comparable"

    result.run = _record_run(
        db, prot, "completed", batch_id=batch_id,
        outcome=result.outcome,
        fare_found=comparison.comparison_fare_minor,
        fare_equivalent=comparison.equivalent,
        drop_detected=comparison.drop_detected,
        comparison_outcome=comparison.outcome,
        drop_amount=comparison.drop_amount_minor,
        benefit=comparison.benefit_minor,
        claim_ref=result.claim.claim_ref if result.claim else None,
        elapsed_ms=elapsed_ms,
    )
    _update_timestamps(prot, now)
    return result


def _check_live(
    db: Session,
    prot: CustomerPriceDropProtection,
    *,
    batch_id: int | None = None,
    now: dt.datetime | None = None,
    supplier_timeout_ms: int = DEFAULT_SUPPLIER_TIMEOUT_MS,
) -> MonitorCheckResult:
    """Live mode: fetch fare from supplier, then compare."""
    result = MonitorCheckResult()
    now = now or _now()
    run_start = time.monotonic()

    supplier_fare = None
    last_error = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            supplier_fare = _fetch_supplier_fare(prot, timeout_ms=supplier_timeout_ms)
            break
        except Exception as e:
            last_error = str(e)
            logger.warning(
                "Supplier fetch attempt %d/%d failed for %s: %s",
                attempt + 1, MAX_RETRIES + 1, prot.protection_ref, e,
            )
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))

    elapsed_ms = int((time.monotonic() - run_start) * 1000)

    if supplier_fare is None:
        result.outcome = "supplier_failure"
        result.error = _sanitize_error(last_error or "supplier returned no data")
        result.run = _record_run(
            db, prot, "failed", batch_id=batch_id,
            outcome="supplier_failure",
            error=result.error,
            elapsed_ms=elapsed_ms,
            retry_count=MAX_RETRIES,
        )
        _update_timestamps(prot, now)
        return result

    try:
        comparison = pds.live_compare(db, prot, supplier_fare)
    except pds.PriceDropError as e:
        result.outcome = "supplier_failure"
        result.error = str(e)
        result.run = _record_run(db, prot, "failed", batch_id=batch_id,
                                 outcome="supplier_failure", error=str(e),
                                 elapsed_ms=elapsed_ms)
        _update_timestamps(prot, now)
        return result

    result.comparison = comparison

    if comparison.equivalent and comparison.drop_detected:
        result.outcome = "drop_detected"
        claim = _safe_create_claim(db, prot, comparison)
        result.claim = claim
    elif comparison.equivalent and not comparison.drop_detected:
        result.outcome = "no_drop"
    elif comparison.outcome == "inconclusive":
        result.outcome = "inconclusive"
    else:
        result.outcome = "not_comparable"

    result.run = _record_run(
        db, prot, "completed", batch_id=batch_id,
        outcome=result.outcome,
        supplier_queried=supplier_svc.active_provider(),
        fare_found=comparison.comparison_fare_minor,
        fare_equivalent=comparison.equivalent,
        drop_detected=comparison.drop_detected,
        comparison_outcome=comparison.outcome,
        drop_amount=comparison.drop_amount_minor,
        benefit=comparison.benefit_minor,
        claim_ref=result.claim.claim_ref if result.claim else None,
        elapsed_ms=elapsed_ms,
    )
    _update_timestamps(prot, now)
    return result


# ---------------------------------------------------------------------------
# Supplier fetch
# ---------------------------------------------------------------------------
def _fetch_supplier_fare(
    prot: CustomerPriceDropProtection,
    *,
    timeout_ms: int = DEFAULT_SUPPLIER_TIMEOUT_MS,
) -> dict[str, Any]:
    """Fetch a fresh fare from the supplier for this protection's route."""
    route = (prot.original_route or "").split("-")
    origin = route[0] if len(route) > 0 else ""
    destination = route[1] if len(route) > 1 else ""

    if not origin or not destination:
        raise ValueError(f"Protection {prot.protection_ref} has no valid route")

    params: dict[str, Any] = {
        "from": origin,
        "to": destination,
        "date": str(prot.original_travel_date) if prot.original_travel_date else "",
        "cabin": prot.original_cabin or "",
        "adults": prot.original_adults,
        "children": prot.original_children,
        "infants": prot.original_infants,
    }

    envelope = supplier_svc.search_flights(params)
    results = envelope.get("results", [])
    if not results:
        raise ValueError("Supplier returned no results for this route")

    best = _select_best_match(results, prot)
    return _result_to_fare_dict(best, envelope.get("currency"))


def _select_best_match(
    results: list[dict[str, Any]],
    prot: CustomerPriceDropProtection,
) -> dict[str, Any]:
    """Select the result that best matches the original booking for comparison."""
    for r in results:
        if _matches_cabin(r, prot):
            return r
    return results[0]


def _matches_cabin(result: dict[str, Any], prot: CustomerPriceDropProtection) -> bool:
    cabin = (result.get("cabin") or result.get("cabin_class") or "").lower()
    orig = (prot.original_cabin or "").lower()
    return cabin == orig if orig else True


def _result_to_fare_dict(result: dict[str, Any], currency: str | None) -> dict[str, Any]:
    """Convert a supplier result to the fare dict expected by compare_fares."""
    fare: dict[str, Any] = {
        "fare_minor": _to_minor(result.get("price") or result.get("fare") or result.get("amount")),
        "origin": result.get("origin") or result.get("from") or "",
        "destination": result.get("destination") or result.get("to") or "",
        "departure_date": result.get("departure_date") or result.get("date"),
        "journey_type": result.get("journey_type") or "one_way",
        "adults": result.get("adults") or 1,
        "children": result.get("children") or 0,
        "infants": result.get("infants") or 0,
        "cabin": result.get("cabin") or result.get("cabin_class"),
        "currency": currency or result.get("currency") or "INR",
    }
    if result.get("return_date"):
        fare["return_date"] = result["return_date"]
    for key in ("fare_family", "baggage_allowance", "cancellation_conditions",
                "change_conditions"):
        if result.get(key):
            fare[key] = result[key]
    for key in ("taxes_minor", "fees_minor", "total_minor"):
        if result.get(key) is not None:
            fare[key] = int(result[key])
        elif key == "total_minor" and result.get("total"):
            fare[key] = _to_minor(result["total"])
    return fare


def _to_minor(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    from decimal import Decimal
    return int(Decimal(str(value)) * 100)


# ---------------------------------------------------------------------------
# Claim creation — idempotent via partial unique index
# ---------------------------------------------------------------------------
def _safe_create_claim(
    db: Session,
    prot: CustomerPriceDropProtection,
    comparison: Any,
) -> CustomerPriceDropClaim | None:
    """Create a claim if the comparison qualifies and no active claim exists.

    Returns None if claim creation is skipped (e.g. duplicate, or demo_confirmed
    would result in a no-op since demo claims cannot trigger real refunds).
    """
    if not comparison.equivalent or not comparison.drop_detected:
        return None
    if comparison.benefit_minor <= 0:
        return None

    customer = db.scalar(
        select(Customer).where(Customer.customer_id == prot.customer_id)
    )
    if customer is None:
        return None

    try:
        claim = pds.create_claim(db, prot, customer, comparison)
        prot.purchase_status = "claimed"
        db.flush()
        try:
            from app.services import price_drop_notification_service as _pd_notif
            _pd_notif.notify_price_drop_detected(db, prot, claim, prot.customer_id)
        except Exception:
            pass
        return claim
    except IntegrityError:
        db.rollback()
        logger.info("Duplicate claim prevented for protection %s", prot.protection_ref)
        return None
    except pds.PriceDropError as e:
        logger.warning("Claim creation failed for %s: %s", prot.protection_ref, e)
        return None


# ---------------------------------------------------------------------------
# Run audit trail
# ---------------------------------------------------------------------------
def _record_run(
    db: Session,
    prot: CustomerPriceDropProtection,
    status: str,
    *,
    batch_id: int | None = None,
    outcome: str | None = None,
    supplier_queried: str | None = None,
    fare_found: int | None = None,
    fare_equivalent: bool = False,
    drop_detected: bool = False,
    comparison_outcome: str | None = None,
    drop_amount: int | None = None,
    benefit: int | None = None,
    claim_ref: str | None = None,
    error: str | None = None,
    elapsed_ms: int | None = None,
    retry_count: int = 0,
) -> CustomerPriceDropMonitorRun:
    run = CustomerPriceDropMonitorRun(
        protection_id=prot.protection_id,
        status=status,
        supplier_queried=supplier_queried,
        fare_found_minor=fare_found,
        fare_equivalent=fare_equivalent,
        drop_detected=drop_detected,
        error_detail=_sanitize_error(error) if error else None,
    )
    run.run_ref = _run_ref()
    run.batch_id = batch_id
    run.outcome = outcome
    run.comparison_outcome = comparison_outcome
    run.drop_amount_minor = drop_amount
    run.benefit_minor = benefit
    run.claim_ref = claim_ref
    run.retry_count = retry_count
    run.supplier_response_ms = elapsed_ms
    if status in ("completed", "failed", "skipped"):
        run.completed_at = _now()
    db.add(run)
    db.flush()
    return run


def _update_timestamps(prot: CustomerPriceDropProtection, now: dt.datetime) -> None:
    prot.last_checked_at = now
    interval = _check_interval(prot)
    prot.next_check_at = now + dt.timedelta(minutes=interval)


def _status_to_outcome(status: str) -> str:
    return {
        "expired": "expired",
        "cancelled": "cancelled",
        "claimed": "already_claimed",
        "pending": "not_active",
    }.get(status, "ineligible")


def _sanitize_error(error: str | None) -> str | None:
    """Strip credentials or tokens from error messages."""
    if error is None:
        return None
    import re
    cleaned = re.sub(r'(key|token|password|secret|auth)[=:]\S+', r'\1=***', error, flags=re.IGNORECASE)
    return cleaned[:500]


# ---------------------------------------------------------------------------
# Batch-level monitoring pass
# ---------------------------------------------------------------------------
class MonitorBatchResult:
    __slots__ = (
        "batch_ref", "batch_id", "status",
        "total_considered", "checked_ok", "drops_found",
        "inconclusive", "supplier_failures", "skipped",
        "retries", "error_summary", "results",
    )

    def __init__(self, batch_ref: str) -> None:
        self.batch_ref = batch_ref
        self.batch_id: int | None = None
        self.status = "running"
        self.total_considered = 0
        self.checked_ok = 0
        self.drops_found = 0
        self.inconclusive = 0
        self.supplier_failures = 0
        self.skipped = 0
        self.retries = 0
        self.error_summary: str | None = None
        self.results: list[MonitorCheckResult] = []


def run_monitoring_pass(
    db: Session,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    trigger_source: str = "manual",
    supplier_timeout_ms: int = DEFAULT_SUPPLIER_TIMEOUT_MS,
    now: dt.datetime | None = None,
) -> MonitorBatchResult:
    """Execute one monitoring pass: find due protections, check each one.

    This is the entry point for external schedulers. It is idempotent and
    safe to call concurrently (protections are locked with SKIP LOCKED).

    Returns a ``MonitorBatchResult`` with aggregate statistics and
    per-protection results.
    """
    now = now or _now()
    batch_ref = _batch_ref()
    batch_result = MonitorBatchResult(batch_ref)

    if not monitoring_enabled(db):
        batch_result.status = "completed"
        batch_result.error_summary = "monitoring disabled"
        return batch_result

    batch_row = _create_batch_row(db, batch_ref, trigger_source)
    batch_result.batch_id = batch_row.batch_id if hasattr(batch_row, "batch_id") else None

    protections = find_due_protections(db, batch_size=batch_size, now=now)
    batch_result.total_considered = len(protections)

    errors: list[str] = []
    for prot in protections:
        try:
            check = check_protection(
                db, prot,
                batch_id=batch_result.batch_id,
                now=now,
                supplier_timeout_ms=supplier_timeout_ms,
            )
            batch_result.results.append(check)
            _tally(batch_result, check)
            db.flush()
        except Exception as e:
            logger.error("Monitor check failed for %s: %s", prot.protection_ref, e)
            errors.append(f"{prot.protection_ref}: {_sanitize_error(str(e))}")
            batch_result.supplier_failures += 1
            try:
                _record_run(db, prot, "failed", batch_id=batch_result.batch_id,
                            outcome="internal_error",
                            error=_sanitize_error(str(e)))
                _update_timestamps(prot, now)
                db.flush()
            except Exception:
                pass

    batch_result.error_summary = "; ".join(errors[:10]) if errors else None
    batch_result.status = "completed" if not errors else "partial" if batch_result.checked_ok > 0 else "failed"

    _finalize_batch_row(db, batch_row, batch_result)
    db.flush()

    try:
        from app.services import price_drop_notification_service as _pd_notif
        if batch_result.drops_found > 0:
            _pd_notif.notify_admin_claims_pending(db, batch_result.drops_found)
        if batch_result.supplier_failures > 0:
            _pd_notif.notify_admin_monitoring_failure(
                db, batch_ref, batch_result.supplier_failures,
            )
        _expired = sum(1 for r in batch_result.results if r.outcome == "expired")
        if _expired > 0:
            _pd_notif.notify_admin_expired_protections(db, _expired)
    except Exception:
        pass

    return batch_result


def _tally(batch: MonitorBatchResult, check: MonitorCheckResult) -> None:
    if check.outcome == "no_drop":
        batch.checked_ok += 1
    elif check.outcome == "drop_detected":
        batch.drops_found += 1
        batch.checked_ok += 1
    elif check.outcome == "inconclusive":
        batch.inconclusive += 1
    elif check.outcome == "supplier_failure":
        batch.supplier_failures += 1
    elif check.outcome in ("expired", "cancelled", "already_claimed", "not_active",
                           "ineligible", "supplier_unavailable"):
        batch.skipped += 1
    elif check.outcome == "not_comparable":
        batch.inconclusive += 1


# ---------------------------------------------------------------------------
# Batch row persistence
# ---------------------------------------------------------------------------
class _BatchRow:
    """Lightweight stand-in when the table exists."""
    def __init__(self, batch_id: int | None = None, **kw: Any) -> None:
        self.batch_id = batch_id
        for k, v in kw.items():
            setattr(self, k, v)


def _create_batch_row(db: Session, batch_ref: str, trigger_source: str) -> _BatchRow:
    try:
        from sqlalchemy import MetaData, Table
        meta = MetaData()
        tbl = Table("customer_price_drop_monitor_batches", meta, autoload_with=db.bind)
        ins = tbl.insert().values(batch_ref=batch_ref, trigger_source=trigger_source)
        result = db.execute(ins)
        db.flush()
        bid = result.inserted_primary_key[0] if result.inserted_primary_key else None
        return _BatchRow(batch_id=bid, batch_ref=batch_ref)
    except Exception:
        return _BatchRow(batch_ref=batch_ref)


def _finalize_batch_row(db: Session, row: _BatchRow, batch: MonitorBatchResult) -> None:
    try:
        from sqlalchemy import MetaData, Table
        meta = MetaData()
        tbl = Table("customer_price_drop_monitor_batches", meta, autoload_with=db.bind)
        db.execute(
            tbl.update()
            .where(tbl.c.batch_ref == batch.batch_ref)
            .values(
                completed_at=_now(),
                status=batch.status,
                total_considered=batch.total_considered,
                checked_ok=batch.checked_ok,
                drops_found=batch.drops_found,
                inconclusive=batch.inconclusive,
                supplier_failures=batch.supplier_failures,
                skipped=batch.skipped,
                retries=batch.retries,
                error_summary=batch.error_summary,
            )
        )
    except Exception:
        pass
