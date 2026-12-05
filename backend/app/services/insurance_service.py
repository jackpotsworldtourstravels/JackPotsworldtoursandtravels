"""insurance_service.py — Travel Insurance enquiries, quotes, payments and policies.

One row per request in ``insurance_enquiries`` (see `app.models_v2.InsuranceEnquiry`),
worked through a fixed status flow::

    NEW ──quote──▶ QUOTED ──payment──▶ PAID ──issue──▶ ISSUED
     │               │ ▲ (re-quote)      │
     └───────────────┴─┴──── cancel ─────┴──▶ CANCELLED

A website checkout arrives already ISSUED: the customer chose a plan, paid
(a demo payment until the gateway is connected) and was shown a policy number.

THERE IS NO INSURER API YET. The policy number a checkout gets is generated
here in the insurer's format, and the desk types the real one when it issues
a policy by hand. Every status change and message is written to
``insurance_activity`` so the desk sees one timeline per enquiry.
"""
from __future__ import annotations

import datetime as dt
import logging
import hashlib
import hmac
import secrets
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, UploadFile, status as http
from sqlalchemy import func, or_, select, true
from sqlalchemy.orm import Session, selectinload

from app.models_v2 import (
    InsuranceActivity,
    InsuranceEnquiry,
    InsurancePlan,
    InsuranceQuote,
    InsuranceTraveller,
    User,
)
from app.config import settings
from app.schemas import insurance as s
from app.services import document_service, insurance_mail, insurance_pdf, storage

logger = logging.getLogger("jackpots.insurance")

SEQUENCE = "seq_insurance_enquiry_number"
AUDIT_MODULE = "TravelInsurance"
GST_RATE = Decimal("0.18")
_CENT = Decimal("0.01")

#: Short codes used in generated policy numbers, matching the website's plan list.
INSURER_CODES = {
    "tata aig": "TAIG",
    "icici lombard": "ICL",
    "hdfc ergo": "HDE",
    "bajaj allianz": "BJA",
}

#: status -> the actions allowed from it.
_ALLOWED = {
    "quote": {"NEW", "QUOTED"},
    "payment": {"QUOTED"},
    "issue": {"PAID"},
    "cancel": {"NEW", "QUOTED", "PAID", "ISSUED"},
}
_ACTION_WORDS = {
    "quote": "send a quote for",
    "payment": "record a payment for",
    "issue": "issue a policy for",
    "cancel": "cancel",
}


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _money(v: Decimal) -> Decimal:
    return Decimal(v).quantize(_CENT, rounding=ROUND_HALF_UP)


def _guard(row: InsuranceEnquiry, action: str) -> None:
    if row.status not in _ALLOWED[action]:
        raise HTTPException(
            http.HTTP_409_CONFLICT,
            f"Can't {_ACTION_WORDS[action]} an enquiry that is {row.status.lower()}.",
        )


def _log(db: Session, row: InsuranceEnquiry, kind: str, body: str, *, admin: User | None = None,
         channel: str | None = None, file_path: str | None = None, file_name: str | None = None) -> None:
    row.activity.append(InsuranceActivity(
        kind=kind, body=body, channel=channel, file_path=file_path, file_name=file_name,
        actor_admin_id=admin.user_id if admin else None, created_at=_now(),
    ))


def _travellers(items: list[s.TravellerIn]) -> list[InsuranceTraveller]:
    return [InsuranceTraveller(position=i, **t.model_dump()) for i, t in enumerate(items)]


def _next_number(db: Session) -> int:
    return int(db.scalar(select(func.nextval(SEQUENCE))))


def _policy_number(insurer: str, number: int) -> str:
    code = INSURER_CODES.get(insurer.strip().lower(), "JPI")
    return f"{code}/TRV/{_now():%Y}/{number:07d}"


# ---------------------------------------------------------------------------
# Customer checkout
# ---------------------------------------------------------------------------
def create_purchase(db: Session, payload: s.PurchaseCreate, *, customer_id: int | None) -> InsuranceEnquiry:
    number = _next_number(db)
    now = _now()
    lead = payload.travellers[0]
    row = InsuranceEnquiry(
        enquiry_reference=f"INS-{number:04d}",
        booking_reference=f"JPI-{now:%y%m%d}-{number:04d}",
        customer_id=customer_id,
        customer_name=lead.full_name,
        email=str(payload.email),
        mobile_number=payload.mobile,
        city=payload.city,
        trip_type=payload.trip_type,
        plan_type=payload.plan_type,
        destination=payload.destination,
        start_date=payload.start_date,
        end_date=payload.end_date,
        number_of_travellers=len(payload.travellers),
        source="website",
        status="ISSUED",
        insurer=payload.insurer,
        plan_name=payload.plan_name,
        sum_insured=payload.sum_insured,
        base_premium=_money(payload.base_premium),
        discount=_money(payload.discount),
        gst=_money(payload.gst),
        total_premium=_money(payload.total_premium),
        promo_code=(payload.promo_code or None),
        payment_method=payload.payment_method,
        # Demo payment until the gateway is connected; the prefix says so.
        payment_reference=f"pay_demo_{secrets.token_hex(7)}",
        paid_at=now,
        policy_number=_policy_number(payload.insurer, number),
        issued_at=now,
        created_at=now,
        updated_at=now,
        travellers=_travellers(payload.travellers),
    )
    db.add(row)
    _log(db, row, "event", f"Bought on the website: {payload.insurer} {payload.plan_name}")
    _log(db, row, "event", f"Payment of ₹{row.total_premium:,.2f} received by {payload.payment_method}")
    _log(db, row, "event", f"Policy {row.policy_number} issued")
    db.commit()
    db.refresh(row)
    return row


def list_for_customer(db: Session, *, customer_id: int, email: str) -> list[InsuranceEnquiry]:
    """The signed-in customer's policies: rows linked to the account, or bought
    with the account's email before signing in."""
    stmt = (
        select(InsuranceEnquiry)
        .where(or_(InsuranceEnquiry.customer_id == customer_id,
                   func.lower(InsuranceEnquiry.email) == email.strip().lower()))
        .order_by(InsuranceEnquiry.created_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


# ---------------------------------------------------------------------------
# Admin desk
# ---------------------------------------------------------------------------
def get(db: Session, enquiry_id: int) -> InsuranceEnquiry:
    row = db.execute(
        select(InsuranceEnquiry)
        .where(InsuranceEnquiry.id == enquiry_id)
        .options(selectinload(InsuranceEnquiry.travellers),
                 selectinload(InsuranceEnquiry.quotes),
                 selectinload(InsuranceEnquiry.activity))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(http.HTTP_404_NOT_FOUND, "No such insurance enquiry.")
    return row


def list_enquiries(db: Session, *, status: str | None, search: str | None,
                   page: int, page_size: int) -> tuple[list[InsuranceEnquiry], int]:
    stmt = select(InsuranceEnquiry)
    if status:
        stmt = stmt.where(InsuranceEnquiry.status == status)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(
            InsuranceEnquiry.enquiry_reference.ilike(like),
            InsuranceEnquiry.booking_reference.ilike(like),
            InsuranceEnquiry.customer_name.ilike(like),
            InsuranceEnquiry.email.ilike(like),
            InsuranceEnquiry.mobile_number.ilike(like),
            InsuranceEnquiry.destination.ilike(like),
            InsuranceEnquiry.policy_number.ilike(like),
        ))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(InsuranceEnquiry.created_at.desc(), InsuranceEnquiry.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
        .options(selectinload(InsuranceEnquiry.quotes), selectinload(InsuranceEnquiry.activity))
    ).scalars().all()
    return list(rows), total


def counts(db: Session) -> dict:
    by_status = dict(db.execute(
        select(InsuranceEnquiry.status, func.count()).group_by(InsuranceEnquiry.status)
    ).all())
    now = _now()
    month_start = dt.datetime(now.year, now.month, 1, tzinfo=dt.timezone.utc)
    issued_month, premium_month = db.execute(
        select(func.count(), func.coalesce(func.sum(InsuranceEnquiry.total_premium), 0))
        .where(InsuranceEnquiry.status == "ISSUED", InsuranceEnquiry.issued_at >= month_start)
    ).one()
    return {
        "total": sum(by_status.values()),
        "new": by_status.get("NEW", 0),
        "quoted": by_status.get("QUOTED", 0),
        "paid": by_status.get("PAID", 0),
        "issued": by_status.get("ISSUED", 0),
        "cancelled": by_status.get("CANCELLED", 0),
        "issued_this_month": issued_month,
        "premium_this_month": _money(Decimal(premium_month)),
    }


_SOURCE_NAMES = {"website": "Website", "phone": "Phone", "whatsapp": "WhatsApp",
                 "walk_in": "Walk-in", "email": "Email"}


def dashboard(db: Session, *, days: int | None) -> s.Dashboard:
    """Figures for Travel Insurance → Dashboard.

    The pipeline counts and alerts are always current; enquiries, premium,
    policies, sources, destinations and insurers cover the last ``days`` days
    (all time when ``days`` is None)."""
    E = InsuranceEnquiry
    now = _now()
    today = now.date()
    since = now - dt.timedelta(days=days) if days else None

    def in_period(col):
        return col >= since if since is not None else true()

    c = counts(db)
    quoted_amount = db.scalar(
        select(func.coalesce(func.sum(E.total_premium), 0)).where(E.status == "QUOTED")) or 0
    enquiries = db.scalar(select(func.count()).select_from(E).where(in_period(E.created_at))) or 0
    sold = (E.status.in_(("PAID", "ISSUED")), E.paid_at.is_not(None), in_period(E.paid_at))
    premium = db.scalar(select(func.coalesce(func.sum(E.total_premium), 0)).where(*sold)) or 0
    issued = db.scalar(select(func.count()).select_from(E).where(
        E.status == "ISSUED", E.issued_at.is_not(None), in_period(E.issued_at))) or 0
    starting = db.scalar(select(func.count()).select_from(E).where(
        E.status == "ISSUED", E.start_date >= today, E.start_date <= today + dt.timedelta(days=7))) or 0

    # Alerts: what the desk should look at now.
    new_waiting = db.scalar(select(func.count()).select_from(E).where(
        E.status == "NEW", E.created_at <= now - dt.timedelta(hours=24))) or 0
    latest_quote = (select(InsuranceQuote.enquiry_id, func.max(InsuranceQuote.id).label("qid"))
                    .group_by(InsuranceQuote.enquiry_id).subquery())
    expiring = db.scalar(
        select(func.count()).select_from(E)
        .join(latest_quote, latest_quote.c.enquiry_id == E.id)
        .join(InsuranceQuote, InsuranceQuote.id == latest_quote.c.qid)
        .where(E.status == "QUOTED", InsuranceQuote.valid_until.is_not(None),
               InsuranceQuote.valid_until <= today + dt.timedelta(days=2))) or 0
    latest_msg = (select(InsuranceActivity.enquiry_id, func.max(InsuranceActivity.id).label("aid"))
                  .where(InsuranceActivity.kind.in_(("message_in", "message_out")))
                  .group_by(InsuranceActivity.enquiry_id).subquery())
    unanswered = db.scalar(
        select(func.count()).select_from(latest_msg)
        .join(InsuranceActivity, InsuranceActivity.id == latest_msg.c.aid)
        .join(E, E.id == latest_msg.c.enquiry_id)
        .where(InsuranceActivity.kind == "message_in", E.status != "CANCELLED")) or 0

    def plural(n: int, one: str, many: str) -> str:
        return f"{n} {one if n == 1 else many}"

    alerts = [a for a in (
        s.DashboardAlert(key="new_waiting", count=new_waiting, screen="enquiries", status="NEW",
                         text=f"{plural(new_waiting, 'new enquiry has', 'new enquiries have')} waited over 24 hours for a quote"),
        s.DashboardAlert(key="quote_expiring", count=expiring, screen="quotations",
                         text=f"{plural(expiring, 'quote expires', 'quotes expire')} within 2 days, unpaid"),
        s.DashboardAlert(key="policy_pending", count=c["paid"], screen="policies",
                         text=f"{plural(c['paid'], 'customer has', 'customers have')} paid and {'is' if c['paid'] == 1 else 'are'} waiting for the policy"),
        s.DashboardAlert(key="unanswered", count=unanswered, screen="messages",
                         text=f"{plural(unanswered, 'customer message is', 'customer messages are')} waiting for a reply"),
        s.DashboardAlert(key="starting_soon", count=starting, screen="policies",
                         text=f"{plural(starting, 'insured trip starts', 'insured trips start')} in the next 7 days"),
    ) if a.count]

    def grouped(col, *where, amount: bool = False, limit: int | None = None) -> list[s.NameCount]:
        stmt = (select(col, func.count(), func.coalesce(func.sum(E.total_premium), 0))
                .where(col.is_not(None), *where).group_by(col)
                .order_by(func.count().desc(), col))
        if limit:
            stmt = stmt.limit(limit)
        return [s.NameCount(name=str(n), count=k, amount=_money(Decimal(a)) if amount else Decimal("0"))
                for n, k, a in db.execute(stmt).all()]

    by_source = [s.NameCount(name=_SOURCE_NAMES.get(r.name, r.name), count=r.count)
                 for r in grouped(E.source, in_period(E.created_at))]
    top_dest = grouped(E.destination, in_period(E.created_at), limit=5)
    top_ins = grouped(E.insurer, *sold, amount=True, limit=5)

    recent = db.execute(
        select(E).order_by(E.created_at.desc(), E.id.desc()).limit(6)
        .options(selectinload(E.quotes), selectinload(E.activity))
    ).scalars().all()

    return s.Dashboard(
        period_days=days, counts=s.EnquiryCounts(**c), quoted_amount=_money(Decimal(quoted_amount)),
        enquiries_in_period=enquiries, premium_collected=_money(Decimal(premium)),
        policies_issued=issued, starting_soon=starting, alerts=alerts,
        by_source=by_source, top_destinations=top_dest, top_insurers=top_ins,
        recent=items(db, list(recent)),
    )


# ---------------------------------------------------------------------------
# Insurers & Plans catalogue
# ---------------------------------------------------------------------------
def _plans_stmt():
    return select(InsurancePlan).order_by(InsurancePlan.sort_order, InsurancePlan.insurer, InsurancePlan.name)


def website_plans(db: Session) -> list[InsurancePlan]:
    """The plans the website lists: active and marked for the website."""
    return list(db.execute(
        _plans_stmt().where(InsurancePlan.is_active.is_(True), InsurancePlan.on_website.is_(True))
    ).scalars().all())


def list_plans(db: Session) -> list[s.PlanOut]:
    rows = db.execute(_plans_stmt()).scalars().all()
    sold = {(i, n): k for i, n, k in db.execute(
        select(InsuranceEnquiry.insurer, InsuranceEnquiry.plan_name, func.count())
        .where(InsuranceEnquiry.status.in_(("PAID", "ISSUED")))
        .group_by(InsuranceEnquiry.insurer, InsuranceEnquiry.plan_name)
    ).all()}
    return [s.PlanOut.model_validate(r).model_copy(update={"sold": sold.get((r.insurer, r.name), 0)})
            for r in rows]


def _plan_out(db: Session, plan_id: int) -> s.PlanOut:
    return next(p for p in list_plans(db) if p.id == plan_id)


def get_plan(db: Session, plan_id: int) -> InsurancePlan:
    row = db.get(InsurancePlan, plan_id)
    if row is None:
        raise HTTPException(http.HTTP_404_NOT_FOUND, "No such plan.")
    return row


def _plan_clash(db: Session, *, code: str | None, insurer: str, name: str, exclude: int | None) -> None:
    clauses = [(func.lower(InsurancePlan.insurer) == insurer.lower()) & (func.lower(InsurancePlan.name) == name.lower())]
    if code:
        clauses.append(InsurancePlan.code == code)
    stmt = select(InsurancePlan).where(or_(*clauses))
    if exclude is not None:
        stmt = stmt.where(InsurancePlan.id != exclude)
    clash = db.execute(stmt).scalars().first()
    if clash is not None:
        what = "code" if code and clash.code == code else "name for this insurer"
        raise HTTPException(http.HTTP_409_CONFLICT, f"Another plan already uses this {what}.")


def create_plan(db: Session, payload: s.PlanIn) -> s.PlanOut:
    _plan_clash(db, code=payload.code, insurer=payload.insurer, name=payload.name, exclude=None)
    now = _now()
    row = InsurancePlan(**payload.model_dump(), created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    return _plan_out(db, row.id)


def update_plan(db: Session, row: InsurancePlan, payload: s.PlanUpdate) -> s.PlanOut:
    fields = payload.model_dump(exclude_unset=True)
    for required in ("insurer", "name", "sum_insured_usd", "base_price", "per_day_price",
                     "student_only", "on_website", "is_active", "sort_order"):
        if required in fields and fields[required] is None:
            raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, f"{required.replace('_', ' ').capitalize()} cannot be empty.")
    if "insurer" in fields or "name" in fields:
        _plan_clash(db, code=None, insurer=fields.get("insurer", row.insurer),
                    name=fields.get("name", row.name), exclude=row.id)
    for k, v in fields.items():
        setattr(row, k, v)
    row.updated_at = _now()
    db.commit()
    return _plan_out(db, row.id)


def create_by_desk(db: Session, payload: s.AdminEnquiryCreate, admin: User) -> InsuranceEnquiry:
    number = _next_number(db)
    now = _now()
    data = payload.model_dump(exclude={"travellers", "mobile"})
    row = InsuranceEnquiry(
        enquiry_reference=f"INS-{number:04d}",
        mobile_number=payload.mobile,
        status="NEW",
        assigned_admin_id=admin.user_id,
        created_at=now,
        updated_at=now,
        travellers=_travellers(payload.travellers),
        **{**data, "email": str(payload.email),
           "number_of_travellers": max(payload.number_of_travellers, len(payload.travellers) or 1)},
    )
    db.add(row)
    _log(db, row, "event", f"Enquiry created by {admin.full_name} ({payload.source.replace('_', ' ')})",
         admin=admin)
    db.commit()
    return get(db, row.id)


def add_quote(db: Session, row: InsuranceEnquiry, payload: s.QuoteCreate, admin: User) -> InsuranceEnquiry:
    _guard(row, "quote")
    premium, discount = _money(payload.premium), _money(payload.discount)
    gst = _money((premium - discount) * GST_RATE)
    total = premium - discount + gst
    row.quotes.append(InsuranceQuote(
        insurer=payload.insurer, plan_name=payload.plan_name, sum_insured=payload.sum_insured,
        premium=premium, discount=discount, gst=gst, total=total,
        valid_until=payload.valid_until or (dt.date.today() + dt.timedelta(days=7)),
        note=payload.note, channels=list(payload.channels),
        sent_by_admin_id=admin.user_id, created_at=_now(),
    ))
    was = row.status
    row.status = "QUOTED"
    row.insurer, row.plan_name, row.sum_insured = payload.insurer, payload.plan_name, payload.sum_insured
    row.base_premium, row.discount, row.gst, row.total_premium = premium, discount, gst, total
    if row.assigned_admin_id is None:
        row.assigned_admin_id = admin.user_id
    word = "Revised quote" if was == "QUOTED" else "Quote"
    _log(db, row, "event",
         f"{word} ready: {payload.insurer} {payload.plan_name}, ₹{total:,.2f}, "
         f"for {', '.join(payload.channels)}", admin=admin)
    db.commit()
    row = get(db, row.id)
    quote = row.quotes[-1]
    _deliver(db, row, admin, payload.channels, f"{word.lower()} {quote.insurer} {quote.plan_name}",
             lambda: insurance_mail.send_quotation(row, quote))
    return get(db, row.id)


def record_payment(db: Session, row: InsuranceEnquiry, payload: s.PaymentRecord, admin: User) -> InsuranceEnquiry:
    _guard(row, "payment")
    row.status = "PAID"
    row.payment_method, row.payment_reference, row.paid_at = payload.method, payload.reference, _now()
    _log(db, row, "event",
         f"Payment of ₹{row.total_premium:,.2f} recorded ({payload.method.replace('_', ' ')}, "
         f"ref {payload.reference})", admin=admin)
    db.commit()
    return get(db, row.id)


def issue_policy(db: Session, row: InsuranceEnquiry, *, policy_number: str, file: UploadFile,
                 admin: User) -> InsuranceEnquiry:
    _guard(row, "issue")
    policy_number = (policy_number or "").strip()
    if not 8 <= len(policy_number) <= 60:
        raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Policy number must be 8 to 60 characters.")
    if (file.content_type or "").split(";")[0].strip().lower() != "application/pdf":
        raise HTTPException(http.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload the policy as a PDF.")
    stored = document_service.store_upload(file, prefix=f"insurance/{row.id}")
    row.status, row.policy_number, row.issued_at = "ISSUED", policy_number, _now()
    _log(db, row, "document", "Policy document uploaded", admin=admin, channel="policy",
         file_path=stored.relative_path, file_name=stored.display_filename)
    _log(db, row, "event", f"Policy {policy_number} issued", admin=admin)
    db.commit()
    row = get(db, row.id)

    def send() -> bool:
        chunks, filename = policy_pdf(row)
        return insurance_mail.send_policy(row, b"".join(chunks), filename)
    _deliver(db, row, admin, ["email"], f"policy {policy_number} with the PDF attached", send)
    return get(db, row.id)


def cancel(db: Session, row: InsuranceEnquiry, payload: s.CancelRequest, admin: User) -> InsuranceEnquiry:
    _guard(row, "cancel")
    was = row.status
    row.status, row.cancelled_at, row.cancel_reason = "CANCELLED", _now(), payload.reason
    what = "Policy" if was == "ISSUED" else "Enquiry"
    _log(db, row, "event", f"{what} cancelled: {payload.reason}", admin=admin)
    db.commit()
    return get(db, row.id)


def email_purchase(bind, enquiry_id: int) -> None:
    """Emails a website buyer their confirmation with the policy PDF attached,
    then records the outcome on the enquiry's timeline.

    Runs as a background task after the checkout response, so the buyer never
    waits on the mail server; it opens its own session on ``bind`` because the
    request's session is closed by then. Never raises."""
    from sqlalchemy.orm import Session as _Session
    try:
        with _Session(bind=bind) as db:
            row = get(db, enquiry_id)
            try:
                chunks, filename = policy_pdf(row)
                ok = insurance_mail.send_purchase(row, b"".join(chunks), filename,
                                                  specimen=insurance_pdf.is_specimen(row))
            except Exception:  # noqa: BLE001 — a delivery problem must not surface
                logger.exception("Purchase email for %s failed.", row.enquiry_reference)
                ok = False
            _log(db, row, "event", insurance_mail.outcome(ok, "purchase confirmation with the policy PDF", row.email),
                 channel="email")
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("Could not record the purchase email for enquiry %s.", enquiry_id)


def add_message(db: Session, row: InsuranceEnquiry, payload: s.MessageCreate, admin: User) -> InsuranceEnquiry:
    """Logs the message on the timeline. An outgoing email-channel message is
    also emailed to the customer; WhatsApp/SMS have no provider yet, so the
    timeline says it was not sent. A customer's reply (direction "in") is
    only recorded."""
    kind = "message_out" if payload.direction == "out" else "message_in"
    _log(db, row, kind, payload.body, admin=admin, channel=payload.channel)
    db.commit()
    if payload.direction == "out":
        row = get(db, row.id)
        _deliver(db, row, admin, [payload.channel], "message", lambda: insurance_mail.send_message(row, payload.body))
    return get(db, row.id)


def _deliver(db: Session, row: InsuranceEnquiry, admin: User, channels, what: str, send_email) -> None:
    """Sends to the customer on each channel and writes the real outcome on the
    timeline. Runs after the action itself is committed, so a mail problem
    never undoes a quote, message or issued policy."""
    for channel in dict.fromkeys(channels):
        if channel == "email":
            try:
                ok = bool(send_email())
            except Exception:  # noqa: BLE001 — a delivery problem must not fail the action
                logger.exception("Insurance email for %s failed.", row.enquiry_reference)
                ok = False
            body = insurance_mail.outcome(ok, what, row.email)
        else:
            body = insurance_mail.not_connected(channel, what)
        _log(db, row, "event", body, admin=admin, channel=channel)
    db.commit()


def update(db: Session, row: InsuranceEnquiry, payload: s.EnquiryUpdate, admin: User) -> InsuranceEnquiry:
    fields = payload.model_dump(exclude_unset=True)
    if "assigned_admin_id" in fields and fields["assigned_admin_id"] != row.assigned_admin_id:
        target = fields["assigned_admin_id"]
        if target is not None and db.get(User, target) is None:
            raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, "No such staff member.")
        row.assigned_admin_id = target
        name = db.get(User, target).full_name if target else "nobody"
        _log(db, row, "event", f"Assigned to {name}", admin=admin)
    if "admin_notes" in fields:
        row.admin_notes = fields["admin_notes"]
    db.commit()
    return get(db, row.id)


# ---------------------------------------------------------------------------
# Policy PDF
# ---------------------------------------------------------------------------
def download_token(row: InsuranceEnquiry) -> str:
    """Lets a buyer who was not signed in download their own policy PDF.

    An HMAC of the enquiry reference under the app's signing secret: it names
    no person, cannot be forged without the secret, and is handed only to the
    browser that completed the purchase (and to the signed-in owner)."""
    msg = f"insurance-pdf:{row.enquiry_reference}".encode()
    return hmac.new(settings.jwt_secret_key.encode(), msg, hashlib.sha256).hexdigest()[:40]


def token_ok(row: InsuranceEnquiry, token: str | None) -> bool:
    return bool(token) and hmac.compare_digest(download_token(row), token)


def get_by_reference(db: Session, reference: str) -> InsuranceEnquiry | None:
    return db.execute(
        select(InsuranceEnquiry).where(InsuranceEnquiry.enquiry_reference == reference)
        .options(selectinload(InsuranceEnquiry.travellers), selectinload(InsuranceEnquiry.activity))
    ).scalar_one_or_none()


def owned_by(row: InsuranceEnquiry, *, customer_id: int, email: str) -> bool:
    return row.customer_id == customer_id or row.email.strip().lower() == (email or "").strip().lower()


def policy_pdf(row: InsuranceEnquiry):
    """The policy PDF for an issued enquiry: the insurer's uploaded document
    when the desk attached one, otherwise the generated policy summary.
    Returns ``(chunks, filename)``."""
    if row.status != "ISSUED" or not row.policy_number:
        raise HTTPException(http.HTTP_409_CONFLICT, "The policy has not been issued yet.")
    base = row.policy_number.replace("/", "-")
    docs = [a for a in row.activity if a.kind == "document" and a.channel == "policy" and a.file_path]
    if docs:
        try:
            fh = storage.backend.open(storage.validate_key(docs[-1].file_path))
            return storage.iter_chunks(fh), f"{base}.pdf"
        except (storage.DocumentBytesMissing, storage.InvalidDocumentKey):
            pass  # the file went missing: fall back to the summary rather than fail
    return iter([insurance_pdf.render(row)]), f"{base}-summary.pdf"


def document(row: InsuranceEnquiry, activity_id: int) -> InsuranceActivity:
    for a in row.activity:
        if a.id == activity_id and a.file_path:
            return a
    raise HTTPException(http.HTTP_404_NOT_FOUND, "No such document.")


# ---------------------------------------------------------------------------
# Serialising
# ---------------------------------------------------------------------------
def _names(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.user_id, User.full_name).where(User.user_id.in_(ids))).all())


_COMPUTED = {"assigned_admin_name", "quote_valid_until", "quote_sent_at", "last_message",
             "message_count", "policy_document_id"}


def _item(row: InsuranceEnquiry, names: dict[int, str]) -> dict:
    data = {f: getattr(row, f) for f in s.EnquiryItem.model_fields.keys() - _COMPUTED}
    data["assigned_admin_name"] = names.get(row.assigned_admin_id)
    if row.quotes:
        latest = row.quotes[-1]
        data["quote_valid_until"], data["quote_sent_at"] = latest.valid_until, latest.created_at
    messages = [a for a in row.activity if a.kind in ("message_in", "message_out")]
    data["message_count"] = len(messages)
    if messages:
        m = messages[-1]
        data["last_message"] = s.MessagePreview(kind=m.kind, body=m.body, channel=m.channel, created_at=m.created_at)
    docs = [a for a in row.activity if a.kind == "document" and a.channel == "policy" and a.file_path]
    data["policy_document_id"] = docs[-1].id if docs else None
    return data


def items(db: Session, rows: list[InsuranceEnquiry]) -> list[s.EnquiryItem]:
    names = _names(db, {r.assigned_admin_id for r in rows})
    return [s.EnquiryItem(**_item(r, names)) for r in rows]


def detail(db: Session, row: InsuranceEnquiry) -> s.EnquiryDetail:
    names = _names(db, {row.assigned_admin_id} | {a.actor_admin_id for a in row.activity})
    data = _item(row, names)
    for f in ("customer_note", "base_premium", "discount", "gst", "promo_code",
              "cancelled_at", "cancel_reason", "admin_notes"):
        data[f] = getattr(row, f)
    data["travellers"] = [s.TravellerOut.model_validate(t) for t in row.travellers]
    data["quotes"] = [s.QuoteOut.model_validate(q) for q in row.quotes]
    data["activity"] = [
        s.ActivityOut(id=a.id, kind=a.kind, body=a.body, channel=a.channel, file_name=a.file_name,
                      has_file=bool(a.file_path), actor_name=names.get(a.actor_admin_id),
                      created_at=a.created_at)
        for a in row.activity
    ]
    return s.EnquiryDetail(**data)
