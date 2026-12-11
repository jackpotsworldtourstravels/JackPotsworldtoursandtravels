"""Fare Alerts — observation dedup backstop (migration 0115, Phase 4).

Adds a PARTIAL UNIQUE index on ``customer_fare_alert_observations
(alert_id, batch_ref) WHERE batch_ref IS NOT NULL`` so a monitoring run writes at
most ONE observation per alert per batch — the database backstop behind the
engine's per-run logic and its ``SELECT ... FOR UPDATE SKIP LOCKED`` claiming.

Fully additive and reversible; no data change; Product-E only. Nothing else is
touched. Verified up/down/re-up on PostgreSQL 18.

Revision ID: 0115_fare_alert_obs_dedup
Revises: 0114_fare_alerts
Create Date: 2026-11-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0115_fare_alert_obs_dedup"
down_revision: Union[str, None] = "0114_fare_alerts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_fao_alert_batch", "customer_fare_alert_observations",
        ["alert_id", "batch_ref"], unique=True,
        postgresql_where=sa.text("batch_ref IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_fao_alert_batch", table_name="customer_fare_alert_observations")
