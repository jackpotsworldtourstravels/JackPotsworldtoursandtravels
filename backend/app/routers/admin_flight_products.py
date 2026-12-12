"""Admin B2C Flight Products — ``/api/admin/flight-products`` (Phase 5).

The desk that enables/disables each additional flight product and edits its
rules. Reads require ``b2c.flight_products.view`` (or manage); every write
requires ``b2c.flight_products.manage``. A super admin holds both implicitly; a
B2B-only admin holds neither.

Only Product A (``price_lock`` — Internal Price Hold) is built so far; the other
product codes are listed as ``built: false`` and cannot be surfaced to customers
even if a config row enables them (``flight_products_service.capability`` gates
that). Every write records a B2C admin-audit row atomically with the change, so
no product toggle or rule change lands unaudited. This desk never moves money —
any product payout rides the existing refund maker-checker under ``b2c.refunds.*``.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.auth.rbac import P, require_scope
from app.database.session import get_db
from app.models_customer import (
    AdminAuditOutcome, Customer, CustomerAuditLog, CustomerPriceLock,
)
from app.models_v2 import User
from app.services import customer_admin_audit_service as b2c_audit
from app.services import flight_products_service as products
from app.services import price_lock_service
from app.services import special_fares_service

router = APIRouter(prefix="/api/admin", tags=["admin-flight-products"])

_NO_PRODUCT = "No such flight product."

#: The admin desk shows holds in these buckets. "active" and "expired" are
#: DERIVED (a held hold past its window reads as expired) exactly as the customer
#: and service layers derive them, so the desk never disagrees with what the
#: customer sees — and this read never mutates a row to settle it.
_HOLD_TABS = ("all", "active", "converted", "cancelled", "expired", "pending_payment")
#: A safety cap so a text search can never materialise an unbounded result set
#: into memory; the desk pages within this window. Ample for an early product.
_HOLD_SCAN_CAP = 2000


class FlightProductUpdate(BaseModel):
    enabled: Optional[bool] = None
    settings: Optional[dict[str, Any]] = None


@router.get(
    "/flight-products",
    summary="List flight products + config",
    description="Requires `b2c.flight_products.view` (or manage). Every Phase 5 product, its enable state, settings and honest capability.",
)
def list_flight_products(
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_FLIGHT_PRODUCTS_VIEW, P.B2C_FLIGHT_PRODUCTS_MANAGE)),
):
    return {"products": products.list_all(db)}


@router.put(
    "/flight-products/{code}",
    summary="Enable/disable a flight product or edit its rules",
    description=(
        "Requires `b2c.flight_products.manage`. Only the fields sent are written; `settings` is "
        "merged, not replaced. Enabling a product does not enable money movement — a demo "
        "deployment stays demo, and any payout still rides the existing refund maker-checker."
    ),
    responses={400: {"description": "Unknown product or nothing to update."}},
)
def update_flight_product(
    code: str,
    payload: FlightProductUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_FLIGHT_PRODUCTS_MANAGE)),
):
    if code not in products.PRODUCTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _NO_PRODUCT)
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No fields to update.")
    # Product D: validate the special_fares settings shape server-side before
    # persisting (fail-closed on unknown category / invalid ages / discounts).
    if code == special_fares_service.PRODUCT_CODE and data.get("settings") is not None:
        try:
            special_fares_service.validate_config(data["settings"])
        except special_fares_service.SpecialFareError as exc:
            raise HTTPException(exc.http_status, detail={"code": exc.code, "message": str(exc)})
    cfg = products.set_config(
        db, code,
        enabled=data.get("enabled"),
        settings=data.get("settings"),
        actor_user_id=user.user_id,
    )
    b2c_audit.record_in_session(
        db, admin=user, action="flight_product.update", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="flight_product_config", entity_id=code,
        new={"changed": sorted(data), "enabled": cfg.enabled},
    )
    db.commit()
    return {
        "product": code,
        "label": products.LABELS.get(code, code),
        "enabled": cfg.enabled,
        "settings": cfg.settings or {},
        "capability": products.capability(db, code),
    }


# ===========================================================================
# Internal Price Hold (Product A) — read-only desk: holds + audit history.
# Everything here requires b2c.flight_products.view (or manage) and NEVER
# mutates a hold: expiry is derived for display, settlement stays a customer /
# sweep concern. No money action lives here — a fee refund rides b2c.refunds.*.
# ===========================================================================
def _effective_status(lock: CustomerPriceLock, now) -> str:
    """What the desk shows: a held hold past its window reads as ``expired``."""
    if lock.status == "held" and price_lock_service.is_expired(lock, now):
        return "expired"
    return lock.status


def _hold_row(lock: CustomerPriceLock, customer: Optional[Customer], now) -> dict[str, Any]:
    return {
        "lock_ref": lock.lock_ref,
        "status": lock.status,
        "effective_status": _effective_status(lock, now),
        "customer": {
            "customer_id": lock.customer_id,
            "customer_code": getattr(customer, "customer_code", None),
            "name": getattr(customer, "full_name", None),
            "email": getattr(customer, "email", None),
        },
        "route": {"from": lock.origin_code, "to": lock.destination_code},
        "travel_date": lock.travel_date.isoformat() if lock.travel_date else None,
        "journey_type": lock.journey_type,
        "airline": lock.airline,
        "flight_number": lock.flight_number,
        "locked_price_minor": lock.locked_price_minor,
        "currency": lock.currency,
        "fee_minor": lock.fee_minor,
        "fee_mode": lock.fee_mode,
        "fee_status": lock.fee_status,
        "credited_minor": lock.credited_minor,
        "converted_booking_ref": lock.converted_booking_ref,
        "locked_at": lock.locked_at.isoformat() if lock.locked_at else None,
        "expires_at": lock.expires_at.isoformat() if lock.expires_at else None,
        "terms_version": lock.terms_version,
        "cancel_reason": lock.cancel_reason,
    }


@router.get(
    "/flight-products/price-lock/holds",
    summary="List Internal Price Holds (active / converted / cancelled / expired)",
    description=(
        "Requires `b2c.flight_products.view` (or manage). Every hold with its customer "
        "reference, filterable by bucket and a free-text search over hold ref, booking ref "
        "and customer. Expiry is derived for display; this read never settles a hold."
    ),
)
def list_price_lock_holds(
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_FLIGHT_PRODUCTS_VIEW, P.B2C_FLIGHT_PRODUCTS_MANAGE)),
    status_filter: str = Query("all", alias="status"),
    q: Optional[str] = Query(None, max_length=120),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    now = price_lock_service._now()
    bucket = status_filter if status_filter in _HOLD_TABS else "all"

    # Counts per bucket (derived expiry split out of the held rows).
    raw = dict(db.execute(
        select(CustomerPriceLock.status, func.count()).group_by(CustomerPriceLock.status)
    ).all())
    held_rows = db.scalars(
        select(CustomerPriceLock).where(CustomerPriceLock.status == "held")
    ).all()
    held_expired = sum(1 for h in held_rows if price_lock_service.is_expired(h, now))
    counts = {
        "all": int(sum(raw.values())),
        "active": int(raw.get("held", 0)) - held_expired,
        "converted": int(raw.get("converted", 0)),
        "cancelled": int(raw.get("cancelled", 0)),
        "expired": int(raw.get("expired", 0)) + held_expired,
        "pending_payment": int(raw.get("pending_payment", 0)),
    }

    stmt = (
        select(CustomerPriceLock, Customer)
        .join(Customer, Customer.customer_id == CustomerPriceLock.customer_id, isouter=True)
        .order_by(CustomerPriceLock.created_at.desc(), CustomerPriceLock.price_lock_id.desc())
    )
    if q:
        term = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            CustomerPriceLock.lock_ref.ilike(term),
            CustomerPriceLock.converted_booking_ref.ilike(term),
            Customer.email.ilike(term),
            Customer.full_name.ilike(term),
            Customer.customer_code.ilike(term),
        ))
    pairs = db.execute(stmt.limit(_HOLD_SCAN_CAP)).all()

    # Bucket by DERIVED status so "active"/"expired" match the customer's view.
    # The "active" bucket is a held hold still inside its window.
    rows = [_hold_row(lk, cust, now) for lk, cust in pairs]
    if bucket != "all":
        target = "held" if bucket == "active" else bucket
        rows = [r for r in rows if r["effective_status"] == target]

    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start:start + page_size]
    return {
        "items": page_rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "counts": counts,
        "capped": len(pairs) >= _HOLD_SCAN_CAP,
    }


@router.get(
    "/flight-products/price-lock/holds/{lock_ref}",
    summary="One Internal Price Hold — detail + audit history",
    description=(
        "Requires `b2c.flight_products.view` (or manage). The full hold, its customer "
        "reference, and the customer-activity trail that mentions this hold reference "
        "(created / converted / cancelled). Read-only; derives expiry without settling."
    ),
    responses={404: {"description": "No such hold."}},
)
def get_price_lock_hold(
    lock_ref: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_FLIGHT_PRODUCTS_VIEW, P.B2C_FLIGHT_PRODUCTS_MANAGE)),
):
    now = price_lock_service._now()
    lock = db.scalar(select(CustomerPriceLock).where(CustomerPriceLock.lock_ref == lock_ref))
    if lock is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such price hold.")
    customer = db.get(Customer, lock.customer_id)
    audit = db.scalars(
        select(CustomerAuditLog)
        .where(CustomerAuditLog.description.ilike(f"%{lock_ref}%"))
        .order_by(CustomerAuditLog.created_at.desc())
        .limit(50)
    ).all()
    trail = [{
        "action": a.action,
        "module": a.module,
        "description": a.description,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    } for a in audit]
    detail = _hold_row(lock, customer, now)
    detail["audit"] = trail
    return detail


@router.get(
    "/flight-products/config-audit",
    summary="Flight-product config change history",
    description=(
        "Requires `b2c.flight_products.view` (or manage). The append-only admin audit "
        "trail for every enable/disable and rule change across the flight products."
    ),
)
def list_flight_product_config_audit(
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_FLIGHT_PRODUCTS_VIEW, P.B2C_FLIGHT_PRODUCTS_MANAGE)),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    entries, total = b2c_audit.list_entries(
        db, entity_type="flight_product_config", page=page, page_size=page_size,
    )
    items = [{
        "created_at": e.created_at.isoformat() if e.created_at else None,
        "admin_name": e.admin_name,
        "admin_email": e.admin_email,
        "action": e.action,
        "product": e.entity_id,
        "outcome": getattr(e.outcome, "value", str(e.outcome)),
        "changed": (e.new_value or {}).get("changed"),
        "enabled": (e.new_value or {}).get("enabled"),
    } for e in entries]
    return {"items": items, "total": total, "page": page, "page_size": page_size}
