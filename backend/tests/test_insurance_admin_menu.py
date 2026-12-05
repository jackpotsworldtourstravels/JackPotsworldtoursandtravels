"""Travel Insurance admin menu — Dashboard and Insurers & Plans, over HTTP.

Proves, on the shared V2 SQLite harness:
  * the dashboard counts the pipeline, the period figures, sources,
    destinations and insurers, and raises the alerts the desk should act on;
  * the plans catalogue: view-only admins read it, only manage changes it,
    duplicates are refused, and hiding a plan removes it from the public
    website list at once while the desk still sees it;
  * the public plan list needs no sign-in.
"""
from __future__ import annotations

from decimal import Decimal

from app.models_v2 import UserRole
from app.auth.rbac import P
from tests.test_insurance_http import ADM, BUY, DESK, PDF, _desk_enquiry, _purchase, _quote, h  # noqa: F401

PUBLIC = "/api/insurance/plans"
PLAN = {
    "code": "icici-plus", "insurer": "ICICI Lombard", "name": "Overseas Travel Plus",
    "sum_insured_usd": 100000, "base_price": "420", "per_day_price": "64", "tag": "recommended",
    "perks": ["Cashless hospitalisation abroad", "  ", "Passport loss ₹10,000"],
    "benefits": {"Deductible": "$50"}, "sort_order": 10,
}


# ------------------------------------------------------------------ dashboard
def test_dashboard_pipeline_period_and_alerts(h):
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    h.client.post(BUY, json=_purchase())                        # website, ISSUED, HDFC ERGO ₹1,770
    quoted = _desk_enquiry(h, H)["id"]                          # phone, Thailand
    _quote(h, H, quoted)                                        # QUOTED ₹1,062
    paid = _desk_enquiry(h, H, source="whatsapp", destination="Japan")["id"]
    _quote(h, H, paid)
    h.client.post(f"{ADM}/enquiries/{paid}/payment", headers=H, json={"method": "upi", "reference": "UTR1"})
    _desk_enquiry(h, H, destination="Thailand")                 # NEW
    h.client.post(f"{ADM}/enquiries/{quoted}/messages", headers=H,
                  json={"body": "Is scuba covered?", "channel": "whatsapp", "direction": "in"})

    r = h.client.get(f"{ADM}/dashboard", headers=H)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["period_days"] == 30
    c = d["counts"]
    assert (c["total"], c["new"], c["quoted"], c["paid"], c["issued"]) == (4, 1, 1, 1, 1)
    assert Decimal(d["quoted_amount"]) == Decimal("1062.00")
    assert d["enquiries_in_period"] == 4 and d["policies_issued"] == 1
    # Paid and issued both count as collected premium.
    assert Decimal(d["premium_collected"]) == Decimal("1770.00") + Decimal("1062.00")
    assert {x["name"]: x["count"] for x in d["by_source"]} == {"Phone": 2, "Website": 1, "WhatsApp": 1}
    assert d["top_destinations"][0] == {"name": "Thailand", "count": 2, "amount": "0"}
    insurers = {x["name"]: Decimal(x["amount"]) for x in d["top_insurers"]}
    assert insurers == {"HDFC ERGO": Decimal("1770.00"), "Tata AIG": Decimal("1062.00")}
    keys = {a["key"]: a for a in d["alerts"]}
    assert keys["policy_pending"]["count"] == 1 and keys["policy_pending"]["screen"] == "policies"
    assert keys["unanswered"]["count"] == 1 and keys["unanswered"]["screen"] == "messages"
    assert "new_waiting" not in keys            # the NEW one is minutes old, not 24 hours
    assert len(d["recent"]) == 4 and d["recent"][0]["status"] == "NEW"

    assert h.client.get(f"{ADM}/dashboard?days=0", headers=H).json()["period_days"] is None
    assert h.client.get(f"{ADM}/dashboard?days=12", headers=H).status_code == 422


def test_dashboard_needs_a_scope(h):
    plain = h.user(UserRole.ADMIN, name="No Grant")["headers"]
    assert h.client.get(f"{ADM}/dashboard", headers=plain).status_code == 403
    viewer = h.user(UserRole.ADMIN, name="Viewer", permissions=[P.B2C_INSURANCE_VIEW])["headers"]
    assert h.client.get(f"{ADM}/dashboard", headers=viewer).status_code == 200


# --------------------------------------------------------------------- plans
def test_plans_catalogue_and_website_list(h):
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    assert h.client.get(PUBLIC).json() == []

    r = h.client.post(f"{ADM}/plans", headers=H, json=PLAN)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["tag"] == "RECOMMENDED" and p["perks"] == ["Cashless hospitalisation abroad", "Passport loss ₹10,000"]
    assert p["on_website"] and p["is_active"] and p["sold"] == 0
    h.client.post(f"{ADM}/plans", headers=H, json={**PLAN, "code": "tata-ess", "insurer": "Tata AIG",
                                                   "name": "Travel Guard Essential", "sort_order": 5})

    web = h.client.get(PUBLIC).json()
    assert [x["code"] for x in web] == ["tata-ess", "icici-plus"]        # display order
    assert "on_website" not in web[0] and "id" not in web[0]

    # Duplicates are refused: same code, or the same plan name for the insurer.
    assert h.client.post(f"{ADM}/plans", headers=H, json=PLAN).status_code == 409
    assert h.client.post(f"{ADM}/plans", headers=H, json={**PLAN, "code": "other"}).status_code == 409
    assert h.client.post(f"{ADM}/plans", headers=H, json={**PLAN, "code": "Bad Code!"}).status_code == 422

    # Hiding a plan takes it off the website; the desk still sees it.
    r = h.client.patch(f"{ADM}/plans/{p['id']}", headers=H, json={"on_website": False, "base_price": "450"})
    assert r.status_code == 200 and r.json()["on_website"] is False and Decimal(r.json()["base_price"]) == 450
    assert [x["code"] for x in h.client.get(PUBLIC).json()] == ["tata-ess"]
    assert len(h.client.get(f"{ADM}/plans", headers=H).json()) == 2
    # Switched off entirely: gone from the website even if marked for it.
    tata = next(x for x in h.client.get(f"{ADM}/plans", headers=H).json() if x["code"] == "tata-ess")
    h.client.patch(f"{ADM}/plans/{tata['id']}", headers=H, json={"is_active": False})
    assert h.client.get(PUBLIC).json() == []

    assert h.client.patch(f"{ADM}/plans/{p['id']}", headers=H, json={"name": None}).status_code == 422
    assert h.client.patch(f"{ADM}/plans/{p['id']}", headers=H,
                          json={"insurer": "Tata AIG", "name": "Travel Guard Essential"}).status_code == 409
    assert h.client.patch(f"{ADM}/plans/999", headers=H, json={"tag": "x"}).status_code == 404


def test_plans_count_what_was_sold(h):
    H = h.user(UserRole.ADMIN, permissions=DESK)["headers"]
    h.client.post(f"{ADM}/plans", headers=H, json={**PLAN, "code": "hdfc-gold", "insurer": "HDFC ERGO",
                                                   "name": "Explorer Gold"})
    h.client.post(BUY, json=_purchase())
    h.client.post(BUY, json=_purchase())
    assert h.client.get(f"{ADM}/plans", headers=H).json()[0]["sold"] == 2


def test_plans_view_reads_manage_writes(h):
    viewer = h.user(UserRole.ADMIN, name="Viewer", permissions=[P.B2C_INSURANCE_VIEW])["headers"]
    assert h.client.get(f"{ADM}/plans", headers=viewer).status_code == 200
    assert h.client.post(f"{ADM}/plans", headers=viewer, json=PLAN).status_code == 403
    plain = h.user(UserRole.ADMIN, name="No Grant")["headers"]
    assert h.client.get(f"{ADM}/plans", headers=plain).status_code == 403
