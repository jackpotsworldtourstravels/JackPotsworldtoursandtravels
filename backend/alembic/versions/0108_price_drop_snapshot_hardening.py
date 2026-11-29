"""0108 — Price Drop Protection: snapshot hardening columns.

Adds columns to ``customer_price_drop_protections`` for the full fare
equivalence check introduced in the hardening pass (Increment 2 review):

  original_return_date        — round-trip return date
  original_fare_family        — fare family / brand
  original_baggage_allowance  — baggage included
  original_cancellation_conditions — cancellation policy
  original_change_conditions  — change/rebooking policy
  original_taxes_minor        — taxes (minor units)
  original_fees_minor         — fees (minor units)
  original_total_minor        — total payable (minor units)

Also adds ``demo_confirmed`` to the claim status CHECK constraint
(a demo protection's claim cannot trigger a real refund).

All columns are nullable so existing protections (created before this
migration) remain valid. New protections capture whatever the supplier
or fare source provides.

Revision ID: 0108
Revises: 0107
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0108"
down_revision = "0107_price_drop_protection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customer_price_drop_protections") as batch:
        batch.add_column(sa.Column("original_return_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("original_fare_family", sa.String(80), nullable=True))
        batch.add_column(sa.Column("original_baggage_allowance", sa.String(200), nullable=True))
        batch.add_column(sa.Column("original_cancellation_conditions", sa.String(200), nullable=True))
        batch.add_column(sa.Column("original_change_conditions", sa.String(200), nullable=True))
        batch.add_column(sa.Column("original_taxes_minor", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("original_fees_minor", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("original_total_minor", sa.BigInteger(), nullable=True))

    # Add demo_confirmed to claim status vocabulary.
    with op.batch_alter_table("customer_price_drop_claims") as batch:
        batch.drop_constraint("ck_price_drop_claim_status")
        batch.create_check_constraint(
            "ck_price_drop_claim_status",
            "status IN ('detected', 'confirmed', 'demo_confirmed', 'benefit_pending', "
            "'benefit_processing', 'benefit_paid', 'rejected', 'expired')",
        )


def downgrade() -> None:
    with op.batch_alter_table("customer_price_drop_claims") as batch:
        batch.drop_constraint("ck_price_drop_claim_status")
        batch.create_check_constraint(
            "ck_price_drop_claim_status",
            "status IN ('detected', 'confirmed', 'benefit_pending', "
            "'benefit_processing', 'benefit_paid', 'rejected', 'expired')",
        )

    with op.batch_alter_table("customer_price_drop_protections") as batch:
        batch.drop_column("original_total_minor")
        batch.drop_column("original_fees_minor")
        batch.drop_column("original_taxes_minor")
        batch.drop_column("original_change_conditions")
        batch.drop_column("original_cancellation_conditions")
        batch.drop_column("original_baggage_allowance")
        batch.drop_column("original_fare_family")
        batch.drop_column("original_return_date")
