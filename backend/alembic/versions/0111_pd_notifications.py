"""0111 — Price Drop Notification Infrastructure.

Extends the notification type enum for Price Drop events and adds a general-purpose
customer event notification outbox for email/SMS delivery of non-booking events.

Revision ID: 0111_pd_notifications
Revises: 0110_claim_lifecycle
"""
from alembic import op
import sqlalchemy as sa

revision = '0111_pd_notifications'
down_revision = '0110_claim_lifecycle'
branch_labels = None
depends_on = None

_NEW_NOTIF_VALUES = (
    "price_drop_activated", "price_drop_monitoring", "price_drop_detected",
    "price_drop_claim_submitted", "price_drop_claim_approved",
    "price_drop_claim_rejected", "price_drop_refund_processing",
    "price_drop_refund_completed", "price_drop_refund_failed",
)


def _is_sqlite():
    return op.get_bind().dialect.name == "sqlite"


def upgrade():
    # --- 1. Extend the notification_type enum ---
    # ALTER TYPE ... ADD VALUE is transactional on PostgreSQL 12+, but the
    # new labels cannot be *used* until this transaction commits. Nothing
    # below writes them, so a single migration is safe.
    if not _is_sqlite():
        for value in _NEW_NOTIF_VALUES:
            op.execute(
                f"ALTER TYPE customer_notification_type_enum "
                f"ADD VALUE IF NOT EXISTS '{value}'"
            )
    # SQLite: the SAEnum with create_type=False stores plain text; no DDL needed.

    # --- 2. Create the customer_event_notifications outbox table ---
    op.create_table(
        "customer_event_notifications",
        sa.Column("event_notification_id", sa.BigInteger, primary_key=True,
                  autoincrement=True),
        sa.Column("customer_id", sa.BigInteger,
                  sa.ForeignKey("customers.customer_id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("event_type", sa.String(60), nullable=False),
        sa.Column("event_ref", sa.String(40), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("recipient", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(200), nullable=True),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("status", sa.String(12), nullable=False,
                  server_default=sa.text("'queued'")),
        sa.Column("attempts", sa.Integer, nullable=False,
                  server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer, nullable=False,
                  server_default=sa.text("3")),
        sa.Column("error_message", sa.String(1000), nullable=True),
        sa.Column("is_demo", sa.Boolean, nullable=False,
                  server_default=sa.text("false")),
        sa.Column("idempotency_key", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("idempotency_key", "channel",
                            name="uq_customer_event_notif_idempotency"),
        sa.CheckConstraint(
            "channel IN ('email', 'sms', 'in_app')",
            name="ck_customer_event_notif_channel",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'sent', 'failed', 'suppressed')",
            name="ck_customer_event_notif_status",
        ),
        sa.Index("ix_customer_event_notif_pending", "status", "created_at"),
    )


def downgrade():
    op.drop_table("customer_event_notifications")
    # PostgreSQL enum values cannot be removed without recreating the type.
    # The 9 added labels are harmless if unused — the column CHECK on the
    # application side already limits accepted values. Skipping the removal
    # follows the same convention as other migrations in this codebase.
