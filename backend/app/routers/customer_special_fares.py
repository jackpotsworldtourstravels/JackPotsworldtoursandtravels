"""Customer Special Fares — ``/api/customer/special-fares/*`` (Product D, v1).

Honest, fail-closed, demo-only. These endpoints only ever REPORT what the active
supplier supports in the current mode and compute a quote server-side; they move
no money and book nothing (the confirmed snapshot is written at booking time by
``special_fares_service.confirm_snapshot`` on the booking passenger). Eligibility
is evaluated per passenger from the data the caller supplies for THAT passenger.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Customer
from app.services import special_fares_service as sf

router = APIRouter(prefix="/api/customer/special-fares", tags=["customer-special-fares"])


class _Passenger(BaseModel):
    date_of_birth: Optional[str] = None
    passenger_index: Optional[int] = None


class EligibilityRequest(BaseModel):
    category: str
    passenger: _Passenger
    travel_date: Optional[str] = None


class QuoteRequest(BaseModel):
    category: str
    passenger: _Passenger
    regular_price_minor: int = Field(..., ge=0)
    travel_date: Optional[str] = None


def _http(exc: sf.SpecialFareError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": str(exc)})


def _date(value: Optional[str]):
    import datetime as dt
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except Exception:  # noqa: BLE001
        return None


@router.get("/categories", summary="Special-fare categories available right now")
def categories(db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    """Every v1 category with its honest status in the current mode; a customer
    surface should show only those with ``available: true`` and label demo ones."""
    return sf.categories_overview(db)


@router.post("/eligibility", summary="Check one passenger's eligibility for a category")
def check_eligibility(payload: EligibilityRequest, db: Session = Depends(get_db),
                      customer: Customer = Depends(get_current_customer)):
    try:
        if payload.category not in sf.CATEGORIES:
            raise sf.SpecialFareError("unknown_category", f"Unknown category {payload.category!r}.", 400)
    except sf.SpecialFareError as exc:
        raise _http(exc)
    result = sf.evaluate_eligibility(
        db, payload.category, payload.passenger.model_dump(), travel_date=_date(payload.travel_date))
    # Customer-safe: return the decision + snapshot (no raw document numbers exist).
    return {"category": payload.category, "eligible": result["eligible"],
            "reason": result["reason"], "eligibility": result["snapshot"]}


@router.post("/quote", summary="Quote a special fare for a passenger (server-authoritative)")
def quote(payload: QuoteRequest, db: Session = Depends(get_db),
          customer: Customer = Depends(get_current_customer)):
    try:
        return sf.quote(db, payload.category, payload.passenger.model_dump(),
                        payload.regular_price_minor, travel_date=_date(payload.travel_date))
    except sf.SpecialFareError as exc:
        raise _http(exc)
