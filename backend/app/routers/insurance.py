"""Travel Insurance — the website checkout and the admin Travel Insurance desk.

Customer side:
  POST /api/customer/insurance/purchases   public; signed-in customers are linked
  GET  /api/customer/insurance/policies    the signed-in customer's policies
  GET  /api/customer/insurance/policies/{reference}/pdf
                                           policy PDF: the owner signed in, or ?token=

Admin side: reads need ``b2c.insurance.view`` or ``b2c.insurance.manage``, every change
needs ``b2c.insurance.manage``. Like every ``b2c.*`` scope these are granted to
each admin explicitly (Super Admin → B2C Access); a super admin holds them all:
  GET   /api/admin/insurance/enquiries            list, filter, search
  GET   /api/admin/insurance/counts               KPI cards
  GET   /api/admin/insurance/dashboard?days=30    Dashboard: pipeline, alerts, sources, top lists
  GET   /api/admin/insurance/plans                Insurers & Plans catalogue
  POST  /api/admin/insurance/plans                add a plan
  PATCH /api/admin/insurance/plans/{id}           edit, or show/hide on the website
Public:
  GET   /api/insurance/plans                      the plans the website lists
  POST  /api/admin/insurance/enquiries            desk-created enquiry
  GET   /api/admin/insurance/enquiries/{id}       detail + travellers, quotes, timeline
  PATCH /api/admin/insurance/enquiries/{id}       assignment, internal notes
  POST  .../{id}/quotes | payment | issue | cancel | messages
  GET   .../{id}/documents/{activity_id}          download an uploaded document
  GET   .../{id}/policy-pdf                       the insurer's PDF, else the generated summary

See `app.services.insurance_service` for the status flow.
"""
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer, get_current_customer_optional
from app.auth.rate_limit import limiter
from app.auth.rbac import P, require_scope
from app.database.session import get_db
from app.models_customer import Customer
from app.models_v2 import User
from app.schemas import insurance as s
from app.schemas.pagination import Page
from app.services import activity_service, insurance_service as svc, storage

router = APIRouter(tags=["travel-insurance"])

ADMIN = "/api/admin/insurance"
_view = require_scope(P.B2C_INSURANCE_VIEW, P.B2C_INSURANCE_MANAGE)
_manage = require_scope(P.B2C_INSURANCE_MANAGE)


# ---------------------------------------------------------------------------
# Customer
# ---------------------------------------------------------------------------
@router.post(
    "/api/customer/insurance/purchases",
    response_model=s.PurchaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Buy a travel insurance plan",
    description=(
        "Public. Called by the website once payment succeeds (a demo payment until the "
        "gateway is connected). Stores the purchase and returns the booking reference and "
        "policy number. A signed-in customer's purchase is linked to their account. A "
        "confirmation email with the policy PDF attached is sent after the response."
    ),
)
@limiter.limit("10/minute")
def create_purchase(
    request: Request,
    payload: s.PurchaseCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    customer: Customer | None = Depends(get_current_customer_optional),
):
    row = svc.create_purchase(db, payload, customer_id=customer.customer_id if customer else None)
    background.add_task(svc.email_purchase, db.get_bind(), row.id)
    return s.PurchaseResponse(
        enquiry_reference=row.enquiry_reference, booking_reference=row.booking_reference,
        policy_number=row.policy_number, payment_reference=row.payment_reference, status=row.status,
        download_token=svc.download_token(row),
    )


@router.get(
    "/api/customer/insurance/policies",
    response_model=list[s.CustomerPolicy],
    summary="My travel insurance policies",
)
def my_policies(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    rows = svc.list_for_customer(db, customer_id=customer.customer_id, email=customer.email)
    return [s.CustomerPolicy.model_validate(r, from_attributes=True) for r in rows]


def _pdf_response(row) -> StreamingResponse:
    chunks, filename = svc.policy_pdf(row)
    return StreamingResponse(chunks, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
    })


@router.get(
    "/api/customer/insurance/policies/{reference}/pdf",
    summary="Download my policy PDF",
    description=(
        "The insurer's policy document when the desk uploaded one, otherwise the policy summary. "
        "Allowed for the signed-in owner, or with the `token` the purchase response returned. "
        "Anything else is a 404, so a reference alone reveals nothing."
    ),
)
@limiter.limit("30/minute")
def customer_policy_pdf(
    request: Request,
    reference: str,
    token: str | None = Query(None, max_length=80),
    db: Session = Depends(get_db),
    customer: Customer | None = Depends(get_current_customer_optional),
):
    row = svc.get_by_reference(db, reference)
    allowed = row is not None and (
        svc.token_ok(row, token)
        or (customer is not None and svc.owned_by(row, customer_id=customer.customer_id, email=customer.email))
    )
    if not allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such policy.")
    return _pdf_response(row)


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------
def _audit(db: Session, request: Request, admin: User, enquiry_id: int, action: str) -> None:
    """Actor-attributed System Logs row. Content-light: never message text or files."""
    meta = activity_service.request_context(request)
    activity_service.log_activity(
        db, admin.user_id, f"Insurance enquiry: {action}", meta["ip_address"],
        activity_type="Update", module=svc.AUDIT_MODULE,
        description=f"{admin.full_name}: {action} (insurance enquiry {enquiry_id})",
        reference_id=enquiry_id, browser=meta["browser"], device=meta["device"],
        merchant_id=getattr(admin, "merchant_id", None), details={"action": action},
    )


@router.get(f"{ADMIN}/enquiries", response_model=Page[s.EnquiryItem], summary="List insurance enquiries")
def list_enquiries(
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = Query(None, max_length=120),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: User = Depends(_view),
):
    if status_filter and status_filter not in s.STATUSES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown status {status_filter!r}.")
    rows, total = svc.list_enquiries(db, status=status_filter, search=search, page=page, page_size=page_size)
    return Page.build(svc.items(db, rows), total, page, page_size)


@router.get(f"{ADMIN}/counts", response_model=s.EnquiryCounts, summary="Insurance desk KPIs")
def counts(db: Session = Depends(get_db), admin: User = Depends(_view)):
    return s.EnquiryCounts(**svc.counts(db))


@router.get(f"{ADMIN}/dashboard", response_model=s.Dashboard, summary="Travel Insurance dashboard")
def dashboard(
    days: int | None = Query(30, description="Period for enquiries, premium, sources, destinations and "
                                             "insurers: 7, 30 or 90 days; 0 for all time."),
    db: Session = Depends(get_db),
    admin: User = Depends(_view),
):
    if days not in (0, 7, 30, 90):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Period must be 7, 30, 90 or 0 (all time).")
    return svc.dashboard(db, days=days or None)


# ---- Insurers & Plans ------------------------------------------------------
@router.get("/api/insurance/plans", response_model=list[s.PublicPlan], summary="Plans on the website")
def public_plans(db: Session = Depends(get_db)):
    """Public. The active plans marked for the website, in display order."""
    return [s.PublicPlan.model_validate(p) for p in svc.website_plans(db)]


@router.get(f"{ADMIN}/plans", response_model=list[s.PlanOut], summary="Insurers & Plans catalogue")
def list_plans(db: Session = Depends(get_db), admin: User = Depends(_view)):
    return svc.list_plans(db)


@router.post(f"{ADMIN}/plans", response_model=s.PlanOut, status_code=status.HTTP_201_CREATED,
             summary="Add a plan")
def create_plan(payload: s.PlanIn, request: Request,
                db: Session = Depends(get_db), admin: User = Depends(_manage)):
    out = svc.create_plan(db, payload)
    _audit_plan(db, request, admin, out.id, f"added plan {out.insurer} {out.name}")
    return out


@router.patch(f"{ADMIN}/plans/{{plan_id}}", response_model=s.PlanOut,
              summary="Edit a plan, or show/hide it on the website")
def update_plan(plan_id: int, payload: s.PlanUpdate, request: Request,
                db: Session = Depends(get_db), admin: User = Depends(_manage)):
    out = svc.update_plan(db, svc.get_plan(db, plan_id), payload)
    _audit_plan(db, request, admin, plan_id,
                f"changed plan {out.insurer} {out.name}: " + ", ".join(sorted(payload.model_fields_set)))
    return out


def _audit_plan(db: Session, request: Request, admin: User, plan_id: int, action: str) -> None:
    meta = activity_service.request_context(request)
    activity_service.log_activity(
        db, admin.user_id, "Insurance plan updated", meta["ip_address"],
        activity_type="Update", module=svc.AUDIT_MODULE,
        description=f"{admin.full_name}: {action}",
        reference_id=plan_id, browser=meta["browser"], device=meta["device"],
        merchant_id=getattr(admin, "merchant_id", None), details={"action": action},
    )


# ---- Enquiries -------------------------------------------------------------
@router.post(f"{ADMIN}/enquiries", response_model=s.EnquiryDetail, status_code=status.HTTP_201_CREATED,
             summary="Create an enquiry taken by phone, WhatsApp, email or walk-in")
def create_enquiry(payload: s.AdminEnquiryCreate, request: Request,
                   db: Session = Depends(get_db), admin: User = Depends(_manage)):
    row = svc.create_by_desk(db, payload, admin)
    _audit(db, request, admin, row.id, "created")
    return svc.detail(db, row)


@router.get(f"{ADMIN}/enquiries/{{enquiry_id}}", response_model=s.EnquiryDetail, summary="Enquiry detail")
def get_enquiry(enquiry_id: int, db: Session = Depends(get_db), admin: User = Depends(_view)):
    return svc.detail(db, svc.get(db, enquiry_id))


@router.patch(f"{ADMIN}/enquiries/{{enquiry_id}}", response_model=s.EnquiryDetail,
              summary="Change assignment or internal notes")
def update_enquiry(enquiry_id: int, payload: s.EnquiryUpdate, request: Request,
                   db: Session = Depends(get_db), admin: User = Depends(_manage)):
    row = svc.update(db, svc.get(db, enquiry_id), payload, admin)
    _audit(db, request, admin, enquiry_id, "updated " + ", ".join(sorted(payload.model_fields_set)))
    return svc.detail(db, row)


@router.post(f"{ADMIN}/enquiries/{{enquiry_id}}/quotes", response_model=s.EnquiryDetail,
             summary="Send a quote (NEW or QUOTED → QUOTED)")
def send_quote(enquiry_id: int, payload: s.QuoteCreate, request: Request,
               db: Session = Depends(get_db), admin: User = Depends(_manage)):
    row = svc.add_quote(db, svc.get(db, enquiry_id), payload, admin)
    _audit(db, request, admin, enquiry_id, "quote sent")
    return svc.detail(db, row)


@router.post(f"{ADMIN}/enquiries/{{enquiry_id}}/payment", response_model=s.EnquiryDetail,
             summary="Record the customer's payment (QUOTED → PAID)")
def record_payment(enquiry_id: int, payload: s.PaymentRecord, request: Request,
                   db: Session = Depends(get_db), admin: User = Depends(_manage)):
    row = svc.record_payment(db, svc.get(db, enquiry_id), payload, admin)
    _audit(db, request, admin, enquiry_id, "payment recorded")
    return svc.detail(db, row)


@router.post(f"{ADMIN}/enquiries/{{enquiry_id}}/issue", response_model=s.EnquiryDetail,
             summary="Upload the policy PDF and issue (PAID → ISSUED)")
def issue_policy(
    enquiry_id: int,
    request: Request,
    policy_number: str = Form(..., max_length=60),
    file: UploadFile = File(..., description="The insurer's policy document, PDF"),
    db: Session = Depends(get_db),
    admin: User = Depends(_manage),
):
    row = svc.issue_policy(db, svc.get(db, enquiry_id), policy_number=policy_number, file=file, admin=admin)
    _audit(db, request, admin, enquiry_id, "policy issued")
    return svc.detail(db, row)


@router.post(f"{ADMIN}/enquiries/{{enquiry_id}}/cancel", response_model=s.EnquiryDetail,
             summary="Cancel an enquiry or policy")
def cancel(enquiry_id: int, payload: s.CancelRequest, request: Request,
           db: Session = Depends(get_db), admin: User = Depends(_manage)):
    row = svc.cancel(db, svc.get(db, enquiry_id), payload, admin)
    _audit(db, request, admin, enquiry_id, "cancelled")
    return svc.detail(db, row)


@router.post(f"{ADMIN}/enquiries/{{enquiry_id}}/messages", response_model=s.EnquiryDetail,
             summary="Log a message sent to, or received from, the customer")
def add_message(enquiry_id: int, payload: s.MessageCreate,
                db: Session = Depends(get_db), admin: User = Depends(_manage)):
    return svc.detail(db, svc.add_message(db, svc.get(db, enquiry_id), payload, admin))


@router.get(f"{ADMIN}/enquiries/{{enquiry_id}}/policy-pdf",
            summary="Download the policy PDF (uploaded insurer document, else the summary)")
def admin_policy_pdf(enquiry_id: int, db: Session = Depends(get_db), admin: User = Depends(_view)):
    return _pdf_response(svc.get(db, enquiry_id))


@router.get(f"{ADMIN}/enquiries/{{enquiry_id}}/documents/{{activity_id}}",
            summary="Download an uploaded document")
def download_document(enquiry_id: int, activity_id: int,
                      db: Session = Depends(get_db), admin: User = Depends(_view)):
    doc = svc.document(svc.get(db, enquiry_id), activity_id)
    try:
        fh = storage.backend.open(storage.validate_key(doc.file_path))
    except (storage.DocumentBytesMissing, storage.InvalidDocumentKey):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The file is no longer stored.")
    name = (doc.file_name or "document.pdf").replace('"', "")
    return StreamingResponse(
        storage.iter_chunks(fh), media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"',
                 "X-Content-Type-Options": "nosniff"},
    )
