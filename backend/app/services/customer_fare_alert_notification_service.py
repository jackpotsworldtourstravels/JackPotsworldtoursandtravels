"""Customer Fare Alerts — notification composition and enqueue (Product E, Phase 5).

REUSES the existing infrastructure end to end — it adds NO queue, table, sender or
scheduler:

* In-app history via ``customer_account_service.notify`` (``CustomerNotification``),
  always kept (demo included), idempotent per (customer, type, title, ref).
* Email / SMS via the shared outbox: ``price_drop_notification_service._enqueue_event``
  enqueues one ``CustomerEventNotification`` per allowed channel, respects
  ``booking_channels_allowed``, dedups per ``(idempotency_key, channel)``, and marks
  demo rows ``is_demo`` (the shared ``process_outbox`` then SUPPRESSES them — no real
  send). Actual delivery is the shared ``process_outbox``.

The Fare Alerts idempotency key is the design's ``fa-{alert_ref}-{observation_id}-{kind}``;
``_enqueue_event`` appends ``:{channel}`` per row, so event identity is consistent
across channels. Templates carry route / date / price / target / currency only — never
an internal id, supplier reference or stack trace. These functions NEVER raise: a
notification problem must not break the monitoring pass.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models_customer import CustomerFareAlert, CustomerFareAlertObservation
from app.services import customer_account_service as acct
from app.services.price_drop_notification_service import _enqueue_event

logger = logging.getLogger(__name__)

TARGET_HIT = "target_hit"
PRICE_DROP = "price_drop"


def _money(minor: Optional[int], currency: str) -> str:
    if minor is None:
        return "—"
    return f"{currency} {minor / 100:,.2f}"


def _demo_prefix(is_demo: bool) -> str:
    return "[DEMO] " if is_demo else ""


def _disclaimer(is_demo: bool) -> str:
    base = (" This is a price watch — the fare is not reserved and availability "
            "is not guaranteed; re-run the search to book.")
    return base + (" Demonstration only — no real fare, payment or message." if is_demo else "")


def _route(alert: CustomerFareAlert) -> str:
    return f"{alert.origin_code}→{alert.destination_code}"


def _when(alert: CustomerFareAlert) -> str:
    d = alert.departure_date.isoformat() if alert.departure_date else ""
    if alert.return_date:
        return f"{d} – {alert.return_date.isoformat()}"
    return d


def _idempotency_key(alert: CustomerFareAlert, observation_id: int, kind: str) -> str:
    return f"fa-{alert.alert_ref}-{observation_id}-{kind}"


# ── templates ────────────────────────────────────────────────────────────────
def target_hit_template(alert: CustomerFareAlert, observed_minor: int, is_demo: bool) -> dict[str, Any]:
    pfx = _demo_prefix(is_demo)
    route, when = _route(alert), _when(alert)
    observed = _money(observed_minor, alert.currency)
    target = _money(alert.target_price_minor, alert.currency)
    title = f"{pfx}Target fare reached — {route} at {observed}"
    message = (
        f"Good news — the fare for {route} ({when}) has reached {observed}, at or "
        f"below your target of {target}. This alert has been automatically paused so "
        f"you are not notified again; resume or edit it any time.{_disclaimer(is_demo)}"
    )
    sms = (f"JackPots: {pfx}{route} fare {observed} hit your target {target}. "
           f"Alert paused.")[:160]
    return dict(title=title, message=message,
                email_subject=f"{pfx}Fare Alert — target reached for {route}",
                email_body=message, sms_body=sms)


def new_low_template(alert: CustomerFareAlert, observed_minor: int,
                     previous_minor: Optional[int], is_demo: bool) -> dict[str, Any]:
    pfx = _demo_prefix(is_demo)
    route, when = _route(alert), _when(alert)
    observed = _money(observed_minor, alert.currency)
    prev = _money(previous_minor, alert.currency) if previous_minor is not None else "your baseline"
    title = f"{pfx}New lower fare — {route} now {observed}"
    message = (
        f"The fare for {route} ({when}) has dropped to {observed}, below the last "
        f"price we told you about ({prev}). We're still watching for your target of "
        f"{_money(alert.target_price_minor, alert.currency)}.{_disclaimer(is_demo)}"
    )
    sms = (f"JackPots: {pfx}{route} fare dropped to {observed} (was {prev}).")[:160]
    return dict(title=title, message=message,
                email_subject=f"{pfx}Fare Alert — new lower fare for {route}",
                email_body=message, sms_body=sms)


# ── enqueue (in-app always; email/sms via the shared outbox) ─────────────────
#: The in-app ``CustomerNotification.notification_type`` is a DB enum with no
#: fare-alert value; adding one would alter a SHARED enum via migration. The
#: existing ``"general"`` type is used instead — the alert is identified by
#: ``related_ref`` (the alert_ref) and the title, which is how the Phase 3 history
#: endpoint already filters. The OUTBOX ``event_type`` is a free string and keeps
#: the ``fare_alert_{kind}`` value.
_INAPP_TYPE = "general"


def _dispatch(db: Session, alert: CustomerFareAlert, observation_id: int,
              kind: str, tmpl: dict[str, Any], is_demo: bool) -> None:
    event_type = f"fare_alert_{kind}"
    try:
        acct.notify(db, alert.customer_id, _INAPP_TYPE, tmpl["title"], tmpl["message"],
                    related_ref=alert.alert_ref)
    except Exception:  # noqa: BLE001 — in-app failure must not break monitoring
        logger.exception("fare-alert in-app notify failed for %s", alert.alert_ref)
    # Email/SMS via the shared outbox (demo -> suppressed by process_outbox).
    _enqueue_event(db, alert.customer_id, event_type, alert.alert_ref,
                   _idempotency_key(alert, observation_id, kind), tmpl, is_demo)


def notify_target_hit(db: Session, alert: CustomerFareAlert,
                      observation: CustomerFareAlertObservation, is_demo: bool) -> None:
    tmpl = target_hit_template(alert, int(observation.observed_price_minor), is_demo)
    _dispatch(db, alert, observation.observation_id, TARGET_HIT, tmpl, is_demo)


def notify_new_low(db: Session, alert: CustomerFareAlert,
                   observation: CustomerFareAlertObservation,
                   previous_minor: Optional[int], is_demo: bool) -> None:
    tmpl = new_low_template(alert, int(observation.observed_price_minor), previous_minor, is_demo)
    _dispatch(db, alert, observation.observation_id, PRICE_DROP, tmpl, is_demo)
