"""travel insurance — the Insurers & Plans catalogue

Revision ID: 0108_insurance_plans
Revises: 0107_travel_insurance
Create Date: 2026-12-05

``insurance_plans``: the plans the admin Travel Insurance desk quotes from and
the website's /insurance page lists (Travel Insurance → Insurers & Plans).
Until now both kept their own hard-coded list.

Seeded with the five plans the website already sold and the four extra plans
the desk quoted, so nothing changes for customers on the day this ships: the
website plans are ``on_website``, the desk-only ones are not.

Additive and standalone: a new table nothing else references. Enquiries keep
the insurer and plan name as text, as before.

HAND-WRITTEN to track ``app.models_v2.InsurancePlan`` exactly.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0108_insurance_plans"
down_revision: Union[str, None] = "0107_travel_insurance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# code, insurer, name, cover USD, base, per day, tag, student only, on website, perks, benefits
SEED = [
    ("tata-ess", "Tata AIG", "Travel Guard Essential", 50000, 290, 39, None, False, True,
     ["Cashless hospitalisation abroad", "Checked-in baggage loss ₹15,000", "Flight delay ₹3,000 (after 6 hours)"],
     {"Trip cancellation": "₹25,000", "Passport loss": "₹5,000", "Personal accident": "₹5,00,000",
      "Adventure sports": "Not covered", "Deductible": "$100", "Schengen compliant": "No"}),
    ("icici-plus", "ICICI Lombard", "Overseas Travel Plus", 100000, 420, 64, "RECOMMENDED", False, True,
     ["Cashless hospitalisation abroad", "Trip cancellation ₹50,000", "Passport loss ₹10,000"],
     {"Checked-in baggage": "₹25,000", "Flight delay": "₹5,000", "Personal accident": "₹10,00,000",
      "Adventure sports": "Not covered", "Deductible": "$50", "Schengen compliant": "Yes"}),
    ("hdfc-gold", "HDFC ERGO", "Explorer Gold", 100000, 515, 84, "SCHENGEN COMPLIANT", False, True,
     ["Cashless hospitalisation abroad", "Adventure sports cover", "Personal liability $25,000"],
     {"Trip cancellation": "₹50,000", "Checked-in baggage": "₹30,000", "Passport loss": "₹10,000",
      "Personal accident": "₹10,00,000", "Deductible": "Nil", "Schengen compliant": "Yes"}),
    ("bajaj-max", "Bajaj Allianz", "Travel Elite Max", 250000, 690, 102, "HIGHEST COVER", False, True,
     ["Cashless hospitalisation abroad", "Trip cancellation ₹1,00,000", "Home burglary while away ₹50,000"],
     {"Checked-in baggage": "₹50,000", "Flight delay": "₹10,000", "Personal accident": "₹25,00,000",
      "Adventure sports": "Covered", "Deductible": "Nil", "Schengen compliant": "Yes"}),
    ("tata-stu", "Tata AIG", "Student Guard", 100000, 610, 22, "FOR STUDENTS", True, True,
     ["Cashless hospitalisation abroad", "Study interruption ₹2,00,000", "Sponsor protection ₹5,00,000"],
     {"Bail bond": "$1,000", "Passport loss": "₹10,000", "Personal accident": "₹10,00,000",
      "Mental health cover": "Covered", "Deductible": "$100", "Schengen compliant": "Yes"}),
    ("tata-plus", "Tata AIG", "Travel Guard Plus", 100000, 400, 124, None, False, False, [], {}),
    ("icici-max", "ICICI Lombard", "Overseas Travel Max", 250000, 640, 130, None, False, False, [], {}),
    ("hdfc-silver", "HDFC ERGO", "Explorer Silver", 50000, 260, 70, None, False, False, [], {}),
    ("bajaj-elite", "Bajaj Allianz", "Travel Elite", 100000, 430, 90, None, False, False, [], {}),
]


def upgrade() -> None:
    plans = op.create_table(
        "insurance_plans",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("insurer", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("sum_insured_usd", sa.Integer(), nullable=False),
        sa.Column("base_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("per_day_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("tag", sa.String(length=40), nullable=True),
        sa.Column("student_only", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("perks", JSONB(), nullable=True),
        # Plain JSON: JSONB would sort the benefit labels instead of keeping their order.
        sa.Column("benefits", sa.JSON(), nullable=True),
        sa.Column("on_website", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("code", name="uq_insurance_plans_code"),
        sa.UniqueConstraint("insurer", "name", name="uq_insurance_plans_insurer_name"),
        sa.CheckConstraint("sum_insured_usd > 0 AND base_price >= 0 AND per_day_price >= 0",
                           name="ck_insurance_plans_amounts"),
    )
    op.bulk_insert(plans, [
        {"code": c, "insurer": i, "name": n, "sum_insured_usd": cover, "base_price": base,
         "per_day_price": day, "tag": tag, "student_only": stu, "on_website": web,
         "perks": perks, "benefits": benefits, "is_active": True, "sort_order": pos * 10}
        for pos, (c, i, n, cover, base, day, tag, stu, web, perks, benefits) in enumerate(SEED)
    ])


def downgrade() -> None:
    op.drop_table("insurance_plans")
