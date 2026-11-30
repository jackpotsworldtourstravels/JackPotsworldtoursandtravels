"""GST invoicing details on hotel bookings

Revision ID: 0117_hotel_booking_gst
Revises: 0116_merge_hotels_flights
Create Date: 2026-11-30

Phase H1, P2 (HB-04). The hotel analogue of migration 0104 (flights): optional
business-invoice details a customer may provide to receive a GST tax invoice for
a hotel stay (common for corporate/business travel in India). Five additive,
NULLABLE columns on ``customer_hotel_bookings`` — a personal booking leaves them
all NULL and is unaffected, so this is safe to apply ahead of the UI change and
never touches an existing booking row.

They mirror the flight columns one-to-one (same names, same lengths), so the two
products describe GST identically and a future TBO-hotel Book request can forward
them verbatim:
  gst_number          -> GSTNumber
  gst_company_name    -> GSTCompanyName
  gst_company_address -> GSTCompanyAddress
  gst_company_email   -> GSTCompanyEmail
  gst_company_contact -> GSTCompanyContactNumber

Pricing is untouched: GST capture records who the invoice is billed to; it does
not change the 12% tax the stay already carries.

HAND-WRITTEN: autogenerate does not see ``models_customer``; this DDL tracks the
new ``CustomerHotelBooking`` columns exactly.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0117_hotel_booking_gst"
down_revision: Union[str, None] = "0116_merge_hotels_flights"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = "customer_hotel_bookings"
_COLUMNS = (
    ("gst_number", sa.String(length=20)),
    ("gst_company_name", sa.String(length=160)),
    ("gst_company_address", sa.String(length=300)),
    ("gst_company_email", sa.String(length=160)),
    ("gst_company_contact", sa.String(length=20)),
)


def upgrade() -> None:
    for name, type_ in _COLUMNS:
        op.add_column(_TABLE, sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(_COLUMNS):
        op.drop_column(_TABLE, name)
