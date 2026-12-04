"""travel insurance — enquiries, travellers, quotes and activity

Revision ID: 0106_travel_insurance
Revises: 0105_supplier_api_calls
Create Date: 2026-12-04

Server storage for the Travel Insurance page (insurance-flow.js) and the
admin Travel Insurance desk (admin-b2c-insurance.js), which until now kept
everything in the browser.

- ``insurance_enquiries``: one row per request, from a website checkout or
  created by the desk. Contact details are plain columns (the buyer may not be
  signed in); ``customer_id`` is a plain column, NOT a foreign key, for the
  same B2C/B2B isolation reason migration 0091 gives for ``package_id``.
- ``insurance_travellers``: the insured people on an enquiry.
- ``insurance_quotes``: quotations the desk sent; the latest one counts.
- ``insurance_activity``: the timeline — status events, messages and
  uploaded documents (files live under ``uploads/``).

There is no insurer or payment API yet, so premiums, payment references and
policy numbers are stored as values the desk or the demo checkout supplies.

Reference numbers ``INS-0043`` come from ``seq_insurance_enquiry_number``.
Additive and standalone: new tables nothing else references.

HAND-WRITTEN to track the ``Insurance*`` models in ``app.models_v2`` exactly.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0106_travel_insurance"
down_revision: Union[str, None] = "0105_supplier_api_calls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEQUENCE = "seq_insurance_enquiry_number"
STATUSES = ("NEW", "QUOTED", "PAID", "ISSUED", "CANCELLED")


def _ts(name: str, nullable: bool = False, default: bool = True) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default else None,
    )


def _enquiry_fk() -> sa.Column:
    return sa.Column(
        "enquiry_id",
        sa.BigInteger(),
        sa.ForeignKey("insurance_enquiries.id", ondelete="CASCADE"),
        nullable=False,
    )


def _admin_fk(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), sa.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.execute(f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE} START WITH 1 INCREMENT BY 1")

    op.create_table(
        "insurance_enquiries",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("enquiry_reference", sa.String(length=40), nullable=False),
        sa.Column("booking_reference", sa.String(length=40), nullable=True),
        # NOT sa.ForeignKey("customers...") — see the module docstring.
        sa.Column("customer_id", sa.BigInteger(), nullable=True),
        sa.Column("customer_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("mobile_number", sa.String(length=30), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("trip_type", sa.String(length=20), nullable=False, server_default="single"),
        sa.Column("plan_type", sa.String(length=20), nullable=False, server_default="regular"),
        sa.Column("destination", sa.String(length=120), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("number_of_travellers", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source", sa.String(length=20), nullable=False, server_default="website"),
        sa.Column("customer_note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="NEW"),
        sa.Column("insurer", sa.String(length=80), nullable=True),
        sa.Column("plan_name", sa.String(length=120), nullable=True),
        sa.Column("sum_insured", sa.String(length=40), nullable=True),
        sa.Column("base_premium", sa.Numeric(12, 2), nullable=True),
        sa.Column("discount", sa.Numeric(12, 2), nullable=True),
        sa.Column("gst", sa.Numeric(12, 2), nullable=True),
        sa.Column("total_premium", sa.Numeric(12, 2), nullable=True),
        sa.Column("promo_code", sa.String(length=30), nullable=True),
        sa.Column("payment_method", sa.String(length=30), nullable=True),
        sa.Column("payment_reference", sa.String(length=80), nullable=True),
        _ts("paid_at", nullable=True, default=False),
        sa.Column("policy_number", sa.String(length=60), nullable=True),
        _ts("issued_at", nullable=True, default=False),
        _ts("cancelled_at", nullable=True, default=False),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        _admin_fk("assigned_admin_id"),
        sa.Column("admin_notes", sa.Text(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("enquiry_reference", name="uq_insurance_enquiries_reference"),
        sa.UniqueConstraint("booking_reference", name="uq_insurance_enquiries_booking_reference"),
        sa.CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in STATUSES) + ")",
            name="ck_insurance_enq_status",
        ),
        sa.CheckConstraint("trip_type IN ('single','annual')", name="ck_insurance_enq_trip_type"),
        sa.CheckConstraint("plan_type IN ('regular','student')", name="ck_insurance_enq_plan_type"),
        sa.CheckConstraint("number_of_travellers BETWEEN 1 AND 9", name="ck_insurance_enq_travellers"),
        sa.CheckConstraint("end_date >= start_date", name="ck_insurance_enq_dates"),
    )
    op.create_index("ix_insurance_enquiries_status", "insurance_enquiries", ["status"])
    op.create_index("ix_insurance_enquiries_created_at", "insurance_enquiries", [sa.text("created_at DESC")])
    op.create_index("ix_insurance_enquiries_customer", "insurance_enquiries", ["customer_id"])
    op.create_index("ix_insurance_enquiries_email", "insurance_enquiries", ["email"])

    op.create_table(
        "insurance_travellers",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _enquiry_fk(),
        sa.Column("position", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(length=10), nullable=True),
        sa.Column("passport_number", sa.String(length=20), nullable=True),
        sa.Column("nominee_name", sa.String(length=150), nullable=True),
        sa.Column("nominee_relation", sa.String(length=40), nullable=True),
        sa.Column("pre_existing_condition", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_insurance_travellers_enquiry", "insurance_travellers", ["enquiry_id"])

    op.create_table(
        "insurance_quotes",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _enquiry_fk(),
        sa.Column("insurer", sa.String(length=80), nullable=False),
        sa.Column("plan_name", sa.String(length=120), nullable=False),
        sa.Column("sum_insured", sa.String(length=40), nullable=True),
        sa.Column("premium", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("gst", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("total", sa.Numeric(12, 2), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("channels", JSONB(), nullable=True),
        _admin_fk("sent_by_admin_id"),
        _ts("created_at"),
        sa.CheckConstraint(
            "premium >= 0 AND discount >= 0 AND gst >= 0 AND total >= 0",
            name="ck_insurance_quote_amounts",
        ),
    )
    op.create_index("ix_insurance_quotes_enquiry", "insurance_quotes", ["enquiry_id"])

    op.create_table(
        "insurance_activity",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _enquiry_fk(),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=True),
        sa.Column("file_path", sa.String(length=300), nullable=True),
        sa.Column("file_name", sa.String(length=200), nullable=True),
        _admin_fk("actor_admin_id"),
        _ts("created_at"),
        sa.CheckConstraint(
            "kind IN ('event','message_in','message_out','document')",
            name="ck_insurance_activity_kind",
        ),
    )
    op.create_index("ix_insurance_activity_enquiry", "insurance_activity", ["enquiry_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_insurance_activity_enquiry", table_name="insurance_activity")
    op.drop_table("insurance_activity")
    op.drop_index("ix_insurance_quotes_enquiry", table_name="insurance_quotes")
    op.drop_table("insurance_quotes")
    op.drop_index("ix_insurance_travellers_enquiry", table_name="insurance_travellers")
    op.drop_table("insurance_travellers")
    for ix in (
        "ix_insurance_enquiries_email",
        "ix_insurance_enquiries_customer",
        "ix_insurance_enquiries_created_at",
        "ix_insurance_enquiries_status",
    ):
        op.drop_index(ix, table_name="insurance_enquiries")
    op.drop_table("insurance_enquiries")
    op.execute(f"DROP SEQUENCE IF EXISTS {SEQUENCE}")
