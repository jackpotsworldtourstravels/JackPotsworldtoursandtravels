"""Price Drop Protection — Phase 5 Product B (migration 0107).

THREE NEW TABLES + ADDITIVE REFUND ANCHOR GENERALISATION.

``customer_price_drop_protections``  — the purchased protection on a booking.
``customer_price_drop_monitor_runs`` — audit trail of monitoring passes.
``customer_price_drop_claims``       — a price drop detected and claimed.

The refund maker-checker (``customer_refund_attempts``, migration 0094) is
generalised to accept payouts from ANY source, not only cancellations:

  - ``source_type`` ('cancellation' | 'price_drop_benefit') says what the
    payout is for.  DEFAULT 'cancellation' so every existing row keeps its
    meaning without a data migration.
  - ``cancellation_ref`` becomes NULLABLE.  Every existing row retains its
    value; the CHECK below enforces that cancellation refunds always have one.
  - ``price_drop_claim_ref`` is a DEDICATED nullable FK to the claims table,
    validated by the database — not a polymorphic string.
  - A combined CHECK ensures exactly ONE anchor is set per source_type:
    cancellation rows must have cancellation_ref and NOT claim_ref;
    price-drop rows must have claim_ref and NOT cancellation_ref.
  - A partial unique index replicates the one-in-flight guard for claims.

EXISTING CANCELLATION RECORDS AND BEHAVIOUR ARE PRESERVED EXACTLY.
No existing constraint is dropped or weakened.  The only alteration to
customer_refund_attempts is making cancellation_ref nullable and adding three
columns + two indexes + two CHECKs.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0107_price_drop_protection"
down_revision: Union[str, None] = "0106_flight_products_price_lock"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# ── vocabulary constants ────────────────────────────────────────────────────
PROTECTION_STATUSES = ("pending", "active", "claimed", "expired", "cancelled")
PROTECTION_MODES = ("demo", "live")
CLAIM_STATUSES = ("detected", "confirmed", "benefit_pending", "benefit_processing",
                  "benefit_paid", "rejected", "expired")
RUN_STATUSES = ("started", "completed", "failed", "skipped")
REFUND_SOURCE_TYPES = ("cancellation", "price_drop_benefit")


def _in(values):
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    # ── 1. Sequences ────────────────────────────────────────────────────────
    op.execute("CREATE SEQUENCE IF NOT EXISTS seq_price_drop_number")
    op.execute("CREATE SEQUENCE IF NOT EXISTS seq_price_drop_claim_number")

    # ── 2. customer_price_drop_protections ──────────────────────────────────
    op.create_table(
        "customer_price_drop_protections",
        sa.Column("protection_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("protection_ref", sa.String(40), nullable=False),
        sa.Column(
            "customer_id", sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("booking_ref", sa.String(20), nullable=False),
        sa.Column("product", sa.String(20), nullable=False, server_default="flight"),
        sa.Column("purchase_mode", sa.String(10), nullable=False, server_default="demo"),
        sa.Column("purchase_fee_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("purchase_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("max_benefit_minor", sa.BigInteger(), nullable=False),
        sa.Column("monitoring_window_hours", sa.Integer(), nullable=False),
        sa.Column("terms_version", sa.String(20), nullable=True),
        sa.Column("idempotency_key", sa.String(80), nullable=True),
        # ── original fare snapshot ──────────────────────────────────────────
        sa.Column("original_fare_minor", sa.BigInteger(), nullable=False),
        sa.Column("original_route", sa.String(40), nullable=True),
        sa.Column("original_travel_date", sa.Date(), nullable=True),
        sa.Column("original_journey_type", sa.String(16), nullable=False, server_default="one_way"),
        sa.Column("original_cabin", sa.String(20), nullable=True),
        sa.Column("original_adults", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("original_children", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("original_infants", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("original_fare_conditions_hash", sa.String(64), nullable=True),
        # ── lifecycle ───────────────────────────────────────────────────────
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now(), onupdate=sa.func.now()),
        # ── constraints ────────────────────────────────────────────────────
        sa.UniqueConstraint("protection_ref", name="uq_price_drop_protection_ref"),
        sa.CheckConstraint(f"purchase_status IN ({_in(PROTECTION_STATUSES)})",
                           name="ck_price_drop_purchase_status"),
        sa.CheckConstraint(f"purchase_mode IN ({_in(PROTECTION_MODES)})",
                           name="ck_price_drop_purchase_mode"),
        sa.CheckConstraint("purchase_fee_minor >= 0", name="ck_price_drop_fee_nonneg"),
        sa.CheckConstraint("max_benefit_minor >= 0", name="ck_price_drop_max_benefit_nonneg"),
        sa.CheckConstraint("original_fare_minor >= 0", name="ck_price_drop_orig_fare_nonneg"),
        sa.CheckConstraint("monitoring_window_hours > 0", name="ck_price_drop_window_positive"),
        sa.CheckConstraint(f"product IN ('flight', 'hotel', 'package')",
                           name="ck_price_drop_product"),
    )
    op.create_index("ix_price_drop_customer", "customer_price_drop_protections", ["customer_id"])
    op.create_index("ix_price_drop_booking", "customer_price_drop_protections", ["booking_ref"])
    op.create_index(
        "uq_price_drop_idem", "customer_price_drop_protections",
        ["customer_id", "idempotency_key"], unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_price_drop_one_active", "customer_price_drop_protections",
        ["customer_id", "booking_ref"], unique=True,
        postgresql_where=sa.text("purchase_status IN ('pending', 'active')"),
    )

    # ── 3. customer_price_drop_monitor_runs ─────────────────────────────────
    op.create_table(
        "customer_price_drop_monitor_runs",
        sa.Column("run_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "protection_id", sa.BigInteger(),
            sa.ForeignKey("customer_price_drop_protections.protection_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="started"),
        sa.Column("supplier_queried", sa.String(40), nullable=True),
        sa.Column("fare_found_minor", sa.BigInteger(), nullable=True),
        sa.Column("fare_equivalent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("drop_detected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        # ── constraints ────────────────────────────────────────────────────
        sa.CheckConstraint(f"status IN ({_in(RUN_STATUSES)})",
                           name="ck_price_drop_run_status"),
    )
    op.create_index("ix_price_drop_run_protection", "customer_price_drop_monitor_runs", ["protection_id"])

    # ── 4. customer_price_drop_claims ───────────────────────────────────────
    op.create_table(
        "customer_price_drop_claims",
        sa.Column("claim_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("claim_ref", sa.String(40), nullable=False),
        sa.Column(
            "protection_id", sa.BigInteger(),
            sa.ForeignKey("customer_price_drop_protections.protection_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_id", sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="detected"),
        # ── comparison evidence ─────────────────────────────────────────────
        sa.Column("comparison_fare_minor", sa.BigInteger(), nullable=False),
        sa.Column("drop_amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("benefit_minor", sa.BigInteger(), nullable=False),
        sa.Column("comparison_evidence", postgresql.JSONB(), nullable=True),
        sa.Column("comparison_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("comparison_route", sa.String(40), nullable=True),
        sa.Column("comparison_travel_date", sa.Date(), nullable=True),
        sa.Column("comparison_journey_type", sa.String(16), nullable=True),
        sa.Column("comparison_cabin", sa.String(20), nullable=True),
        sa.Column("comparison_adults", sa.Integer(), nullable=True),
        sa.Column("comparison_children", sa.Integer(), nullable=True),
        sa.Column("comparison_infants", sa.Integer(), nullable=True),
        sa.Column("comparison_fare_conditions_hash", sa.String(64), nullable=True),
        # ── monitor link ────────────────────────────────────────────────────
        sa.Column(
            "monitor_run_id", sa.BigInteger(),
            sa.ForeignKey("customer_price_drop_monitor_runs.run_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now(), onupdate=sa.func.now()),
        # ── constraints ────────────────────────────────────────────────────
        sa.UniqueConstraint("claim_ref", name="uq_price_drop_claim_ref"),
        sa.CheckConstraint(f"status IN ({_in(CLAIM_STATUSES)})",
                           name="ck_price_drop_claim_status"),
        sa.CheckConstraint("comparison_fare_minor >= 0", name="ck_price_drop_cmp_fare_nonneg"),
        sa.CheckConstraint("drop_amount_minor >= 0", name="ck_price_drop_drop_nonneg"),
        sa.CheckConstraint("benefit_minor >= 0", name="ck_price_drop_benefit_nonneg"),
        sa.CheckConstraint("benefit_minor <= drop_amount_minor",
                           name="ck_price_drop_benefit_capped"),
    )
    op.create_index("ix_price_drop_claim_protection", "customer_price_drop_claims", ["protection_id"])
    op.create_index("ix_price_drop_claim_customer", "customer_price_drop_claims", ["customer_id"])
    op.create_index(
        "uq_price_drop_one_active_claim", "customer_price_drop_claims",
        ["protection_id"], unique=True,
        postgresql_where=sa.text("status NOT IN ('rejected', 'expired', 'benefit_paid')"),
    )

    # ── 5. Generalise customer_refund_attempts anchor ───────────────────────
    op.add_column(
        "customer_refund_attempts",
        sa.Column("source_type", sa.String(20), nullable=False, server_default="cancellation"),
    )
    op.alter_column("customer_refund_attempts", "cancellation_ref", nullable=True)
    op.add_column(
        "customer_refund_attempts",
        sa.Column(
            "price_drop_claim_ref", sa.String(40),
            sa.ForeignKey("customer_price_drop_claims.claim_ref", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "ck_refund_source_type", "customer_refund_attempts",
        f"source_type IN ({_in(REFUND_SOURCE_TYPES)})",
    )
    op.create_check_constraint(
        "ck_refund_source_valid", "customer_refund_attempts",
        "(source_type = 'cancellation' AND cancellation_ref IS NOT NULL AND price_drop_claim_ref IS NULL) "
        "OR (source_type = 'price_drop_benefit' AND price_drop_claim_ref IS NOT NULL AND cancellation_ref IS NULL)",
    )
    op.create_index(
        "uq_refund_attempt_claim_number", "customer_refund_attempts",
        ["price_drop_claim_ref", "attempt_number"], unique=True,
        postgresql_where=sa.text("price_drop_claim_ref IS NOT NULL"),
    )
    op.create_index(
        "uq_refund_attempt_one_claim_in_flight", "customer_refund_attempts",
        ["price_drop_claim_ref"], unique=True,
        postgresql_where=sa.text("price_drop_claim_ref IS NOT NULL AND status IN ('pending', 'processing')"),
    )
    op.create_index("ix_refund_attempt_claim_ref", "customer_refund_attempts", ["price_drop_claim_ref"])


def downgrade() -> None:
    # ── Reverse customer_refund_attempts changes ────────────────────────────
    # FAIL-CLOSED guard (mirrors 0112): count Price Drop records BEFORE any
    # DELETE/alter/DDL. With PostgreSQL transactional DDL (env.py wraps the run
    # in one transaction) a raise here rolls everything back, leaving the
    # version at 0107 and all protections/claims/benefit-refund rows intact.
    # This replaces the earlier behaviour, which DELETEd price_drop_benefit
    # refund attempts and would then have dropped the claims/protections
    # tables, destroying financial/business history.
    bind = op.get_bind()
    protections = bind.execute(
        sa.text("SELECT count(*) FROM customer_price_drop_protections")
    ).scalar() or 0
    claims = bind.execute(
        sa.text("SELECT count(*) FROM customer_price_drop_claims")
    ).scalar() or 0
    pd_refunds = bind.execute(sa.text(
        "SELECT count(*) FROM customer_refund_attempts "
        "WHERE source_type = 'price_drop_benefit' OR price_drop_claim_ref IS NOT NULL"
    )).scalar() or 0
    if protections or claims or pd_refunds:
        raise RuntimeError(
            "Refusing to downgrade migration 0107 (Price Drop Protection): financial/business "
            f"records exist (protections={protections}, claims={claims}, benefit refund "
            f"attempts={pd_refunds}). Downgrading would destroy financial history, which this "
            "migration will not do. Nothing was dropped; the schema remains at 0107. Archive or "
            "migrate these Price Drop records before attempting the downgrade again."
        )
    op.drop_index("ix_refund_attempt_claim_ref", table_name="customer_refund_attempts")
    op.drop_index("uq_refund_attempt_one_claim_in_flight", table_name="customer_refund_attempts")
    op.drop_index("uq_refund_attempt_claim_number", table_name="customer_refund_attempts")
    op.drop_constraint("ck_refund_source_valid", "customer_refund_attempts", type_="check")
    op.drop_constraint("ck_refund_source_type", "customer_refund_attempts", type_="check")
    op.drop_column("customer_refund_attempts", "price_drop_claim_ref")
    op.alter_column("customer_refund_attempts", "cancellation_ref", nullable=False)
    op.drop_column("customer_refund_attempts", "source_type")

    # ── Drop tables (reverse order of creation) ─────────────────────────────
    op.drop_index("uq_price_drop_one_active_claim", table_name="customer_price_drop_claims")
    op.drop_index("ix_price_drop_claim_customer", table_name="customer_price_drop_claims")
    op.drop_index("ix_price_drop_claim_protection", table_name="customer_price_drop_claims")
    op.drop_table("customer_price_drop_claims")

    op.drop_index("ix_price_drop_run_protection", table_name="customer_price_drop_monitor_runs")
    op.drop_table("customer_price_drop_monitor_runs")

    op.drop_index("uq_price_drop_one_active", table_name="customer_price_drop_protections")
    op.drop_index("uq_price_drop_idem", table_name="customer_price_drop_protections")
    op.drop_index("ix_price_drop_booking", table_name="customer_price_drop_protections")
    op.drop_index("ix_price_drop_customer", table_name="customer_price_drop_protections")
    op.drop_table("customer_price_drop_protections")

    # ── Drop sequences ──────────────────────────────────────────────────────
    op.execute("DROP SEQUENCE IF EXISTS seq_price_drop_claim_number")
    op.execute("DROP SEQUENCE IF EXISTS seq_price_drop_number")
