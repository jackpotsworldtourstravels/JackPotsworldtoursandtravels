"""Admin Price Drop Protection overview — ``/api/admin/price-drop-protections/*``.

Increment 5: read-only overview of all protections for the admin panel.
Reuses existing RBAC and audit conventions.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from typing import Optional

from app.auth.rbac import P, require, require_b2c_access
from app.database.session import get_db
from app.models_customer import (
    CustomerPriceDropProtection,
    CustomerPriceDropClaim,
)
from app.models_v2 import User
from app.services import price_drop_service as pd_svc

router = APIRouter(
    prefix="/api/admin/price-drop-protections",
    tags=["admin-price-drop-protections"],
    dependencies=[Depends(require_b2c_access)],
)


def _summary(prot, claim_count: int = 0) -> dict:
    return {
        "protection_ref": prot.protection_ref,
        "customer_id": prot.customer_id,
        "booking_ref": prot.booking_ref,
        "product": prot.product,
        "purchase_mode": prot.purchase_mode,
        "purchase_status": prot.purchase_status,
        "purchase_fee_minor": prot.purchase_fee_minor,
        "currency": prot.currency,
        "max_benefit_minor": prot.max_benefit_minor,
        "monitoring_window_hours": prot.monitoring_window_hours,
        "original_fare_minor": prot.original_fare_minor,
        "original_route": prot.original_route,
        "original_travel_date": str(prot.original_travel_date) if prot.original_travel_date else None,
        "expires_at": prot.expires_at.isoformat() if prot.expires_at else None,
        "created_at": prot.created_at.isoformat() if prot.created_at else None,
        "terms_version": prot.terms_version,
        "claim_count": claim_count,
    }


@router.get(
    "",
    summary="List all price-drop protections",
    description="Requires `refund.view`. Filterable by status, customer, and mode.",
)
def list_protections(
    status_filter: Optional[str] = Query(None, alias="status"),
    customer_id: Optional[int] = Query(None),
    mode: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require(P.REFUND_VIEW)),
):
    q = select(CustomerPriceDropProtection)
    if status_filter:
        q = q.where(CustomerPriceDropProtection.purchase_status == status_filter)
    if customer_id:
        q = q.where(CustomerPriceDropProtection.customer_id == customer_id)
    if mode:
        q = q.where(CustomerPriceDropProtection.purchase_mode == mode)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    items = list(db.scalars(
        q.order_by(CustomerPriceDropProtection.created_at.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all())
    return {
        "items": [_summary(p) for p in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get(
    "/{protection_ref}",
    summary="Protection detail with claims",
    description="Requires `refund.view`.",
    responses={404: {"description": "No such protection."}},
)
def get_protection(
    protection_ref: str,
    db: Session = Depends(get_db),
    _: User = Depends(require(P.REFUND_VIEW)),
):
    prot = db.scalar(
        select(CustomerPriceDropProtection).where(
            CustomerPriceDropProtection.protection_ref == protection_ref
        )
    )
    if prot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such protection.")
    claims = list(db.scalars(
        select(CustomerPriceDropClaim).where(
            CustomerPriceDropClaim.protection_id == prot.protection_id
        ).order_by(CustomerPriceDropClaim.created_at.desc())
    ).all())
    detail = _summary(prot, claim_count=len(claims))
    detail["claims"] = [
        {
            "claim_ref": c.claim_ref,
            "status": c.status,
            "benefit_minor": c.benefit_minor,
            "drop_amount_minor": c.drop_amount_minor,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in claims
    ]
    return detail
