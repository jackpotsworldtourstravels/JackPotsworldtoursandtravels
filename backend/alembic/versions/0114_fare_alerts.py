"""Fare Alerts — Phase 5 Product E, schema foundation (migration 0114).

THREE NEW TABLES, FULLY ADDITIVE. Nothing existing is altered, dropped or
widened; Products A/B/C/D and every booking / refund table are untouched. Fare
Alerts MOVES NO MONEY and books nothing, so (unlike 0112) there is no refund
anchor to extend and the downgrade is a plain reversible drop.

  ``customer_fare_alerts`` — the standing price watch: route, dates, party
     (counts + child AGES only, never identity), target, track mode, an
     IMMUTABLE creation ``baseline_*`` snapshot, and lifecycle / cadence. One
     ACTIVE alert per identical criteria is a PARTIAL unique index WHERE
     status='active' (a paused row never occupies the slot — design R1.1-3).
  ``customer_fare_alert_observations`` — per-check price history (models the
     Product B monitor-run shape). ``not_found`` / ``error`` / ``skipped`` rows
     are kept and fail closed; only a ``comparable`` row may drive a trigger.
  ``customer_fare_alert_triggers`` — drop / target-hit events; delivery reuses
     the existing ``CustomerEventNotification`` outbox (no new notification
     table). One trigger per (alert, observation) is a unique index.

All money columns are minor-unit integers. The models' ``__table_args__`` mirror
these CHECKs / indexes for the SQLite test schema. Verified up/down on PG18.

Revision ID: 0114_fare_alerts
Revises: 0113_special_fares_snapshot
Create Date: 2026-11-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0114_fare_alerts"
down_revision: Union[str, None] = "0113_special_fares_snapshot"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# ── vocabulary constants ────────────────────────────────────────────────────
ALERT_STATUSES = ("active", "paused", "triggered", "expired", "deleted")
JOURNEY_TYPES = ("one_way", "round_trip")
TRACK_MODES = ("exact", "comparable")
MODES = ("demo", "live")
OBSERVATION_STATUSES = ("observed", "not_found", "error", "skipped")
TRIGGER_KINDS = ("price_drop", "target_hit")


def _in(values):
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    # Ref allocation sequence (mirrors price_lock / zero_cancellation).
    op.execute("CREATE SEQUENCE IF NOT EXISTS seq_fare_alert_number")
    # ── 1. customer_fare_alerts ─────────────────────────────────────────────
    op.create_table(
        "customer_fare_alerts",
        sa.Column("alert_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("alert_ref", sa.String(40), nullable=False),
        sa.Column(
            "customer_id", sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
        ),
        # ── route / journey / party (non-identifying) ───────────────────────
        sa.Column("origin_code", sa.String(10), nullable=False),
        sa.Column("destination_code", sa.String(10), nullable=False),
        sa.Column("journey_type", sa.String(12), nullable=False),
        sa.Column("departure_date", sa.Date(), nullable=False),
        sa.Column("return_date", sa.Date(), nullable=True),
        sa.Column("flexible_dates", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("adults", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("children", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("infants", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("child_ages", postgresql.JSONB(), nullable=True),
        sa.Column("cabin_class", sa.String(20), nullable=False),
        sa.Column("track_mode", sa.String(12), nullable=False, server_default="comparable"),
        sa.Column("flight_id", sa.String(80), nullable=True),
        sa.Column("target_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        # ── immutable baseline (captured at creation — design R1.1-2) ───────
        sa.Column("baseline_price_minor", sa.BigInteger(), nullable=True),
        sa.Column("baseline_fare_family", sa.String(60), nullable=True),
        sa.Column("baseline_refundable", sa.Boolean(), nullable=True),
        sa.Column("baseline_baggage", sa.String(60), nullable=True),
        sa.Column("baseline_included", postgresql.JSONB(), nullable=True),
        sa.Column("baseline_flight_id", sa.String(80), nullable=True),
        sa.Column("baseline_captured_at", sa.DateTime(timezone=True), nullable=True),
        # ── lifecycle / cadence ──────────────────────────────────────────────
        sa.Column("status", sa.String(12), nullable=False, server_default="active"),
        sa.Column("mode", sa.String(10), nullable=False, server_default="demo"),
        sa.Column("last_price_minor", sa.BigInteger(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("terms_version", sa.String(20), nullable=True),
        sa.Column("idempotency_key", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now(), onupdate=sa.func.now()),
        # ── constraints ──────────────────────────────────────────────────────
        sa.UniqueConstraint("alert_ref", name="uq_fa_ref"),
        sa.CheckConstraint(f"journey_type IN ({_in(JOURNEY_TYPES)})", name="ck_fa_journey_type"),
        sa.CheckConstraint(f"track_mode IN ({_in(TRACK_MODES)})", name="ck_fa_track_mode"),
        sa.CheckConstraint(f"status IN ({_in(ALERT_STATUSES)})", name="ck_fa_status"),
        sa.CheckConstraint(f"mode IN ({_in(MODES)})", name="ck_fa_mode"),
        sa.CheckConstraint("target_price_minor > 0", name="ck_fa_target_positive"),
        sa.CheckConstraint("adults >= 0 AND children >= 0 AND infants >= 0", name="ck_fa_pax_nonneg"),
        sa.CheckConstraint("baseline_price_minor IS NULL OR baseline_price_minor >= 0",
                           name="ck_fa_baseline_price_nonneg"),
        sa.CheckConstraint("last_price_minor IS NULL OR last_price_minor >= 0",
                           name="ck_fa_last_price_nonneg"),
    )
    op.create_index("ix_fa_customer", "customer_fare_alerts", ["customer_id"])
    op.create_index("ix_fa_due", "customer_fare_alerts", ["status", "next_check_at"])
    op.create_index(
        "ix_fa_criteria", "customer_fare_alerts",
        ["origin_code", "destination_code", "journey_type", "departure_date",
         "return_date", "cabin_class"],
    )
    op.create_index(
        "uq_fa_idem", "customer_fare_alerts", ["customer_id", "idempotency_key"],
        unique=True, postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    # One ACTIVE alert per identical criteria per customer. The SERVICE layer is
    # the primary guard (design R1.1-3); this partial index is the race backstop
    # for round-trip criteria (return_date NOT NULL). One-way alerts (return_date
    # NULL) are distinct under SQL NULL semantics and rely on the service check.
    op.create_index(
        "uq_fa_one_active", "customer_fare_alerts",
        ["customer_id", "origin_code", "destination_code", "journey_type",
         "departure_date", "return_date", "cabin_class", "adults", "children",
         "infants", "track_mode"],
        unique=True, postgresql_where=sa.text("status = 'active'"),
    )

    # ── 2. customer_fare_alert_observations ─────────────────────────────────
    op.create_table(
        "customer_fare_alert_observations",
        sa.Column("observation_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "alert_id", sa.BigInteger(),
            sa.ForeignKey("customer_fare_alerts.alert_id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("batch_ref", sa.String(40), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="observed"),
        sa.Column("supplier", sa.String(40), nullable=True),
        sa.Column("mode", sa.String(10), nullable=False, server_default="demo"),
        sa.Column("flight_id", sa.String(80), nullable=True),
        sa.Column("observed_price_minor", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("cabin_class", sa.String(20), nullable=True),
        sa.Column("fare_family", sa.String(60), nullable=True),
        sa.Column("refundable", sa.Boolean(), nullable=True),
        sa.Column("baggage", sa.String(60), nullable=True),
        sa.Column("comparable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("drop_detected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"status IN ({_in(OBSERVATION_STATUSES)})", name="ck_fao_status"),
        sa.CheckConstraint("observed_price_minor IS NULL OR observed_price_minor >= 0",
                           name="ck_fao_price_nonneg"),
    )
    op.create_index("ix_fao_alert", "customer_fare_alert_observations", ["alert_id", "observed_at"])
    op.create_index("ix_fao_batch", "customer_fare_alert_observations", ["batch_ref"])

    # ── 3. customer_fare_alert_triggers ─────────────────────────────────────
    op.create_table(
        "customer_fare_alert_triggers",
        sa.Column("trigger_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "alert_id", sa.BigInteger(),
            sa.ForeignKey("customer_fare_alerts.alert_id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "observation_id", sa.BigInteger(),
            sa.ForeignKey("customer_fare_alert_observations.observation_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("trigger_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("target_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("notified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"kind IN ({_in(TRIGGER_KINDS)})", name="ck_fat_kind"),
        sa.CheckConstraint("trigger_price_minor >= 0", name="ck_fat_trigger_price_nonneg"),
        sa.CheckConstraint("target_price_minor >= 0", name="ck_fat_target_price_nonneg"),
    )
    op.create_index("ix_fat_alert", "customer_fare_alert_triggers", ["alert_id", "triggered_at"])
    op.create_index(
        "uq_fat_one_per_observation", "customer_fare_alert_triggers",
        ["alert_id", "observation_id"], unique=True,
    )


def downgrade() -> None:
    # Fully reversible: Fare Alerts moves no money and has no refund anchor, so
    # there is nothing financial to protect. Drop in reverse creation order.
    op.drop_index("uq_fat_one_per_observation", table_name="customer_fare_alert_triggers")
    op.drop_index("ix_fat_alert", table_name="customer_fare_alert_triggers")
    op.drop_table("customer_fare_alert_triggers")

    op.drop_index("ix_fao_batch", table_name="customer_fare_alert_observations")
    op.drop_index("ix_fao_alert", table_name="customer_fare_alert_observations")
    op.drop_table("customer_fare_alert_observations")

    op.drop_index("uq_fa_one_active", table_name="customer_fare_alerts")
    op.drop_index("uq_fa_idem", table_name="customer_fare_alerts")
    op.drop_index("ix_fa_criteria", table_name="customer_fare_alerts")
    op.drop_index("ix_fa_due", table_name="customer_fare_alerts")
    op.drop_index("ix_fa_customer", table_name="customer_fare_alerts")
    op.drop_table("customer_fare_alerts")
    op.execute("DROP SEQUENCE IF EXISTS seq_fare_alert_number")
