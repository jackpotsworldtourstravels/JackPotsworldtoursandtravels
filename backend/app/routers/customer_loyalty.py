"""Customer Loyalty & Rewards — DEMO points programme (Feature 3).

All routes are customer-scoped (signed in). Points are demo points with no
monetary value; nothing here touches payment, refund or booking-amount maths.
``simulate-earn`` is a demo trigger, NOT a hook into any real booking.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer
from app.config import settings
from app.database.session import get_db
from app.models_customer import Customer
from app.schemas.loyalty import (
    LedgerEntryOut,
    LoyaltyHistory,
    LoyaltySummary,
    SimulateEarnRequest,
)
from app.services import loyalty_service as loyalty

router = APIRouter(prefix="/api/customer", tags=["customer-loyalty"])


@router.get("/loyalty", response_model=LoyaltySummary, summary="My rewards summary (DEMO)")
def get_loyalty(db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    return loyalty.summary(db, customer)


@router.get("/loyalty/history", response_model=LoyaltyHistory, summary="My points history (DEMO)")
def get_loyalty_history(db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    member = loyalty.provision(db, customer)
    rows = loyalty.history(db, member)
    return LoyaltyHistory(count=len(rows), entries=[LedgerEntryOut.model_validate(r) for r in rows])


@router.post("/loyalty/simulate-earn", response_model=LoyaltySummary,
             summary="Simulate earning demo points on an eligible booking (DEMO)")
def simulate_earn(payload: SimulateEarnRequest, db: Session = Depends(get_db),
                  customer: Customer = Depends(get_current_customer)):
    # DEMO-ONLY GATE. Simulated earning lets the caller name the amount, so it
    # must never be reachable on a real deployment — a customer could otherwise
    # award themselves points. It is forced off on any deployed host (see
    # settings.loyalty_demo_earn_enabled); when off, the endpoint behaves as if
    # it does not exist (404) rather than revealing a disabled demo surface.
    if not settings.loyalty_demo_earn_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    member = loyalty.provision(db, customer)
    loyalty.simulate_earn(db, member, payload.amount_inr, payload.reference)
    db.commit()
    return loyalty.summary(db, customer)
