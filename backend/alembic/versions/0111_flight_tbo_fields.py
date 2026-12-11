"""flight_tbo_fields — make the TBO flight booking path storable end to end.

Numbered 0111, after ``0110_cab_booking``: it was first written as 0110 on top of
0109 while the cab work was developed in parallel, and was renumbered (never
having been applied to any database) so the chain keeps a single head.

Purely additive, and inert until ``FLIGHT_SUPPLIER=tbo``: every column is
nullable and a demo booking leaves them all NULL.

Fixes/enables from docs/TBO_LIVE_GAP_AUDIT_2026-12-08.md (Phase 1, flights):

  * BUG B1 — widen ``customer_bookings.supplier_offer_id`` from String(80) to
    String(2000). A TBO offer handle is a ``"<TraceId>|<ResultIndex>"`` pair
    ~1,300 chars long; the 80-char cap made the booking quote/POST 422 and would
    have truncated the handle, breaking FareQuote/Book.
  * Ticket record — per-passenger ``supplier_ticket_number`` / ``supplier_ticket_id``
    (TicketId is MANDATORY on SendChangeRequest, bug B7) and booking-level
    ``supplier_invoice_no`` (TBO InvoiceNo; admin/finance only).
  * Compliance/address — per-passenger ``pan``, ``passport_issue_date``,
    ``address_line1``, ``city``, ``country_code``, collected only where TBO
    requires them and mandatory on the TBO Book request (doc §5).

The downgrade removes the added columns and narrows the handle back to 80 —
which would re-truncate a stored TBO handle, so downgrade only on a DB that has
no live TBO bookings.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0111_flight_tbo_fields"
down_revision: Union[str, None] = "0110_cab_booking"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # B1: widen the offer handle column so a ~1,300-char TBO handle fits whole.
    op.alter_column(
        "customer_bookings", "supplier_offer_id",
        existing_type=sa.String(80), type_=sa.String(2000), existing_nullable=True,
    )
    op.add_column(
        "customer_bookings",
        sa.Column("supplier_invoice_no", sa.String(40), nullable=True),
    )

    for name, col in (
        ("pan", sa.String(10)),
        ("passport_issue_date", sa.Date()),
        ("address_line1", sa.String(120)),
        ("city", sa.String(80)),
        ("country_code", sa.String(3)),
        ("supplier_ticket_number", sa.String(40)),
        ("supplier_ticket_id", sa.String(40)),
    ):
        op.add_column("customer_booking_passengers", sa.Column(name, col, nullable=True))


def downgrade() -> None:
    for name in (
        "supplier_ticket_id", "supplier_ticket_number", "country_code",
        "city", "address_line1", "passport_issue_date", "pan",
    ):
        op.drop_column("customer_booking_passengers", name)
    op.drop_column("customer_bookings", "supplier_invoice_no")
    op.alter_column(
        "customer_bookings", "supplier_offer_id",
        existing_type=sa.String(2000), type_=sa.String(80), existing_nullable=True,
    )
