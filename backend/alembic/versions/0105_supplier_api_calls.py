"""supplier API call telemetry

Revision ID: 0105_supplier_api_calls
Revises: 0104_flight_booking_gst
Create Date: 2026-12-01

Phase 6 (TBO integration). One row per outbound supplier API call — the
audit/debug trail certification and production support need. It records WHICH
supplier, WHICH operation, a correlation id, the response status, the duration
and a SANITIZED detail. It never stores credentials, tokens, PII or raw bodies;
the writer (``services.supplier_log_service``) enforces that.

Additive and standalone: a brand-new table that no existing row references, so
applying it changes nothing about current behaviour. A fresh checkout on the
demo/catalogue defaults simply never writes to it.

HAND-WRITTEN: autogenerate does not see ``models_supplier_log`` (its own Base);
this DDL tracks the ``SupplierApiCall`` model exactly.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0105_supplier_api_calls"
down_revision: Union[str, None] = "0104_flight_booking_gst"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "supplier_api_calls",
        sa.Column("supplier_api_call_id", sa.BigInteger(), primary_key=True),
        sa.Column("supplier", sa.String(length=20), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("correlation_id", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("detail", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_supplier_api_calls_supplier", "supplier_api_calls", ["supplier"])
    op.create_index("ix_supplier_api_calls_correlation_id", "supplier_api_calls", ["correlation_id"])
    op.create_index("ix_supplier_api_calls_created_at", "supplier_api_calls", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_supplier_api_calls_created_at", table_name="supplier_api_calls")
    op.drop_index("ix_supplier_api_calls_correlation_id", table_name="supplier_api_calls")
    op.drop_index("ix_supplier_api_calls_supplier", table_name="supplier_api_calls")
    op.drop_table("supplier_api_calls")
