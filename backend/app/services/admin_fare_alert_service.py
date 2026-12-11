"""Admin Fare Alerts — read aggregation + audited controls (Product E, Phase 6).

READ-MOSTLY. Dashboard KPIs, alert search, detail and histories are derived from
ACTUAL records (no sample values, bounded queries, demo/live distinguished). The
only mutations are pause / resume / config, each delegated to the EXISTING Phase 3
service / ``FlightProductConfig`` and written through the EXISTING B2C admin audit —
this module never mutates an immutable baseline, fabricates an observation, or adds
a parallel state machine. All of it is for authorized B2C admins only (RBAC is
enforced in the router).
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models_customer import (
    AdminAuditOutcome,
    Customer,
    CustomerEventNotification,
    CustomerFareAlert,
    CustomerFareAlertObservation,
    CustomerFareAlertTrigger,
)
from app.services import customer_admin_audit_service as b2c_audit
from app.services import customer_fare_alert_service as fa
from app.services import customer_fare_alert_monitor_service as monitor
from app.services import flight_products_service as products

PRODUCT = "fare_alerts"
_SORTABLE = {
    "created_at": CustomerFareAlert.created_at,
    "status": CustomerFareAlert.status,
    "departure_date": CustomerFareAlert.departure_date,
    "last_checked_at": CustomerFareAlert.last_checked_at,
    "next_check_at": CustomerFareAlert.next_check_at,
    "target_price_minor": CustomerFareAlert.target_price_minor,
}


def _parse_dt(value: Any) -> Optional[dt.datetime]:
    if value in (None, ""):
        return None
    if isinstance(value, dt.datetime):
        return value
    try:
        d = dt.date.fromisoformat(str(value)[:10])
        return dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc)
    except (ValueError, TypeError):
        return None


def _counts_by(db: Session, column, base_where) -> dict[str, int]:
    rows = db.execute(
        select(column, func.count()).where(*base_where).group_by(column)
    ).all()
    return {str(k): int(v) for k, v in rows}


# ── dashboard ────────────────────────────────────────────────────────────────
def dashboard_summary(db: Session, *, date_from: Any = None, date_to: Any = None) -> dict[str, Any]:
    """KPI figures derived entirely from records, bounded (counts only), with demo
    and live distinguished. Empty data yields zeros, not nulls."""
    df, dt_ = _parse_dt(date_from), _parse_dt(date_to)
    a_where = []
    if df:
        a_where.append(CustomerFareAlert.created_at >= df)
    if dt_:
        a_where.append(CustomerFareAlert.created_at <= dt_)
    alert_counts = _counts_by(db, CustomerFareAlert.status, a_where)
    total_alerts = sum(alert_counts.values())
    target_hit_alerts = db.scalar(
        select(func.count(func.distinct(CustomerFareAlertTrigger.alert_id)))
        .where(CustomerFareAlertTrigger.kind == "target_hit")
    ) or 0

    o_where = []
    if df:
        o_where.append(CustomerFareAlertObservation.observed_at >= df)
    if dt_:
        o_where.append(CustomerFareAlertObservation.observed_at <= dt_)
    obs_status = _counts_by(db, CustomerFareAlertObservation.status, o_where)
    obs_mode = _counts_by(db, CustomerFareAlertObservation.mode, o_where)
    comparable = db.scalar(select(func.count()).select_from(CustomerFareAlertObservation)
                           .where(*o_where, CustomerFareAlertObservation.comparable == True)) or 0  # noqa: E712
    checks_completed = sum(obs_status.values())
    failures = int(obs_status.get("not_found", 0)) + int(obs_status.get("error", 0))

    trig_kind = _counts_by(db, CustomerFareAlertTrigger.kind, [])

    n_where = [CustomerEventNotification.event_type.like("fare_alert_%")]
    if df:
        n_where.append(CustomerEventNotification.created_at >= df)
    if dt_:
        n_where.append(CustomerEventNotification.created_at <= dt_)
    notif_status = _counts_by(db, CustomerEventNotification.status, n_where)
    notif_demo = db.scalar(select(func.count()).select_from(CustomerEventNotification)
                           .where(*n_where, CustomerEventNotification.is_demo == True)) or 0  # noqa: E712

    cap = fa.capability(db)
    return {
        "mode": cap["mode"],
        "enabled": cap["enabled"],
        "available": cap["available"],
        "monitoring_enabled": monitor.monitoring_enabled(db),
        "alerts": {
            "total": total_alerts,
            "active": int(alert_counts.get("active", 0)),
            "paused": int(alert_counts.get("paused", 0)),
            "triggered": int(alert_counts.get("triggered", 0)),
            "expired": int(alert_counts.get("expired", 0)),
            "deleted": int(alert_counts.get("deleted", 0)),
            "target_hit": int(target_hit_alerts),
        },
        "monitoring": {
            "checks_completed": checks_completed,
            "failures": failures,
            "comparable": int(comparable),
            "non_comparable": max(0, int(obs_status.get("observed", 0)) - int(comparable)),
            "demo": int(obs_mode.get("demo", 0)),
            "live": int(obs_mode.get("live", 0)),
        },
        "triggers": {
            "target_hit": int(trig_kind.get("target_hit", 0)),
            "price_drop": int(trig_kind.get("price_drop", 0)),
            "total": sum(trig_kind.values()),
        },
        "notifications": {
            "pending": int(notif_status.get("queued", 0)),
            "delivered": int(notif_status.get("sent", 0)),
            "failed": int(notif_status.get("failed", 0)),
            "suppressed": int(notif_status.get("suppressed", 0)),
            "total": sum(notif_status.values()),
            "demo": int(notif_demo),
        },
    }


# ── search / detail ───────────────────────────────────────────────────────────
def _alert_row(a: CustomerFareAlert, customer: Optional[Customer]) -> dict[str, Any]:
    return {
        "alert_ref": a.alert_ref,
        "customer_id": a.customer_id,
        "customer_code": customer.customer_code if customer else None,
        "customer_name": customer.full_name if customer else None,   # safe display name only
        "origin": a.origin_code,
        "destination": a.destination_code,
        "journey_type": a.journey_type,
        "departure_date": _iso(a.departure_date),
        "return_date": _iso(a.return_date),
        "pax": {"adults": a.adults, "children": a.children, "infants": a.infants},
        "child_ages": a.child_ages or [],
        "cabin_class": a.cabin_class,
        "track_mode": a.track_mode,
        "flight_id": a.flight_id,
        "baseline_price_minor": a.baseline_price_minor,
        "target_price_minor": a.target_price_minor,
        "last_price_minor": a.last_price_minor,
        "currency": a.currency,
        "status": a.status,
        "mode": a.mode,
        "last_checked_at": _iso(a.last_checked_at),
        "next_check_at": _iso(a.next_check_at),
        "created_at": _iso(a.created_at),
    }


def _iso(v: Any) -> Optional[str]:
    return v.isoformat() if v is not None else None


def search_alerts(
    db: Session, *, q: str | None = None, status: str | None = None,
    track_mode: str | None = None, mode: str | None = None,
    origin: str | None = None, destination: str | None = None,
    date_from: Any = None, date_to: Any = None, sort: str = "created_at",
    descending: bool = True, page: int = 1, page_size: int = 25,
) -> dict[str, Any]:
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    where = []
    if status:
        where.append(CustomerFareAlert.status == status)
    if track_mode:
        where.append(CustomerFareAlert.track_mode == track_mode)
    if mode:
        where.append(CustomerFareAlert.mode == mode)
    if origin:
        where.append(CustomerFareAlert.origin_code == origin.strip().upper())
    if destination:
        where.append(CustomerFareAlert.destination_code == destination.strip().upper())
    df, dt_ = _parse_dt(date_from), _parse_dt(date_to)
    if df:
        where.append(CustomerFareAlert.created_at >= df)
    if dt_:
        where.append(CustomerFareAlert.created_at <= dt_)
    if q:
        term = f"%{q.strip()}%"
        where.append(or_(
            CustomerFareAlert.alert_ref.ilike(term),
            CustomerFareAlert.origin_code.ilike(term),
            CustomerFareAlert.destination_code.ilike(term),
            CustomerFareAlert.customer_id.in_(
                select(Customer.customer_id).where(or_(
                    Customer.customer_code.ilike(term), Customer.full_name.ilike(term)))
            ),
        ))

    base = select(CustomerFareAlert).where(*where)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    col = _SORTABLE.get(sort, CustomerFareAlert.created_at)
    order = col.desc() if descending else col.asc()
    rows = db.scalars(
        base.order_by(order).offset((page - 1) * page_size).limit(page_size)
    ).all()
    cust_ids = {r.customer_id for r in rows}
    customers = {c.customer_id: c for c in db.scalars(
        select(Customer).where(Customer.customer_id.in_(cust_ids))).all()} if cust_ids else {}
    return {
        "items": [_alert_row(r, customers.get(r.customer_id)) for r in rows],
        "total": int(total), "page": page, "page_size": page_size,
    }


def get_alert(db: Session, ref: str) -> Optional[CustomerFareAlert]:
    return db.scalar(select(CustomerFareAlert).where(CustomerFareAlert.alert_ref == ref))


def alert_detail(db: Session, ref: str) -> Optional[dict[str, Any]]:
    a = get_alert(db, ref)
    if a is None:
        return None
    customer = db.get(Customer, a.customer_id)
    row = _alert_row(a, customer)
    latest = db.scalar(
        select(CustomerFareAlertObservation)
        .where(CustomerFareAlertObservation.alert_id == a.alert_id,
               CustomerFareAlertObservation.comparable == True)  # noqa: E712
        .order_by(CustomerFareAlertObservation.observed_at.desc()).limit(1)
    )
    diff = None
    if latest is not None and latest.observed_price_minor is not None and a.baseline_price_minor is not None:
        diff = int(latest.observed_price_minor) - int(a.baseline_price_minor)
    row["baseline"] = {
        "price_minor": a.baseline_price_minor, "fare_family": a.baseline_fare_family,
        "refundable": a.baseline_refundable, "baggage": a.baseline_baggage,
        "flight_id": a.baseline_flight_id, "captured_at": _iso(a.baseline_captured_at),
    }
    row["latest_comparable_minor"] = latest.observed_price_minor if latest else None
    row["difference_from_baseline_minor"] = diff
    return row


def _paginate(db: Session, stmt, page: int, page_size: int):
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return rows, int(total), page, page_size


def list_observations(db: Session, alert: CustomerFareAlert, *, page=1, page_size=25) -> dict[str, Any]:
    stmt = (select(CustomerFareAlertObservation)
            .where(CustomerFareAlertObservation.alert_id == alert.alert_id)
            .order_by(CustomerFareAlertObservation.observed_at.desc()))
    rows, total, page, page_size = _paginate(db, stmt, page, page_size)
    return {"items": [{
        "status": o.status, "mode": o.mode, "supplier": o.supplier,
        "observed_price_minor": o.observed_price_minor, "currency": o.currency,
        "cabin_class": o.cabin_class, "fare_family": o.fare_family,
        "refundable": o.refundable, "baggage": o.baggage, "flight_id": o.flight_id,
        "comparable": bool(o.comparable), "drop_detected": bool(o.drop_detected),
        "reason": o.error_detail, "observed_at": _iso(o.observed_at),
    } for o in rows], "total": total, "page": page, "page_size": page_size}


def list_triggers(db: Session, alert: CustomerFareAlert, *, page=1, page_size=25) -> dict[str, Any]:
    stmt = (select(CustomerFareAlertTrigger)
            .where(CustomerFareAlertTrigger.alert_id == alert.alert_id)
            .order_by(CustomerFareAlertTrigger.triggered_at.desc()))
    rows, total, page, page_size = _paginate(db, stmt, page, page_size)
    return {"items": [{
        "kind": t.kind, "trigger_price_minor": t.trigger_price_minor,
        "target_price_minor": t.target_price_minor, "currency": t.currency,
        "notified": bool(t.notified), "observation_id": t.observation_id,
        "notification_ref": f"fa-{alert.alert_ref}-{t.observation_id}-{t.kind}",
        "triggered_at": _iso(t.triggered_at),
    } for t in rows], "total": total, "page": page, "page_size": page_size}


def list_notifications(db: Session, alert: CustomerFareAlert, *, page=1, page_size=25) -> dict[str, Any]:
    # Admin-safe: technical delivery status + sanitized error (admins only), but NEVER
    # the recipient address, message body, credentials or provider secrets.
    stmt = (select(CustomerEventNotification)
            .where(CustomerEventNotification.event_ref == alert.alert_ref,
                   CustomerEventNotification.event_type.like("fare_alert_%"))
            .order_by(CustomerEventNotification.created_at.desc()))
    rows, total, page, page_size = _paginate(db, stmt, page, page_size)
    return {"items": [{
        "channel": e.channel, "event_type": e.event_type, "status": e.status,
        "is_demo": bool(e.is_demo), "attempts": e.attempts,
        "error_detail": e.error_message, "created_at": _iso(e.created_at),
        "sent_at": _iso(e.sent_at),
    } for e in rows], "total": total, "page": page, "page_size": page_size}


# ── audited controls (reuse the Phase 3 state transitions) ───────────────────
def pause_alert(db: Session, admin: Any, alert: CustomerFareAlert, reason: str | None) -> CustomerFareAlert:
    owner = db.get(Customer, alert.customer_id)
    prev = alert.status
    updated = fa.pause(db, owner, alert)   # existing state-transition logic
    b2c_audit.record_in_session(
        db, admin=admin, action="fare_alert.pause", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_fare_alert", entity_id=alert.alert_ref,
        previous={"status": prev}, new={"status": updated.status}, reason=reason,
    )
    return updated


def resume_alert(db: Session, admin: Any, alert: CustomerFareAlert, reason: str | None) -> CustomerFareAlert:
    owner = db.get(Customer, alert.customer_id)
    prev = alert.status
    updated = fa.resume(db, owner, alert)  # raises active_duplicate_exists (409) per R1.1-3
    b2c_audit.record_in_session(
        db, admin=admin, action="fare_alert.resume", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_fare_alert", entity_id=alert.alert_ref,
        previous={"status": prev}, new={"status": updated.status}, reason=reason,
    )
    return updated


# ── configuration (existing FlightProductConfig; validated; audited) ─────────
_INT_FIELDS = ("check_interval_minutes", "flex_check_interval_minutes",
               "throttle_hours", "max_active_alerts")
_BOOL_FIELDS = ("monitoring_enabled",)


def config_view(db: Session) -> dict[str, Any]:
    cfg = products.get_config(db, PRODUCT)
    settings = dict(fa.DEFAULT_SETTINGS)
    settings.update({
        "check_interval_minutes": monitor.DEFAULT_CHECK_INTERVAL_MIN,
        "flex_check_interval_minutes": monitor.FLEX_CHECK_INTERVAL_MIN,
        "throttle_hours": monitor.THROTTLE_HOURS,
        "monitoring_enabled": True,
        "max_active_alerts": None,
    })
    if cfg and cfg.settings:
        settings.update(cfg.settings)
    cap = fa.capability(db)
    return {
        "product": PRODUCT, "enabled": bool(cfg and cfg.enabled),
        "mode": cap["mode"], "available": cap["available"],
        "monitoring_enabled": monitor.monitoring_enabled(db),
        "default_batch_size": monitor.DEFAULT_BATCH_SIZE,
        "max_batch_size": monitor.MAX_BATCH_SIZE,
        "settings": settings,
        # Live mode is derived from supplier availability (demo-only v1); it CANNOT
        # be switched on from config while no authorized supplier exists.
        "live_configurable": False,
    }


def validate_settings(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in (raw or {}).items():
        if k in _INT_FIELDS:
            if v is None:
                out[k] = None
                continue
            try:
                iv = int(v)
            except (TypeError, ValueError):
                raise fa.FareAlertError("invalid_setting", f"{k} must be a whole number.", 422)
            if iv <= 0:
                raise fa.FareAlertError("invalid_setting", f"{k} must be positive.", 422)
            out[k] = iv
        elif k in _BOOL_FIELDS:
            out[k] = bool(v)
        elif k == "currency":
            s = str(v).strip().upper()
            if len(s) != 3:
                raise fa.FareAlertError("invalid_setting", "currency must be a 3-letter code.", 422)
            out[k] = s
        else:
            raise fa.FareAlertError("invalid_setting", f"Unknown setting {k!r}.", 422)
    return out


def update_config(db: Session, admin: Any, *, enabled: bool | None, settings: dict | None) -> dict[str, Any]:
    clean = validate_settings(settings) if settings is not None else None
    cfg = products.set_config(db, PRODUCT, enabled=enabled, settings=clean,
                              actor_user_id=getattr(admin, "user_id", None))
    b2c_audit.record_in_session(
        db, admin=admin, action="fare_alert.config_update", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="flight_product_config", entity_id=PRODUCT,
        new={"enabled": cfg.enabled, "changed": sorted((clean or {}).keys())},
    )
    return config_view(db)
