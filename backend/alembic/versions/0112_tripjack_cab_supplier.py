"""tripjack cab supplier — source_supplier + vendor booking columns

Revision ID: 0112_tripjack_cab_supplier
Revises: 0111_recover_super_admin_email
Create Date: 2026-12-11

TripJack joins the own fleet as a SECOND, independent cab supplier (see
``app.services.cab_supplier_service``). This adds, to ``customer_cab_bookings``
only:

  - ``source_supplier`` (NOT NULL, default ``'fleet'``) — which supplier
    sourced the car. Every existing row backfills to ``'fleet'``, so nothing
    about the own-fleet product changes.
  - ``tripjack_booking_id`` / ``tripjack_booking_status`` /
    ``tripjack_payment_status`` / ``tripjack_payment_ref`` /
    ``tripjack_confirmed_at`` — all nullable, filled in only once an admin
    confirms a TripJack-sourced booking with the vendor
    (``cab_supplier_service.confirm_vendor_booking``), AFTER the customer's
    HDFC payment is already captured. NULL for every fleet booking, forever.

No other table changes. Downgrade refuses while any row has
``source_supplier = 'tripjack'`` or a non-NULL ``tripjack_booking_id`` — those
columns would be destroyed with no way back.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0112_tripjack_cab_supplier"
down_revision: Union[str, None] = "0111_recover_super_admin_email"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "customer_cab_bookings"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("source_supplier", sa.String(20), nullable=False, server_default="fleet"))
    op.add_column(TABLE, sa.Column("tripjack_booking_id", sa.String(40), nullable=True))
    op.add_column(TABLE, sa.Column("tripjack_booking_status", sa.String(30), nullable=True))
    op.add_column(TABLE, sa.Column("tripjack_payment_status", sa.String(30), nullable=True))
    op.add_column(TABLE, sa.Column("tripjack_payment_ref", sa.String(64), nullable=True))
    op.add_column(TABLE, sa.Column("tripjack_confirmed_at", sa.DateTime(timezone=True), nullable=True))

    op.create_check_constraint(
        "ck_customer_cab_bookings_source_supplier", TABLE,
        "source_supplier IN ('fleet', 'tripjack')",
    )
    # The server_default did the backfill for existing rows; drop it so the
    # ORM model (which sets it in Python, not the DB) is the single source of
    # the default for every row written from here on.
    op.alter_column(TABLE, "source_supplier", server_default=None)


def downgrade() -> None:
    conn = op.get_bind()
    row = conn.execute(
        sa.text(
            f"SELECT count(*) AS n FROM {TABLE} "
            "WHERE source_supplier = 'tripjack' OR tripjack_booking_id IS NOT NULL"
        )
    ).mappings().first()
    if row and row["n"]:
        raise RuntimeError(
            f"ABORT downgrade: {row['n']} cab booking(s) are TripJack-sourced or carry a "
            "TripJack booking id. Downgrading would destroy that data with no way back."
        )

    op.drop_constraint("ck_customer_cab_bookings_source_supplier", TABLE, type_="check")
    op.drop_column(TABLE, "tripjack_confirmed_at")
    op.drop_column(TABLE, "tripjack_payment_ref")
    op.drop_column(TABLE, "tripjack_payment_status")
    op.drop_column(TABLE, "tripjack_booking_status")
    op.drop_column(TABLE, "tripjack_booking_id")
    op.drop_column(TABLE, "source_supplier")
