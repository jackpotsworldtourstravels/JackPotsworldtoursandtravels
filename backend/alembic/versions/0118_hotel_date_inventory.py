"""Date-based hotel room inventory + reservation ledger

Revision ID: 0118_hotel_date_inventory
Revises: 0117_hotel_booking_gst
Create Date: 2026-11-30

H2 Phase 1 — date-specific room availability and atomic reservation. TWO NEW
TABLES, both additive; no existing table is touched, so every historical hotel
booking stays readable exactly as it was.

  ``customer_hotel_room_inventory``        — SUPPLY. One row per (room, date):
      the sellable ``allotment`` that night and a ``stop_sell`` flag. A date with
      no row falls back to the room's static ``total_inventory``, so a property
      that predates this migration keeps selling on its old stock. The reserve
      path locks this row ``FOR UPDATE`` as its serialization point.

  ``customer_hotel_booking_reservations``  — DEMAND. One row per (booking, room,
      night) with a ``quantity`` and a ``held|confirmed|released`` lifecycle.
      Availability = allotment − Σ quantity over ``confirmed`` + unexpired
      ``held`` rows. ``held`` rows carry an ``expires_at`` so an abandoned/unpaid
      booking frees its nights automatically.

BACKFILL (upgrade only, PostgreSQL). Existing ACTIVE bookings (``pending`` or
``confirmed``) whose stay has not fully elapsed (``check_out_date > CURRENT_DATE``)
are given ``confirmed`` reservation rows for each night, so availability is
correct from the moment this lands — a room someone already booked can never be
resold. We deliberately record them as ``confirmed`` (never-expiring), the
conservative choice: a pre-existing hold is treated as a real commitment rather
than something that might lapse. Per-room counts come from
``customer_hotel_booking_rooms`` when present (migration 0058+), else from the
parent booking's ``room_id`` × ``rooms_count``. Check-out is EXCLUSIVE, so a
10→13 stay backfills the 10th, 11th and 12th.

Downgrade drops both tables (and with them the backfilled rows); nothing else is
affected.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0118_hotel_date_inventory"
down_revision: Union[str, None] = "0117_hotel_booking_gst"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customer_hotel_room_inventory",
        sa.Column("customer_hotel_room_inventory_id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "room_id", sa.BigInteger(),
            sa.ForeignKey("customer_hotel_rooms.customer_hotel_room_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stay_date", sa.Date(), nullable=False),
        sa.Column("allotment", sa.Integer(), nullable=False),
        sa.Column("stop_sell", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("room_id", "stay_date", name="uq_hotel_room_inventory_room_date"),
        sa.CheckConstraint("allotment >= 0", name="ck_hotel_room_inventory_allotment_nonneg"),
    )

    op.create_table(
        "customer_hotel_booking_reservations",
        sa.Column("customer_hotel_booking_reservation_id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "hotel_booking_id", sa.BigInteger(),
            sa.ForeignKey("customer_hotel_bookings.customer_hotel_booking_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "room_id", sa.BigInteger(),
            sa.ForeignKey("customer_hotel_rooms.customer_hotel_room_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("stay_date", sa.Date(), nullable=False),
        sa.Column("quantity", sa.SmallInteger(), nullable=False, server_default=sa.text("1")),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="held"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "hotel_booking_id", "room_id", "stay_date",
            name="uq_hotel_reservation_booking_room_date",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_hotel_reservation_qty_positive"),
        sa.CheckConstraint(
            "status IN ('held', 'confirmed', 'released')",
            name="ck_hotel_reservation_status",
        ),
    )
    op.create_index(
        "ix_hotel_reservation_room_date_status",
        "customer_hotel_booking_reservations", ["room_id", "stay_date", "status"],
    )
    op.create_index(
        "ix_hotel_reservation_booking",
        "customer_hotel_booking_reservations", ["hotel_booking_id"],
    )
    op.create_index(
        "ix_hotel_reservation_active_expiry",
        "customer_hotel_booking_reservations", ["status", "expires_at"],
    )

    # ---- backfill (PostgreSQL) -------------------------------------------
    # Active bookings that still have nights ahead become confirmed reservations
    # so the ledger reflects stock already taken. Two sources, mutually exclusive
    # per booking: the per-room rows (0058+), else the parent room_id/rooms_count.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            INSERT INTO customer_hotel_booking_reservations
                (hotel_booking_id, room_id, stay_date, quantity, status, created_at, updated_at)
            SELECT b.customer_hotel_booking_id, br.room_id, gs::date,
                   COUNT(*)::smallint, 'confirmed', now(), now()
            FROM customer_hotel_bookings b
            JOIN customer_hotel_booking_rooms br
              ON br.hotel_booking_id = b.customer_hotel_booking_id
            CROSS JOIN LATERAL generate_series(
                b.check_in_date, b.check_out_date - INTERVAL '1 day', INTERVAL '1 day'
            ) AS gs
            WHERE b.status IN ('pending', 'confirmed')
              AND b.check_out_date > CURRENT_DATE
            GROUP BY b.customer_hotel_booking_id, br.room_id, gs::date
            ON CONFLICT ON CONSTRAINT uq_hotel_reservation_booking_room_date DO NOTHING
            """
        )
        op.execute(
            """
            INSERT INTO customer_hotel_booking_reservations
                (hotel_booking_id, room_id, stay_date, quantity, status, created_at, updated_at)
            SELECT b.customer_hotel_booking_id, b.room_id, gs::date,
                   GREATEST(b.rooms_count, 1)::smallint, 'confirmed', now(), now()
            FROM customer_hotel_bookings b
            CROSS JOIN LATERAL generate_series(
                b.check_in_date, b.check_out_date - INTERVAL '1 day', INTERVAL '1 day'
            ) AS gs
            WHERE b.status IN ('pending', 'confirmed')
              AND b.check_out_date > CURRENT_DATE
              AND NOT EXISTS (
                  SELECT 1 FROM customer_hotel_booking_rooms br
                  WHERE br.hotel_booking_id = b.customer_hotel_booking_id
              )
            ON CONFLICT ON CONSTRAINT uq_hotel_reservation_booking_room_date DO NOTHING
            """
        )


def downgrade() -> None:
    op.drop_index("ix_hotel_reservation_active_expiry", table_name="customer_hotel_booking_reservations")
    op.drop_index("ix_hotel_reservation_booking", table_name="customer_hotel_booking_reservations")
    op.drop_index("ix_hotel_reservation_room_date_status", table_name="customer_hotel_booking_reservations")
    op.drop_table("customer_hotel_booking_reservations")
    op.drop_table("customer_hotel_room_inventory")
