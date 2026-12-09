"""Admin endpoints for Price Drop notification operational controls (Increment 6).

Provides visibility into the notification outbox and authorized retry of failed
deliveries. All endpoints are gated by ``require_b2c_access`` and audited via
the existing B2C audit system.

This router DOES NOT:
    - Start a production scheduler
    - Send notifications to real customer addresses (unless outbox processing is
      explicitly triggered and delivery channels are configured)
    - Approve or reject claims
    - Dispatch refunds
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.auth.deps import get_current_user
from app.auth.rbac import require_b2c_access
from app.models_customer import AdminAuditOutcome
from app.services import (
    price_drop_notification_service as pd_notif,
    customer_admin_audit_service as b2c_audit,
)

router = APIRouter(
    prefix="/api/admin/price-drop-notifications",
    tags=["admin-price-drop-notifications"],
    dependencies=[Depends(require_b2c_access())],
)


class NotificationRow(BaseModel):
    event_notification_id: int
    customer_id: int
    event_type: str
    event_ref: str
    channel: str
    recipient: str
    status: str
    attempts: int
    max_attempts: int
    error_message: str | None
    is_demo: bool
    idempotency_key: str
    created_at: str
    sent_at: str | None

    model_config = {"from_attributes": True}


class OutboxSummary(BaseModel):
    queued: int = 0
    sent: int = 0
    failed: int = 0
    suppressed: int = 0


class ProcessResult(BaseModel):
    sent: int
    failed: int
    skipped: int
    total: int


def _row_to_dict(row) -> dict:
    return {
        "event_notification_id": row.event_notification_id,
        "customer_id": row.customer_id,
        "event_type": row.event_type,
        "event_ref": row.event_ref,
        "channel": row.channel,
        "recipient": row.recipient,
        "status": row.status,
        "attempts": row.attempts,
        "max_attempts": row.max_attempts,
        "error_message": row.error_message,
        "is_demo": row.is_demo,
        "idempotency_key": row.idempotency_key,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
    }


@router.get("/summary", response_model=OutboxSummary)
def outbox_summary(
    db: Session = Depends(get_db),
):
    """Aggregate notification delivery status counts."""
    raw = pd_notif.delivery_summary(db)
    return OutboxSummary(
        queued=raw.get("queued", 0),
        sent=raw.get("sent", 0),
        failed=raw.get("failed", 0),
        suppressed=raw.get("suppressed", 0),
    )


@router.get("/pending")
def list_pending(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """List queued notifications awaiting delivery."""
    rows = pd_notif.list_pending(db, limit=min(limit, 200))
    return {"items": [_row_to_dict(r) for r in rows], "count": len(rows)}


@router.get("/failed")
def list_failed(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """List failed notifications."""
    rows = pd_notif.list_failed(db, limit=min(limit, 200))
    return {"items": [_row_to_dict(r) for r in rows], "count": len(rows)}


@router.post("/retry/{event_notification_id}")
def retry_notification(
    event_notification_id: int,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """Reset a failed notification to queued for retry. Audited."""
    row = pd_notif.retry_failed(db, event_notification_id)
    if row is None:
        return {"ok": False, "detail": "Notification not found or not in failed state."}
    b2c_audit.record_independently(
        admin=user,
        action="price_drop_notification.retry",
        outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_event_notification",
        entity_id=str(event_notification_id),
        reason=f"Notification {event_notification_id} reset to queued for retry.",
    )
    db.commit()
    return {"ok": True, "notification": _row_to_dict(row)}


@router.post("/process-outbox", response_model=ProcessResult)
def process_outbox(
    batch_size: int = 50,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """Manually trigger outbox processing. Idempotent, bounded, audited.

    This is NOT an always-on scheduler. It processes up to ``batch_size`` queued
    notifications in a single pass. Failed deliveries are recorded and can be
    retried via the retry endpoint.
    """
    result = pd_notif.process_outbox(db, batch_size=min(batch_size, 200))
    b2c_audit.record_independently(
        admin=user,
        action="price_drop_notification.process_outbox",
        outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_event_notification",
        reason=(
            f"Outbox processed: {result['sent']} sent, {result['failed']} failed, "
            f"{result['skipped']} skipped, {result['total']} total."
        ),
    )
    return ProcessResult(**result)
