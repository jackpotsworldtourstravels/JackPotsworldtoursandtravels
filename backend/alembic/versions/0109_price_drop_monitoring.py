"""0109 — Price Drop Protection: monitoring engine columns.

Adds monitoring lifecycle columns to ``customer_price_drop_protections``
so the monitoring engine can track when each protection was last checked
and when the next check is due:

  last_checked_at    — timestamp of the most recent monitoring run
  next_check_at      — timestamp when the next check is due
  check_interval_minutes — configurable per-protection check frequency

Adds ``customer_price_drop_monitor_batches`` to record batch-level
monitoring statistics (one row per monitoring pass invocation).

Adds ``outcome`` and ``run_ref`` to ``customer_price_drop_monitor_runs``
for richer per-protection result recording.

All new columns are nullable so existing protections and runs remain valid.

Revision ID: 0109_price_drop_monitoring
Revises: 0108
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0109_price_drop_monitoring"
down_revision = "0108"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # -- protection monitoring columns --
    with op.batch_alter_table("customer_price_drop_protections") as batch:
        batch.add_column(sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("check_interval_minutes", sa.Integer(), nullable=True, server_default="60"))

    # -- monitor run enrichments --
    with op.batch_alter_table("customer_price_drop_monitor_runs") as batch:
        batch.add_column(sa.Column("run_ref", sa.String(40), nullable=True))
        batch.add_column(sa.Column("batch_id", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("outcome", sa.String(30), nullable=True))
        batch.add_column(sa.Column("comparison_outcome", sa.String(20), nullable=True))
        batch.add_column(sa.Column("drop_amount_minor", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("benefit_minor", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("claim_ref", sa.String(40), nullable=True))
        batch.add_column(sa.Column("retry_count", sa.Integer(), nullable=True, server_default="0"))
        batch.add_column(sa.Column("supplier_response_ms", sa.Integer(), nullable=True))

    # -- batch-level monitoring statistics --
    op.create_table(
        "customer_price_drop_monitor_batches",
        sa.Column("batch_id", sa.BigInteger(), primary_key=True),
        sa.Column("batch_ref", sa.String(40), nullable=False, unique=True),
        sa.Column("trigger_source", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),
        sa.Column("total_considered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("checked_ok", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("drops_found", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("inconclusive", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("supplier_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'partial', 'failed')",
            name="ck_monitor_batch_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("customer_price_drop_monitor_batches")

    with op.batch_alter_table("customer_price_drop_monitor_runs") as batch:
        batch.drop_column("supplier_response_ms")
        batch.drop_column("retry_count")
        batch.drop_column("claim_ref")
        batch.drop_column("benefit_minor")
        batch.drop_column("drop_amount_minor")
        batch.drop_column("comparison_outcome")
        batch.drop_column("outcome")
        batch.drop_column("batch_id")
        batch.drop_column("run_ref")

    with op.batch_alter_table("customer_price_drop_protections") as batch:
        batch.drop_column("check_interval_minutes")
        batch.drop_column("next_check_at")
        batch.drop_column("last_checked_at")
