"""tripjack cab booking/payment state machine + vendor attempt log

Revision ID: 0113_tripjack_cab_state_machine
Revises: 0112_tripjack_cab_supplier
Create Date: 2026-12-11

Purely additive — 0112 is not edited. Addresses the TripJack remediation
plan's Phase 1:

  - ``customer_cab_bookings`` gains a CHECK vocabulary on the two columns
    0112 left free-text (``tripjack_booking_status`` / left unconstrained;
    ``tripjack_payment_status`` is left as-is, superseded in practice by the
    booking_status machine below), plus new columns for the cancellation
    state machine, backoff scheduling, and the vendor-fare-vs-selling-price
    split (see ``vendor_total_fare`` / ``agent_markup_amount`` /
    ``tripjack_payment_amount``) and the manual-verification audit trail
    (``tripjack_admin_note`` / ``tripjack_payment_verified_by`` /
    ``tripjack_payment_verified_at``).
  - A unique partial index on ``tripjack_booking_id`` — once we have one, it
    identifies exactly one booking.
  - A new table, ``customer_cab_tripjack_attempts``: one row per TripJack API
    call. An outcome of ``timeout``/``transport_error`` is never treated as a
    failure — it means the result is unknown, and only a human resolves it
    (see ``app.services.tripjack_cab_booking_lifecycle`` and
    ``docs/tripjack-cab-reconciliation-runbook.md``).

No existing row's data is touched: every new column is nullable or carries a
safe default, and nothing here changes behaviour for a ``source_supplier =
'fleet'`` booking. Downgrade refuses while any attempt row or any non-NULL
state-machine column exists, for the same reason 0112 refuses.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0113_tripjack_cab_state_machine"
down_revision: Union[str, None] = "0112_tripjack_cab_supplier"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BOOKINGS = "customer_cab_bookings"
ATTEMPTS = "customer_cab_tripjack_attempts"

TRIPJACK_BOOKING_STATUSES = (
    "not_started", "creation_failed", "booking_creation_unknown", "creating", "booking_created",
    "price_increase_pending_consent", "payment_pending", "paying", "payment_failed", "payment_unknown",
    "payment_awaiting_manual_verification", "paid", "failed_permanent",
)
TRIPJACK_CANCELLATION_STATUSES = (
    "cancellation_pending", "cancelled", "vendor_cancellation_failed",
    "vendor_cancellation_unknown", "failed_permanent",
)
TRIPJACK_ATTEMPT_OPERATIONS = (
    "create_booking", "create_payment", "get_booking_details",
    "amendment_charges", "amendment_cancellation",
)
TRIPJACK_ATTEMPT_OUTCOMES = ("started", "success", "refused", "timeout", "transport_error", "unknown")


def _in_list(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.add_column(BOOKINGS, sa.Column("tripjack_cancellation_status", sa.String(30), nullable=True))
    op.add_column(BOOKINGS, sa.Column("tripjack_next_retry_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(BOOKINGS, sa.Column("vendor_total_fare", sa.Numeric(12, 2), nullable=True))
    op.add_column(
        BOOKINGS, sa.Column("agent_markup_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
    )
    op.add_column(BOOKINGS, sa.Column("tripjack_payment_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column(BOOKINGS, sa.Column("tripjack_admin_note", sa.Text(), nullable=True))
    op.add_column(BOOKINGS, sa.Column("tripjack_payment_verified_by", sa.String(120), nullable=True))
    op.add_column(BOOKINGS, sa.Column("tripjack_payment_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(BOOKINGS, sa.Column("tripjack_lease_token", sa.String(64), nullable=True))
    op.add_column(BOOKINGS, sa.Column("tripjack_lease_expires_at", sa.DateTime(timezone=True), nullable=True))

    op.create_check_constraint(
        "ck_customer_cab_bookings_tripjack_booking_status", BOOKINGS,
        f"tripjack_booking_status IS NULL OR tripjack_booking_status IN {_in_list(TRIPJACK_BOOKING_STATUSES)}",
    )
    op.create_check_constraint(
        "ck_customer_cab_bookings_tripjack_cancellation_status", BOOKINGS,
        "tripjack_cancellation_status IS NULL OR tripjack_cancellation_status IN "
        f"{_in_list(TRIPJACK_CANCELLATION_STATUSES)}",
    )
    op.create_check_constraint(
        "ck_customer_cab_bookings_agent_markup_non_negative", BOOKINGS, "agent_markup_amount >= 0",
    )
    op.create_index(
        "uq_customer_cab_bookings_tripjack_booking_id", BOOKINGS, ["tripjack_booking_id"], unique=True,
        postgresql_where=sa.text("tripjack_booking_id IS NOT NULL"),
    )
    # The server_default did the backfill; drop it the same way 0112 dropped
    # source_supplier's — the ORM model is the single source of the default
    # for every row written from here on.
    op.alter_column(BOOKINGS, "agent_markup_amount", server_default=None)

    op.create_table(
        ATTEMPTS,
        sa.Column("customer_cab_tripjack_attempt_id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "cab_booking_id", sa.BigInteger(),
            sa.ForeignKey(f"{BOOKINGS}.customer_cab_booking_id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("operation", sa.String(30), nullable=False),
        sa.Column("attempt_number", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("outcome", sa.String(20), nullable=False, server_default="started"),
        sa.Column("lease_token", sa.String(64), nullable=True),
        sa.Column("request_json", JSONB(), nullable=True),
        sa.Column("response_json", JSONB(), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            f"operation IN {_in_list(TRIPJACK_ATTEMPT_OPERATIONS)}",
            name="ck_customer_cab_tripjack_attempts_operation",
        ),
        sa.CheckConstraint(
            f"outcome IN {_in_list(TRIPJACK_ATTEMPT_OUTCOMES)}", name="ck_customer_cab_tripjack_attempts_outcome",
        ),
    )
    op.create_index(
        "ix_customer_cab_tripjack_attempts_booking", ATTEMPTS, ["cab_booking_id", "operation", "attempt_number"],
    )
    op.create_index("ix_customer_cab_tripjack_attempts_stuck", ATTEMPTS, ["outcome", "started_at"])


def downgrade() -> None:
    conn = op.get_bind()
    row = conn.execute(sa.text(f"SELECT count(*) AS n FROM {ATTEMPTS}")).mappings().first()
    if row and row["n"]:
        raise RuntimeError(
            f"ABORT downgrade: {row['n']} TripJack attempt row(s) exist. Downgrading would "
            "destroy that log with no way back."
        )
    row = conn.execute(
        sa.text(
            f"SELECT count(*) AS n FROM {BOOKINGS} WHERE tripjack_cancellation_status IS NOT NULL "
            "OR tripjack_next_retry_at IS NOT NULL OR vendor_total_fare IS NOT NULL "
            "OR agent_markup_amount <> 0 OR tripjack_payment_amount IS NOT NULL "
            "OR tripjack_admin_note IS NOT NULL OR tripjack_payment_verified_by IS NOT NULL "
            "OR tripjack_lease_token IS NOT NULL"
        )
    ).mappings().first()
    if row and row["n"]:
        raise RuntimeError(
            f"ABORT downgrade: {row['n']} cab booking(s) carry 0113 state-machine data. "
            "Downgrading would destroy that data with no way back."
        )

    op.drop_index("ix_customer_cab_tripjack_attempts_stuck", table_name=ATTEMPTS)
    op.drop_index("ix_customer_cab_tripjack_attempts_booking", table_name=ATTEMPTS)
    op.drop_table(ATTEMPTS)

    op.drop_index("uq_customer_cab_bookings_tripjack_booking_id", table_name=BOOKINGS)
    op.drop_constraint("ck_customer_cab_bookings_agent_markup_non_negative", BOOKINGS, type_="check")
    op.drop_constraint("ck_customer_cab_bookings_tripjack_cancellation_status", BOOKINGS, type_="check")
    op.drop_constraint("ck_customer_cab_bookings_tripjack_booking_status", BOOKINGS, type_="check")

    op.drop_column(BOOKINGS, "tripjack_lease_expires_at")
    op.drop_column(BOOKINGS, "tripjack_lease_token")
    op.drop_column(BOOKINGS, "tripjack_payment_verified_at")
    op.drop_column(BOOKINGS, "tripjack_payment_verified_by")
    op.drop_column(BOOKINGS, "tripjack_admin_note")
    op.drop_column(BOOKINGS, "tripjack_payment_amount")
    op.drop_column(BOOKINGS, "agent_markup_amount")
    op.drop_column(BOOKINGS, "vendor_total_fare")
    op.drop_column(BOOKINGS, "tripjack_next_retry_at")
    op.drop_column(BOOKINGS, "tripjack_cancellation_status")
