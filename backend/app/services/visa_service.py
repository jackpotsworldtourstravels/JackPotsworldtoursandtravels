"""Visa Service — the manual visa enquiry desk.

WHAT THIS IS: customers send their details and documents from /visa; the visa
desk reviews them by hand in the Admin Portal. WHAT IT IS NOT: nothing here
calls a government or third-party visa API, and no status is ever set to
"approved"/"rejected" by code — those record the destination authority's
decision, entered by a person.

The one automatic transition is documents_pending → documents_received, made
when a customer's upload clears the last outstanding document request. It
records a fact (the files are in), never a decision.

Every dict returned here has the shape the frontend's VisaService has always
used (frontend/assets/js/visa-data.js), so the screens are unchanged.
"""
from __future__ import annotations

import datetime as dt
import logging
import random
import re
from typing import Iterable, Optional

from fastapi import HTTPException, UploadFile, status as http
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.auth.rbac import P, has_b2c_scope
from app.models_v2 import (
    User, UserRole, UserStatus,
    VisaCallback, VisaCallbackEvent, VisaDestination, VisaDocumentKind, VisaEnquiry, VisaEnquiryDocument,
    VisaEnquiryEvent, VisaType,
)
from app.schemas import visa as s
from app.services import document_service, storage

log = logging.getLogger(__name__)
#: India has no DST, so a fixed offset is exact (and needs no tzdata on Windows).
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")

STATUS_LABELS = {
    "new": "New", "under_review": "Under Review", "documents_pending": "Documents Pending",
    "documents_received": "Documents Received", "processing": "Processing",
    "approved": "Approved", "rejected": "Rejected", "cancelled": "Cancelled",
}
#: What the customer's tracking page says for each status.
CUSTOMER_STATUS_TEXT = {
    "new": "Received — waiting for our visa desk to review it.",
    "under_review": "Our visa desk is reviewing your details and documents.",
    "documents_pending": "We need some documents from you — see below.",
    "documents_received": "Your documents are in. Our visa desk is checking them.",
    "processing": "Your application is being processed.",
    "approved": "The visa has been granted by the destination authority.",
    "rejected": "The visa was refused by the destination authority.",
    "cancelled": "This enquiry was cancelled.",
}
OPEN_SLOT_STATES = ("requested", "reupload")
_EXT_FOR_TYPE = {"application/pdf": {"pdf"}, "image/jpeg": {"jpg", "jpeg"}, "image/png": {"png"}}


# ============================================================ small helpers
def _iso(ts: Optional[dt.datetime]) -> Optional[str]:
    if ts is None:
        return None
    if ts.tzinfo is None:          # SQLite in tests hands back naive UTC
        ts = ts.replace(tzinfo=dt.timezone.utc)
    return ts.astimezone(IST).isoformat(timespec="seconds")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def human_size(n: Optional[int]) -> str:
    if not n:
        return ""
    if n >= 1024 * 1024:
        return f"{n / 1048576:.1f} MB"
    return f"{max(1, round(n / 1024))} KB"


def _bad(msg: str, code: int = http.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=code, detail=msg)


def _photo_url(d: VisaDestination) -> tuple[Optional[str], Optional[str]]:
    if d.photo_key:
        v = int((d.updated_at or _now()).timestamp())
        u = f"/api/visa/destinations/{d.slug}/photo?v={v}"
        return u, u
    if d.image_slug:
        return (f"/assets/destinations/{d.image_slug}-480.webp", f"/assets/destinations/{d.image_slug}-1600.webp")
    return None, None


# ================================================================ catalogue
def destination_dict(d: VisaDestination, types: Iterable[VisaType]) -> dict:
    small, large = _photo_url(d)
    live = [t for t in types if t.destination_slug == d.slug and t.active]
    prices = [t.price_inr for t in live if t.price_inr]
    return {
        "slug": d.slug, "name": d.name, "short": d.short_name or d.name, "code": d.country_code,
        "region": d.region, "image": "upload" if d.photo_key else d.image_slug,
        "imageSmall": small, "imageLarge": large, "hasUploadedPhoto": bool(d.photo_key),
        "tagline": d.tagline, "intro": d.intro,
        "facts": {"processing": d.processing_note, "passport": d.passport_note},
        "trending": d.trending, "active": d.active, "order": d.sort_order,
        "visaTypeCount": len(live), "fromPrice": min(prices) if prices else None,
    }


def type_dict(t: VisaType) -> dict:
    return {
        "id": t.code, "dest": t.destination_slug, "name": t.name, "category": t.category,
        "duration": t.duration, "entry": t.entry, "stay": t.stay, "processing": t.processing,
        "price": t.price_inr, "tag": t.tag, "description": t.description,
        "requirements": list(t.requirements or []), "active": t.active,
    }


def kind_dict(k: VisaDocumentKind) -> dict:
    return {"code": k.code, "name": k.name, "help": k.help, "formats": list(k.formats or []), "maxMB": k.max_mb}


def catalogue(db: Session, *, include_inactive: bool) -> dict:
    dests = db.scalars(select(VisaDestination).order_by(VisaDestination.sort_order, VisaDestination.name)).all()
    types = db.scalars(select(VisaType).order_by(VisaType.sort_order, VisaType.code)).all()
    kinds = db.scalars(select(VisaDocumentKind).order_by(VisaDocumentKind.sort_order, VisaDocumentKind.code)).all()
    if not include_inactive:
        live = {d.slug for d in dests if d.active}
        dests = [d for d in dests if d.active]
        types = [t for t in types if t.active and t.destination_slug in live]
    return {
        "destinations": [destination_dict(d, types) for d in dests],
        "types": [type_dict(t) for t in types],
        "documents": [kind_dict(k) for k in kinds],
    }


def _kinds(db: Session) -> dict[str, VisaDocumentKind]:
    return {k.code: k for k in db.scalars(select(VisaDocumentKind)).all()}


def _get_dest(db: Session, slug: str) -> VisaDestination:
    d = db.get(VisaDestination, slug)
    if d is None:
        _bad("No such destination.", http.HTTP_404_NOT_FOUND)
    return d


def _get_type(db: Session, code: str) -> VisaType:
    t = db.get(VisaType, code)
    if t is None:
        _bad("No such visa type.", http.HTTP_404_NOT_FOUND)
    return t


def create_destination(db: Session, body: s.VisaDestinationIn) -> VisaDestination:
    if db.get(VisaDestination, body.slug) is not None:
        _bad("A destination with this URL slug already exists.", http.HTTP_409_CONFLICT)
    d = VisaDestination(
        slug=body.slug, name=body.name.strip(), short_name=_short(body.short, body.name),
        country_code=body.code, region=body.region, image_slug=None, tagline=body.tagline.strip(),
        intro=body.intro.strip(), processing_note=(body.facts.get("processing") or "").strip()[:60],
        passport_note=(body.facts.get("passport") or "").strip()[:60],
        trending=body.trending, active=body.active, sort_order=body.order,
    )
    db.add(d)
    db.commit()
    return d


def _short(short: Optional[str], name: str) -> Optional[str]:
    short = (short or "").strip()
    return short if short and short != name.strip() else None


def update_destination(db: Session, slug: str, body: s.VisaDestinationPatch) -> VisaDestination:
    d = _get_dest(db, slug)
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        d.name = data["name"].strip()
    if "short" in data:
        d.short_name = _short(data["short"], d.name)
    if "code" in data:
        if not re.fullmatch(r"[A-Za-z]{2}", data["code"]):
            _bad("Country code must be 2 letters.")
        d.country_code = data["code"].upper()
    for src, dst in (("region", "region"), ("order", "sort_order"), ("tagline", "tagline"),
                     ("intro", "intro"), ("trending", "trending"), ("active", "active")):
        if src in data and data[src] is not None:
            setattr(d, dst, data[src].strip() if isinstance(data[src], str) else data[src])
    if data.get("facts") is not None:
        d.processing_note = (data["facts"].get("processing") or "").strip()[:60]
        d.passport_note = (data["facts"].get("passport") or "").strip()[:60]
    db.commit()
    return d


_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}


def set_destination_photo(db: Session, slug: str, upload: UploadFile) -> VisaDestination:
    d = _get_dest(db, slug)
    declared = (upload.content_type or "").split(";")[0].strip().lower()
    if declared not in _PHOTO_TYPES:
        _bad("Upload a JPEG, PNG or WebP photo.", http.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
    stored = document_service.store_upload(upload, prefix=f"visa/destinations/{slug}")
    old = d.photo_key
    d.photo_key = stored.relative_path
    d.updated_at = _now()
    db.commit()
    if old:
        _discard(old)
    return d


def clear_destination_photo(db: Session, slug: str) -> VisaDestination:
    d = _get_dest(db, slug)
    old, d.photo_key = d.photo_key, None
    d.updated_at = _now()
    db.commit()
    if old:
        _discard(old)
    return d


def create_type(db: Session, body: s.VisaTypeIn) -> VisaType:
    _get_dest(db, body.dest)
    base = re.sub(r"[^a-z0-9]+", "-", f"{body.dest[:2]}-{body.name.lower()}").strip("-")[:30]
    code, n = base, 2
    while db.get(VisaType, code) is not None:
        code, n = f"{base[:27]}-{n}", n + 1
    basic = [{"doc": c, "mandatory": True, "enabled": True}
             for c in ("passport_front", "passport_back", "photo") if c in _kinds(db)]
    t = VisaType(
        code=code, destination_slug=body.dest, name=body.name.strip(), category=body.category,
        duration=body.duration.strip(), entry=body.entry, stay=body.stay.strip(),
        processing=body.processing.strip(), price_inr=body.price or None, tag=(body.tag or "").strip() or None,
        description=body.description.strip(), requirements=basic, active=body.active,
    )
    db.add(t)
    db.commit()
    return t


def update_type(db: Session, code: str, body: s.VisaTypePatch) -> VisaType:
    t = _get_type(db, code)
    data = body.model_dump(exclude_unset=True)
    for f in ("name", "category", "duration", "entry", "stay", "processing", "description", "active"):
        if f in data and data[f] is not None:
            setattr(t, f, data[f].strip() if isinstance(data[f], str) else data[f])
    if "tag" in data:
        t.tag = (data["tag"] or "").strip() or None
    if data.get("clear_price"):
        t.price_inr = None
    elif "price" in data:
        t.price_inr = data["price"] or None
    db.commit()
    return t


def save_requirements(db: Session, code: str, body: s.VisaRequirementsIn) -> VisaType:
    t = _get_type(db, code)
    kinds = _kinds(db)
    unknown = [r.doc for r in body.requirements if r.doc not in kinds]
    if unknown:
        _bad("Unknown document kind: " + ", ".join(unknown))
    t.requirements = [r.model_dump() for r in body.requirements]
    db.commit()
    return t


def save_document_kind(db: Session, body: s.VisaDocumentKindIn, *, code: Optional[str] = None) -> VisaDocumentKind:
    from app.config import settings
    if body.maxMB > settings.max_upload_mb:
        _bad(f"The server accepts files up to {settings.max_upload_mb} MB.")
    if code is None:
        base = re.sub(r"[^a-z0-9]+", "_", body.name.lower()).strip("_")[:30] or "document"
        code, n = base, 2
        while db.get(VisaDocumentKind, code) is not None:
            code, n = f"{base[:27]}_{n}", n + 1
        k = VisaDocumentKind(code=code, sort_order=99)
        db.add(k)
    else:
        k = db.get(VisaDocumentKind, code)
        if k is None:
            _bad("No such document kind.", http.HTTP_404_NOT_FOUND)
    k.name, k.help, k.formats, k.max_mb = body.name.strip(), body.help.strip(), list(body.formats), body.maxMB
    db.commit()
    return k


# ================================================================ enquiries
def _new_reference(db: Session) -> str:
    ymd = dt.datetime.now(IST).strftime("%y%m%d")
    for _ in range(20):
        ref = f"JPW-VISA-{ymd}-{random.randint(1000, 9999)}"
        if db.scalar(select(VisaEnquiry.id).where(VisaEnquiry.reference == ref)) is None:
            return ref
    _bad("Could not allocate a reference — please try again.", http.HTTP_503_SERVICE_UNAVAILABLE)


def _discard(key: str) -> None:
    try:
        document_service.discard_file(key)
    except Exception:  # noqa: BLE001 — cleanup is best-effort; the row is what matters
        log.warning("visa: could not delete stored file %s", key)


def _check_and_store(upload: UploadFile, kind: VisaDocumentKind, reference: str):
    """The shared upload checks (type allowlist, magic-byte sniff, global cap)
    run in document_service.store_upload; the per-document rules the desk set
    (accepted formats, max size) are enforced here on top."""
    declared = (upload.content_type or "").split(";")[0].strip().lower()
    allowed = set(kind.formats or [])
    if not (_EXT_FOR_TYPE.get(declared, set()) & allowed):
        _bad(f"{kind.name}: this file type isn't accepted. Use "
             + ", ".join(f.upper() for f in kind.formats) + ".", http.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
    stored = document_service.store_upload(upload, prefix=f"visa/enquiries/{reference}")
    if stored.size_bytes > kind.max_mb * 1024 * 1024:
        _discard(stored.relative_path)
        _bad(f"{kind.name}: the file is {human_size(stored.size_bytes)}. The limit is {kind.max_mb} MB.",
             http.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    return stored


def create_enquiry(db: Session, body: s.VisaEnquiryCreate, files: list[tuple[str, UploadFile]]) -> VisaEnquiry:
    d = db.get(VisaDestination, body.dest)
    t = db.get(VisaType, body.visa_type)
    if d is None or not d.active or t is None or not t.active or t.destination_slug != d.slug:
        _bad("This visa option is no longer available. Please choose again.", http.HTTP_409_CONFLICT)
    reqs = [r for r in (t.requirements or []) if r.get("enabled", True)]
    allowed = {r["doc"] for r in reqs}
    kinds = _kinds(db)

    seen: dict[str, UploadFile] = {}
    for code, up in files:
        if code not in allowed or code not in kinds:
            _bad(f"'{code}' is not a document this visa asks for.")
        if code in seen:
            _bad(f"{kinds[code].name} was attached twice.")
        seen[code] = up
    missing = [kinds[r["doc"]].name for r in reqs if r.get("mandatory") and r["doc"] not in seen and r["doc"] in kinds]
    if missing:
        _bad("Required documents missing: " + ", ".join(missing) + ".")

    reference = _new_reference(db)
    stored_keys: list[str] = []
    try:
        docs = []
        for code, up in seen.items():
            st = _check_and_store(up, kinds[code], reference)
            stored_keys.append(st.relative_path)
            docs.append(VisaEnquiryDocument(
                doc_code=code, stored_path=st.relative_path, original_filename=st.display_filename,
                content_type=st.content_type, size_bytes=st.size_bytes, checksum=st.checksum,
                state="pending", uploaded_at=_now(),
            ))
        details = body.model_dump(mode="json", include={"applicant", "contact", "passport", "history", "employment"})
        details["purpose"] = body.purpose
        e = VisaEnquiry(
            reference=reference, destination_slug=d.slug, destination_name=d.name,
            visa_type_code=t.code, visa_type_name=f"{t.name} · {t.entry}",
            travellers=body.travellers, arrival_date=body.arrival, departure_date=body.departure,
            full_name=body.applicant.full_name.strip(), email=str(body.contact.email).lower(),
            mobile=body.contact.mobile.strip(), passport_number=body.passport.number,
            details=details, status="new", source="b2c_website",
        )
        e.documents = docs
        e.events = [VisaEnquiryEvent(kind="status", status="new", note="Enquiry submitted",
                                     customer_visible=True, actor_label="Website")]
        db.add(e)
        db.commit()
    except IntegrityError:
        db.rollback()
        for k in stored_keys:
            _discard(k)
        _bad("Could not save the enquiry — please try again.", http.HTTP_409_CONFLICT)
    except Exception:
        db.rollback()
        for k in stored_keys:
            _discard(k)
        raise
    return e


def _load(db: Session, reference: str) -> VisaEnquiry:
    e = db.scalar(
        select(VisaEnquiry)
        .where(VisaEnquiry.reference == reference.strip().upper())
        .options(selectinload(VisaEnquiry.documents), selectinload(VisaEnquiry.events))
    )
    if e is None:
        _bad("No such enquiry.", http.HTTP_404_NOT_FOUND)
    return e


def get_enquiry(db: Session, reference: str) -> VisaEnquiry:
    return _load(db, reference)


def _admin_names(db: Session, ids: Iterable[Optional[int]]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.user_id: u.full_name for u in db.scalars(select(User).where(User.user_id.in_(ids))).all()}


def _sections(e: VisaEnquiry) -> dict:
    det = e.details or {}
    a, c, p = det.get("applicant") or {}, det.get("contact") or {}, det.get("passport") or {}
    h, emp = det.get("history") or {}, det.get("employment") or {}
    history_txt = h.get("travelled_detail") or ("None in the last 5 years" if h.get("travelled") is False else "")
    if h.get("refused"):
        history_txt = (history_txt + " · " if history_txt else "") + "Refused before: " + (h.get("refused_detail") or "yes")
    return {
        "applicant": {
            "full_name": e.full_name, "gender": a.get("gender", ""), "dob": a.get("dob", ""),
            "nationality": a.get("nationality", ""), "residence": a.get("residence", ""),
            "birth_place": a.get("birth_place", ""), "marital": a.get("marital", ""),
            "email": e.email, "mobile": e.mobile, "whatsapp": c.get("whatsapp", ""),
            "address": c.get("address", ""), "city": c.get("city", ""), "state": c.get("state", ""),
            "postal": c.get("postal", ""), "country": c.get("country", ""),
        },
        "passport": {
            "number": e.passport_number, "type": p.get("type", ""), "issued": p.get("issued", ""),
            "expiry": p.get("expiry", ""), "country": p.get("country", ""), "place": p.get("place", ""),
        },
        "travel": {"purpose": det.get("purpose", ""), "accommodation": det.get("accommodation", ""),
                   "history": history_txt},
        "employment": {k: emp.get(k, "") for k in ("type", "company", "designation", "income", "sponsor")},
    }


def list_item(e: VisaEnquiry, names: dict[int, str]) -> dict:
    sec = _sections(e)
    return {
        "id": e.reference, "dest": e.destination_slug, "dest_name": e.destination_name,
        "visa_type": e.visa_type_code, "visa_type_name": e.visa_type_name,
        "travellers": e.travellers, "arrival": e.arrival_date.isoformat(), "departure": e.departure_date.isoformat(),
        "submitted_at": _iso(e.created_at), "updated_at": _iso(e.updated_at), "status": e.status,
        "applicant": {k: sec["applicant"][k] for k in ("full_name", "email", "mobile")},
        "passport": {"number": e.passport_number},
        "assigned_to": names.get(e.assigned_admin_id, "") if e.assigned_admin_id else "",
        "assigned_to_id": e.assigned_admin_id,
    }


def list_enquiries(db: Session, limit: int = 2000) -> list[dict]:
    rows = db.scalars(select(VisaEnquiry).order_by(VisaEnquiry.created_at.desc(), VisaEnquiry.id.desc()).limit(limit)).all()
    names = _admin_names(db, (r.assigned_admin_id for r in rows))
    return [list_item(r, names) for r in rows]


def doc_dict(x: VisaEnquiryDocument) -> dict:
    return {
        "doc": x.doc_code, "file": x.original_filename or "", "size": human_size(x.size_bytes),
        "state": x.state, "reason": x.reason or "", "uploaded": bool(x.stored_path),
        "content_type": x.content_type or "", "uploaded_at": _iso(x.uploaded_at),
    }


def detail(db: Session, e: VisaEnquiry) -> dict:
    names = _admin_names(db, [e.assigned_admin_id])
    out = list_item(e, names)
    out.update(_sections(e))
    out["documents"] = [doc_dict(x) for x in e.documents]
    out["notes"] = [{"by": ev.actor_label, "at": _iso(ev.created_at), "text": ev.note}
                    for ev in e.events if ev.kind == "note"]
    out["history"] = [{"status": ev.status, "by": ev.actor_label, "at": _iso(ev.created_at), "note": ev.note,
                       "kind": ev.kind, "customer_visible": ev.customer_visible}
                      for ev in e.events if ev.kind != "note"]
    return out


def _event(e: VisaEnquiry, kind: str, note: str, actor: Optional[User], *, visible: bool = False,
           label: Optional[str] = None) -> None:
    e.events.append(VisaEnquiryEvent(
        kind=kind, status=e.status, note=note[:2000], customer_visible=visible,
        actor_user_id=actor.user_id if actor else None,
        actor_label=label or (actor.full_name if actor else "System"),
    ))
    e.updated_at = _now()


def change_status(db: Session, e: VisaEnquiry, body: s.VisaStatusChange, actor: User) -> str:
    if body.status == e.status and not body.note.strip():
        _bad("Choose a different status or add a note.")
    previous = e.status
    e.status = body.status
    _event(e, "status", body.note.strip(), actor, visible=True)
    db.commit()
    return previous


def add_note(db: Session, e: VisaEnquiry, text: str, actor: User) -> None:
    _event(e, "note", text.strip(), actor)
    db.commit()


def request_documents(db: Session, e: VisaEnquiry, body: s.VisaDocumentRequest, actor: User) -> list[str]:
    kinds = _kinds(db)
    unknown = [c for c in body.docs if c not in kinds]
    if unknown:
        _bad("Unknown document kind: " + ", ".join(unknown))
    by_code = {x.doc_code: x for x in e.documents}
    msg = body.message.strip()
    for code in dict.fromkeys(body.docs):
        slot = by_code.get(code)
        if slot is None:
            e.documents.append(VisaEnquiryDocument(doc_code=code, state="requested", reason=msg[:300] or None))
        else:
            # Asking again for a file already received means "send a new one".
            slot.state = "reupload" if slot.stored_path else "requested"
            if msg:
                slot.reason = msg[:300]
    names = [kinds[c].name for c in dict.fromkeys(body.docs)]
    e.status = "documents_pending"
    _event(e, "request", "Requested: " + ", ".join(names) + (f" — {msg}" if msg else ""), actor, visible=True)
    db.commit()
    return names


def set_document_state(db: Session, e: VisaEnquiry, code: str, body: s.VisaDocumentState, actor: User) -> str:
    slot = next((x for x in e.documents if x.doc_code == code), None)
    if slot is None or not slot.stored_path:
        _bad("That document has not been uploaded.", http.HTTP_404_NOT_FOUND)
    name = _kinds(db).get(code)
    name = name.name if name else code
    slot.state = body.state
    slot.reason = body.reason.strip()[:300] or None
    if body.state == "reupload":
        e.status = "documents_pending"
        _event(e, "doc", f"Re-upload asked: {name} — {body.reason.strip()}", actor, visible=True)
    else:
        _event(e, "doc", f"Verified: {name}", actor)
    db.commit()
    return name


def assign(db: Session, e: VisaEnquiry, admin_id: Optional[int], actor: User) -> str:
    if admin_id is None:
        e.assigned_admin_id = None
        label = "Unassigned"
    else:
        staff = {m["id"]: m["name"] for m in list_staff(db)}
        if admin_id not in staff:
            _bad("That staff member cannot work visa enquiries.")
        e.assigned_admin_id = admin_id
        label = "Assigned to " + staff[admin_id]
    _event(e, "edit", label, actor)
    db.commit()
    return label


def edit_enquiry(db: Session, e: VisaEnquiry, body: s.VisaEnquiryEdit, actor: User) -> list[str]:
    changed: list[str] = []
    if body.visa_type != e.visa_type_code:
        t = _get_type(db, body.visa_type)
        if t.destination_slug != e.destination_slug:
            _bad("That visa type belongs to another destination.")
        e.visa_type_code, e.visa_type_name = t.code, f"{t.name} · {t.entry}"
        changed.append("visa type")
    for attr, val, label in (("travellers", body.travellers, "travellers"),
                             ("arrival_date", body.arrival, "arrival"),
                             ("departure_date", body.departure, "departure"),
                             ("full_name", body.full_name.strip(), "name"),
                             ("email", str(body.email).lower(), "email"),
                             ("mobile", body.mobile.strip(), "mobile")):
        if getattr(e, attr) != val:
            setattr(e, attr, val)
            changed.append(label)
    det = dict(e.details or {})
    if (det.get("purpose") or "") != body.purpose.strip():
        det["purpose"] = body.purpose.strip()
        e.details = det
        changed.append("purpose")
    if not changed:
        _bad("Nothing was changed.")
    _event(e, "edit", "Details edited (" + ", ".join(changed) + "): " + body.reason.strip(), actor)
    db.commit()
    return changed


def list_staff(db: Session) -> list[dict]:
    """Platform staff who may work the visa desk (hold b2c.visa.manage, or super admin)."""
    users = db.scalars(select(User).where(User.role.in_([UserRole.SUPER_ADMIN, UserRole.ADMIN]))).all()
    out = [{"id": u.user_id, "name": u.full_name} for u in users
           if u.status == UserStatus.ACTIVE and has_b2c_scope(u, P.B2C_VISA_MANAGE)]
    return sorted(out, key=lambda m: m["name"].lower())


def open_document(e: VisaEnquiry, code: str):
    slot = next((x for x in e.documents if x.doc_code == code), None)
    if slot is None or not slot.stored_path:
        _bad("That document has not been uploaded.", http.HTTP_404_NOT_FOUND)
    try:
        key = storage.validate_key(slot.stored_path)
        return storage.backend.open(key), slot
    except Exception:  # noqa: BLE001
        _bad("The file is missing from storage.", http.HTTP_404_NOT_FOUND)


# ======================================================= customer tracking
def find_for_customer(db: Session, reference: str, email: str) -> VisaEnquiry:
    e = db.scalar(
        select(VisaEnquiry)
        .where(VisaEnquiry.reference == reference.strip().upper())
        .options(selectinload(VisaEnquiry.documents), selectinload(VisaEnquiry.events))
    )
    # One answer for "no such reference" and "wrong email", so the form cannot
    # be used to discover which references exist.
    if e is None or e.email.lower() != email.strip().lower():
        _bad("No enquiry matches that reference and email.", http.HTTP_404_NOT_FOUND)
    return e


def customer_view(db: Session, e: VisaEnquiry) -> dict:
    kinds = _kinds(db)
    k = lambda c: kinds.get(c)  # noqa: E731
    return {
        "reference": e.reference, "dest": e.destination_slug, "dest_name": e.destination_name,
        "visa_type_name": e.visa_type_name, "travellers": e.travellers,
        "arrival": e.arrival_date.isoformat(), "departure": e.departure_date.isoformat(),
        "submitted_at": _iso(e.created_at), "status": e.status,
        "status_label": STATUS_LABELS.get(e.status, e.status),
        "status_text": CUSTOMER_STATUS_TEXT.get(e.status, ""),
        "full_name": e.full_name,
        "timeline": [{"status": ev.status, "label": STATUS_LABELS.get(ev.status, ev.status),
                      "at": _iso(ev.created_at), "note": ev.note}
                     for ev in e.events if ev.customer_visible],
        "documents": [{
            "doc": x.doc_code, "name": k(x.doc_code).name if k(x.doc_code) else x.doc_code,
            "help": k(x.doc_code).help if k(x.doc_code) else "",
            "formats": list(k(x.doc_code).formats) if k(x.doc_code) else ["pdf"],
            "maxMB": k(x.doc_code).max_mb if k(x.doc_code) else 5,
            "state": x.state, "reason": x.reason or "", "file": x.original_filename or "",
            "can_upload": x.state in OPEN_SLOT_STATES and e.status not in ("approved", "rejected", "cancelled"),
        } for x in e.documents],
    }


def customer_upload(db: Session, e: VisaEnquiry, code: str, upload: UploadFile) -> tuple[str, bool]:
    """Store a document the desk asked for. Returns (document name, whether this
    upload cleared the last outstanding request)."""
    if e.status in ("approved", "rejected", "cancelled"):
        _bad("This enquiry is closed. Please contact our visa desk.", http.HTTP_409_CONFLICT)
    slot = next((x for x in e.documents if x.doc_code == code), None)
    if slot is None or slot.state not in OPEN_SLOT_STATES:
        _bad("We have not asked for this document. Please contact our visa desk.", http.HTTP_409_CONFLICT)
    kind = _kinds(db).get(code)
    if kind is None:
        _bad("Unknown document kind.")
    st = _check_and_store(upload, kind, e.reference)
    old = slot.stored_path
    slot.stored_path, slot.original_filename = st.relative_path, st.display_filename
    slot.content_type, slot.size_bytes, slot.checksum = st.content_type, st.size_bytes, st.checksum
    slot.state, slot.uploaded_at = "pending", _now()
    cleared = e.status == "documents_pending" and not any(x.state in OPEN_SLOT_STATES for x in e.documents)
    if cleared:
        e.status = "documents_received"
    _event(e, "upload", f"Uploaded: {kind.name}", None, visible=True, label="Customer")
    try:
        db.commit()
    except Exception:
        db.rollback()
        _discard(st.relative_path)
        raise
    if old:
        _discard(old)
    return kind.name, cleared


# ======================================================= "Talk to an expert"
CALLBACK_LABELS = {"new": "New", "contacted": "Contacted", "not_reachable": "Not reachable", "resolved": "Resolved"}
CALLBACK_OTHER_NAME = "Other / not sure yet"


def _new_callback_reference(db: Session) -> str:
    ymd = dt.datetime.now(IST).strftime("%y%m%d")
    for _ in range(20):
        ref = f"JPW-VSUP-{ymd}-{random.randint(1000, 9999)}"
        if db.scalar(select(VisaCallback.id).where(VisaCallback.reference == ref)) is None:
            return ref
    _bad("Could not allocate a reference — please try again.", http.HTTP_503_SERVICE_UNAVAILABLE)


def _cb_event(c: VisaCallback, kind: str, note: str, actor: Optional[User], label: Optional[str] = None) -> None:
    c.events.append(VisaCallbackEvent(
        kind=kind, status=c.status, note=note[:2000],
        actor_user_id=actor.user_id if actor else None,
        actor_label=label or (actor.full_name if actor else "System"),
    ))
    c.updated_at = _now()


def create_callback(db: Session, body: s.VisaCallbackCreate) -> VisaCallback:
    slug, name = None, CALLBACK_OTHER_NAME
    if body.country != s.CALLBACK_OTHER:
        d = db.get(VisaDestination, body.country)
        if d is None or not d.active:
            _bad("Please choose the country you are travelling to.", 422)
        slug, name = d.slug, d.name
    c = VisaCallback(reference=_new_callback_reference(db), destination_slug=slug, country_name=name,
                     full_name=body.full_name, mobile=body.mobile, status="new")
    db.add(c)
    _cb_event(c, "created", "Requested a call back from “Talk to an expert” on the Visa page.", None, label="Website")
    db.commit()
    db.refresh(c)
    return c


def callback_dict(c: VisaCallback, *, events: bool = False) -> dict:
    out = {
        "reference": c.reference, "country": c.country_name, "dest": c.destination_slug,
        "full_name": c.full_name, "mobile": c.mobile, "mobile_display": f"+91 {c.mobile[:5]} {c.mobile[5:]}",
        "status": c.status, "status_label": CALLBACK_LABELS.get(c.status, c.status),
        "source": c.source, "assigned_admin_id": c.assigned_admin_id,
        "assigned_name": c.assigned_admin.full_name if c.assigned_admin else None,
        "created_at": _iso(c.created_at), "updated_at": _iso(c.updated_at),
    }
    if events:
        out["events"] = [{"kind": ev.kind, "status": ev.status, "status_label": CALLBACK_LABELS.get(ev.status, ev.status),
                          "note": ev.note, "by": ev.actor_label, "at": _iso(ev.created_at)} for ev in c.events]
    return out


def _aware(ts: dt.datetime) -> dt.datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=dt.timezone.utc)


def list_callbacks(db: Session) -> dict:
    rows = db.scalars(select(VisaCallback).options(selectinload(VisaCallback.assigned_admin),
                                                   selectinload(VisaCallback.events))
                      .order_by(VisaCallback.created_at.desc(), VisaCallback.id.desc())).all()
    counts = {k: 0 for k in CALLBACK_LABELS}
    for c in rows:
        counts[c.status] = counts.get(c.status, 0) + 1
    today = dt.datetime.now(IST).date()
    week_ago = _now() - dt.timedelta(days=7)
    contacted_today, waits = 0, []
    for c in rows:
        first = next((ev for ev in c.events if ev.kind == "status"), None)
        if first is not None:
            if _aware(first.created_at).astimezone(IST).date() == today and first.status != "new":
                contacted_today += 1
            if _aware(c.created_at) >= week_ago:
                waits.append((_aware(first.created_at) - _aware(c.created_at)).total_seconds() / 60)
    return {
        "items": [callback_dict(c) for c in rows],
        "counts": {"all": len(rows), **counts},
        "stats": {"contacted_today": contacted_today,
                  "avg_minutes_to_first_call": round(sum(waits) / len(waits)) if waits else None},
    }


def get_callback(db: Session, reference: str) -> VisaCallback:
    c = db.scalar(select(VisaCallback).where(VisaCallback.reference == reference.strip().upper()))
    if c is None:
        _bad("Call-back request not found.", http.HTTP_404_NOT_FOUND)
    return c


def update_callback(db: Session, c: VisaCallback, body: s.VisaCallbackUpdate, actor: User) -> list[str]:
    changed: list[str] = []
    if body.assign and body.admin_id != c.assigned_admin_id:
        if body.admin_id is None:
            c.assigned_admin_id = None
            _cb_event(c, "assign", "Unassigned", actor)
        else:
            staff = {m["id"]: m["name"] for m in list_staff(db)}
            if body.admin_id not in staff:
                _bad("That staff member cannot work the visa desk.")
            c.assigned_admin_id = body.admin_id
            _cb_event(c, "assign", "Assigned to " + staff[body.admin_id], actor)
        changed.append("assignee")
    note = body.note.strip()
    if body.status and body.status != c.status:
        c.status = body.status
        _cb_event(c, "status", note, actor)
        changed.append("status")
    elif note:
        _cb_event(c, "note", note, actor)
        changed.append("note")
    if not changed:
        _bad("Nothing was changed.")
    db.commit()
    db.refresh(c)
    return changed
