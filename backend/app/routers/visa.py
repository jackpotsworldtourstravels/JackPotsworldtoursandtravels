"""Visa Service — public enquiry/tracking endpoints and the admin visa desk.

A MANUAL service: no government or third-party visa API is called, and no
endpoint here approves a visa. Business rules live in app.services.visa_service.

Public (no session):
  GET  /api/visa/catalogue                         active destinations, visa types, document kinds
  POST /api/visa/enquiries                         multipart: payload (JSON) + files[] + file_docs[]
  POST /api/visa/track                             {reference, email} → status, timeline, documents
  POST /api/visa/track/upload                      multipart: reference, email, doc, file
  GET  /api/visa/destinations/{slug}/photo         an uploaded destination photo

Admin (b2c.visa.view to read, b2c.visa.manage to change; super admin holds both):
  /api/admin/visa/...                              see each route
"""

import json
import logging
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.auth.rate_limit import limiter
from app.auth.rbac import P, require_scope
from app.config import settings
from app.database.session import get_db
from app.models_v2 import User
from app.routers.documents import _attachment
from app.schemas import visa as s
from app.services import activity_service, email_service, storage, visa_service as svc

log = logging.getLogger(__name__)
router = APIRouter(tags=["visa"])

VIEW = require_scope(P.B2C_VISA_VIEW, P.B2C_VISA_MANAGE)
MANAGE = require_scope(P.B2C_VISA_MANAGE)


def _site() -> str:
    return (settings.frontend_base_url or "").rstrip("/")


def _track_link(reference: str) -> str:
    return f"{_site()}/visa?track={reference}"


def _bg(fn, *args, **kwargs):
    """Run an email send after the response; a failure is logged, never raised."""
    def run():
        try:
            fn(*args, **kwargs)
        except Exception:  # noqa: BLE001 — no caller is left to see it
            log.exception("visa: background email failed")
    return run


def _audit(db: Session, actor: User, action: str, reference: str, description: str, details: dict | None = None):
    try:
        activity_service.log_activity(
            db, actor.user_id, action, activity_type="Update", module="Visa",
            description=f"{reference}: {description}", details={"reference": reference, **(details or {})},
        )
    except Exception:  # noqa: BLE001 — the change itself is committed; the log is secondary
        db.rollback()
        log.exception("visa: activity log failed")


# ====================================================================== public
@router.get("/api/visa/catalogue", summary="Visa catalogue (public)",
            description="Active destinations and visa types, and every document kind. No session needed.")
def public_catalogue(db: Session = Depends(get_db)):
    return svc.catalogue(db, include_inactive=False)


@router.post("/api/visa/enquiries", status_code=status.HTTP_201_CREATED, summary="Submit a visa enquiry",
             description=("Public, multipart. `payload` is the form as JSON; each file goes in `files` with its "
                          "document code at the same position in `file_docs`. Stores the enquiry and its files "
                          "and returns the reference. The visa desk is emailed as a courtesy."))
@limiter.limit("5/minute")
def submit_enquiry(
    request: Request,
    background: BackgroundTasks,
    payload: str = Form(..., max_length=20000),
    files: list[UploadFile] = File(default=[]),
    file_docs: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
):
    try:
        body = s.VisaEnquiryCreate.model_validate(json.loads(payload))
    except (ValueError, ValidationError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else "The form could not be read."
        raise HTTPException(422, msg.replace("Value error, ", ""))
    if len(files) != len(file_docs):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Each file needs its document code.")
    if len(files) > 20:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Too many files.")
    e = svc.create_enquiry(db, body, list(zip(file_docs, files)))
    background.add_task(_bg(
        email_service.send_visa_desk_alert,
        f"New Visa Enquiry – {e.destination_name} – {e.reference}",
        f"New visa enquiry — {e.reference}",
        [("Destination", e.destination_name), ("Visa type", e.visa_type_name),
         ("Travellers", str(e.travellers)),
         ("Travel dates", f"{e.arrival_date:%d %b %Y} – {e.departure_date:%d %b %Y}"),
         ("Applicant", e.full_name), ("Email", e.email), ("Mobile", e.mobile),
         ("Documents attached", str(len(e.documents)))],
        reply_to=e.email, admin_link=f"{_site()}/admin/",
    ))
    return {"reference": e.reference, "persisted": True, "submitted_at": svc._iso(e.created_at),
            "status": e.status}


@router.post("/api/visa/track", summary="Track a visa enquiry",
             description="Public. Reference and the email used on the enquiry → status, timeline and documents.")
@limiter.limit("10/minute")
def track(request: Request, body: s.VisaTrackRequest, db: Session = Depends(get_db)):
    return svc.customer_view(db, svc.find_for_customer(db, body.reference, str(body.email)))


@router.post("/api/visa/track/upload", summary="Upload a requested visa document",
             description="Public, multipart. Only a document the visa desk has asked for (or asked to re-upload).")
@limiter.limit("10/minute")
def track_upload(
    request: Request,
    background: BackgroundTasks,
    reference: str = Form(..., max_length=24),
    email: str = Form(..., max_length=160),
    doc: str = Form(..., max_length=40),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    e = svc.find_for_customer(db, reference, email)
    name, cleared = svc.customer_upload(db, e, doc, file)
    background.add_task(_bg(
        email_service.send_visa_desk_alert,
        f"Visa document uploaded – {e.reference}",
        f"Customer uploaded a document — {e.reference}",
        [("Applicant", e.full_name), ("Document", name),
         ("Enquiry status", svc.STATUS_LABELS.get(e.status, e.status)),
         ("All requested documents in", "Yes" if cleared else "Not yet")],
        reply_to=e.email, admin_link=f"{_site()}/admin/",
    ))
    return svc.customer_view(db, e)


@router.post("/api/visa/callbacks", status_code=status.HTTP_201_CREATED, summary="Request a call from a visa expert",
             description="Public. The \"Talk to an expert\" popup: country (catalogue slug or `other`), full name and "
                         "a 10-digit Indian mobile. Stored for Admin → Visa Support; the visa desk is emailed.")
@limiter.limit("5/minute")
def request_callback(request: Request, body: s.VisaCallbackCreate, background: BackgroundTasks,
                     db: Session = Depends(get_db)):
    c = svc.create_callback(db, body)
    background.add_task(_bg(
        email_service.send_visa_desk_alert,
        f"Visa call-back request – {c.country_name} – {c.reference}",
        f"Call-back requested — {c.reference}",
        [("Country", c.country_name), ("Name", c.full_name), ("Mobile", "+91 " + c.mobile),
         ("Source", "Talk to an expert (Visa page)")],
        reply_to=None, admin_link=f"{_site()}/admin/",
    ))
    return {"reference": c.reference, "persisted": True}


@router.get("/api/visa/destinations/{slug}/photo", summary="Destination photo (uploaded)",
            response_class=StreamingResponse)
def destination_photo(slug: str, db: Session = Depends(get_db)):
    d = db.get(svc.VisaDestination, slug)
    if d is None or not d.photo_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    ext = d.photo_key.rsplit(".", 1)[-1].lower()
    media = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(ext)
    if media is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    try:
        fh = storage.backend.open(storage.validate_key(d.photo_key))
    except Exception:  # noqa: BLE001
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    return StreamingResponse(storage.iter_chunks(fh), media_type=media, headers={
        "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})


# ======================================================================= admin
A = "/api/admin/visa"


@router.get(f"{A}/catalogue", summary="Visa catalogue (admin, incl. hidden)")
def admin_catalogue(db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return svc.catalogue(db, include_inactive=True)


@router.get(f"{A}/staff", summary="Staff who can work visa enquiries")
def staff(db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return svc.list_staff(db)


@router.get(f"{A}/callbacks", summary="\"Talk to an expert\" call-back requests, newest first")
def list_callbacks(db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return svc.list_callbacks(db)


@router.get(f"{A}/callbacks/{{reference}}", summary="Call-back request detail with its history")
def callback_detail(reference: str, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return svc.callback_dict(svc.get_callback(db, reference), events=True)


@router.patch(f"{A}/callbacks/{{reference}}", summary="Update a call-back request (status, assignee, call note)")
def update_callback(reference: str, body: s.VisaCallbackUpdate, db: Session = Depends(get_db),
                    actor: User = Depends(MANAGE)):
    c = svc.get_callback(db, reference)
    changed = svc.update_callback(db, c, body, actor)
    _audit(db, actor, "visa_callback_update", c.reference, "updated " + ", ".join(changed),
           {"status": c.status, "assigned_admin_id": c.assigned_admin_id})
    return svc.callback_dict(c, events=True)


@router.get(f"{A}/enquiries", summary="All visa enquiries, newest first")
def list_enquiries(db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return svc.list_enquiries(db)


@router.get(f"{A}/enquiries/{{reference}}", summary="Visa enquiry detail")
def enquiry_detail(reference: str, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return svc.detail(db, svc.get_enquiry(db, reference))


@router.get(f"{A}/enquiries/{{reference}}/documents/{{doc}}/file", response_class=StreamingResponse,
            summary="Download an uploaded visa document")
def enquiry_document(reference: str, doc: str, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    fh, slot = svc.open_document(svc.get_enquiry(db, reference), doc)
    headers = {"Content-Disposition": _attachment(slot.original_filename or "document"),
               "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if slot.size_bytes:
        headers["Content-Length"] = str(slot.size_bytes)
    return StreamingResponse(storage.iter_chunks(fh), media_type=slot.content_type or "application/octet-stream",
                             headers=headers)


@router.post(f"{A}/enquiries/{{reference}}/status", summary="Record a status change")
def change_status(reference: str, body: s.VisaStatusChange, background: BackgroundTasks,
                  db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    e = svc.get_enquiry(db, reference)
    previous = svc.change_status(db, e, body, actor)
    _audit(db, actor, "visa_enquiry_status", e.reference, f"{previous} → {e.status}",
           {"from_status": previous, "to_status": e.status, "notified": body.notify})
    if body.notify:
        background.add_task(_bg(email_service.send_visa_customer_update, e.email, e.full_name, e.reference,
                                svc.STATUS_LABELS[e.status], body.note.strip() or svc.CUSTOMER_STATUS_TEXT[e.status],
                                _track_link(e.reference)))
    return svc.detail(db, svc.get_enquiry(db, reference))


@router.post(f"{A}/enquiries/{{reference}}/notes", summary="Add an internal note")
def add_note(reference: str, body: s.VisaNoteCreate, db: Session = Depends(get_db),
             actor: User = Depends(MANAGE)):
    e = svc.get_enquiry(db, reference)
    svc.add_note(db, e, body.text, actor)
    return svc.detail(db, svc.get_enquiry(db, reference))


@router.post(f"{A}/enquiries/{{reference}}/request-documents", summary="Ask the customer for documents")
def request_documents(reference: str, body: s.VisaDocumentRequest, background: BackgroundTasks,
                      db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    e = svc.get_enquiry(db, reference)
    names = svc.request_documents(db, e, body, actor)
    _audit(db, actor, "visa_enquiry_request_documents", e.reference, "Requested: " + ", ".join(names),
           {"docs": body.docs, "notified": body.notify})
    if body.notify:
        msg = "Please upload: " + ", ".join(names) + "." + (f"\n\n{body.message.strip()}" if body.message.strip() else "")
        background.add_task(_bg(email_service.send_visa_customer_update, e.email, e.full_name, e.reference,
                                "documents needed", msg, _track_link(e.reference)))
    return svc.detail(db, svc.get_enquiry(db, reference))


@router.post(f"{A}/enquiries/{{reference}}/documents/{{doc}}/state", summary="Verify a document or ask for a re-upload")
def document_state(reference: str, doc: str, body: s.VisaDocumentState, background: BackgroundTasks,
                   db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    e = svc.get_enquiry(db, reference)
    name = svc.set_document_state(db, e, doc, body, actor)
    _audit(db, actor, "visa_enquiry_document_state", e.reference, f"{name}: {body.state}", {"doc": doc})
    if body.state == "reupload" and body.notify:
        background.add_task(_bg(email_service.send_visa_customer_update, e.email, e.full_name, e.reference,
                                "please re-upload a document", f"{name}: {body.reason.strip()}",
                                _track_link(e.reference)))
    return svc.detail(db, svc.get_enquiry(db, reference))


@router.post(f"{A}/enquiries/{{reference}}/assign", summary="Assign the enquiry to a staff member")
def assign(reference: str, body: s.VisaAssign, db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    e = svc.get_enquiry(db, reference)
    label = svc.assign(db, e, body.admin_id, actor)
    _audit(db, actor, "visa_enquiry_assign", e.reference, label, {"admin_id": body.admin_id})
    return svc.detail(db, svc.get_enquiry(db, reference))


@router.patch(f"{A}/enquiries/{{reference}}", summary="Edit an enquiry's trip and contact details")
def edit(reference: str, body: s.VisaEnquiryEdit, db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    e = svc.get_enquiry(db, reference)
    changed = svc.edit_enquiry(db, e, body, actor)
    _audit(db, actor, "visa_enquiry_edit", e.reference, "Edited " + ", ".join(changed), {"reason": body.reason})
    return svc.detail(db, svc.get_enquiry(db, reference))


# ------------------------------------------------------------- catalogue edits
def _dest_out(db: Session, slug: str) -> dict:
    cat = svc.catalogue(db, include_inactive=True)
    return next(d for d in cat["destinations"] if d["slug"] == slug)


@router.post(f"{A}/destinations", status_code=status.HTTP_201_CREATED, summary="Add a destination")
def create_destination(body: s.VisaDestinationIn, db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    d = svc.create_destination(db, body)
    _audit(db, actor, "visa_destination_create", d.slug, "Destination added")
    return _dest_out(db, d.slug)


@router.patch(f"{A}/destinations/{{slug}}", summary="Edit a destination (only the fields sent)")
def update_destination(slug: str, body: s.VisaDestinationPatch, db: Session = Depends(get_db),
                       actor: User = Depends(MANAGE)):
    svc.update_destination(db, slug, body)
    _audit(db, actor, "visa_destination_update", slug, "Destination edited",
           {"fields": sorted(body.model_dump(exclude_unset=True))})
    return _dest_out(db, slug)


@router.post(f"{A}/destinations/{{slug}}/photo", summary="Upload a destination photo")
def upload_destination_photo(slug: str, file: UploadFile = File(...), db: Session = Depends(get_db),
                             actor: User = Depends(MANAGE)):
    svc.set_destination_photo(db, slug, file)
    _audit(db, actor, "visa_destination_photo", slug, "Photo uploaded")
    return _dest_out(db, slug)


@router.delete(f"{A}/destinations/{{slug}}/photo", summary="Remove an uploaded destination photo")
def delete_destination_photo(slug: str, db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    svc.clear_destination_photo(db, slug)
    _audit(db, actor, "visa_destination_photo", slug, "Uploaded photo removed")
    return _dest_out(db, slug)


@router.post(f"{A}/types", status_code=status.HTTP_201_CREATED, summary="Add a visa type")
def create_type(body: s.VisaTypeIn, db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    t = svc.create_type(db, body)
    _audit(db, actor, "visa_type_create", t.code, f"Visa type added: {t.name}")
    return svc.type_dict(t)


@router.patch(f"{A}/types/{{code}}", summary="Edit a visa type (only the fields sent)")
def update_type(code: str, body: s.VisaTypePatch, db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    t = svc.update_type(db, code, body)
    _audit(db, actor, "visa_type_update", code, "Visa type edited",
           {"fields": sorted(body.model_dump(exclude_unset=True))})
    return svc.type_dict(t)


@router.put(f"{A}/types/{{code}}/requirements", summary="Replace a visa type's document requirements")
def save_requirements(code: str, body: s.VisaRequirementsIn, db: Session = Depends(get_db),
                      actor: User = Depends(MANAGE)):
    t = svc.save_requirements(db, code, body)
    _audit(db, actor, "visa_type_requirements", code, "Document requirements saved")
    return svc.type_dict(t)


@router.post(f"{A}/document-kinds", status_code=status.HTTP_201_CREATED, summary="Add a document kind")
def create_kind(body: s.VisaDocumentKindIn, db: Session = Depends(get_db), actor: User = Depends(MANAGE)):
    k = svc.save_document_kind(db, body)
    _audit(db, actor, "visa_document_kind_save", k.code, f"Document kind added: {k.name}")
    return svc.kind_dict(k)


@router.put(f"{A}/document-kinds/{{code}}", summary="Edit a document kind")
def update_kind(code: str, body: s.VisaDocumentKindIn, db: Session = Depends(get_db),
                actor: User = Depends(MANAGE)):
    k = svc.save_document_kind(db, body, code=code)
    _audit(db, actor, "visa_document_kind_save", k.code, f"Document kind edited: {k.name}")
    return svc.kind_dict(k)
