"""Admin Fare Alerts — ``/api/admin/fare-alerts/*`` (Product E, Phase 6).

The B2C-admin dashboard, search, detail, histories, audited pause/resume, config
and the cron-driven monitoring sweep. Reads require ``b2c.flight_products.view``
(or manage); every mutation requires ``b2c.flight_products.manage`` and is written
through the existing B2C admin audit. No money, no customer identity documents, no
immutable-baseline mutation. Ordinary customers can never reach it.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth.rbac import P, require_scope
from app.database.session import get_db
from app.models_customer import AdminAuditOutcome
from app.models_v2 import User
from app.services import admin_fare_alert_service as adm
from app.services import customer_admin_audit_service as b2c_audit
from app.services import customer_fare_alert_monitor_service as monitor
from app.services import customer_fare_alert_service as fa

router = APIRouter(prefix="/api/admin/fare-alerts", tags=["admin-fare-alerts"])

_VIEW = require_scope(P.B2C_FLIGHT_PRODUCTS_VIEW, P.B2C_FLIGHT_PRODUCTS_MANAGE)
_MANAGE = require_scope(P.B2C_FLIGHT_PRODUCTS_MANAGE)


def _http(exc: fa.FareAlertError) -> HTTPException:
    detail = {"code": exc.code, "message": exc.message}
    if exc.extra:
        detail.update(exc.extra)
    return HTTPException(status_code=exc.status_code, detail=detail)


def _owned_alert(db: Session, ref: str):
    a = adm.get_alert(db, ref)
    if a is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No such fare alert."})
    return a


class _ReasonBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Optional[str] = None


class _ConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Optional[bool] = None
    settings: Optional[dict] = None


# ── dashboard / search / detail (view) ───────────────────────────────────────
@router.get("/dashboard", summary="Fare Alerts KPI dashboard")
def dashboard(db: Session = Depends(get_db), _: User = Depends(_VIEW),
              date_from: Optional[str] = Query(None), date_to: Optional[str] = Query(None)):
    return adm.dashboard_summary(db, date_from=date_from, date_to=date_to)


@router.get("/alerts", summary="Search Fare Alerts (server-side filter + pagination)")
def list_alerts(
    db: Session = Depends(get_db), _: User = Depends(_VIEW),
    q: Optional[str] = Query(None), status: Optional[str] = Query(None),
    track_mode: Optional[str] = Query(None), mode: Optional[str] = Query(None),
    origin: Optional[str] = Query(None), destination: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None), date_to: Optional[str] = Query(None),
    sort: str = Query("created_at"), descending: bool = Query(True),
    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
):
    return adm.search_alerts(db, q=q, status=status, track_mode=track_mode, mode=mode,
                             origin=origin, destination=destination, date_from=date_from,
                             date_to=date_to, sort=sort, descending=descending,
                             page=page, page_size=page_size)


@router.get("/alerts/{ref}", summary="Fare Alert detail")
def alert_detail(ref: str, db: Session = Depends(get_db), _: User = Depends(_VIEW)):
    detail = adm.alert_detail(db, ref)
    if detail is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No such fare alert."})
    return detail


@router.get("/alerts/{ref}/observations", summary="Price / monitoring observation history")
def observations(ref: str, db: Session = Depends(get_db), _: User = Depends(_VIEW),
                 page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100)):
    return adm.list_observations(db, _owned_alert(db, ref), page=page, page_size=page_size)


@router.get("/alerts/{ref}/triggers", summary="Trigger history")
def triggers(ref: str, db: Session = Depends(get_db), _: User = Depends(_VIEW),
             page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100)):
    return adm.list_triggers(db, _owned_alert(db, ref), page=page, page_size=page_size)


@router.get("/alerts/{ref}/notifications", summary="Notification delivery history")
def notifications(ref: str, db: Session = Depends(get_db), _: User = Depends(_VIEW),
                  page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100)):
    return adm.list_notifications(db, _owned_alert(db, ref), page=page, page_size=page_size)


# ── audited controls (manage) ─────────────────────────────────────────────────
@router.post("/alerts/{ref}/pause", summary="Pause an alert (audited)")
def pause(ref: str, payload: _ReasonBody = _ReasonBody(), db: Session = Depends(get_db),
          user: User = Depends(_MANAGE)):
    alert = _owned_alert(db, ref)
    try:
        updated = adm.pause_alert(db, user, alert, payload.reason)
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    db.refresh(updated)
    return adm.alert_detail(db, ref)


@router.post("/alerts/{ref}/resume", summary="Resume an alert (rejects active duplicate; audited)")
def resume(ref: str, payload: _ReasonBody = _ReasonBody(), db: Session = Depends(get_db),
           user: User = Depends(_MANAGE)):
    alert = _owned_alert(db, ref)
    try:
        adm.resume_alert(db, user, alert, payload.reason)
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    return adm.alert_detail(db, ref)


# ── configuration (view / manage) ─────────────────────────────────────────────
@router.get("/config", summary="Fare Alerts configuration")
def get_config(db: Session = Depends(get_db), _: User = Depends(_VIEW)):
    return adm.config_view(db)


@router.put("/config", summary="Update Fare Alerts configuration (audited)")
def put_config(payload: _ConfigBody, db: Session = Depends(get_db), user: User = Depends(_MANAGE)):
    try:
        view = adm.update_config(db, user, enabled=payload.enabled, settings=payload.settings)
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    return view


# ── monitoring sweep (manage) ─────────────────────────────────────────────────
@router.post("/monitor", summary="Run one bounded demo fare-alert monitoring sweep (cron)")
def run_monitor(db: Session = Depends(get_db), user: User = Depends(_MANAGE),
                max_alerts: int = Query(default=50, ge=1, le=500)):
    """Bounded by ``max_alerts`` (no unbounded loop); returns a structured summary.
    Each run records a B2C admin-audit row. ``b2c.flight_products.manage`` only."""
    batch = monitor.run_monitoring_pass(db, batch_size=max_alerts)
    b2c_audit.record_in_session(
        db, admin=user, action="fare_alert.monitor_run", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="fare_alert_monitor", entity_id=batch.batch_ref, new=batch.as_dict(),
    )
    db.commit()
    return batch.as_dict()
