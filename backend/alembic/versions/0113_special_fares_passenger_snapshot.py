"""Flight Product D — Special Fares: booking-passenger snapshot (migration 0113).

WHY THE EXISTING MODELS ARE INSUFFICIENT. A confirmed special fare must record,
on the booking, WHICH category each passenger flew under, the eligibility the
platform accepted, and the special-vs-regular price the supplier quoted — so the
booking is auditable and a later cancellation/refund works from the amount
actually charged. ``customer_booking_passengers`` holds passenger identity but
has NO field for any of this. The Special Fares config lives in
``flight_product_configs`` (reused, no change) and the offer/eligibility are
computed server-side (no persistence needed) — ONLY the confirmed booking
snapshot needs new storage, and one row already exists per passenger, so this is
columns on that row, NOT a new table.

WHAT CHANGES — ``customer_booking_passengers`` only, all ADDITIVE and NULLABLE:
  * special_fare_category        VARCHAR(20)  NULL  (CHECK NULL or v1 vocabulary)
  * special_fare_mode            VARCHAR(10)  NULL  (CHECK NULL or demo|live)
  * special_fare_terms_version   VARCHAR(20)  NULL
  * special_fare_eligibility     JSONB        NULL  (rule + verified facts; NO raw document numbers)
  * regular_price_minor          BIGINT       NULL  (CHECK NULL or >= 0)
  * special_fare_price_minor     BIGINT       NULL  (CHECK NULL or >= 0)
  * special_fare_supplier_ref    VARCHAR(120) NULL

No new table. No existing column is altered or dropped. No index is needed (the
snapshot is read by the passenger's own PK / its booking). ``__table_args__`` on
``CustomerBookingPassenger`` mirror these CHECKs so the SQLite test schema
enforces them too (house rule).

EXISTING BOOKINGS ARE UNAFFECTED. Every column is nullable with no server
default, so adding them rewrites no existing row's meaning (all read NULL = "no
special fare"), and Products A/B/C and the cancellation/refund paths are
untouched. Rollback simply drops the seven columns (and their CHECKs); because
they are new and nullable, a downgrade on a database that has special-fare
bookings loses only the Product-D snapshot annotations, never any booking,
payment or refund record — so no financial history is destroyed. (If that
annotation loss is itself unacceptable later, a fail-closed guard can be added as
in 0112; for v1 the columns carry no money-movement record, only a snapshot.)

Revision ID: 0113_special_fares_passenger_snapshot
Revises: 0112_zero_cancellation
Create Date: 2026-11-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0113_special_fares_snapshot"
down_revision: Union[str, None] = "0112_zero_cancellation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = "customer_booking_passengers"
CATEGORIES = ("student", "senior", "corporate", "promotional")


def _in(values):
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("special_fare_category", sa.String(20), nullable=True))
    op.add_column(_TABLE, sa.Column("special_fare_mode", sa.String(10), nullable=True))
    op.add_column(_TABLE, sa.Column("special_fare_terms_version", sa.String(20), nullable=True))
    op.add_column(_TABLE, sa.Column("special_fare_eligibility", postgresql.JSONB(), nullable=True))
    op.add_column(_TABLE, sa.Column("regular_price_minor", sa.BigInteger(), nullable=True))
    op.add_column(_TABLE, sa.Column("special_fare_price_minor", sa.BigInteger(), nullable=True))
    op.add_column(_TABLE, sa.Column("special_fare_supplier_ref", sa.String(120), nullable=True))
    op.create_check_constraint(
        "ck_bp_special_fare_category", _TABLE,
        f"special_fare_category IS NULL OR special_fare_category IN ({_in(CATEGORIES)})",
    )
    op.create_check_constraint(
        "ck_bp_special_fare_mode", _TABLE,
        "special_fare_mode IS NULL OR special_fare_mode IN ('demo', 'live')",
    )
    op.create_check_constraint(
        "ck_bp_special_fare_price_nonneg", _TABLE,
        "special_fare_price_minor IS NULL OR special_fare_price_minor >= 0",
    )
    op.create_check_constraint(
        "ck_bp_regular_price_nonneg", _TABLE,
        "regular_price_minor IS NULL OR regular_price_minor >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_bp_regular_price_nonneg", _TABLE, type_="check")
    op.drop_constraint("ck_bp_special_fare_price_nonneg", _TABLE, type_="check")
    op.drop_constraint("ck_bp_special_fare_mode", _TABLE, type_="check")
    op.drop_constraint("ck_bp_special_fare_category", _TABLE, type_="check")
    op.drop_column(_TABLE, "special_fare_supplier_ref")
    op.drop_column(_TABLE, "special_fare_price_minor")
    op.drop_column(_TABLE, "regular_price_minor")
    op.drop_column(_TABLE, "special_fare_eligibility")
    op.drop_column(_TABLE, "special_fare_terms_version")
    op.drop_column(_TABLE, "special_fare_mode")
    op.drop_column(_TABLE, "special_fare_category")
