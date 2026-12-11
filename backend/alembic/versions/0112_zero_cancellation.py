"""Zero Cancellation — Phase 5 Product C (migration 0112).

TWO NEW TABLES + ADDITIVE REFUND-ANCHOR EXTENSION. This mirrors the Product B
``0107`` generalisation exactly; it does NOT add a second refund executor or a
separate payout system.

  ``customer_zero_cancellation_protections`` — the purchased, FLIGHT-ONLY cover
     on a booking. The premium lives on THIS row (``purchase_fee_minor`` +
     ``fee_provider*`` + ``fee_paid_at``), never as a second
     ``CustomerBookingPayment`` (design R1.2/R1.8).
  ``customer_zero_cancellation_claims`` — a covered cancellation claimed. Always
     anchored to a real ``customer_cancellation_requests`` row
     (``cancellation_ref`` NOT NULL FK); the airline refund rides that existing
     flow, the ZC benefit is a separate capped top-up.

The refund maker-checker (``customer_refund_attempts``, 0094, generalised in
0107) gains a THIRD source:

  - ``source_type`` CHECK vocabulary → adds ``'zero_cancellation_benefit'``.
  - ``zero_cancellation_claim_ref`` — a DEDICATED nullable FK to the claims
    table, validated by the database (not a polymorphic string), mirroring
    ``price_drop_claim_ref``.
  - ``ck_refund_source_valid`` is rewritten so EACH source_type requires exactly
    its own anchor and NULLs the other two. Existing ``cancellation`` and
    ``price_drop_benefit`` rows keep their meaning (the new column defaults NULL),
    so NO data migration is needed.
  - Per-source indexes: an attempt-number uniqueness and a one-in-flight partial
    unique, matching the price-drop anchor.

EXISTING CANCELLATION AND PRICE-DROP RECORDS AND BEHAVIOUR ARE PRESERVED EXACTLY.
No existing constraint is dropped or weakened beyond widening the two refund
CHECKs to admit the new source. This increment does NOT touch any refund service
code (``initiate_refund`` / ``dispatch_attempt`` / ``_lock_payment``); the R1.10
cancellation-lock-before-payment-lock dispatch change belongs to a later
increment.

Revision ID: 0112_zero_cancellation
Revises: 0111_pd_notifications
Create Date: 2026-11-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0112_zero_cancellation"
down_revision: Union[str, None] = "0111_pd_notifications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# ── vocabulary constants ────────────────────────────────────────────────────
PROTECTION_STATUSES = ("pending", "active", "claimed", "expired", "cancelled")
PROTECTION_MODES = ("demo", "live")
CLAIM_STATUSES = (
    "detected", "confirmed", "demo_confirmed", "pending_review", "approved",
    "benefit_pending", "benefit_processing", "benefit_paid", "rejected", "expired",
)
# Refund source vocabulary before and after this migration.
REFUND_SOURCE_TYPES_OLD = ("cancellation", "price_drop_benefit")
REFUND_SOURCE_TYPES_NEW = ("cancellation", "price_drop_benefit", "zero_cancellation_benefit")

# ck_refund_source_valid — the 0107 (two-arm) and 0112 (three-arm) bodies.
SOURCE_VALID_OLD = (
    "(source_type = 'cancellation' AND cancellation_ref IS NOT NULL AND price_drop_claim_ref IS NULL) "
    "OR (source_type = 'price_drop_benefit' AND price_drop_claim_ref IS NOT NULL AND cancellation_ref IS NULL)"
)
SOURCE_VALID_NEW = (
    "(source_type = 'cancellation' AND cancellation_ref IS NOT NULL AND price_drop_claim_ref IS NULL "
    "AND zero_cancellation_claim_ref IS NULL) "
    "OR (source_type = 'price_drop_benefit' AND price_drop_claim_ref IS NOT NULL AND cancellation_ref IS NULL "
    "AND zero_cancellation_claim_ref IS NULL) "
    "OR (source_type = 'zero_cancellation_benefit' AND zero_cancellation_claim_ref IS NOT NULL "
    "AND cancellation_ref IS NULL AND price_drop_claim_ref IS NULL)"
)


def _in(values):
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    # ── 1. Sequences (ref allocation, mirroring 0107) ───────────────────────
    op.execute("CREATE SEQUENCE IF NOT EXISTS seq_zero_cancellation_number")
    op.execute("CREATE SEQUENCE IF NOT EXISTS seq_zero_cancellation_claim_number")

    # ── 2. customer_zero_cancellation_protections (FLIGHT-ONLY) ─────────────
    op.create_table(
        "customer_zero_cancellation_protections",
        sa.Column("protection_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("protection_ref", sa.String(40), nullable=False),
        sa.Column(
            "customer_id", sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("booking_ref", sa.String(20), nullable=False),
        sa.Column("product", sa.String(20), nullable=False, server_default="flight"),
        # ── premium (on this row; NEVER a CustomerBookingPayment) ───────────
        sa.Column("purchase_mode", sa.String(10), nullable=False, server_default="demo"),
        sa.Column("purchase_fee_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("purchase_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("fee_provider", sa.String(40), nullable=True),
        sa.Column("fee_provider_order_id", sa.String(120), nullable=True),
        sa.Column("fee_paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(80), nullable=True),
        sa.Column("terms_version", sa.String(20), nullable=True),
        # ── coverage & benefit snapshot (commercial values pending business) ─
        sa.Column("protection_rate_pct", sa.Numeric(6, 3), nullable=True),
        sa.Column("benefit_rate_pct", sa.Numeric(6, 3), nullable=True),
        sa.Column("max_benefit_minor", sa.BigInteger(), nullable=True),
        sa.Column("original_booking_value_minor", sa.BigInteger(), nullable=True),
        sa.Column("coverage_snapshot", postgresql.JSONB(), nullable=True),
        # ── lifecycle ───────────────────────────────────────────────────────
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now(), onupdate=sa.func.now()),
        # ── constraints ──────────────────────────────────────────────────────
        sa.UniqueConstraint("protection_ref", name="uq_zc_protection_ref"),
        sa.CheckConstraint("product = 'flight'", name="ck_zc_product_flight_only"),
        sa.CheckConstraint(f"purchase_mode IN ({_in(PROTECTION_MODES)})", name="ck_zc_purchase_mode"),
        sa.CheckConstraint(f"purchase_status IN ({_in(PROTECTION_STATUSES)})", name="ck_zc_purchase_status"),
        sa.CheckConstraint("purchase_fee_minor >= 0", name="ck_zc_fee_nonneg"),
        sa.CheckConstraint("max_benefit_minor IS NULL OR max_benefit_minor >= 0",
                           name="ck_zc_max_benefit_nonneg"),
        sa.CheckConstraint("original_booking_value_minor IS NULL OR original_booking_value_minor >= 0",
                           name="ck_zc_booking_value_nonneg"),
    )
    op.create_index("ix_zc_customer", "customer_zero_cancellation_protections", ["customer_id"])
    op.create_index("ix_zc_booking", "customer_zero_cancellation_protections", ["booking_ref"])
    op.create_index(
        "uq_zc_idem", "customer_zero_cancellation_protections",
        ["customer_id", "idempotency_key"], unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_zc_one_active", "customer_zero_cancellation_protections",
        ["customer_id", "booking_ref"], unique=True,
        postgresql_where=sa.text("purchase_status IN ('pending', 'active')"),
    )

    # ── 3. customer_zero_cancellation_claims ────────────────────────────────
    op.create_table(
        "customer_zero_cancellation_claims",
        sa.Column("claim_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("claim_ref", sa.String(40), nullable=False),
        sa.Column(
            "protection_id", sa.BigInteger(),
            sa.ForeignKey("customer_zero_cancellation_protections.protection_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_id", sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cancellation_ref", sa.String(40),
            sa.ForeignKey("customer_cancellation_requests.cancellation_ref", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="detected"),
        sa.Column("cancellation_reason", sa.String(60), nullable=True),
        # ── amounts (minor units) ─────────────────────────────────────────────
        sa.Column("covered_loss_minor", sa.BigInteger(), nullable=False),
        sa.Column("requested_benefit_minor", sa.BigInteger(), nullable=True),
        sa.Column("benefit_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cap_minor", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("evidence", postgresql.JSONB(), nullable=True),
        sa.Column("idempotency_key", sa.String(80), nullable=True),
        # ── review / approval lifecycle ───────────────────────────────────────
        sa.Column("reviewed_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("refund_initiated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now(), onupdate=sa.func.now()),
        # ── constraints ──────────────────────────────────────────────────────
        sa.UniqueConstraint("claim_ref", name="uq_zc_claim_ref"),
        sa.CheckConstraint(f"status IN ({_in(CLAIM_STATUSES)})", name="ck_zc_claim_status"),
        sa.CheckConstraint("covered_loss_minor >= 0", name="ck_zc_claim_covered_loss_nonneg"),
        sa.CheckConstraint("benefit_minor >= 0", name="ck_zc_claim_benefit_nonneg"),
        sa.CheckConstraint("benefit_minor <= covered_loss_minor", name="ck_zc_claim_benefit_capped"),
        sa.CheckConstraint("requested_benefit_minor IS NULL OR requested_benefit_minor >= 0",
                           name="ck_zc_claim_requested_nonneg"),
        sa.CheckConstraint("cap_minor IS NULL OR cap_minor >= 0", name="ck_zc_claim_cap_nonneg"),
    )
    op.create_index("ix_zc_claim_protection", "customer_zero_cancellation_claims", ["protection_id"])
    op.create_index("ix_zc_claim_customer", "customer_zero_cancellation_claims", ["customer_id"])
    op.create_index("ix_zc_claim_cancellation", "customer_zero_cancellation_claims", ["cancellation_ref"])
    op.create_index(
        "uq_zc_one_active_claim", "customer_zero_cancellation_claims",
        ["protection_id"], unique=True,
        postgresql_where=sa.text("status NOT IN ('rejected', 'expired', 'benefit_paid')"),
    )
    op.create_index(
        "uq_zc_claim_idem", "customer_zero_cancellation_claims",
        ["customer_id", "idempotency_key"], unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # ── 4. Extend customer_refund_attempts with the ZC anchor ───────────────
    op.add_column(
        "customer_refund_attempts",
        sa.Column(
            "zero_cancellation_claim_ref", sa.String(40),
            sa.ForeignKey("customer_zero_cancellation_claims.claim_ref", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    # Widen source_type so the 25-char 'zero_cancellation_benefit' fits (was
    # String(20) in 0094/0107). Purely additive — no value is truncated.
    op.alter_column(
        "customer_refund_attempts", "source_type",
        existing_type=sa.String(20), type_=sa.String(30),
        existing_nullable=False, existing_server_default="cancellation",
    )
    # Widen the source_type vocabulary and rewrite the exactly-one-anchor CHECK.
    op.drop_constraint("ck_refund_source_type", "customer_refund_attempts", type_="check")
    op.create_check_constraint(
        "ck_refund_source_type", "customer_refund_attempts",
        f"source_type IN ({_in(REFUND_SOURCE_TYPES_NEW)})",
    )
    op.drop_constraint("ck_refund_source_valid", "customer_refund_attempts", type_="check")
    op.create_check_constraint(
        "ck_refund_source_valid", "customer_refund_attempts", SOURCE_VALID_NEW,
    )
    op.create_index(
        "uq_refund_attempt_zc_number", "customer_refund_attempts",
        ["zero_cancellation_claim_ref", "attempt_number"], unique=True,
        postgresql_where=sa.text("zero_cancellation_claim_ref IS NOT NULL"),
    )
    op.create_index(
        "uq_refund_attempt_one_zc_in_flight", "customer_refund_attempts",
        ["zero_cancellation_claim_ref"], unique=True,
        postgresql_where=sa.text("zero_cancellation_claim_ref IS NOT NULL AND status IN ('pending', 'processing')"),
    )
    op.create_index(
        "ix_refund_attempt_zc_ref", "customer_refund_attempts", ["zero_cancellation_claim_ref"],
    )


def downgrade() -> None:
    # ── FAIL-CLOSED: never delete or rewrite Zero Cancellation financial history ─
    # Before dropping ANYTHING, check for Zero Cancellation records. If any exist
    # (protections, claims, or benefit refund attempts) the downgrade is BLOCKED by
    # raising. With PostgreSQL's transactional DDL (see env.py — "Will assume
    # transactional DDL") the aborted migration rolls back entirely: the version
    # stays at 0112, every ZC table and the refund anchor remain intact, and all
    # existing Product A/B and cancellation records are untouched. This replaces the
    # earlier approach, which deleted ZC benefit refund attempts — unacceptable for
    # financial records.
    bind = op.get_bind()
    protections = bind.execute(
        sa.text("SELECT count(*) FROM customer_zero_cancellation_protections")
    ).scalar() or 0
    claims = bind.execute(
        sa.text("SELECT count(*) FROM customer_zero_cancellation_claims")
    ).scalar() or 0
    zc_refunds = bind.execute(sa.text(
        "SELECT count(*) FROM customer_refund_attempts "
        "WHERE source_type = 'zero_cancellation_benefit' OR zero_cancellation_claim_ref IS NOT NULL"
    )).scalar() or 0
    if protections or claims or zc_refunds:
        raise RuntimeError(
            "Refusing to downgrade migration 0112 (Zero Cancellation): financial/business "
            f"records exist (protections={protections}, claims={claims}, benefit refund "
            f"attempts={zc_refunds}). Downgrading would destroy financial history, which this "
            "migration will not do. Nothing was dropped; the schema remains at 0112. Archive or "
            "migrate these Zero Cancellation records before attempting the downgrade again."
        )

    # ── No Zero Cancellation data: safe to remove the new schema in reverse order ─
    op.drop_index("ix_refund_attempt_zc_ref", table_name="customer_refund_attempts")
    op.drop_index("uq_refund_attempt_one_zc_in_flight", table_name="customer_refund_attempts")
    op.drop_index("uq_refund_attempt_zc_number", table_name="customer_refund_attempts")
    # Restore the 0107 (two-arm / two-value) refund CHECKs before dropping the column.
    op.drop_constraint("ck_refund_source_valid", "customer_refund_attempts", type_="check")
    op.create_check_constraint(
        "ck_refund_source_valid", "customer_refund_attempts", SOURCE_VALID_OLD,
    )
    op.drop_constraint("ck_refund_source_type", "customer_refund_attempts", type_="check")
    op.create_check_constraint(
        "ck_refund_source_type", "customer_refund_attempts",
        f"source_type IN ({_in(REFUND_SOURCE_TYPES_OLD)})",
    )
    # Narrow source_type back to String(20). Safe: the guard above proved NO ZC
    # rows exist, so the remaining values ('cancellation', 'price_drop_benefit')
    # are <= 18 chars.
    op.alter_column(
        "customer_refund_attempts", "source_type",
        existing_type=sa.String(30), type_=sa.String(20),
        existing_nullable=False, existing_server_default="cancellation",
    )
    op.drop_column("customer_refund_attempts", "zero_cancellation_claim_ref")

    # ── Drop tables (reverse order of creation) ─────────────────────────────
    op.drop_index("uq_zc_claim_idem", table_name="customer_zero_cancellation_claims")
    op.drop_index("uq_zc_one_active_claim", table_name="customer_zero_cancellation_claims")
    op.drop_index("ix_zc_claim_cancellation", table_name="customer_zero_cancellation_claims")
    op.drop_index("ix_zc_claim_customer", table_name="customer_zero_cancellation_claims")
    op.drop_index("ix_zc_claim_protection", table_name="customer_zero_cancellation_claims")
    op.drop_table("customer_zero_cancellation_claims")

    op.drop_index("uq_zc_one_active", table_name="customer_zero_cancellation_protections")
    op.drop_index("uq_zc_idem", table_name="customer_zero_cancellation_protections")
    op.drop_index("ix_zc_booking", table_name="customer_zero_cancellation_protections")
    op.drop_index("ix_zc_customer", table_name="customer_zero_cancellation_protections")
    op.drop_table("customer_zero_cancellation_protections")

    # ── Drop sequences ──────────────────────────────────────────────────────
    op.execute("DROP SEQUENCE IF EXISTS seq_zero_cancellation_claim_number")
    op.execute("DROP SEQUENCE IF EXISTS seq_zero_cancellation_number")
