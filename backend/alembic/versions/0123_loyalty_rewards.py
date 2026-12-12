"""Loyalty & Rewards — DEMO points programme (Demo Enhancement Pack, Feature 3).

Creates ``loyalty_members`` and ``loyalty_ledger``. No rows are seeded: a member
is provisioned on the customer's first visit to the Rewards screen (a demo
welcome bonus + a couple of sample demo entries), so the tables start empty and
fill per real signed-in customer.

SIMULATED POINTS ONLY. These tables hold demo points with no monetary value;
nothing here touches the payment, refund or booking-amount maths. DEPENDS ON
0122 (down_revision); DOWNGRADE drops both tables.
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "0123_loyalty_rewards"
down_revision: Union[str, None] = "0122_hotel_videos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "loyalty_members",
        sa.Column("member_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.BigInteger(),
                  sa.ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False),
        sa.Column("points_balance", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("lifetime_points", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("customer_id", name="uq_loyalty_member_customer"),
        sa.CheckConstraint("points_balance >= 0", name="ck_loyalty_balance_nonneg"),
        sa.CheckConstraint("lifetime_points >= 0", name="ck_loyalty_lifetime_nonneg"),
    )
    op.create_table(
        "loyalty_ledger",
        sa.Column("entry_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("member_id", sa.BigInteger(),
                  sa.ForeignKey("loyalty_members.member_id", ondelete="CASCADE"), nullable=False),
        sa.Column("delta", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="earn"),
        sa.Column("description", sa.String(length=160), nullable=False),
        sa.Column("reference", sa.String(length=60), nullable=True),
        sa.Column("balance_after", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_loyalty_ledger_member", "loyalty_ledger", ["member_id", "entry_id"])
    # DATABASE-LEVEL IDEMPOTENCY GUARD. A member may hold at most one ledger
    # entry per (non-null) reference, so a duplicated or retried simulate-earn
    # request carrying the same reference cannot earn twice even under a race.
    # Partial, so the many reference-less entries (e.g. the welcome bonus) are
    # unaffected.
    op.create_index(
        "uq_loyalty_ledger_member_ref", "loyalty_ledger", ["member_id", "reference"],
        unique=True, postgresql_where=sa.text("reference IS NOT NULL"),
        sqlite_where=sa.text("reference IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_loyalty_ledger_member_ref", table_name="loyalty_ledger")
    op.drop_index("ix_loyalty_ledger_member", table_name="loyalty_ledger")
    op.drop_table("loyalty_ledger")
    op.drop_table("loyalty_members")
