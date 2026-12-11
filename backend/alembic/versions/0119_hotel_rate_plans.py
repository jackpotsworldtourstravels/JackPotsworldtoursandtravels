"""Multiple room rate plans + immutable rate snapshot on booked rooms

Revision ID: 0119_hotel_rate_plans
Revises: 0118_hotel_date_inventory
Create Date: 2026-11-30

H2 Phase 2 — Multiple Room Rate Plans. One physical room type (e.g. "Deluxe")
can be sold under several bookable rate plans (Room Only, Breakfast Included,
Flexible Stay), each with its own meal inclusion, cancellation terms and price.

TWO ADDITIVE CHANGES, nothing existing is rewritten:

  ``customer_hotel_rate_plans`` — a rate plan belongs to ONE room type. It never
      holds inventory: all plans for a room share that room's Phase 1 per-date
      stock (reservations key on ``room_id``), so selecting a plan can never
      create a duplicate physical room or oversell. A room with NO rate-plan rows
      keeps selling exactly as before through an implicit default built from its
      own ``base_price_per_night`` / ``meal_plan`` / ``cancellation_policy``.

  ``customer_hotel_booking_rooms`` gains nullable ``rate_*`` snapshot columns —
      the plan id (historical reference only, never required to stay active), its
      code/name, meal inclusion, refundability, the ABSOLUTE free-cancellation
      deadline computed at booking time, the cancellation policy text, the plan's
      nightly price and currency, and a JSON ``rate_snapshot`` holding the price
      breakdown (base, markup, tax rate) needed to reproduce the booked figure.
      Editing or deactivating a plan later never touches these rows. Existing
      booked rooms leave them NULL and read exactly as before.

Downgrade drops the snapshot columns and the table; nothing else is affected.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0119_hotel_rate_plans"
down_revision: Union[str, None] = "0118_hotel_date_inventory"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customer_hotel_rate_plans",
        sa.Column("customer_hotel_rate_plan_id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "room_id", sa.BigInteger(),
            sa.ForeignKey("customer_hotel_rooms.customer_hotel_room_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=400), nullable=True),
        sa.Column("meal_plan", sa.String(length=60), nullable=False, server_default="Room only"),
        #: Does cancelling before the deadline earn a refund review? Non-refundable
        #: plans never do. The amount is still a maker-checker decision; this only
        #: records whether the plan PROMISES refundability.
        sa.Column("is_refundable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        #: Hours before check-in that free cancellation stays open (only meaningful
        #: when refundable). NULL = refundable with no stated deadline, or (with
        #: is_refundable false) not applicable.
        sa.Column("free_cancellation_until_hours", sa.Integer(), nullable=True),
        sa.Column("cancellation_policy", sa.String(length=255), nullable=True),
        #: Occupancy limits for THIS plan (a plan may be narrower than the room).
        sa.Column("min_guests", sa.SmallInteger(), nullable=True),
        sa.Column("max_guests", sa.SmallInteger(), nullable=True),
        #: Authoritative nightly price for this plan (supplier base, pre-markup —
        #: markup/tax are applied by the pricing service exactly as for a room).
        sa.Column("price_per_night", sa.Numeric(12, 2), nullable=False),
        #: Optional validity window (inclusive). NULL ends are open.
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("room_id", "code", name="uq_hotel_rate_plan_room_code"),
        sa.CheckConstraint("price_per_night >= 0", name="ck_hotel_rate_plan_price_nonneg"),
        sa.CheckConstraint(
            "min_guests IS NULL OR min_guests >= 1", name="ck_hotel_rate_plan_min_guests",
        ),
        sa.CheckConstraint(
            "max_guests IS NULL OR max_guests >= 1", name="ck_hotel_rate_plan_max_guests",
        ),
        sa.CheckConstraint(
            "min_guests IS NULL OR max_guests IS NULL OR max_guests >= min_guests",
            name="ck_hotel_rate_plan_guest_range",
        ),
    )
    op.create_index(
        "ix_hotel_rate_plan_room_active",
        "customer_hotel_rate_plans", ["room_id", "is_active"],
    )

    # ---- immutable snapshot on each booked room --------------------------
    with op.batch_alter_table("customer_hotel_booking_rooms") as batch:
        batch.add_column(sa.Column(
            "rate_plan_id", sa.BigInteger(),
            sa.ForeignKey("customer_hotel_rate_plans.customer_hotel_rate_plan_id", ondelete="SET NULL"),
            nullable=True,
        ))
        batch.add_column(sa.Column("rate_plan_code", sa.String(length=30), nullable=True))
        batch.add_column(sa.Column("rate_plan_name", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("rate_meal_plan", sa.String(length=60), nullable=True))
        batch.add_column(sa.Column("rate_is_refundable", sa.Boolean(), nullable=True))
        batch.add_column(sa.Column(
            "rate_free_cancellation_deadline", sa.DateTime(timezone=True), nullable=True,
        ))
        batch.add_column(sa.Column("rate_cancellation_policy", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("rate_price_per_night", sa.Numeric(12, 2), nullable=True))
        batch.add_column(sa.Column("rate_currency", sa.String(length=3), nullable=True))
        batch.add_column(sa.Column(
            "rate_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True,
        ))


def downgrade() -> None:
    with op.batch_alter_table("customer_hotel_booking_rooms") as batch:
        batch.drop_column("rate_snapshot")
        batch.drop_column("rate_currency")
        batch.drop_column("rate_price_per_night")
        batch.drop_column("rate_cancellation_policy")
        batch.drop_column("rate_free_cancellation_deadline")
        batch.drop_column("rate_is_refundable")
        batch.drop_column("rate_meal_plan")
        batch.drop_column("rate_plan_name")
        batch.drop_column("rate_plan_code")
        batch.drop_column("rate_plan_id")
    op.drop_index("ix_hotel_rate_plan_room_active", table_name="customer_hotel_rate_plans")
    op.drop_table("customer_hotel_rate_plans")
