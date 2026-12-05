"""Visa Service over HTTP — public enquiry/tracking and the admin desk.

Real router + service + RBAC on the shared V2 SQLite harness, with files
written to a temporary LocalStorage. Proves:
  * the public catalogue hides inactive destinations / visa types;
  * a submission stores the enquiry, its files and a "submitted" event, and
    returns a JPW-VISA-YYMMDD-NNNN reference; required documents are enforced,
    as are each document kind's accepted formats and size limit;
  * b2c.visa.view reads, b2c.visa.manage writes, a plain ADMIN gets neither,
    SUPER_ADMIN gets both;
  * status / notes / document requests / document checks / assignment / edits
    land on the timeline, and only customer-visible events reach tracking;
  * tracking needs the matching email; a customer can upload only what was
    asked for, and clearing the last request moves documents_pending →
    documents_received (the only automatic transition — never approval);
  * the admin can download the stored file; catalogue edits persist.

Nothing reaches SMTP (sends are stubbed) or PostgreSQL.
"""
from __future__ import annotations

import datetime as dt
import json
import re

import pytest

from app.auth.rate_limit import limiter
from app.config import settings
from app.models_v2 import UserRole, VisaDestination, VisaDocumentKind, VisaType
from app.routers import visa as router_mod
from app.services import email_service, storage
from tests._v2_harness import Harness

PDF = b"%PDF-1.4\n" + b"0" * 2048
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 1024
ADM = "/api/admin/visa"


@pytest.fixture()
def sent(monkeypatch):
    log = []
    monkeypatch.setattr(email_service, "send_visa_desk_alert", lambda *a, **k: log.append(("desk", a, k)) or True)
    monkeypatch.setattr(email_service, "send_visa_customer_update", lambda *a, **k: log.append(("customer", a, k)) or True)
    return log


@pytest.fixture()
def h(monkeypatch, tmp_path, sent):
    root = tmp_path / "uploads"
    root.mkdir()
    monkeypatch.setattr(settings, "upload_root", str(root))
    monkeypatch.setattr(storage, "backend", storage.LocalStorage(root))
    harness = Harness(router_mod.router)
    harness.app.state.limiter = limiter
    monkeypatch.setattr(limiter, "enabled", False)
    _seed_catalogue(harness)
    yield harness
    harness.dispose()


def _seed_catalogue(h):
    db = h.db()
    db.add_all([
        VisaDestination(slug="uae", name="Dubai (United Arab Emirates)", short_name="Dubai (UAE)", country_code="AE",
                        region="Middle East", image_slug="dubai", tagline="", intro="", processing_note="3–4 days",
                        passport_note="6 months", trending=True, active=True, sort_order=1),
        VisaDestination(slug="saudi-arabia", name="Saudi Arabia", country_code="SA", region="Middle East",
                        tagline="", intro="", processing_note="", passport_note="", trending=False, active=False,
                        sort_order=2),
        VisaDocumentKind(code="passport_front", name="Passport front page", help="", formats=["pdf", "jpg", "jpeg", "png"], max_mb=5, sort_order=1),
        VisaDocumentKind(code="photo", name="Applicant photograph", help="", formats=["jpg", "jpeg", "png"], max_mb=2, sort_order=2),
        VisaDocumentKind(code="bank", name="Bank statement", help="", formats=["pdf"], max_mb=1, sort_order=3),
        VisaDocumentKind(code="hotel", name="Hotel booking", help="", formats=["pdf", "jpg", "jpeg", "png"], max_mb=5, sort_order=4),
    ])
    db.flush()
    req = [{"doc": "passport_front", "mandatory": True, "enabled": True},
           {"doc": "photo", "mandatory": True, "enabled": True},
           {"doc": "bank", "mandatory": False, "enabled": True}]
    db.add_all([
        VisaType(code="ae-t30", destination_slug="uae", name="30 Days Tourist Visa", category="Tourist",
                 duration="30 Days", entry="Single Entry", stay="Up to 30 days", processing="3–4 working days",
                 price_inr=6999, tag=None, description="", requirements=req, active=True, sort_order=1),
        VisaType(code="ae-t90", destination_slug="uae", name="90 Days Tourist Visa", category="Tourist",
                 duration="90 Days", entry="Multiple Entry", stay="", processing="5–7 working days",
                 price_inr=None, tag=None, description="", requirements=req, active=False, sort_order=2),
    ])
    db.commit()
    db.close()


def _payload(**over):
    future = dt.date.today() + dt.timedelta(days=30)
    p = {
        "dest": "uae", "visa_type": "ae-t30", "travellers": 2, "purpose": "Tourism / holiday",
        "arrival": future.isoformat(), "departure": (future + dt.timedelta(days=6)).isoformat(),
        "applicant": {"full_name": "Asha Rao", "gender": "Female", "dob": "1992-03-14", "nationality": "Indian",
                      "residence": "India", "birth_place": "Hyderabad", "marital": "Married"},
        "contact": {"email": "asha@tt-qa.com", "mobile": "+919000000012", "whatsapp": "", "address": "1 MG Road",
                    "city": "Hyderabad", "state": "Telangana", "postal": "500001", "country": "India"},
        "passport": {"number": "z1234567", "type": "Ordinary", "issued": "2020-01-14", "expiry": "2030-01-13",
                     "country": "India", "place": "Hyderabad"},
        "history": {"travelled": True, "travelled_detail": "Thailand 2024", "refused": False, "refused_detail": ""},
        "employment": {"type": "Salaried", "company": "Infosys", "designation": "Analyst", "income": "", "sponsor": "Self"},
    }
    p.update(over)
    return p


def _submit(h, payload=None, files=None):
    files = files if files is not None else [("passport_front", "passport.pdf", PDF, "application/pdf"),
                                             ("photo", "me.png", PNG, "image/png")]
    return h.client.post(
        "/api/visa/enquiries",
        data={"payload": json.dumps(payload or _payload()), "file_docs": [f[0] for f in files]},
        files=[("files", (f[1], f[2], f[3])) for f in files],
    )


def _staff(h, *perms, role=UserRole.ADMIN, name="Rahul Sharma"):
    return h.user(role, permissions=list(perms), name=name)


# ------------------------------------------------------------------ public
def test_public_catalogue_hides_inactive(h):
    r = h.client.get("/api/visa/catalogue")
    assert r.status_code == 200
    body = r.json()
    assert [d["slug"] for d in body["destinations"]] == ["uae"]
    assert [t["id"] for t in body["types"]] == ["ae-t30"]
    d = body["destinations"][0]
    assert d["short"] == "Dubai (UAE)" and d["fromPrice"] == 6999 and d["visaTypeCount"] == 1
    assert d["imageSmall"] == "/assets/destinations/dubai-480.webp"
    assert {k["code"] for k in body["documents"]} >= {"passport_front", "photo"}


def test_submit_stores_enquiry_and_files(h, sent):
    r = _submit(h)
    assert r.status_code == 201, r.text
    out = r.json()
    assert re.fullmatch(r"JPW-VISA-\d{6}-\d{4}", out["reference"])
    assert out["persisted"] is True and out["status"] == "new"
    assert [m[0] for m in sent] == ["desk"]

    admin = _staff(h, "b2c.visa.view")
    d = h.client.get(f"{ADM}/enquiries/{out['reference']}", headers=admin["headers"]).json()
    assert d["applicant"]["full_name"] == "Asha Rao"
    assert d["passport"]["number"] == "Z1234567"
    assert d["travel"]["history"] == "Thailand 2024"
    assert {x["doc"] for x in d["documents"]} == {"passport_front", "photo"}
    assert all(x["uploaded"] and x["state"] == "pending" for x in d["documents"])
    assert d["history"][0]["note"] == "Enquiry submitted" and d["history"][0]["by"] == "Website"


def test_required_document_missing_is_refused(h):
    r = _submit(h, files=[("passport_front", "p.pdf", PDF, "application/pdf")])
    assert r.status_code == 400
    assert "Applicant photograph" in r.json()["detail"]


def test_per_document_format_and_size_limits(h):
    # photo accepts jpg/png only
    r = _submit(h, files=[("passport_front", "p.pdf", PDF, "application/pdf"), ("photo", "p.pdf", PDF, "application/pdf")])
    assert r.status_code == 415
    # bank is limited to 1 MB
    big = b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 10)
    r = _submit(h, files=[("passport_front", "p.pdf", PDF, "application/pdf"), ("photo", "me.png", PNG, "image/png"),
                          ("bank", "b.pdf", big, "application/pdf")])
    assert r.status_code == 413
    # a renamed file fails the content sniff
    r = _submit(h, files=[("passport_front", "p.pdf", b"<html>hi</html>", "application/pdf"), ("photo", "me.png", PNG, "image/png")])
    assert r.status_code == 400


def test_inactive_visa_type_and_bad_dates_refused(h):
    assert _submit(h, _payload(visa_type="ae-t90")).status_code == 409
    past = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    assert _submit(h, _payload(arrival=past)).status_code == 422


# ---------------------------------------------------------------- RBAC
def test_scopes(h):
    ref = _submit(h).json()["reference"]
    plain = h.user(UserRole.ADMIN)
    viewer = _staff(h, "b2c.visa.view")
    su = h.user(UserRole.SUPER_ADMIN)
    assert h.client.get(f"{ADM}/enquiries", headers=plain["headers"]).status_code == 403
    assert h.client.get(f"{ADM}/enquiries", headers=viewer["headers"]).status_code == 200
    assert h.client.get(f"{ADM}/enquiries", headers=su["headers"]).status_code == 200
    body = {"status": "under_review", "note": ""}
    assert h.client.post(f"{ADM}/enquiries/{ref}/status", json=body, headers=viewer["headers"]).status_code == 403
    assert h.client.post(f"{ADM}/enquiries/{ref}/status", json=body, headers=su["headers"]).status_code == 200


# ---------------------------------------------------------------- the desk
def test_status_notes_and_timeline(h, sent):
    ref = _submit(h).json()["reference"]
    m = _staff(h, "b2c.visa.manage")
    r = h.client.post(f"{ADM}/enquiries/{ref}/status", json={"status": "under_review", "note": "Checking", "notify": True},
                      headers=m["headers"])
    assert r.status_code == 200 and r.json()["status"] == "under_review"
    assert sent[-1][0] == "customer"
    # rejected needs a note
    assert h.client.post(f"{ADM}/enquiries/{ref}/status", json={"status": "rejected", "note": ""},
                         headers=m["headers"]).status_code == 422
    r = h.client.post(f"{ADM}/enquiries/{ref}/notes", json={"text": "Bank balance fine"}, headers=m["headers"])
    d = r.json()
    assert d["notes"][0]["text"] == "Bank balance fine" and d["notes"][0]["by"] == "Rahul Sharma"
    assert [e["status"] for e in d["history"]] == ["new", "under_review"]

    # tracking shows status events but never internal notes
    t = h.client.post("/api/visa/track", json={"reference": ref.lower(), "email": "ASHA@tt-qa.com"}).json()
    assert t["status"] == "under_review"
    assert all("Bank balance" not in e["note"] for e in t["timeline"])


def test_tracking_requires_matching_email(h):
    ref = _submit(h).json()["reference"]
    r = h.client.post("/api/visa/track", json={"reference": ref, "email": "someone@tt-qa.com"})
    assert r.status_code == 404
    r = h.client.post("/api/visa/track", json={"reference": "JPW-VISA-000000-0000", "email": "asha@tt-qa.com"})
    assert r.status_code == 404


def test_request_upload_and_documents_received(h, sent):
    ref = _submit(h).json()["reference"]
    m = _staff(h, "b2c.visa.manage")
    r = h.client.post(f"{ADM}/enquiries/{ref}/request-documents",
                      json={"docs": ["hotel", "photo"], "message": "Plain white background please"},
                      headers=m["headers"])
    d = r.json()
    assert d["status"] == "documents_pending"
    states = {x["doc"]: x["state"] for x in d["documents"]}
    assert states["hotel"] == "requested" and states["photo"] == "reupload"
    assert sent[-1][0] == "customer"

    form = {"reference": ref, "email": "asha@tt-qa.com"}
    # not asked for → refused
    r = h.client.post("/api/visa/track/upload", data={**form, "doc": "bank"},
                      files={"file": ("b.pdf", PDF, "application/pdf")})
    assert r.status_code == 409
    r = h.client.post("/api/visa/track/upload", data={**form, "doc": "hotel"},
                      files={"file": ("hotel.pdf", PDF, "application/pdf")})
    assert r.status_code == 200 and r.json()["status"] == "documents_pending"
    r = h.client.post("/api/visa/track/upload", data={**form, "doc": "photo"},
                      files={"file": ("new.png", PNG, "image/png")})
    t = r.json()
    assert t["status"] == "documents_received"
    assert all(not x["can_upload"] for x in t["documents"])
    assert sent[-1][0] == "desk"


def test_document_check_download_assign_and_edit(h):
    ref = _submit(h).json()["reference"]
    m = _staff(h, "b2c.visa.manage", name="Anita Nair")
    r = h.client.get(f"{ADM}/enquiries/{ref}/documents/passport_front/file", headers=m["headers"])
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"

    r = h.client.post(f"{ADM}/enquiries/{ref}/documents/photo/state", json={"state": "reupload", "reason": ""},
                      headers=m["headers"])
    assert r.status_code == 422
    r = h.client.post(f"{ADM}/enquiries/{ref}/documents/passport_front/state", json={"state": "verified"},
                      headers=m["headers"])
    assert {x["doc"]: x["state"] for x in r.json()["documents"]}["passport_front"] == "verified"

    staff = h.client.get(f"{ADM}/staff", headers=m["headers"]).json()
    assert {"id": m["id"], "name": "Anita Nair"} in staff
    r = h.client.post(f"{ADM}/enquiries/{ref}/assign", json={"admin_id": m["id"]}, headers=m["headers"])
    assert r.json()["assigned_to"] == "Anita Nair"
    plain = h.user(UserRole.ADMIN)
    assert h.client.post(f"{ADM}/enquiries/{ref}/assign", json={"admin_id": plain["id"]},
                         headers=m["headers"]).status_code == 400

    d = h.client.get(f"{ADM}/enquiries/{ref}", headers=m["headers"]).json()
    edit = {"visa_type": "ae-t90", "travellers": 3, "arrival": d["arrival"], "departure": d["departure"],
            "full_name": "Asha R. Rao", "email": "asha@tt-qa.com", "mobile": "+919000000012",
            "purpose": "Visiting family or friends", "reason": "Customer called"}
    r = h.client.patch(f"{ADM}/enquiries/{ref}", json=edit, headers=m["headers"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["travellers"] == 3 and d["visa_type"] == "ae-t90" and d["travel"]["purpose"] == "Visiting family or friends"
    assert "Customer called" in d["history"][-1]["note"]


def test_catalogue_edits_persist(h):
    m = _staff(h, "b2c.visa.manage")
    r = h.client.patch(f"{ADM}/destinations/saudi-arabia", json={"active": True}, headers=m["headers"])
    assert r.status_code == 200 and r.json()["active"] is True
    r = h.client.post(f"{ADM}/destinations", json={"slug": "japan", "name": "Japan", "code": "jp", "region": "Asia",
                                                    "facts": {"processing": "5 days"}}, headers=m["headers"])
    assert r.status_code == 201 and r.json()["code"] == "JP"
    assert h.client.post(f"{ADM}/destinations", json={"slug": "japan", "name": "Japan", "code": "JP", "region": "Asia"},
                         headers=m["headers"]).status_code == 409
    r = h.client.post(f"{ADM}/types", json={"dest": "japan", "name": "15 Days Tourist Visa", "duration": "15 Days",
                                             "entry": "Single Entry", "processing": "5 days", "price": None},
                      headers=m["headers"])
    assert r.status_code == 201
    code = r.json()["id"]
    assert [q["doc"] for q in r.json()["requirements"]] == ["passport_front", "photo"]
    r = h.client.put(f"{ADM}/types/{code}/requirements",
                     json={"requirements": [{"doc": "passport_front", "mandatory": True}, {"doc": "hotel", "mandatory": False}]},
                     headers=m["headers"])
    assert r.status_code == 200 and len(r.json()["requirements"]) == 2
    r = h.client.patch(f"{ADM}/types/ae-t30", json={"clear_price": True}, headers=m["headers"])
    assert r.json()["price"] is None
    r = h.client.post(f"{ADM}/document-kinds", json={"name": "Marriage certificate", "formats": ["pdf"], "maxMB": 4},
                      headers=m["headers"])
    assert r.status_code == 201 and r.json()["code"] == "marriage_certificate"

    pub = h.client.get("/api/visa/catalogue").json()
    # a new destination starts hidden until the desk switches it on
    assert {d["slug"] for d in pub["destinations"]} == {"uae", "saudi-arabia"}


def test_destination_photo_upload_and_serve(h):
    m = _staff(h, "b2c.visa.manage")
    r = h.client.post(f"{ADM}/destinations/saudi-arabia/photo", files={"file": ("p.png", PNG, "image/png")},
                      headers=m["headers"])
    assert r.status_code == 200, r.text
    url = r.json()["imageLarge"]
    assert url.startswith("/api/visa/destinations/saudi-arabia/photo")
    got = h.client.get(url)
    assert got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"
    r = h.client.post(f"{ADM}/destinations/saudi-arabia/photo", files={"file": ("p.pdf", PDF, "application/pdf")},
                      headers=m["headers"])
    assert r.status_code == 415


# ---------------------------------------------------- "Talk to an expert"
def test_callback_request_stored_and_desk_alerted(h, sent):
    r = h.client.post("/api/visa/callbacks", json={"country": "uae", "full_name": "  Priya   Menon ",
                                                   "mobile": "+91 98450-22310"})
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    assert re.fullmatch(r"JPW-VSUP-\d{6}-\d{4}", ref) and r.json()["persisted"] is True
    desk = [x for x in sent if x[0] == "desk"]
    assert desk and ref in desk[-1][1][0] and ("Mobile", "+91 9845022310") in desk[-1][1][2]

    su = h.user(UserRole.SUPER_ADMIN)
    body = h.client.get(f"{ADM}/callbacks", headers=su["headers"]).json()
    item = body["items"][0]
    assert item["reference"] == ref and item["full_name"] == "Priya Menon" and item["mobile"] == "9845022310"
    assert item["country"] == "Dubai (United Arab Emirates)" and item["status"] == "new"
    assert body["counts"]["new"] == 1 and body["counts"]["all"] == 1

    # "Other / not sure yet" needs no catalogue country.
    r = h.client.post("/api/visa/callbacks", json={"country": "other", "full_name": "Arjun Reddy", "mobile": "9000177452"})
    assert r.status_code == 201
    assert h.client.get(f"{ADM}/callbacks/{r.json()['reference']}", headers=su["headers"]).json()["country"] == "Other / not sure yet"


@pytest.mark.parametrize("payload, msg", [
    ({"country": "uae", "full_name": "Priya", "mobile": "12345"}, "10-digit"),
    ({"country": "uae", "full_name": "Priya", "mobile": "5845022310"}, "10-digit"),
    ({"country": "uae", "full_name": "1", "mobile": "9845022310"}, "full name"),
    ({"country": "saudi-arabia", "full_name": "Priya", "mobile": "9845022310"}, "country"),  # inactive
    ({"country": "atlantis", "full_name": "Priya", "mobile": "9845022310"}, "country"),
])
def test_callback_validation(h, payload, msg):
    r = h.client.post("/api/visa/callbacks", json=payload)
    assert r.status_code == 422
    assert msg in r.text


def test_callback_desk_workflow_and_scopes(h):
    ref = h.client.post("/api/visa/callbacks", json={"country": "uae", "full_name": "Kavya Rao",
                                                     "mobile": "8123456021"}).json()["reference"]
    plain = h.user(UserRole.ADMIN)
    viewer = _staff(h, "b2c.visa.view")
    m = _staff(h, "b2c.visa.manage", name="Laxmi Devi")
    assert h.client.get(f"{ADM}/callbacks", headers=plain["headers"]).status_code == 403
    assert h.client.get(f"{ADM}/callbacks", headers=viewer["headers"]).status_code == 200
    assert h.client.patch(f"{ADM}/callbacks/{ref}", json={"status": "contacted"},
                          headers=viewer["headers"]).status_code == 403

    r = h.client.patch(f"{ADM}/callbacks/{ref}", json={"assign": True, "admin_id": m["id"]}, headers=m["headers"])
    assert r.status_code == 200 and r.json()["assigned_name"] == "Laxmi Devi"
    r = h.client.patch(f"{ADM}/callbacks/{ref}", json={"status": "contacted", "note": "Travelling 20 Jan, family of 4"},
                       headers=m["headers"])
    out = r.json()
    assert out["status"] == "contacted" and out["status_label"] == "Contacted"
    kinds = [(e["kind"], e["by"]) for e in out["events"]]
    assert kinds == [("created", "Website"), ("assign", "Laxmi Devi"), ("status", "Laxmi Devi")]
    assert out["events"][-1]["note"] == "Travelling 20 Jan, family of 4"

    r = h.client.patch(f"{ADM}/callbacks/{ref}", json={"note": "Sent Tourist visa link"}, headers=m["headers"])
    assert r.json()["events"][-1]["kind"] == "note"
    assert h.client.patch(f"{ADM}/callbacks/{ref}", json={}, headers=m["headers"]).status_code == 400
    assert h.client.patch(f"{ADM}/callbacks/{ref}", json={"assign": True, "admin_id": plain["id"]},
                          headers=m["headers"]).status_code == 400
    lst = h.client.get(f"{ADM}/callbacks", headers=m["headers"]).json()
    assert lst["counts"]["contacted"] == 1 and lst["stats"]["contacted_today"] == 1
    assert h.client.get(f"{ADM}/callbacks/JPW-VSUP-000000-0000", headers=m["headers"]).status_code == 404
