"""Travel Insurance — website checkout, admin desk and policy PDFs, end to end.

    python tests/verify_insurance.py            # against JPW_BASE (default http://127.0.0.1:8000)

WHAT THIS PROTECTS

1. **A website purchase is stored and issued.** The public checkout returns a
   booking id, a policy number and a download token, and refuses a total that
   does not add up (the server re-checks base - discount + GST).
2. **The policy PDF reaches only its owner.** With the purchase's token it
   downloads; with a wrong token, no token, or another reference it is a 404,
   so a booking number alone reveals nothing.
3. **The admin desk is a B2C grant.** ``b2c.insurance.view`` reads and
   ``b2c.insurance.manage`` works it, granted to each admin explicitly; no
   session is refused; a Super Admin holds every B2C scope. ``JPW_ADMIN_*``
   must be an admin holding ``b2c.insurance.manage``.
4. **The desk flow runs in order, and only in order.** New -> Quoted -> Paid
   -> Issued, with GST worked out on the server, a payment refused before a
   quote, the insurer's PDF stored on issue and served back byte for byte.
5. **Cancel, messages and counts** change what the desk reads back.

Every row this script creates uses a unique ``ins-verify-*`` email and is
deleted at the end (files included), pass or fail.

EMAIL. The desk now emails customers for real when the server has SMTP set
up. This script keeps that to two messages: quotes and messages go by WhatsApp
(not connected, so nothing leaves), and the purchase confirmation and the
issued-policy email go to ``@example.com`` addresses, a domain that accepts no
mail (RFC 7505 null MX).

Skips with exit 0 when
migration 0107 is not applied.
"""
import datetime as dt
import sys
import time
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))

import minihttp as requests  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database.session import SessionLocal  # noqa: E402
from config import ADMIN, BASE, PDF, SUPER, Checker, H, login  # noqa: E402

check = Checker()
TAG = f"ins-verify-{int(time.time())}"
ADM = f"{BASE}/api/admin/insurance"
BUY = f"{BASE}/api/customer/insurance/purchases"


def day(n: int) -> str:
    return (dt.date.today() + dt.timedelta(days=n)).isoformat()


def purchase(**over):
    body = {
        "trip_type": "single", "plan_type": "regular", "destination": "Schengen countries",
        "start_date": day(7), "end_date": day(11), "email": f"{TAG}-web@example.com", "mobile": "9876543210",
        "city": "Hyderabad",
        "travellers": [{"full_name": "Verify Traveller", "date_of_birth": "1990-05-02", "gender": "F",
                        "passport_number": "K1234567", "nominee_name": "Verify Nominee", "nominee_relation": "Spouse"}],
        "insurer": "HDFC ERGO", "plan_name": "Explorer Gold", "sum_insured": "$1,00,000",
        "base_premium": "2000.00", "discount": "500.00", "gst": "270.00", "total_premium": "1770.00",
        "promo_code": "JPSAFE25", "payment_method": "upi",
    }
    body.update(over)
    return requests.post(BUY, json=body)


def cleanup():
    from app.services import storage
    db = SessionLocal()
    try:
        files = db.execute(text(
            "SELECT a.file_path FROM insurance_activity a JOIN insurance_enquiries e ON e.id = a.enquiry_id "
            "WHERE e.email LIKE :t AND a.file_path IS NOT NULL"), {"t": f"{TAG}%"}).scalars().all()
        for f in files:
            storage.backend.delete(f)
        n = db.execute(text("DELETE FROM insurance_enquiries WHERE email LIKE :t"), {"t": f"{TAG}%"}).rowcount
        db.commit()
        print(f"\n  cleanup: removed {n} enquiries and {len(files)} files created by this run")
    finally:
        db.close()


def main() -> int:
    db = SessionLocal()
    try:
        has_tables = db.execute(text("SELECT to_regclass('insurance_enquiries')")).scalar()
    finally:
        db.close()
    if not has_tables:
        print("SKIP: migration 0107_travel_insurance is not applied.")
        return 0

    try:
        print("\n=== 1. Website purchase ===")
        r = purchase()
        check("purchase is created (201)", r.status_code == 201, r.text[:200])
        out = r.json() if r.status_code == 201 else {}
        check("purchase is issued immediately", out.get("status") == "ISSUED")
        check("booking id and policy number are returned",
              str(out.get("booking_reference", "")).startswith("JPI-") and "/TRV/" in str(out.get("policy_number", "")))
        check("demo payment is marked as demo", str(out.get("payment_reference", "")).startswith("pay_demo_"))
        check("a total that does not add up is refused (422)", purchase(total_premium="99.00").status_code == 422)
        check("an end date before the start is refused (422)", purchase(end_date=day(1)).status_code == 422)

        print("\n=== 2. Policy PDF access ===")
        ref, token = out.get("enquiry_reference", "INS-0"), out.get("download_token", "")
        url = f"{BASE}/api/customer/insurance/policies/{ref}/pdf"
        r = requests.get(f"{url}?token={token}")
        check("the purchase's token downloads a PDF", r.status_code == 200 and r.content[:5] == b"%PDF-", r.status_code)
        check("no token is a 404", requests.get(url).status_code == 404)
        check("a wrong token is a 404", requests.get(f"{url}?token={'0' * 40}").status_code == 404)
        check("another reference with this token is a 404",
              requests.get(f"{BASE}/api/customer/insurance/policies/INS-999999/pdf?token={token}").status_code == 404)

        print("\n=== 3. Who may open the desk ===")
        admin = H(login(*ADMIN))
        check("no session is refused", requests.get(f"{ADM}/enquiries").status_code in (401, 403))
        check("an Admin with b2c.insurance.manage can list enquiries",
              requests.get(f"{ADM}/enquiries", headers=admin).status_code == 200)
        try:
            su = H(login(*SUPER))
            check("a Super Admin holds the B2C scope (200)", requests.get(f"{ADM}/counts", headers=su).status_code == 200)
        except AssertionError as exc:
            print(f"  SKIP  Super Admin access -- cannot sign the Super Admin in here ({str(exc)[:80]})")
        # The purchase confirmation is emailed after the checkout response; its
        # real outcome lands on the timeline a moment later.
        found = requests.get(f"{ADM}/enquiries?search={ref}", headers=admin).json().get("items", [])
        last = ""
        for _ in range(20):
            if not found:
                break
            acts = requests.get(f"{ADM}/enquiries/{found[0]['id']}", headers=admin).json().get("activity", [])
            last = acts[-1]["body"] if acts else ""
            if last.startswith("Email "):
                break
            time.sleep(0.5)
        check("the purchase confirmation email's outcome is recorded", "purchase confirmation" in last, last[:120])

        print("\n=== 4. Desk flow ===")
        r = requests.post(f"{ADM}/enquiries", headers=admin, json={
            "customer_name": "Verify Desk", "email": f"{TAG}-desk@example.com", "mobile": "9123456780",
            "destination": "Thailand", "start_date": day(20), "end_date": day(27), "number_of_travellers": 2,
            "source": "phone", "customer_note": "verify_insurance.py"})
        check("desk enquiry is created as NEW", r.status_code == 201 and r.json()["status"] == "NEW", r.text[:200])
        eid = r.json()["id"]
        check("payment before a quote is refused (409)", requests.post(
            f"{ADM}/enquiries/{eid}/payment", headers=admin, json={"method": "upi", "reference": "UTR1"}).status_code == 409)
        r = requests.post(f"{ADM}/enquiries/{eid}/quotes", headers=admin, json={
            "insurer": "Tata AIG", "plan_name": "Travel Guard Essential", "sum_insured": "$50,000",
            "premium": "1000", "discount": "100", "channels": ["whatsapp"]})
        d = r.json()
        check("quote moves it to QUOTED", r.status_code == 200 and d["status"] == "QUOTED", r.text[:200])
        check("an unconnected channel is shown as not sent",
              d.get("activity", [{}])[-1].get("body", "").startswith("WhatsApp not sent"))
        check("GST is worked out on the server (18% of 900)",
              D(d.get("gst", "0")) == D("162.00") and D(d.get("total_premium", "0")) == D("1062.00"))
        r = requests.post(f"{ADM}/enquiries/{eid}/payment", headers=admin, json={"method": "bank_transfer", "reference": "UTR998877"})
        check("payment moves it to PAID", r.status_code == 200 and r.json()["status"] == "PAID")
        check("a short policy number is refused (422)", requests.post(
            f"{ADM}/enquiries/{eid}/issue", headers=admin, data={"policy_number": "x1"},
            files={"file": ("policy.pdf", PDF, "application/pdf")}).status_code == 422)
        r = requests.post(f"{ADM}/enquiries/{eid}/issue", headers=admin, data={"policy_number": "TAIG/TRV/2026/7654321"},
                          files={"file": ("policy.pdf", PDF, "application/pdf")})
        check("upload + issue moves it to ISSUED", r.status_code == 200 and r.json()["status"] == "ISSUED", r.text[:200])
        last = r.json()["activity"][-1]["body"] if r.status_code == 200 else ""
        check("issuing records the policy email's real outcome", last.startswith("Email "), last[:120])
        r = requests.get(f"{ADM}/enquiries/{eid}/policy-pdf", headers=admin)
        check("the desk gets the uploaded PDF back byte for byte", r.status_code == 200 and r.content == PDF)
        check("a quote on an issued policy is refused (409)", requests.post(
            f"{ADM}/enquiries/{eid}/quotes", headers=admin,
            json={"insurer": "Tata AIG", "plan_name": "X Plan", "premium": "10"}).status_code == 409)

        print("\n=== 5. Cancel, messages, counts ===")
        before = requests.get(f"{ADM}/counts", headers=admin).json()
        r = requests.post(f"{ADM}/enquiries", headers=admin, json={
            "customer_name": "Verify Cancel", "email": f"{TAG}-cancel@example.com", "mobile": "9123456781",
            "destination": "Japan", "start_date": day(30), "end_date": day(35)})
        cid = r.json()["id"]
        r = requests.post(f"{ADM}/enquiries/{cid}/messages", headers=admin,
                          json={"body": "Sharing options shortly", "channel": "whatsapp"})
        check("a message is logged on the timeline",
              r.status_code == 200 and [a["kind"] for a in r.json()["activity"]][-2:] == ["message_out", "event"])
        r = requests.post(f"{ADM}/enquiries/{cid}/cancel", headers=admin, json={"reason": "Verify run cancellation"})
        check("cancel moves it to CANCELLED", r.status_code == 200 and r.json()["status"] == "CANCELLED")
        after = requests.get(f"{ADM}/counts", headers=admin).json()
        check("counts follow (cancelled +1)", after["cancelled"] == before["cancelled"] + 1, (before, after))
        r = requests.get(f"{ADM}/enquiries?search={TAG}", headers=admin)
        check("search finds this run's enquiries", r.status_code == 200 and r.json()["total"] == 3, r.json().get("total"))
    finally:
        cleanup()

    return check.report()


if __name__ == "__main__":
    sys.exit(main())
