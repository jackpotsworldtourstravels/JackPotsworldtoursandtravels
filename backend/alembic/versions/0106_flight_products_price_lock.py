"""flight product config + customer price locks — Phase 5 Product A.

TWO TABLES, ADDITIVE.

``flight_product_configs`` is the shared Phase 5 admin on/off switch: ONE ROW PER
PRODUCT, ``enabled`` defaulting FALSE so nothing is live in production until an
owner turns it on with real backing. ``settings`` is per-product JSON (for
``price_lock``: ``fee_minor``, ``duration_hours``, ``currency``,
``fee_refundable_on_expiry``).

``customer_price_locks`` is Product A — an Internal Price Hold (never a guaranteed
fare lock). The model mirrors this schema in ``__table_args__`` so the SQLite test
schema enforces the same rules. Honesty + idempotency live in the constraints:

* at most ONE active (``held``) hold per identical quote per customer
  (``uq_price_lock_one_active``);
* a repeat create with the same ``idempotency_key`` reuses the hold
  (``uq_price_lock_idem``);
* money columns are minor-unit integers and CHECK >= 0; status + fee_status +
  fee_mode are CHECK-constrained vocabularies.

Demo supplier mode only in this deployment: a hold is a demo hold, no real money
moves; expiry is derived from ``expires_at`` (no sweep daemon is introduced).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0106_flight_products_price_lock"
down_revision: Union[str, None] = "0105_customer_reschedules"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEQUENCE = "seq_price_lock_number"
LOCK_STATUSES = ("pending_payment", "held", "converted", "expired", "cancelled")
FEE_STATUSES = ("pending", "captured", "credited", "forfeited", "refunded")
FEE_MODES = ("demo", "live")


def upgrade() -> None:
    op.create_table(
        "flight_product_configs",
        sa.Column("product_code", sa.String(length=40), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("settings", postgresql.JSONB(), nullable=True),
        sa.Column("updated_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(), onupdate=sa.func.now(),
        ),
    )

    op.execute(f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE} START WITH 1 INCREMENT BY 1")

    op.create_table(
        "customer_price_locks",
        sa.Column("price_lock_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("lock_ref", sa.String(length=40), nullable=False),
        sa.Column(
            "customer_id", sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
        ),
        # quote snapshot
        sa.Column("origin_code", sa.String(length=10), nullable=True),
        sa.Column("destination_code", sa.String(length=10), nullable=True),
        sa.Column("travel_date", sa.Date(), nullable=True),
        sa.Column("journey_type", sa.String(length=16), nullable=False, server_default="one_way"),
        sa.Column("return_date", sa.Date(), nullable=True),
        sa.Column("cabin", sa.String(length=20), nullable=True),
        sa.Column("airline", sa.String(length=100), nullable=True),
        sa.Column("flight_number", sa.String(length=20), nullable=True),
        sa.Column("flight_key", sa.String(length=120), nullable=True),
        sa.Column("adults", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("children", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("infants", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("quote_hash", sa.String(length=64), nullable=False),
        # fee
        sa.Column("fee_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("fee_mode", sa.String(length=10), nullable=False, server_default="demo"),
        sa.Column("fee_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("fee_provider", sa.String(length=40), nullable=True),
        sa.Column("fee_provider_order_id", sa.String(length=120), nullable=True),
        sa.Column("fee_paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=80), nullable=True),
        # lifecycle
        sa.Column("status", sa.String(length=24), nullable=False, server_default="held"),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("converted_booking_ref", sa.String(length=20), nullable=True),
        sa.Column("credited_minor", sa.BigInteger(), nullable=True),
        sa.Column("cancel_reason", sa.String(length=255), nullable=True),
        sa.Column("terms_version", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(), onupdate=sa.func.now(),
        ),
        sa.UniqueConstraint("lock_ref", name="uq_price_lock_ref"),
        sa.CheckConstraint("fee_minor >= 0", name="ck_price_lock_fee_nonneg"),
        sa.CheckConstraint("locked_price_minor >= 0", name="ck_price_lock_price_nonneg"),
        sa.CheckConstraint(
            "status IN (" + ", ".join(f"'{v}'" for v in LOCK_STATUSES) + ")",
            name="ck_price_lock_status",
        ),
        sa.CheckConstraint(
            "fee_status IN (" + ", ".join(f"'{v}'" for v in FEE_STATUSES) + ")",
            name="ck_price_lock_fee_status",
        ),
        sa.CheckConstraint(
            "fee_mode IN (" + ", ".join(f"'{v}'" for v in FEE_MODES) + ")",
            name="ck_price_lock_fee_mode",
        ),
    )
    op.create_index("ix_price_lock_customer", "customer_price_locks", ["customer_id"])
    # Idempotent create — a repeat with the same key reuses the hold.
    op.create_index(
        "uq_price_lock_idem", "customer_price_locks", ["customer_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )
    # At most one ACTIVE (held) hold per identical quote per customer.
    op.create_index(
        "uq_price_lock_one_active", "customer_price_locks", ["customer_id", "quote_hash"],
        unique=True,
        postgresql_where=sa.text("status = 'held'"),
        sqlite_where=sa.text("status = 'held'"),
    )


def downgrade() -> None:
    op.drop_index("uq_price_lock_one_active", table_name="customer_price_locks")
    op.drop_index("uq_price_lock_idem", table_name="customer_price_locks")
    op.drop_index("ix_price_lock_customer", table_name="customer_price_locks")
    op.drop_table("customer_price_locks")
    op.execute(f"DROP SEQUENCE IF EXISTS {SEQUENCE}")
    op.drop_table("flight_product_configs")
