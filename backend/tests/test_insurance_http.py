"""Travel Insurance — website checkout and admin desk, over HTTP.

Real router + service + RBAC on the shared V2 SQLite harness. Proves:
  * the public checkout stores an ISSUED purchase with travellers and a
    three-event timeline, and refuses totals that don't add up;
  * the admin routes need an explicit ``b2c.insurance.*`` grant (view reads,
    manage changes; a plain Admin is refused, a super admin is allowed);
  * customers are emailed (purchase, quote, message, issued policy) and the
    real outcome is on the timeline; a mail failure never undoes an action;
  * the desk flow NEW → QUOTED → PAID → ISSUED, with GST worked out on the
    server, the policy PDF stored and downloadable, and steps out of order
    refused with 409;
  * cancel, messages, counts, list filter and search.

Files go to a temporary folder; nothing reaches PostgreSQL or a real insurer.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from app.auth.rate_limit import limiter
from app.auth.rbac import P
from app.config import settings
from app.models_v2 import UserRole
from app.routers import insurance as router_mod
from app.services import email_service, storage
from tests._v2_harness import Harness

BUY = "/api/customer/insurance/purchases"
ADM = "/api/admin/insurance"
#: The explicit grant a desk admin needs (b2c.* scopes are never role defaults).
DESK = [P.B2C_INSURANCE_MANAGE]
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@pytest.fixture()
def h(monkeypatch, tmp_path):
    harness = Harness(router_mod.router)
    harness.app.state.limiter = limiter
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(settings, "upload_root", str(tmp_path))
    monkeypatch.setattr(storage, "backend", storage.LocalStorage(tmp_path))
    # Never reach a real mail server: record what would be sent.
    harness.outbox = []
    monkeypatch.setattr(email_service, "smtp_configured", lambda: True)
    monkeypatch.setattr(email_service, "_send", lambda to, subject, text, html, attachments=None: harness.outbox.append(
        {"to": to, "subject": subject, "text": text, "html": html, "attachments": attachments or []}) is None)
    yield harness
    harness.dispose()


def _day(n: int) -> str:
    return (dt.date.today() + dt.timedelta(days=n)).isoformat()


def _purchase(**over):
    body = {
        "trip_type": "single", "plan_type": "regular", "destination": "Schengen Countries",
        "start_date": _day(7), "end_date": _day(11),
        "email": "asha@tt-qa.com", "mobile": "9876543210", "city": "Hyderabad",
        "travellers": [
            {"full_name": "Asha Rao", "date_of_birth": "1990-05-02", "gender": "F",
             "passport_number": "k1234567", "nominee_name": "Ravi Rao", "nominee_relation": "Spouse"},
            {"full_name": "Ravi Rao", "date_of_birth": "1988-01-10", "gender": "M",
             "passport_number": "L7654321", "nominee_name": "Asha Rao", "nominee_relation": "Spouse"},
        ],
        "insurer": "HDFC ERGO", "plan_name": "Explorer Gold", "sum_insured": "$100K",
        "base_premium": "2000.00", "discount": "500.00", "gst": "270.00", "total_premium": "1770.00",
        "promo_code": "JPSAFE25", "payment_method": "upi",
    }
    body.update(over)
    return body


def _desk_enquiry(h, headers, **over):
    body = {"customer_name": "Kiran Shah", "email": "kiran@tt-qa.com", "mobile": "9123456780",
            "destination": "Thailand", "start_date": _day(20), "end_date": _day(27),
            "number_of_travellers": 2, "source": "phone", "customer_note": "Family trip"}
    body.update(over)
    r = h.client.post(f"{ADM}/enquiries", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ checkout
def test_website_purchase_is_stored_issued(h):
    r = h.client.post(BUY, json=_purchase())
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["status"] == "ISSUED"
    assert out["enquiry_reference"] == "INS-0001"
    assert out["booking_reference"].startswith("JPI-") and out["booking_reference"].endswith("-0001")
    assert out["policy_number"].startswith("HDE/TRV/")
    assert out["payment_reference"].startswith("pay_demo_")

    admin = h.user(UserRole.ADMIN, permissions=DESK)
    page = h.client.get(f"{ADM}/enquiries", headers=admin["headers"]).json()
    assert page["total"] == 1
    d = h.client.get(f"{ADM}/enquiries/{page['items'][0]['id']}", headers=admin["headers"]).json()
    assert d["customer_name"] == "Asha Rao" and d["number_of_travellers"] == 2
    assert d["source"] == "website" and Decimal(d["total_premium"]) == Decimal("1770.00")
    assert [t["passport_number"] for t in d["travellers"]] == ["K1234567", "L7654321"]
    # Bought, paid, issued — then the confirmation email, sent after the response.
    assert len(d["activity"]) == 4
    assert d["activity"][-1]["body"].startswith("Email delivered to asha@tt-qa.com: purchase confirmation")
    mail = h.outbox[-1]
    assert mail["to"] == "asha@tt-qa.com" and out["booking_reference"] in mail["subject"]
    assert mail["attachments"][0][0].startswith("HDE-TRV-") and mail["attachments"][0][1][:5] == b"%PDF-"
    for text in (out["policy_number"], "Asha Rao, Ravi Rao", "JPSAFE25", "₹1,770.00", "SPECIMEN"):
        assert text in mail["text"] and text in mail["html"], text


def test_purchase_with_wrong_total_is_refused(h):
    assert h.client.post(BUY, json=_purchase(total_premium="99.00")).status_code == 422


def test_purchase_validation(h):
    assert h.client.post(BUY, json=_purchase(end_date=_day(1))).status_code == 422
    assert h.client.post(BUY, json=_purchase(mobile="12")).status_code == 422
    bad = _purchase()
    bad["travellers"][0]["passport_number"] = "12345"
    assert h.client.post(BUY, json=bad).status_code == 422
    assert h.client.post(BUY, json=_purchase(travellers=[])).status_code == 422


def test_my_policies_needs_a_customer_session(h):
    assert h.client.get("/api/customer/insurance/policies").status_code in (401, 403)


# ------------------------------------------------------------- authorization
def test_admin_routes_need_a_b2c_insurance_scope(h):
    assert h.client.get(f"{ADM}/enquiries").status_code in (401, 403)
    # A plain Admin without the grant is refused: b2c.* scopes are never role defaults.
    plain = h.user(UserRole.ADMIN, name="No Grant")["headers"]
    assert h.client.get(f"{ADM}/enquiries", headers=plain).status_code == 403
    # A super admin holds every B2C scope.
    su = h.user(UserRole.SUPER_ADMIN)["headers"]
    assert h.client.get(f"{ADM}/counts", headers=su).status_code == 200
    # VIEW reads everything but changes nothing.
    viewer = h.user(UserRole.ADMIN, permissions=[P.B2C_INSURANCE_VIEW], name="Read Only")["headers"]
    assert h.client.get(f"{ADM}/counts", headers=viewer).status_code == 200
    manager = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    eid = _desk_enquiry(h, manager)["id"]
    assert h.client.get(f"{ADM}/enquiries/{eid}", headers=viewer).status_code == 200
    for method, path, body in [
        ("post", "/enquiries", {"customer_name": "X Y", "email": "x@tt-qa.com", "mobile": "9123456780",
                                "destination": "Bali", "start_date": _day(5), "end_date": _day(6)}),
        ("post", f"/enquiries/{eid}/quotes", {"insurer": "Tata AIG", "plan_name": "Plan A", "premium": "10"}),
        ("post", f"/enquiries/{eid}/messages", {"body": "hi", "channel": "email"}),
        ("post", f"/enquiries/{eid}/cancel", {"reason": "View-only try"}),
        ("patch", f"/enquiries/{eid}", {"admin_notes": "x"}),
    ]:
        r = getattr(h.client, method)(f"{ADM}{path}", headers=viewer, json=body)
        assert r.status_code == 403, (path, r.status_code)
    assert h.outbox == []


# ---------------------------------------------------------------- desk flow
def test_desk_flow_new_to_issued(h):
    admin = h.user(UserRole.ADMIN, permissions=DESK, name="Sneha Menon")
    H = admin["headers"]
    e = _desk_enquiry(h, H)
    eid = e["id"]
    assert e["status"] == "NEW" and e["enquiry_reference"].startswith("INS-")
    assert e["assigned_admin_name"] == "Sneha Menon"

    # Out of order: can't take payment or issue before a quote.
    assert h.client.post(f"{ADM}/enquiries/{eid}/payment", headers=H,
                         json={"method": "upi", "reference": "UTR123"}).status_code == 409

    q = h.client.post(f"{ADM}/enquiries/{eid}/quotes", headers=H, json={
        "insurer": "Tata AIG", "plan_name": "Travel Guard Essential", "sum_insured": "$50K",
        "premium": "1000", "discount": "100", "channels": ["email", "whatsapp"],
    })
    assert q.status_code == 200, q.text
    d = q.json()
    assert d["status"] == "QUOTED"
    assert Decimal(d["gst"]) == Decimal("162.00") and Decimal(d["total_premium"]) == Decimal("1062.00")
    assert d["quotes"][0]["valid_until"] is not None

    # Re-quote is allowed while QUOTED.
    d = h.client.post(f"{ADM}/enquiries/{eid}/quotes", headers=H, json={
        "insurer": "ICICI Lombard", "plan_name": "Travel Plus", "premium": "1200"}).json()
    assert len(d["quotes"]) == 2 and d["insurer"] == "ICICI Lombard"

    d = h.client.post(f"{ADM}/enquiries/{eid}/payment", headers=H,
                      json={"method": "bank_transfer", "reference": "UTR998877"}).json()
    assert d["status"] == "PAID" and d["payment_reference"] == "UTR998877"

    # A non-PDF is refused; a short policy number is refused.
    bad = h.client.post(f"{ADM}/enquiries/{eid}/issue", headers=H, data={"policy_number": "ICL/TRV/2026/77"},
                        files={"file": ("p.png", b"\x89PNG\r\n\x1a\n0000", "image/png")})
    assert bad.status_code == 415
    short = h.client.post(f"{ADM}/enquiries/{eid}/issue", headers=H, data={"policy_number": "x1"},
                          files={"file": ("policy.pdf", PDF, "application/pdf")})
    assert short.status_code == 422

    ok = h.client.post(f"{ADM}/enquiries/{eid}/issue", headers=H, data={"policy_number": "ICL/TRV/2026/0000771"},
                       files={"file": ("policy.pdf", PDF, "application/pdf")})
    assert ok.status_code == 200, ok.text
    d = ok.json()
    assert d["status"] == "ISSUED" and d["policy_number"] == "ICL/TRV/2026/0000771"
    doc = next(a for a in d["activity"] if a["has_file"])
    dl = h.client.get(f"{ADM}/enquiries/{eid}/documents/{doc['id']}", headers=H)
    assert dl.status_code == 200 and dl.content == PDF
    assert h.client.get(f"{ADM}/enquiries/{eid}/documents/999999", headers=H).status_code == 404

    # Can't quote an issued policy.
    assert h.client.post(f"{ADM}/enquiries/{eid}/quotes", headers=H, json={
        "insurer": "Tata AIG", "plan_name": "X Plan", "premium": "10"}).status_code == 409

    # The queue row carries what the desk's tabs need without a detail request.
    row = h.client.get(f"{ADM}/enquiries", headers=H).json()["items"][0]
    assert row["policy_document_id"] == doc["id"] and row["payment_reference"] == "UTR998877"
    assert row["quote_sent_at"] and row["quote_valid_until"]

    # The queue row carries what the desk's tabs need without a detail request.
    row = h.client.get(f"{ADM}/enquiries", headers=H).json()["items"][0]
    assert row["policy_document_id"] == doc["id"] and row["payment_reference"] == "UTR998877"
    assert row["quote_sent_at"] and row["quote_valid_until"]

    c = h.client.get(f"{ADM}/counts", headers=H).json()
    assert c["issued"] == 1 and c["issued_this_month"] == 1
    assert Decimal(str(c["premium_this_month"])) == Decimal(d["total_premium"])


def test_cancel_messages_assign_and_notes(h):
    admin = h.user(UserRole.ADMIN, permissions=DESK)
    other = h.user(UserRole.ADMIN, permissions=DESK, name="Arjun Nair")
    H = admin["headers"]
    eid = _desk_enquiry(h, H)["id"]

    d = h.client.post(f"{ADM}/enquiries/{eid}/messages", headers=H,
                      json={"body": "Sharing plan options shortly", "channel": "whatsapp"}).json()
    assert d["activity"][-2]["kind"] == "message_out"
    # WhatsApp has no provider: the timeline says so instead of claiming it went out.
    assert d["activity"][-1]["body"].startswith("WhatsApp not sent") and h.outbox == []
    d = h.client.post(f"{ADM}/enquiries/{eid}/messages", headers=H,
                      json={"body": "Thanks!", "channel": "whatsapp", "direction": "in"}).json()
    assert d["activity"][-1]["kind"] == "message_in"
    row = h.client.get(f"{ADM}/enquiries", headers=H).json()["items"][0]
    assert row["message_count"] == 2 and row["last_message"]["body"] == "Thanks!"

    d = h.client.patch(f"{ADM}/enquiries/{eid}", headers=H,
                       json={"assigned_admin_id": other["id"], "admin_notes": "VIP"}).json()
    assert d["assigned_admin_name"] == "Arjun Nair" and d["admin_notes"] == "VIP"
    assert h.client.patch(f"{ADM}/enquiries/{eid}", headers=H,
                          json={"assigned_admin_id": 123456789}).status_code == 422

    assert h.client.post(f"{ADM}/enquiries/{eid}/cancel", headers=H, json={"reason": "no"}).status_code == 422
    d = h.client.post(f"{ADM}/enquiries/{eid}/cancel", headers=H,
                      json={"reason": "Customer changed plans"}).json()
    assert d["status"] == "CANCELLED" and d["cancel_reason"] == "Customer changed plans"
    assert h.client.post(f"{ADM}/enquiries/{eid}/cancel", headers=H,
                         json={"reason": "again please"}).status_code == 409


def test_list_filter_and_search(h):
    admin = h.user(UserRole.ADMIN, permissions=DESK)
    H = admin["headers"]
    _desk_enquiry(h, H, customer_name="Zephyr Singh")
    _desk_enquiry(h, H)
    h.client.post(BUY, json=_purchase())

    assert h.client.get(f"{ADM}/enquiries", headers=H, params={"status": "NEW"}).json()["total"] == 2
    assert h.client.get(f"{ADM}/enquiries", headers=H, params={"status": "ISSUED"}).json()["total"] == 1
    assert h.client.get(f"{ADM}/enquiries", headers=H, params={"status": "BOGUS"}).status_code == 422
    assert h.client.get(f"{ADM}/enquiries", headers=H, params={"search": "zephyr"}).json()["total"] == 1
    assert h.client.get(f"{ADM}/enquiries", headers=H, params={"search": "JPI-"}).json()["total"] == 1
    assert h.client.get(f"{ADM}/enquiries/999999", headers=H).status_code == 404


# ---------------------------------------------------------------- policy PDF
def test_customer_pdf_needs_the_token_or_the_owner(h):
    out = h.client.post(BUY, json=_purchase()).json()
    ref, token = out["enquiry_reference"], out["download_token"]
    url = f"/api/customer/insurance/policies/{ref}/pdf"

    ok = h.client.get(url, params={"token": token})
    assert ok.status_code == 200, ok.text
    assert ok.content.startswith(b"%PDF") and ok.headers["content-type"] == "application/pdf"
    assert "summary.pdf" in ok.headers["content-disposition"]

    assert h.client.get(url).status_code == 404
    assert h.client.get(url, params={"token": "0" * 40}).status_code == 404
    assert h.client.get("/api/customer/insurance/policies/INS-9999/pdf", params={"token": token}).status_code == 404


def test_admin_pdf_serves_upload_else_summary(h):
    admin = h.user(UserRole.ADMIN, permissions=DESK)
    H = admin["headers"]
    h.client.post(BUY, json=_purchase())
    web_id = h.client.get(f"{ADM}/enquiries", headers=H).json()["items"][0]["id"]
    r = h.client.get(f"{ADM}/enquiries/{web_id}/policy-pdf", headers=H)
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and "summary.pdf" in r.headers["content-disposition"]

    eid = _desk_enquiry(h, H)["id"]
    assert h.client.get(f"{ADM}/enquiries/{eid}/policy-pdf", headers=H).status_code == 409
    h.client.post(f"{ADM}/enquiries/{eid}/quotes", headers=H, json={"insurer": "Tata AIG", "plan_name": "Plus", "premium": "900"})
    h.client.post(f"{ADM}/enquiries/{eid}/payment", headers=H, json={"method": "upi", "reference": "UTR777"})
    h.client.post(f"{ADM}/enquiries/{eid}/issue", headers=H, data={"policy_number": "TAIG/TRV/2026/1234567"},
                  files={"file": ("policy.pdf", PDF, "application/pdf")})
    r = h.client.get(f"{ADM}/enquiries/{eid}/policy-pdf", headers=H)
    assert r.status_code == 200 and r.content == PDF
    assert h.client.get(f"{ADM}/enquiries/{eid}/policy-pdf").status_code in (401, 403)


# ------------------------------------------------------------------ emails
def _quote(h, H, eid, channels=("email",)):
    r = h.client.post(f"{ADM}/enquiries/{eid}/quotes", headers=H, json={
        "insurer": "Tata AIG", "plan_name": "Travel Guard Essential", "sum_insured": "$50,000",
        "premium": "1000", "discount": "100", "note": "Covers adventure sports.", "channels": list(channels)})
    assert r.status_code == 200, r.text
    return r.json()


def test_quote_is_emailed_to_the_customer(h):
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    eid = _desk_enquiry(h, H)["id"]
    d = _quote(h, H, eid, channels=("email", "whatsapp"))
    assert len(h.outbox) == 1
    mail = h.outbox[0]
    assert mail["to"] == "kiran@tt-qa.com" and d["enquiry_reference"] in mail["subject"]
    for text in ("Tata AIG", "Travel Guard Essential", "₹1,000.00", "₹100.00", "₹162.00", "₹1,062.00",
                 "Covers adventure sports.", "Thailand"):
        assert text in mail["text"] and text in mail["html"], text
    bodies = [a["body"] for a in d["activity"][-2:]]
    assert bodies[0].startswith("Email delivered to kiran@tt-qa.com")
    assert bodies[1].startswith("WhatsApp not sent")
    assert d["activity"][-2]["channel"] == "email"


def test_email_message_is_sent_and_reply_is_not(h):
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    eid = _desk_enquiry(h, H)["id"]
    d = h.client.post(f"{ADM}/enquiries/{eid}/messages", headers=H,
                      json={"body": "Line one" + chr(10) + "<b>not html</b>", "channel": "email"}).json()
    assert len(h.outbox) == 1 and "Line one" in h.outbox[0]["text"]
    assert "&lt;b&gt;not html&lt;/b&gt;" in h.outbox[0]["html"]
    assert d["activity"][-1]["body"].startswith("Email delivered")
    h.client.post(f"{ADM}/enquiries/{eid}/messages", headers=H,
                  json={"body": "Customer said yes", "channel": "email", "direction": "in"})
    assert len(h.outbox) == 1


def test_issued_policy_is_emailed_with_the_pdf(h):
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    eid = _desk_enquiry(h, H)["id"]
    _quote(h, H, eid)
    h.client.post(f"{ADM}/enquiries/{eid}/payment", headers=H, json={"method": "upi", "reference": "UTR123"})
    r = h.client.post(f"{ADM}/enquiries/{eid}/issue", headers=H, data={"policy_number": "TAIG/TRV/2026/0000123"},
                      files={"file": ("policy.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    mail = h.outbox[-1]
    assert "TAIG/TRV/2026/0000123" in mail["subject"]
    assert mail["attachments"] == [("TAIG-TRV-2026-0000123.pdf", PDF)]
    assert r.json()["activity"][-1]["body"].startswith("Email delivered")


def test_a_mail_failure_is_shown_and_does_not_undo_the_action(h, monkeypatch):
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    eid = _desk_enquiry(h, H)["id"]
    monkeypatch.setattr(email_service, "_send", lambda *a, **k: False)
    d = _quote(h, H, eid)
    assert d["status"] == "QUOTED"
    assert d["activity"][-1]["body"].startswith("Email not sent to kiran@tt-qa.com")
    assert "mail server" in d["activity"][-1]["body"]

    def boom(*a, **k):
        raise RuntimeError("smtp exploded")
    monkeypatch.setattr(email_service, "_send", boom)
    monkeypatch.setattr(email_service, "smtp_configured", lambda: False)
    d = h.client.post(f"{ADM}/enquiries/{eid}/messages", headers=H,
                      json={"body": "Hello", "channel": "email"}).json()
    assert "not set up" in d["activity"][-1]["body"]


def test_a_failed_purchase_email_does_not_break_checkout(h, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("smtp exploded")
    monkeypatch.setattr(email_service, "_send", boom)
    r = h.client.post(BUY, json=_purchase())
    assert r.status_code == 201 and r.json()["status"] == "ISSUED"
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    eid = h.client.get(f"{ADM}/enquiries", headers=H).json()["items"][0]["id"]
    last = h.client.get(f"{ADM}/enquiries/{eid}", headers=H).json()["activity"][-1]["body"]
    assert last.startswith("Email not sent to asha@tt-qa.com: purchase confirmation")
