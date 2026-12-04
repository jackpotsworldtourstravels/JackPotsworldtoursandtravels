"""Fill the Travel Insurance desk with realistic demo enquiries on a LOCAL database.

    python backend/scripts/seed_insurance_demo.py           # add the demo set once
    python backend/scripts/seed_insurance_demo.py --reset   # remove it and add it again
    python backend/scripts/seed_insurance_demo.py --remove  # remove it only

Ten enquiries across every status (New, Quoted, Paid, Issued, Cancelled, and
two expired policies), with travellers, quotes, payments, a timeline and a few
customer messages, dated relative to today so the desk always looks current.

Demo rows are marked with ``admin_notes = DEMO_MARK`` and are the only rows
``--reset``/``--remove`` touch; real website purchases and desk enquiries are
never deleted. No policy PDFs are attached (the demo has no insurer documents).

Like seed_account.py, this refuses to run against a database that does not look
local. It is a development tool.
"""
import argparse
import datetime as dt
import sys
from decimal import Decimal
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import delete, func, select, text  # noqa: E402

from app.config import settings  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.models_v2 import (  # noqa: E402
    InsuranceActivity,
    InsuranceEnquiry,
    InsuranceQuote,
    InsuranceTraveller,
)
from app.services.insurance_service import SEQUENCE, _policy_number  # noqa: E402
from seed_account import looks_local  # noqa: E402

DEMO_MARK = "Demo data (seed_insurance_demo.py)"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.date.today()
GST = Decimal("0.18")


def at(days: int, hh: int = 10, mm: int = 0) -> dt.datetime:
    d = TODAY + dt.timedelta(days=days)
    return dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST)


def day(n: int) -> dt.date:
    return TODAY + dt.timedelta(days=n)


def money(premium: int, discount: int = 0) -> dict:
    p, d = Decimal(premium), Decimal(discount)
    gst = ((p - d) * GST).quantize(Decimal("0.01"))
    return {"base_premium": p, "discount": d, "gst": gst, "total_premium": p - d + gst}


# name, dob, gender, passport, nominee, relation
T = tuple[str, str, str, str, str, str]

DEMO: list[dict] = [
    dict(name="Rajesh Kumar", mobile="+919848022671", email="rajesh.kumar@gmail.com", city="Hyderabad",
         dest="Thailand", start=7, end=11, source="website", status="PAID", created=at(0, 10, 32),
         plan=("ICICI Lombard", "Overseas Travel Plus", "$1,00,000", 1284, 0), pay=("upi", "TXN-HD7731920", at(0, 10, 35)),
         trav=[("Rajesh Kumar", "1988-03-14", "M", "N4829137", "Priya Kumar", "Spouse"),
               ("Priya Kumar", "1990-07-22", "F", "P7731840", "Rajesh Kumar", "Spouse")],
         msgs=[("in", "whatsapp", "Paid just now. When will I get the policy?", at(0, 10, 40))]),
    dict(name="Anita Sharma", mobile="+919900145732", email="anita.sharma93@gmail.com", city="Bengaluru",
         dest="Schengen countries", start=18, end=31, source="whatsapp", status="QUOTED", created=at(-1, 14, 15),
         quote=("HDFC ERGO", "Explorer Gold", "$1,00,000", 2486, 200, at(-1, 14, 40), 6, ["email", "whatsapp"],
                "This plan meets the Schengen visa rule of €30,000 medical cover in every member country."),
         trav=[("Anita Sharma", "1993-11-03", "F", "R2207461", "Kamal Sharma", "Parent")],
         msgs=[("in", "whatsapp", "Hi, I am visiting 5 Schengen countries. Do I need a separate policy for each?", at(-1, 14, 15)),
               ("out", "whatsapp", "One Schengen-compliant policy covers all of them. HDFC ERGO Explorer Gold meets the €30,000 visa rule.", at(-1, 14, 22)),
               ("in", "whatsapp", "Great. Can you send the quote again? I lost the email.", at(-1, 14, 25)),
               ("out", "whatsapp", "Sent again with the payment link. It is valid for a week.", at(-1, 14, 40))]),
    dict(name="Vikram Patel", mobile="+919825061188", email="vikram.patel@outlook.com", city="Ahmedabad",
         dest="United States", start=16, end=32, source="phone", status="NEW", created=at(-1, 11, 2),
         note="Visa interview next week. Wants to know if $1,00,000 cover is enough for the US.",
         trav=[("Vikram Patel", "1979-01-09", "M", "M5521093", "Hetal Patel", "Spouse")],
         msgs=[("in", "email", "Is $1,00,000 enough for the US? I have a visa interview next week.", at(-1, 11, 10))]),
    dict(name="Meera Nair", mobile="+919447032901", email="meera.nair@gmail.com", city="Kochi",
         dest="Singapore", start=6, end=10, source="website", status="ISSUED", created=at(-2, 18, 48),
         plan=("Tata AIG", "Travel Guard Essential", "$50,000", 1476, 0), pay=("netbanking", "TXN-HD7729810", at(-2, 18, 55)),
         issued=at(-1, 9, 20),
         trav=[("Meera Nair", "1985-05-17", "F", "K8823014", "Arun Nair", "Spouse"),
               ("Arun Nair", "1983-02-02", "M", "K8823015", "Meera Nair", "Spouse"),
               ("Diya Nair", "2014-09-11", "F", "T4401287", "Meera Nair", "Parent")],
         msgs=[("out", "email", "Your policy and emergency card are attached. Have a lovely trip!", at(-1, 9, 21)),
               ("in", "email", "Thanks, received the PDF.", at(-1, 9, 40))]),
    dict(name="Arjun Reddy", mobile="+919000077412", email="arjun.reddy91@gmail.com", city="Hyderabad",
         dest="United Arab Emirates", start=-5, end=-3, source="walk_in", status="CANCELLED", created=at(-6, 16, 20),
         plan=("Tata AIG", "Travel Guard Essential", "$50,000", 519, 0), pay=("upi", "TXN-HD7728402", at(-6, 16, 31)),
         cancelled=(at(-5, 11, 5), "Trip cancelled by the customer before departure"),
         trav=[("Arjun Reddy", "1991-12-25", "M", "S3390217", "Lakshmi Reddy", "Parent")]),
    dict(name="Deepika Joshi", mobile="+919769011823", email="deepika.joshi@yahoo.com", city="Mumbai",
         dest="Maldives", start=21, end=26, source="website", status="PAID", created=at(-6, 9, 15),
         plan=("ICICI Lombard", "Overseas Travel Plus", "$1,00,000", 1692, 0), pay=("card", "TXN-HD7731544", at(-6, 9, 20)),
         trav=[("Deepika Joshi", "1995-06-30", "F", "V1187320", "Rohan Joshi", "Spouse"),
               ("Rohan Joshi", "1994-04-12", "M", "V1187321", "Deepika Joshi", "Spouse")]),
    dict(name="Suresh Menon", mobile="+919895040217", email="suresh.menon62@gmail.com", city="Chennai",
         dest="Australia", start=39, end=49, source="phone", status="QUOTED", created=at(-7, 15, 40),
         quote=("Bajaj Allianz", "Travel Elite Max", "$2,50,000", 3653, 0, at(-7, 16, 0), 1, ["email"],
                "Both travellers are over 55, so we picked the plan with the highest medical cover."),
         trav=[("Suresh Menon", "1962-08-19", "M", "L6672014", "Geetha Menon", "Spouse"),
               ("Geetha Menon", "1966-03-04", "F", "L6672015", "Suresh Menon", "Spouse")]),
    dict(name="Farhan Qureshi", mobile="+919811052364", email="farhan.q@gmail.com", city="Delhi",
         dest="United Kingdom", start=14, end=27, source="email", status="NEW", created=at(-7, 12, 5),
         note="Family of four, two seniors (68 and 65). Asked for a plan suggestion.",
         trav=[("Farhan Qureshi", "1980-10-21", "M", "P9012475", "Sana Qureshi", "Spouse"),
               ("Sana Qureshi", "1984-02-08", "F", "P9012476", "Farhan Qureshi", "Spouse"),
               ("Imran Qureshi", "1956-06-15", "M", "J2210983", "Farhan Qureshi", "Child"),
               ("Nasreen Qureshi", "1959-01-01", "F", "J2210984", "Farhan Qureshi", "Child")],
         msgs=[("in", "email", "We are 4 people, 2 of us are seniors. Please suggest a plan.", at(-7, 12, 5))]),
    dict(name="Kavya Iyer", mobile="+919840011223", email="kavya.iyer@gmail.com", city="Chennai",
         dest="Schengen countries", start=-32, end=-18, source="website", status="ISSUED", created=at(-40, 20, 10),
         plan=("HDFC ERGO", "Explorer Gold", "$1,00,000", 1983, 0), pay=("upi", "TXN-HD7690012", at(-40, 20, 14)),
         issued=at(-40, 20, 14),
         trav=[("Kavya Iyer", "1996-08-08", "F", "U5512093", "Lakshmi Iyer", "Parent")]),
    dict(name="Rohit Malhotra", mobile="+919810077654", email="rohit.malhotra@gmail.com", city="Gurugram",
         dest="United States", start=-45, end=-31, source="phone", status="ISSUED", created=at(-52, 12, 0),
         quote=("Bajaj Allianz", "Travel Elite Max", "$2,50,000", 3288, 0, at(-52, 12, 30), 7, ["email", "whatsapp"], None),
         pay=("bank_transfer", "UTR 4421 7781 0093", at(-51, 17, 5)), issued=at(-50, 11, 0),
         trav=[("Rohit Malhotra", "1987-12-01", "M", "Z3310987", "Neha Malhotra", "Spouse")]),
]


def build(spec: dict, number: int) -> InsuranceEnquiry:
    created = spec["created"]
    row = InsuranceEnquiry(
        enquiry_reference=f"INS-{number:04d}",
        customer_name=spec["name"], email=spec["email"], mobile_number=spec["mobile"], city=spec["city"],
        destination=spec["dest"], start_date=day(spec["start"]), end_date=day(spec["end"]),
        number_of_travellers=len(spec["trav"]), source=spec["source"], status=spec["status"],
        customer_note=spec.get("note"), admin_notes=DEMO_MARK, created_at=created, updated_at=created,
    )
    if spec["source"] == "website":
        row.booking_reference = f"JPI-{created:%y%m%d}-{number:04d}"
    row.travellers = [
        InsuranceTraveller(position=i, full_name=n, date_of_birth=dt.date.fromisoformat(dob), gender=g,
                           passport_number=pp, nominee_name=nom, nominee_relation=rel)
        for i, (n, dob, g, pp, nom, rel) in enumerate(spec["trav"])
    ]
    events: list[InsuranceActivity] = []

    def ev(kind, body, when, channel=None):
        events.append(InsuranceActivity(kind=kind, body=body, channel=channel, created_at=when))

    label = {"website": "website", "phone": "phone", "whatsapp": "WhatsApp", "walk_in": "walk-in", "email": "email"}
    if spec["source"] == "website":
        ins, plan, *_ = spec["plan"]
        ev("event", f"Bought on the website: {ins} {plan}", created)
    else:
        ev("event", f"Enquiry received by {label[spec['source']]}", created)

    if "quote" in spec:
        ins, plan, cover, premium, discount, sent, valid_days, channels, note = spec["quote"]
        m = money(premium, discount)
        row.quotes = [InsuranceQuote(
            insurer=ins, plan_name=plan, sum_insured=cover, premium=m["base_premium"], discount=m["discount"],
            gst=m["gst"], total=m["total_premium"], valid_until=day(valid_days) if spec["status"] == "QUOTED" else sent.date() + dt.timedelta(days=valid_days),
            note=note, channels=channels, created_at=sent,
        )]
        row.insurer, row.plan_name, row.sum_insured = ins, plan, cover
        for k, v in m.items():
            setattr(row, k, v)
        ev("event", f"Quote sent: {ins} {plan}, ₹{m['total_premium']:,.2f} via {', '.join(channels)}", sent)
    if "plan" in spec:
        ins, plan, cover, premium, discount = spec["plan"]
        row.insurer, row.plan_name, row.sum_insured = ins, plan, cover
        for k, v in money(premium, discount).items():
            setattr(row, k, v)
    if "pay" in spec:
        method, ref, when = spec["pay"]
        row.payment_method, row.payment_reference, row.paid_at = method, ref, when
        ev("event", f"Payment of ₹{row.total_premium:,.2f} received ({method.replace('_', ' ')}, ref {ref})", when)
    if "issued" in spec:
        row.issued_at = spec["issued"]
        row.policy_number = _policy_number(row.insurer, 47000 + number)
        ev("event", f"Policy {row.policy_number} issued", spec["issued"])
    if "cancelled" in spec:
        when, reason = spec["cancelled"]
        row.cancelled_at, row.cancel_reason = when, reason
        ev("event", f"Enquiry cancelled: {reason}", when)
    for direction, channel, body, when in spec.get("msgs", []):
        ev("message_out" if direction == "out" else "message_in", body, when, channel)

    row.activity = sorted(events, key=lambda a: a.created_at)
    row.updated_at = max(a.created_at for a in row.activity)
    return row


def remove(db) -> int:
    ids = db.scalars(select(InsuranceEnquiry.id).where(InsuranceEnquiry.admin_notes == DEMO_MARK)).all()
    if ids:
        db.execute(delete(InsuranceEnquiry).where(InsuranceEnquiry.id.in_(ids)))
    # With nothing real left, restart references at INS-0001 rather than climbing on every reset.
    if not db.scalar(select(func.count()).select_from(InsuranceEnquiry)):
        db.execute(text(f"SELECT setval('{SEQUENCE}', 1, false)"))
    return len(ids)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--reset", action="store_true", help="remove the demo set, then add it again")
    p.add_argument("--remove", action="store_true", help="remove the demo set only")
    p.add_argument("--i-know-this-is-not-local", action="store_true")
    args = p.parse_args()

    url = settings.database_url
    if not looks_local(url) and not args.i_know_this_is_not_local:
        host = url.split("@")[-1].split("/")[0] if "@" in url else "?"
        print(f"refusing: {host} does not look like a local database.", file=sys.stderr)
        return 2

    db = SessionLocal()
    try:
        if args.reset or args.remove:
            print(f"removed {remove(db)} demo enquiries")
            if args.remove:
                db.commit()
                return 0
        elif db.scalar(select(func.count()).where(InsuranceEnquiry.admin_notes == DEMO_MARK)):
            print("demo enquiries are already there; use --reset to recreate them")
            return 0
        # Oldest first, so references rise with the date like real ones would.
        for spec in sorted(DEMO, key=lambda s: s["created"]):
            db.add(build(spec, int(db.scalar(select(func.nextval(SEQUENCE))))))
        db.commit()
        print(f"added {len(DEMO)} demo insurance enquiries")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
