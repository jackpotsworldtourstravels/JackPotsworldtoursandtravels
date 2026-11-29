"""Price Drop Protection — notification service (Increment 6).

REUSES THE EXISTING NOTIFICATION INFRASTRUCTURE, adding no second system.

In-app notifications → ``customer_account_service.notify()``
    Already idempotent per (customer_id, type, title, related_ref).

Email/SMS delivery → ``CustomerEventNotification`` outbox
    One row per (idempotency_key, channel), enqueued in the SAME transaction as
    the business event. Actual sending is performed by ``process_outbox()``,
    which is callable but never always-on — it must be invoked explicitly by an
    admin endpoint or external trigger.

Admin alerts → ``notification_service.notify_admins()``
    For operational events (claims awaiting review, monitoring failures, etc.).

Customer preferences → ``customer_notification_preferences_service``
    ``booking_channels_allowed()`` for transactional messages (fail-open).
    Price drop notifications are TRANSACTIONAL (booking category) — a fare-drop
    claim result is part of the booking lifecycle, not marketing.

DEMO SAFETY
    Demo protection events create in-app notifications tagged as demo.
    Demo outbox rows have ``is_demo=True`` and ``status='suppressed'`` — the
    outbox processor skips them, and they are NEVER sent to real addresses.

IDEMPOTENCY KEYS
    Each notification has a deterministic idempotency key built from the event
    type and the business reference. The unique index on
    ``(idempotency_key, channel)`` prevents duplicates even under concurrent
    workers. The in-app layer's own deduplication provides a second barrier.

THIS MODULE DOES NOT:
    - Import payment providers
    - Dispatch real refunds
    - Create or approve claims
    - Start a production scheduler
    - Fabricate price drops or fare data
    - Send notifications to real addresses for demo events
"""
from __future__ import annotations

import datetime as dt
import html
import logging
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import (
    Customer,
    CustomerEventNotification,
)
from app.services import (
    customer_account_service as acct,
    customer_notification_preferences_service as prefs,
    email_service,
    notification_service,
    sms_service,
)

logger = logging.getLogger("jackpots.price_drop_notifications")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_QUEUED = "queued"
_SENT = "sent"
_FAILED = "failed"
_SUPPRESSED = "suppressed"
_EMAIL = "email"
_SMS = "sms"

MAX_DELIVERY_ATTEMPTS = 3


# ---------------------------------------------------------------------------
# Template rendering — honest, professional, no guaranteed language
# ---------------------------------------------------------------------------
def _money(amount_minor: int | None, currency: str | None) -> str:
    """Format minor-unit amount. Never a card or account number."""
    cur = (currency or "INR").upper()
    if amount_minor is None or amount_minor == 0:
        return f"{cur} 0.00"
    major = amount_minor / 100
    return f"{cur} {major:,.2f}"


def _demo_prefix(is_demo: bool) -> str:
    return "[DEMO] " if is_demo else ""


def _demo_disclaimer(is_demo: bool) -> str:
    if not is_demo:
        return ""
    return (
        "\n\n---\nThis is a demonstration notification. No real payment has "
        "been taken and no live fare monitoring is active."
    )


class _Templates:
    """Message templates for each Price Drop event.

    Every template returns a dict with title, message, email_subject,
    email_body, sms_body. All text is composed from actual business data.
    """

    @staticmethod
    def protection_activated(
        protection_ref: str, booking_ref: str, fee: str,
        window_hours: int, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        title = f"{pfx}Price Drop Protection activated"
        message = (
            f"Your Price Drop Protection ({protection_ref}) is now active for "
            f"booking {booking_ref}. Protection fee: {fee}. "
            f"Monitoring window: {window_hours} hours. "
            f"If a qualifying lower fare is detected during this period, "
            f"a claim will be created on your behalf. "
            f"Terms and conditions apply.{disclaimer}"
        )
        email_subject = f"{pfx}Price Drop Protection activated — {protection_ref}"
        sms_body = (
            f"JackPots: {pfx}Price Drop Protection {protection_ref} is active "
            f"for booking {booking_ref}. Fee: {fee}. Window: {window_hours}h."
        )
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def monitoring_update(
        protection_ref: str, update_type: str, detail: str, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        type_labels = {
            "activated": "Monitoring started",
            "lower_fare_detected": "Lower fare detected",
            "monitoring_ended": "Monitoring ended",
            "expired": "Protection expired",
        }
        label = type_labels.get(update_type, "Monitoring update")
        title = f"{pfx}{label}"
        message = (
            f"Price Drop Protection {protection_ref}: {label}. {detail}{disclaimer}"
        )
        email_subject = f"{pfx}Price Drop Protection — {label}"
        sms_body = (
            f"JackPots: {pfx}PD Protection {protection_ref}: {label}. {detail}"
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def price_drop_detected(
        protection_ref: str, booking_ref: str, claim_ref: str,
        benefit_amount: str, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        title = f"{pfx}Price drop detected — claim created"
        message = (
            f"A qualifying lower fare has been detected for your booking "
            f"{booking_ref} (Protection {protection_ref}). "
            f"A claim ({claim_ref}) has been created with an eligible benefit "
            f"of {benefit_amount}. "
            f"This claim will be reviewed before any benefit is processed. "
            f"Approval is not guaranteed.{disclaimer}"
        )
        email_subject = f"{pfx}Price drop detected — claim {claim_ref}"
        sms_body = (
            f"JackPots: {pfx}Price drop found for {booking_ref}. "
            f"Claim {claim_ref} created. Benefit: {benefit_amount}. Review pending."
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def claim_submitted(claim_ref: str, booking_ref: str, is_demo: bool) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        title = f"{pfx}Claim submitted for review"
        message = (
            f"Your Price Drop Protection claim ({claim_ref}) for booking "
            f"{booking_ref} has been submitted for review. "
            f"Our team will evaluate the claim. Approval is not guaranteed. "
            f"You will be notified of the outcome.{disclaimer}"
        )
        email_subject = f"{pfx}Claim {claim_ref} submitted for review"
        sms_body = (
            f"JackPots: {pfx}Claim {claim_ref} for {booking_ref} is under review. "
            f"Approval is not guaranteed."
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def claim_approved(
        claim_ref: str, booking_ref: str, benefit_amount: str, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        title = f"{pfx}Claim approved"
        message = (
            f"Your Price Drop Protection claim ({claim_ref}) for booking "
            f"{booking_ref} has been approved. Eligible benefit: {benefit_amount}. "
            f"Please note that approval does not necessarily mean the refund has "
            f"been processed. You will receive a separate notification when the "
            f"refund is initiated.{disclaimer}"
        )
        email_subject = f"{pfx}Claim {claim_ref} approved"
        sms_body = (
            f"JackPots: {pfx}Claim {claim_ref} approved. "
            f"Benefit: {benefit_amount}. Refund processing will follow."
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def claim_rejected(
        claim_ref: str, booking_ref: str, reason: str | None, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        safe_reason = reason or "The claim did not meet the eligibility criteria."
        if len(safe_reason) > 200:
            safe_reason = safe_reason[:197] + "..."
        title = f"{pfx}Claim not approved"
        message = (
            f"Your Price Drop Protection claim ({claim_ref}) for booking "
            f"{booking_ref} was not approved. Reason: {safe_reason}{disclaimer}"
        )
        email_subject = f"{pfx}Claim {claim_ref} — not approved"
        sms_body = (
            f"JackPots: {pfx}Claim {claim_ref} was not approved. "
            f"Reason: {safe_reason}"
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def refund_processing(
        claim_ref: str, booking_ref: str, amount: str, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        title = f"{pfx}Refund processing"
        message = (
            f"The benefit refund for your claim ({claim_ref}, booking "
            f"{booking_ref}) is now being processed. Amount: {amount}. "
            f"Processing does not mean the payment has been completed. "
            f"You will be notified when the refund is confirmed by the "
            f"payment provider.{disclaimer}"
        )
        email_subject = f"{pfx}Refund processing — claim {claim_ref}"
        sms_body = (
            f"JackPots: {pfx}Refund for claim {claim_ref} is processing. "
            f"Amount: {amount}. Completion notification will follow."
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def refund_completed(
        claim_ref: str, booking_ref: str, amount: str, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        title = f"{pfx}Refund completed"
        message = (
            f"The benefit refund for your claim ({claim_ref}, booking "
            f"{booking_ref}) has been completed. Amount refunded: {amount}. "
            f"Please allow time for the funds to appear in your account "
            f"depending on your payment provider.{disclaimer}"
        )
        email_subject = f"{pfx}Refund completed — claim {claim_ref}"
        sms_body = (
            f"JackPots: {pfx}Refund for claim {claim_ref} completed. "
            f"Amount: {amount}."
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )

    @staticmethod
    def refund_failed(
        claim_ref: str, booking_ref: str, is_demo: bool,
    ) -> dict:
        pfx = _demo_prefix(is_demo)
        disclaimer = _demo_disclaimer(is_demo)
        title = f"{pfx}Refund requires attention"
        message = (
            f"The benefit refund for your claim ({claim_ref}, booking "
            f"{booking_ref}) could not be completed at this time. "
            f"Our team has been notified and will follow up. "
            f"No action is required from you.{disclaimer}"
        )
        email_subject = f"{pfx}Refund update — claim {claim_ref}"
        sms_body = (
            f"JackPots: {pfx}Refund for claim {claim_ref} needs attention. "
            f"Our team has been notified."
        )[:160]
        return dict(
            title=title, message=message,
            email_subject=email_subject, email_body=message,
            sms_body=sms_body,
        )


templates = _Templates()


# ---------------------------------------------------------------------------
# Outbox — enqueue + process
# ---------------------------------------------------------------------------
def _enqueue_event(
    db: Session,
    customer_id: int,
    event_type: str,
    event_ref: str,
    idempotency_key: str,
    tmpl: dict,
    is_demo: bool,
) -> list[CustomerEventNotification]:
    """Enqueue email and SMS outbox rows for one event. Idempotent.

    Returns the rows created or found (possibly empty if channels suppressed).
    NEVER raises — queuing a notification must not break the business event.
    """
    rows: list[CustomerEventNotification] = []
    try:
        with db.begin_nested():
            customer = db.get(Customer, customer_id)
            if customer is None:
                logger.warning(
                    "No customer %s for event %s:%s; cannot enqueue.",
                    customer_id, event_type, event_ref,
                )
                return []

            # Respect customer channel preferences (transactional, fail-open).
            allowed = prefs.booking_channels_allowed(db, customer_id)

            wanted: list[tuple[str, str | None, str | None, str]] = []
            if customer.email and allowed.get("email", True):
                wanted.append((_EMAIL, customer.email, tmpl["email_subject"], tmpl["email_body"]))
            if customer.mobile and allowed.get("sms", True):
                wanted.append((_SMS, customer.mobile, None, tmpl["sms_body"]))

            for channel, recipient, subject, body in wanted:
                idem_key = f"{idempotency_key}:{channel}"
                existing = db.scalar(
                    select(CustomerEventNotification).where(
                        CustomerEventNotification.idempotency_key == idem_key,
                        CustomerEventNotification.channel == channel,
                    )
                )
                if existing is not None:
                    rows.append(existing)
                    continue

                status = _SUPPRESSED if is_demo else _QUEUED
                row = CustomerEventNotification(
                    customer_id=customer_id,
                    event_type=event_type,
                    event_ref=event_ref,
                    channel=channel,
                    recipient=recipient or "",
                    subject=subject,
                    body=body,
                    status=status,
                    attempts=0,
                    is_demo=is_demo,
                    idempotency_key=idem_key,
                )
                db.add(row)
                rows.append(row)
            db.flush()
    except IntegrityError:
        logger.info("Duplicate notification enqueue for %s; idempotent.", idempotency_key)
    except Exception:  # noqa: BLE001
        logger.exception(
            "Could not enqueue notification for %s:%s; the business event is unaffected.",
            event_type, event_ref,
        )
    return rows


def _text_to_html(subject: str, text_body: str) -> str:
    """Wrap plain text in a minimal branded shell."""
    safe = html.escape(text_body).replace("\n", "<br>")
    return (
        '<div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">'
        f'<h2 style="color:#0A2540;">{html.escape(subject)}</h2>'
        f'<div style="white-space:pre-wrap; font-size:14px; line-height:1.6;">{safe}</div>'
        '<hr style="border:none; border-top:1px solid #eee; margin:24px 0;">'
        '<p style="font-size:12px; color:#888;">JackPots World Tours &amp; Travels</p>'
        '</div>'
    )


def process_outbox(db: Session, batch_size: int = 50) -> dict:
    """Process pending event notifications. Callable, idempotent, bounded.

    NOT an always-on scheduler. Must be invoked explicitly (admin endpoint,
    external cron, etc.). Disabled by default.

    Returns counts: {sent, failed, skipped, total}.
    """
    from app.config import settings as app_settings

    pending = list(db.scalars(
        select(CustomerEventNotification)
        .where(
            CustomerEventNotification.status == _QUEUED,
            CustomerEventNotification.attempts < CustomerEventNotification.max_attempts,
        )
        .order_by(CustomerEventNotification.created_at)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    ))

    counts = {"sent": 0, "failed": 0, "skipped": 0, "total": len(pending)}

    for row in pending:
        if row.is_demo:
            row.status = _SUPPRESSED
            row.error_message = "Demo event — not sent."
            counts["skipped"] += 1
            continue

        row.attempts += 1

        if row.channel == _EMAIL:
            if not getattr(app_settings, "lifecycle_emails_enabled", False):
                row.status = _SUPPRESSED
                row.error_message = "Lifecycle emails disabled."
                counts["skipped"] += 1
                continue
            try:
                subject = row.subject or "JackPots World — Notification"
                html_body = _text_to_html(subject, row.body)
                ok = email_service._send(row.recipient, subject, row.body, html_body)
                if ok:
                    row.status = _SENT
                    row.sent_at = dt.datetime.now(dt.timezone.utc)
                    counts["sent"] += 1
                else:
                    row.status = _FAILED
                    row.error_message = "Email send returned False (SMTP not configured or refused)."
                    counts["failed"] += 1
            except Exception as exc:  # noqa: BLE001
                row.status = _FAILED
                row.error_message = f"{type(exc).__name__}: {str(exc)}"[:1000]
                counts["failed"] += 1
                logger.warning("Email delivery failed for %s: %s", row.idempotency_key, exc)

        elif row.channel == _SMS:
            result = sms_service.send(row.recipient, row.body)
            if result.ok:
                row.status = _SENT
                row.sent_at = dt.datetime.now(dt.timezone.utc)
                counts["sent"] += 1
            elif result.suppressed:
                row.status = _SUPPRESSED
                row.error_message = result.detail
                counts["skipped"] += 1
            else:
                row.status = _FAILED
                row.error_message = result.detail[:1000]
                counts["failed"] += 1
        else:
            row.status = _SUPPRESSED
            row.error_message = f"Unsupported channel: {row.channel}"
            counts["skipped"] += 1

    db.commit()
    if counts["failed"] > 0:
        try:
            notify_admin_delivery_failures(db, counts["failed"])
            db.commit()
        except Exception:
            pass
    return counts


# ---------------------------------------------------------------------------
# Customer notification events (A–I)
# ---------------------------------------------------------------------------
def notify_protection_activated(
    db: Session, protection: Any, customer_id: int,
) -> None:
    """Event A — Protection activated."""
    is_demo = getattr(protection, "purchase_mode", "") == "demo"
    ref = protection.protection_ref
    booking_ref = protection.booking_ref
    fee = _money(protection.purchase_fee_minor, protection.currency)
    window = protection.monitoring_window_hours or 0

    tmpl = templates.protection_activated(ref, booking_ref, fee, window, is_demo)

    acct.notify(
        db, customer_id, "price_drop_activated",
        tmpl["title"], tmpl["message"], related_ref=ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_activated", ref,
        f"pd_activated:{ref}", tmpl, is_demo,
    )


def notify_monitoring_update(
    db: Session, protection: Any, customer_id: int,
    update_type: str, detail: str,
) -> None:
    """Event B — Monitoring update (only on meaningful status changes)."""
    is_demo = getattr(protection, "purchase_mode", "") == "demo"
    ref = protection.protection_ref

    tmpl = templates.monitoring_update(ref, update_type, detail, is_demo)

    acct.notify(
        db, customer_id, "price_drop_monitoring",
        tmpl["title"], tmpl["message"], related_ref=ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_monitoring", ref,
        f"pd_monitor:{ref}:{update_type}", tmpl, is_demo,
    )


def notify_price_drop_detected(
    db: Session, protection: Any, claim: Any, customer_id: int,
) -> None:
    """Event C — Price drop detected and claim created."""
    is_demo = getattr(protection, "purchase_mode", "") == "demo"
    prot_ref = protection.protection_ref
    booking_ref = protection.booking_ref
    claim_ref = claim.claim_ref
    benefit = _money(getattr(claim, "benefit_minor", 0), protection.currency)

    tmpl = templates.price_drop_detected(
        prot_ref, booking_ref, claim_ref, benefit, is_demo,
    )

    acct.notify(
        db, customer_id, "price_drop_detected",
        tmpl["title"], tmpl["message"], related_ref=claim_ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_detected", claim_ref,
        f"pd_detected:{claim_ref}", tmpl, is_demo,
    )


def notify_claim_submitted(
    db: Session, claim: Any, booking_ref: str, customer_id: int,
    is_demo: bool = False,
) -> None:
    """Event D — Claim submitted for review."""
    claim_ref = claim.claim_ref
    tmpl = templates.claim_submitted(claim_ref, booking_ref, is_demo)

    acct.notify(
        db, customer_id, "price_drop_claim_submitted",
        tmpl["title"], tmpl["message"], related_ref=claim_ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_claim_submitted", claim_ref,
        f"pd_claim_submitted:{claim_ref}", tmpl, is_demo,
    )


def notify_claim_approved(
    db: Session, claim: Any, booking_ref: str, customer_id: int,
    benefit_minor: int, currency: str | None, is_demo: bool = False,
) -> None:
    """Event E — Claim approved."""
    claim_ref = claim.claim_ref
    benefit = _money(benefit_minor, currency)
    tmpl = templates.claim_approved(claim_ref, booking_ref, benefit, is_demo)

    acct.notify(
        db, customer_id, "price_drop_claim_approved",
        tmpl["title"], tmpl["message"], related_ref=claim_ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_claim_approved", claim_ref,
        f"pd_claim_approved:{claim_ref}", tmpl, is_demo,
    )


def notify_claim_rejected(
    db: Session, claim: Any, booking_ref: str, customer_id: int,
    reason: str | None, is_demo: bool = False,
) -> None:
    """Event F — Claim rejected."""
    claim_ref = claim.claim_ref
    tmpl = templates.claim_rejected(claim_ref, booking_ref, reason, is_demo)

    acct.notify(
        db, customer_id, "price_drop_claim_rejected",
        tmpl["title"], tmpl["message"], related_ref=claim_ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_claim_rejected", claim_ref,
        f"pd_claim_rejected:{claim_ref}", tmpl, is_demo,
    )


def notify_refund_processing(
    db: Session, claim: Any, booking_ref: str, customer_id: int,
    amount_minor: int, currency: str | None, is_demo: bool = False,
) -> None:
    """Event G — Refund processing."""
    claim_ref = claim.claim_ref
    amount = _money(amount_minor, currency)
    tmpl = templates.refund_processing(claim_ref, booking_ref, amount, is_demo)

    acct.notify(
        db, customer_id, "price_drop_refund_processing",
        tmpl["title"], tmpl["message"], related_ref=claim_ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_refund_processing", claim_ref,
        f"pd_refund_processing:{claim_ref}", tmpl, is_demo,
    )


def notify_refund_completed(
    db: Session, claim: Any, booking_ref: str, customer_id: int,
    amount_minor: int, currency: str | None, is_demo: bool = False,
) -> None:
    """Event H — Refund completed (provider confirmed)."""
    claim_ref = claim.claim_ref
    amount = _money(amount_minor, currency)
    tmpl = templates.refund_completed(claim_ref, booking_ref, amount, is_demo)

    acct.notify(
        db, customer_id, "price_drop_refund_completed",
        tmpl["title"], tmpl["message"], related_ref=claim_ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_refund_completed", claim_ref,
        f"pd_refund_completed:{claim_ref}", tmpl, is_demo,
    )


def notify_refund_failed(
    db: Session, claim: Any, booking_ref: str, customer_id: int,
    is_demo: bool = False,
) -> None:
    """Event I — Refund failed or requires intervention."""
    claim_ref = claim.claim_ref
    tmpl = templates.refund_failed(claim_ref, booking_ref, is_demo)

    acct.notify(
        db, customer_id, "price_drop_refund_failed",
        tmpl["title"], tmpl["message"], related_ref=claim_ref,
    )
    _enqueue_event(
        db, customer_id, "price_drop_refund_failed", claim_ref,
        f"pd_refund_failed:{claim_ref}", tmpl, is_demo,
    )


# ---------------------------------------------------------------------------
# Admin notifications
# ---------------------------------------------------------------------------
def notify_admin_claims_pending(db: Session, count: int) -> None:
    """Alert admins that claims are awaiting review."""
    notification_service.notify_admins(
        db,
        "Price Drop — Claims awaiting review",
        f"{count} Price Drop Protection claim(s) are awaiting review. "
        f"Please check the admin claims dashboard.",
    )


def notify_admin_monitoring_failure(
    db: Session, batch_ref: str, failures: int,
) -> None:
    """Alert admins of monitoring batch failures."""
    notification_service.notify_admins(
        db,
        "Price Drop — Monitoring failures",
        f"Monitoring batch {batch_ref} completed with {failures} supplier "
        f"failure(s). Check the monitoring dashboard for details.",
    )


def notify_admin_supplier_errors(
    db: Session, supplier: str, error_count: int,
) -> None:
    """Alert admins of repeated supplier errors."""
    notification_service.notify_admins(
        db,
        f"Price Drop — Repeated {supplier} errors",
        f"The {supplier} supplier has produced {error_count} error(s) in "
        f"recent monitoring passes. Investigation may be required.",
    )


def notify_admin_expired_protections(db: Session, count: int) -> None:
    """Alert admins that protections have expired."""
    notification_service.notify_admins(
        db,
        "Price Drop — Protections expired",
        f"{count} Price Drop Protection(s) have expired without a qualifying "
        f"fare drop being detected.",
    )


def notify_admin_refund_failure(
    db: Session, claim_ref: str, error_summary: str,
) -> None:
    """Alert admins of a refund failure requiring attention."""
    safe_error = error_summary[:300] if error_summary else "Unknown error"
    notification_service.notify_admins(
        db,
        f"Price Drop — Refund failed ({claim_ref})",
        f"The benefit refund for claim {claim_ref} has failed and may require "
        f"manual intervention. Summary: {safe_error}",
    )


def notify_admin_refund_manual_intervention(
    db: Session, claim_ref: str,
) -> None:
    """Alert admins that a refund requires manual processing."""
    notification_service.notify_admins(
        db,
        f"Price Drop — Manual refund required ({claim_ref})",
        f"The refund for claim {claim_ref} requires manual processing. "
        f"Please check the refund dashboard.",
    )


def notify_admin_delivery_failures(
    db: Session, failure_count: int,
) -> None:
    """Alert admins of repeated notification delivery failures."""
    notification_service.notify_admins(
        db,
        "Price Drop — Notification delivery failures",
        f"{failure_count} customer notification(s) have failed delivery after "
        f"maximum retries. Check the notification outbox for details.",
    )


# ---------------------------------------------------------------------------
# Outbox queries for admin operational controls
# ---------------------------------------------------------------------------
def list_pending(db: Session, limit: int = 50) -> list[CustomerEventNotification]:
    """List queued notifications (oldest first)."""
    return list(db.scalars(
        select(CustomerEventNotification)
        .where(CustomerEventNotification.status == _QUEUED)
        .order_by(CustomerEventNotification.created_at)
        .limit(limit)
    ))


def list_failed(db: Session, limit: int = 50) -> list[CustomerEventNotification]:
    """List failed notifications (newest first)."""
    return list(db.scalars(
        select(CustomerEventNotification)
        .where(CustomerEventNotification.status == _FAILED)
        .order_by(CustomerEventNotification.updated_at.desc())
        .limit(limit)
    ))


def retry_failed(db: Session, event_notification_id: int) -> CustomerEventNotification | None:
    """Reset a failed notification to queued for retry. Returns the row or None."""
    row = db.get(CustomerEventNotification, event_notification_id)
    if row is None or row.status != _FAILED:
        return None
    row.status = _QUEUED
    row.error_message = None
    db.flush()
    return row


def delivery_summary(db: Session) -> dict:
    """Aggregate counts by status for the admin dashboard."""
    from sqlalchemy import func as sqfunc
    rows = db.execute(
        select(
            CustomerEventNotification.status,
            sqfunc.count(),
        )
        .group_by(CustomerEventNotification.status)
    ).all()
    return {status: count for status, count in rows}
