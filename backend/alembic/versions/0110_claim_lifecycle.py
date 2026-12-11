"""0110 — Price Drop Claims: lifecycle and review columns.

Extends ``customer_price_drop_claims`` for the claim review/approval
workflow (Increment 4):

  reviewed_by_user_id  — admin who reviewed the claim
  reviewed_at          — when the review happened
  approved_at          — when the claim was approved for payout
  approved_by_user_id  — admin who approved (may differ from reviewer)
  rejection_reason     — mandatory when rejecting
  refund_initiated_at  — when refund was first initiated
  paid_at              — when the claim was fully paid

Updates the claim status CHECK to add ``pending_review`` and ``approved``.
These sit between ``confirmed`` and ``benefit_pending`` in the lifecycle:

  detected → confirmed → pending_review → approved → benefit_pending
                                        → rejected

``demo_confirmed`` claims skip the entire review/payout path.

All new columns are nullable so existing claims remain valid.

Revision ID: 0110_claim_lifecycle
Revises: 0109_price_drop_monitoring
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0110_claim_lifecycle"
down_revision = "0109_price_drop_monitoring"
branch_labels = None
depends_on = None

_NEW_STATUSES = (
    "'detected', 'confirmed', 'demo_confirmed', 'pending_review', 'approved', "
    "'benefit_pending', 'benefit_processing', 'benefit_paid', 'rejected', 'expired'"
)
_OLD_STATUSES = (
    "'detected', 'confirmed', 'demo_confirmed', 'benefit_pending', "
    "'benefit_processing', 'benefit_paid', 'rejected', 'expired'"
)


def upgrade() -> None:
    with op.batch_alter_table("customer_price_drop_claims") as batch:
        batch.add_column(sa.Column("reviewed_by_user_id", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("approved_by_user_id", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("rejection_reason", sa.String(500), nullable=True))
        batch.add_column(sa.Column("refund_initiated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("customer_price_drop_claims") as batch:
        batch.drop_constraint("ck_price_drop_claim_status")
        batch.create_check_constraint(
            "ck_price_drop_claim_status",
            f"status IN ({_NEW_STATUSES})",
        )


def downgrade() -> None:
    with op.batch_alter_table("customer_price_drop_claims") as batch:
        batch.drop_constraint("ck_price_drop_claim_status")
        batch.create_check_constraint(
            "ck_price_drop_claim_status",
            f"status IN ({_OLD_STATUSES})",
        )

    with op.batch_alter_table("customer_price_drop_claims") as batch:
        batch.drop_column("paid_at")
        batch.drop_column("refund_initiated_at")
        batch.drop_column("rejection_reason")
        batch.drop_column("approved_by_user_id")
        batch.drop_column("approved_at")
        batch.drop_column("reviewed_at")
        batch.drop_column("reviewed_by_user_id")
