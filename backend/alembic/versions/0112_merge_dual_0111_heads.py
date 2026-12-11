"""Merge point: 0111_recover_super_admin_email (PR #86) and
0111_flight_tbo_fields (PR #84) both descend from 0110_cab_booking.
Both are additive and touch disjoint tables, so nothing to reconcile.

Revision ID: 0112_merge_dual_0111_heads
Revises: 0111_recover_super_admin_email, 0111_flight_tbo_fields
Create Date: 2026-12-11

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0112_merge_dual_0111_heads"
down_revision = ("0111_recover_super_admin_email", "0111_flight_tbo_fields")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
