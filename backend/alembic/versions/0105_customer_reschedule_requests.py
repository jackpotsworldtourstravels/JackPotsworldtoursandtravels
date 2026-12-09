"""customer_reschedule_requests — Phase 3B (Flight Rescheduling, B2C).

WHY A NEW TABLE, NOT A REUSE.
Per the brief's "inspect existing models first": there is no B2C reschedule
store. The B2B side has reschedule on ``service_requests``
(``request_type='reschedule'``), but that table is keyed to ``merchant_id`` /
``user_id`` and carries no ``customer_id`` — it was never shaped to hold a
customer's request. ``customer_cancellation_requests`` (0089) is the sibling
for cancellations and this mirrors its shape exactly, one desk over: polymorphic
by ``product`` + ``booking_ref`` (no FK to any one booking table — the service
layer resolves it the way Phase 2 already does), status is a plain string with a
CHECK, the actor lives in the portal-wide activity log rather than a column here,
and the reference is date-stamped and sequence-backed (``RSH-20261127-000001``).

WHAT IT STORES. The ORIGINAL itinerary is snapshotted onto the row at request
time (``original_*``) so the booking's own history survives the change, and the
chosen NEW flight (``new_*``) with the server-computed money: ``fare_difference``,
``change_fee`` and ``amount_payable``. A reschedule is PAYABLE, never a refund
(airlines do not refund a down-fare on a reissue) — so there is no refund column.

IDEMPOTENCY AT THE DATABASE. A partial unique index allows at most one OPEN
(``requested``/``approved``) request per booking, so a double-submit cannot open
two. Demo supplier mode only: approving applies the date change to the booking;
no live supplier call and no money movement happen here.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0105_customer_reschedules"
down_revision: Union[str, None] = "0104_flight_booking_gst"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEQUENCE = "seq_customer_reschedule_number"
PRODUCTS = ("flight", "hotel", "package")
STATUSES = ("requested", "approved", "rejected")


def upgrade() -> None:
    op.execute(f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE} START WITH 1 INCREMENT BY 1")

    op.create_table(
        "customer_reschedule_requests",
        sa.Column("reschedule_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("reschedule_ref", sa.String(length=40), nullable=False),
        sa.Column(
            "customer_id", sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("product", sa.String(length=20), nullable=False),
        sa.Column("booking_ref", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="requested"),
        # Snapshot of the ORIGINAL flight, taken at request time so the change is reversible-on-paper.
        sa.Column("original_flight_number", sa.String(length=16), nullable=True),
        sa.Column("original_travel_date", sa.Date(), nullable=True),
        sa.Column("original_departure", sa.String(length=8), nullable=True),
        sa.Column("original_arrival", sa.String(length=8), nullable=True),
        sa.Column("original_base_fare", sa.Numeric(12, 2), nullable=True),
        # The chosen NEW flight.
        sa.Column("new_flight_number", sa.String(length=16), nullable=False),
        sa.Column("new_travel_date", sa.Date(), nullable=False),
        sa.Column("new_departure", sa.String(length=8), nullable=True),
        sa.Column("new_arrival", sa.String(length=8), nullable=True),
        sa.Column("new_duration_label", sa.String(length=40), nullable=True),
        sa.Column("new_base_fare", sa.Numeric(12, 2), nullable=True),
        # The money, all computed server-side; a reschedule is payable, never refundable.
        sa.Column("fare_difference", sa.Numeric(12, 2), nullable=True),
        sa.Column("change_fee", sa.Numeric(12, 2), nullable=True),
        sa.Column("amount_payable", sa.Numeric(12, 2), nullable=True),
        sa.Column("admin_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(), onupdate=sa.func.now(),
        ),
        sa.UniqueConstraint("reschedule_ref", name="uq_customer_reschedule_ref"),
        sa.CheckConstraint(
            "product IN (" + ", ".join(f"'{p}'" for p in PRODUCTS) + ")",
            name="ck_customer_reschedule_product",
        ),
        sa.CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in STATUSES) + ")",
            name="ck_customer_reschedule_status",
        ),
        sa.CheckConstraint("change_fee IS NULL OR change_fee >= 0", name="ck_customer_reschedule_fee_nonneg"),
        sa.CheckConstraint("amount_payable IS NULL OR amount_payable >= 0", name="ck_customer_reschedule_payable_nonneg"),
    )
    op.create_index("ix_customer_reschedule_customer", "customer_reschedule_requests", ["customer_id"])
    op.create_index("ix_customer_reschedule_booking_ref", "customer_reschedule_requests", ["booking_ref"])
    op.create_index("ix_customer_reschedule_status", "customer_reschedule_requests", ["status"])
    op.create_index(
        "ix_customer_reschedule_created_at",
        "customer_reschedule_requests", [sa.text("created_at DESC")],
    )
    # At most one OPEN request per booking — idempotency at the database.
    op.create_index(
        "uq_customer_reschedule_one_open", "customer_reschedule_requests", ["booking_ref"],
        unique=True, postgresql_where=sa.text("status IN ('requested', 'approved')"),
        sqlite_where=sa.text("status IN ('requested', 'approved')"),
    )


def downgrade() -> None:
    op.drop_index("uq_customer_reschedule_one_open", table_name="customer_reschedule_requests")
    op.drop_index("ix_customer_reschedule_created_at", table_name="customer_reschedule_requests")
    op.drop_index("ix_customer_reschedule_status", table_name="customer_reschedule_requests")
    op.drop_index("ix_customer_reschedule_booking_ref", table_name="customer_reschedule_requests")
    op.drop_index("ix_customer_reschedule_customer", table_name="customer_reschedule_requests")
    op.drop_table("customer_reschedule_requests")
    op.execute(f"DROP SEQUENCE IF EXISTS {SEQUENCE}")
