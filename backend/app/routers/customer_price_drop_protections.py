"""Customer-facing Price Drop Protection endpoints — /api/customer/price-drop-protections/*.

Increment 5: thin REST layer over price_drop_service for the customer UI.
Customers can check eligibility, view terms/quote, purchase, list, view,
and cancel their own protections. No admin or claim-management actions.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Customer
from app.services import price_drop_service as pdp_svc


router = APIRouter(
    prefix="/api/customer/price-drop-protections",
    tags=["customer-price-drop-protections"],
)


class PurchaseBody(BaseModel):
    booking_ref: str
    fare_minor: int
    route_from: str
    route_to: str
    travel_date: Optional[str] = None
    cabin_class: Optional[str] = None
    pax_count: Optional[int] = None
    idempotency_key: Optional[str] = None


@router.get(
    "/eligibility",
    summary="Check eligibility for a booking",
    responses={404: {"description": "Booking not found."}},
)
def check_eligibility(
    booking_ref: str = Query(...),
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    """Returns whether the customer can purchase Price Drop Protection on this booking."""
    try:
        return pdp_svc.is_eligible(db, customer, booking_ref)
    except pdp_svc.PriceDropError as exc:
        raise HTTPException(exc.http_status, exc.message)


@router.get(
    "/quote",
    summary="Current quote (fee, monitoring window, max benefit)",
)
def get_quote(db: Session = Depends(get_db)):
    return pdp_svc.quote(db)


@router.get(
    "/terms",
    summary="Protection terms as plain-text bullet points",
)
def get_terms(db: Session = Depends(get_db)):
    return {"terms": pdp_svc.terms(db), "version": pdp_svc.TERMS_VERSION}


@router.post(
    "",
    summary="Purchase protection on a booking",
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Already protected or unavailable."}},
)
def purchase(
    body: PurchaseBody,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        params = {
            "fare_minor": body.fare_minor,
            "from": body.route_from,
            "to": body.route_to,
        }
        if body.travel_date:
            params["travel_date"] = body.travel_date
        if body.cabin_class:
            params["cabin_class"] = body.cabin_class
        if body.pax_count is not None:
            params["pax_count"] = body.pax_count
        prot = pdp_svc.create(
            db, customer, body.booking_ref, params,
            idempotency_key=body.idempotency_key,
        )
        db.commit()
        return _prot_summary(prot)
    except pdp_svc.PriceDropError as exc:
        raise HTTPException(exc.http_status, exc.message)


@router.get(
    "",
    summary="List my protections",
)
def list_mine(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    prots = pdp_svc.list_for(db, customer)
    for p in prots:
        pdp_svc.settle_if_expired(db, p)
    db.commit()
    return {"items": [_prot_summary(p) for p in prots]}


@router.get(
    "/{protection_ref}",
    summary="Get one of my protections",
    responses={404: {"description": "No such protection."}},
)
def get_one(
    protection_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    prot = pdp_svc.get_owned(db, customer, protection_ref)
    if prot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such protection.")
    pdp_svc.settle_if_expired(db, prot)
    db.commit()
    return _prot_summary(prot)


@router.post(
    "/{protection_ref}/cancel",
    summary="Cancel a protection",
    responses={404: {"description": "No such protection."}, 409: {"description": "Cannot cancel."}},
)
def cancel(
    protection_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    prot = pdp_svc.get_owned(db, customer, protection_ref)
    if prot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such protection.")
    try:
        prot = pdp_svc.cancel(db, customer, prot)
        db.commit()
        return _prot_summary(prot)
    except pdp_svc.PriceDropError as exc:
        raise HTTPException(exc.http_status, exc.message)


def _prot_summary(p) -> dict:
    return {
        "protection_ref": p.protection_ref,
        "booking_ref": p.booking_ref,
        "status": p.purchase_status,
        "mode": p.purchase_mode,
        "fee_minor": p.purchase_fee_minor,
        "currency": p.currency,
        "max_benefit_minor": p.max_benefit_minor,
        "monitoring_hours": p.monitoring_window_hours,
        "expires_at": str(p.expires_at) if p.expires_at else None,
        "created_at": str(p.created_at) if p.created_at else None,
    }
