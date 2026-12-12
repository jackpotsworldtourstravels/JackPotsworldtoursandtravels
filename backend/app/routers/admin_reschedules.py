"""Admin desk for B2C flight reschedules — ``/api/admin/reschedules`` (Phase 3B).

The reschedule sibling of ``admin_cancellations``: list the requests, open one,
and approve or reject it. Approving APPLIES the date change to the booking (demo
mode — no live supplier call, no money movement). Same RBAC shape as the
cancellation desk: the whole router needs b2c access, and each action needs
``customer.view``; the actor is recorded in the portal-wide activity log.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.rbac import P, require, require_b2c_access
from app.database.session import get_db
from app.models_customer import Customer, CustomerRescheduleRequest
from app.models_v2 import User
from app.schemas.customer_reschedule import (
    AdminRescheduleCustomerRef,
    AdminRescheduleList,
    AdminRescheduleListItem,
    RescheduleDecision,
)
from app.services import activity_service
from app.services import customer_reschedule_service as service

router = APIRouter(
    prefix="/api/admin/reschedules",
    tags=["admin-reschedules"],
    dependencies=[Depends(require_b2c_access())],
)

_STATUSES = ("requested", "approved", "rejected")


def _f(v):
    return float(v) if v is not None else None


def _item(db: Session, req: CustomerRescheduleRequest) -> AdminRescheduleListItem:
    c = db.get(Customer, req.customer_id)
    return AdminRescheduleListItem(
        reschedule_ref=req.reschedule_ref,
        booking_ref=req.booking_ref,
        product=req.product,
        status=req.status,
        customer=AdminRescheduleCustomerRef(
            id=req.customer_id,
            name=(c.full_name if c else "") or "",
            email=(c.email if c else "") or "",
        ),
        original_flight_number=req.original_flight_number,
        original_travel_date=req.original_travel_date,
        new_flight_number=req.new_flight_number,
        new_travel_date=req.new_travel_date,
        fare_difference=_f(req.fare_difference),
        change_fee=_f(req.change_fee),
        amount_payable=_f(req.amount_payable),
        reason=req.reason,
        admin_notes=req.admin_notes,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.get(
    "",
    response_model=AdminRescheduleList,
    summary="List flight reschedule requests",
)
def list_reschedules(
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require(P.CUSTOMER_VIEW)),
):
    q = select(CustomerRescheduleRequest).order_by(CustomerRescheduleRequest.created_at.desc())
    if status_filter in _STATUSES:
        q = q.where(CustomerRescheduleRequest.status == status_filter)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(
            CustomerRescheduleRequest.reschedule_ref.ilike(like)
            | CustomerRescheduleRequest.booking_ref.ilike(like)
        )
    rows = list(db.scalars(q).all())
    return AdminRescheduleList(items=[_item(db, r) for r in rows], total=len(rows))


@router.get(
    "/{reschedule_ref}",
    response_model=AdminRescheduleListItem,
    summary="Open one reschedule request",
    responses={404: {"description": "No such request."}},
)
def get_reschedule(
    reschedule_ref: str,
    db: Session = Depends(get_db),
    _: User = Depends(require(P.CUSTOMER_VIEW)),
):
    req = service.get(db, reschedule_ref)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such request.")
    return _item(db, req)


@router.patch(
    "/{reschedule_ref}",
    response_model=AdminRescheduleListItem,
    summary="Approve or reject a reschedule request",
    description="`action` is approve | reject, each legal only from `requested`. Approving applies the "
                "date change to the booking.",
    responses={404: {"description": "No such request."},
               400: {"description": "Unknown action, or not legal from this request's status."}},
)
def decide_reschedule(
    reschedule_ref: str,
    payload: RescheduleDecision,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require(P.CUSTOMER_VIEW)),
):
    req = service.get(db, reschedule_ref)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such request.")
    try:
        service.decide(db, req, payload.action, payload.admin_notes)
    except service.RescheduleError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, exc.message) from exc

    activity_service.log_activity(
        db, user.user_id, f"reschedule_{payload.action}",
        module="Bookings",
        description=f"{req.reschedule_ref} ({req.booking_ref})",
        details={"reschedule_ref": req.reschedule_ref, "booking_ref": req.booking_ref, "action": payload.action},
    )
    db.commit()
    db.refresh(req)
    return _item(db, req)
