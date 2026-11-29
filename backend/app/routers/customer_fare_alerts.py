"""Customer Fare Alerts — ``/api/customer/fare-alerts/*`` (Product E, v1).

Honest, fail-closed, demo-only. A signed-in customer creates a standing price
watch and reads its history/notifications; the service layer owns every business
rule (ownership, trusted baseline, duplicate/idempotency, lifecycle). This router
does HTTP shape-validation (Pydantic, ``extra='forbid'`` so a client cannot slip
in a baseline or criteria field) and response shaping only. It moves no money,
books nothing, and sends no notification in this phase.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Customer, CustomerFareAlert, CustomerFareAlertObservation
from app.services import customer_fare_alert_service as fa

router = APIRouter(prefix="/api/customer/fare-alerts", tags=["customer-fare-alerts"])

_STATUSES = {"active", "paused", "triggered", "expired", "deleted"}


# ── request models (extra='forbid' rejects baseline/criteria tampering) ──────
class CreateFareAlertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: str
    destination: str
    journey_type: str = "one_way"
    departure_date: str
    return_date: Optional[str] = None
    cabin_class: str
    adults: int = Field(1, ge=0)
    children: int = Field(0, ge=0)
    infants: int = Field(0, ge=0)
    child_ages: Optional[list[int]] = None
    track_mode: str = "comparable"
    flight_id: Optional[str] = None
    target_price_minor: int = Field(..., ge=1)
    currency: Optional[str] = None
    flexible_dates: bool = False


class EditFareAlertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_price_minor: Optional[int] = Field(None, ge=1)
    flexible_dates: Optional[bool] = None


# ── helpers ──────────────────────────────────────────────────────────────────
def _http(exc: fa.FareAlertError) -> HTTPException:
    detail = {"code": exc.code, "message": exc.message}
    if exc.extra:
        detail.update(exc.extra)
    return HTTPException(status_code=exc.status_code, detail=detail)


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _public(alert: CustomerFareAlert) -> dict[str, Any]:
    """Customer-safe view of an alert — no internal supplier references or secrets.
    The baseline price is shown (it is the customer's own watch basis); the
    baseline flight id is included so the UI can label an exact watch."""
    return {
        "alert_ref": alert.alert_ref,
        "status": alert.status,
        "mode": alert.mode,
        "origin": alert.origin_code,
        "destination": alert.destination_code,
        "journey_type": alert.journey_type,
        "departure_date": _iso(alert.departure_date),
        "return_date": _iso(alert.return_date),
        "flexible_dates": bool(alert.flexible_dates),
        "adults": alert.adults,
        "children": alert.children,
        "infants": alert.infants,
        "child_ages": alert.child_ages or [],
        "cabin_class": alert.cabin_class,
        "track_mode": alert.track_mode,
        "flight_id": alert.flight_id,
        "target_price_minor": alert.target_price_minor,
        "currency": alert.currency,
        "baseline_price_minor": alert.baseline_price_minor,
        "baseline_flight_id": alert.baseline_flight_id,
        "baseline_captured_at": _iso(alert.baseline_captured_at),
        "last_price_minor": alert.last_price_minor,
        "last_checked_at": _iso(alert.last_checked_at),
        "next_check_at": _iso(alert.next_check_at),
        "expires_at": _iso(alert.expires_at),
        "created_at": _iso(alert.created_at),
        "updated_at": _iso(alert.updated_at),
    }


def _search_link(alert: CustomerFareAlert) -> str:
    """A deep link back to flight search, prefilled with the alert's criteria, so
    one tap re-runs the LIVE search (design §4). Nothing is reserved."""
    parts = [
        f"from={alert.origin_code}", f"to={alert.destination_code}",
        f"date={_iso(alert.departure_date) or ''}",
    ]
    if alert.return_date:
        parts.append(f"return={_iso(alert.return_date)}")
    parts += [
        f"adults={alert.adults}", f"children={alert.children}",
        f"infants={alert.infants}", f"cabin={alert.cabin_class}",
    ]
    return "/flights.html?" + "&".join(parts)


def _observation_public(o: CustomerFareAlertObservation) -> dict[str, Any]:
    return {
        "status": o.status,
        "mode": o.mode,
        "observed_price_minor": o.observed_price_minor,
        "currency": o.currency,
        "cabin_class": o.cabin_class,
        "fare_family": o.fare_family,
        "refundable": o.refundable,
        "baggage": o.baggage,
        "comparable": bool(o.comparable),
        "drop_detected": bool(o.drop_detected),
        "flight_id": o.flight_id,
        "observed_at": _iso(o.observed_at),
    }


def _owned_or_404(db: Session, customer: Customer, ref: str) -> CustomerFareAlert:
    alert = fa.get_owned(db, customer, ref)
    if alert is None:
        # Never confirm another customer's alert — a miss is always 404.
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No such fare alert."})
    return alert


# ── endpoints ────────────────────────────────────────────────────────────────
@router.get("/capability", summary="Whether Fare Alerts is available and in which mode")
def capability(db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    return fa.capability(db)


@router.post("", summary="Create a fare alert (trusted server-side baseline)")
def create(
    payload: CreateFareAlertRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    try:
        alert = fa.create(db, customer, payload.model_dump(), idempotency_key=idempotency_key)
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    db.refresh(alert)
    return {"alert": _public(alert), "search_link": _search_link(alert)}


@router.get("", summary="List the authenticated customer's alerts")
def list_alerts(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if status is not None and status not in _STATUSES:
        raise HTTPException(status_code=422, detail={"code": "invalid_status", "message": "Unknown status filter."})
    rows, total = fa.list_for(db, customer, status=status, limit=limit, offset=offset)
    return {
        "alerts": [_public(a) for a in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{ref}", summary="One alert with its search deep-link")
def detail(ref: str, db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    alert = _owned_or_404(db, customer, ref)
    return {"alert": _public(alert), "search_link": _search_link(alert)}


@router.get("/{ref}/history", summary="Price observations for an alert")
def history(
    ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    alert = _owned_or_404(db, customer, ref)
    rows, total = fa.history_for(db, customer, alert, limit=limit, offset=offset)
    return {
        "observations": [_observation_public(o) for o in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{ref}/notifications", summary="Notifications for an alert")
def notifications(
    ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    alert = _owned_or_404(db, customer, ref)
    items = fa.notifications_for(db, customer, alert, limit=limit, offset=offset)
    return {"notifications": [
        {**n, "created_at": _iso(n.get("created_at")), "sent_at": _iso(n.get("sent_at"))}
        if ("created_at" in n or "sent_at" in n) else n
        for n in items
    ]}


@router.patch("/{ref}", summary="Edit an alert's target or flexibility")
def edit(
    ref: str,
    payload: EditFareAlertRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    alert = _owned_or_404(db, customer, ref)
    try:
        alert = fa.edit(db, customer, alert, payload.model_dump(exclude_unset=True))
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    db.refresh(alert)
    return {"alert": _public(alert)}


@router.post("/{ref}/pause", summary="Pause an alert (idempotent)")
def pause(ref: str, db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    alert = _owned_or_404(db, customer, ref)
    try:
        alert = fa.pause(db, customer, alert)
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    db.refresh(alert)
    return {"alert": _public(alert)}


@router.post("/{ref}/resume", summary="Resume a paused alert (rejects an active duplicate)")
def resume(ref: str, db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    alert = _owned_or_404(db, customer, ref)
    try:
        alert = fa.resume(db, customer, alert)
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    db.refresh(alert)
    return {"alert": _public(alert)}


@router.delete("/{ref}", summary="Delete an alert (soft; evidence preserved)")
def delete(ref: str, db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    alert = _owned_or_404(db, customer, ref)
    try:
        alert = fa.delete(db, customer, alert)
    except fa.FareAlertError as exc:
        db.rollback()
        raise _http(exc)
    db.commit()
    db.refresh(alert)
    return {"alert": _public(alert)}
