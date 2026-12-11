"""cab booking — suppliers, fleet, fare rules, bookings, payments, timeline

Revision ID: 0110_cab_booking
Revises: 0109_visa_callbacks
Create Date: 2026-12-05

Server storage for the Cab Booking module, which until now kept everything in
the browser (``frontend/assets/js/cab-data.js``, ``window.CabStore``).

New tables, all ``customer_cab_*`` and all on the B2C Base (``models_customer``):

- ``customer_cab_suppliers``: fleet operators, or the business's own fleet.
- ``customer_cab_models``: the cars a customer picks between (Swift, Innova...).
- ``customer_cab_vehicles``: physical cars, unique by normalised registration.
- ``customer_cab_drivers``: chauffeurs, unique by normalised licence number.
- ``customer_cab_fare_rules``: one rate card per category.
- ``customer_cab_pricing_settings``: the single row of shared fare settings.
- ``customer_cab_rental_packages``: 4h/40km-style hourly rental bundles.
- ``customer_cab_bookings``: one booking; trip, car and fare are snapshots.
- ``customer_cab_booking_payments``: payment attempts (the 0062 shape, reusing
  ``customer_payment_status_enum`` — no new enum type).
- ``customer_cab_booking_events``: the booking's timeline.

Booking references ``JPC000123`` come from ``seq_customer_cab_booking_ref``.

SHARED CHANGES (the only non-additive part):

- ``customer_cancellation_requests.ck_customer_cancellation_product`` (0089)
  now also allows ``'cab'``.
- ``customer_refund_attempts.ck_refund_attempt_payment_table`` (0094) now also
  allows ``'customer_cab_booking_payments'``.
- ``customer_booking_notifications.ck_customer_booking_notification_product``
  (0097) now also allows ``'cab'``, so a cab confirmation can be queued.
- ``customer_coupons.trip_types`` (nullable): which cab trip types a coupon is
  for; NULL means all. Only a ``product_type = 'cab'`` coupon may set it.
  Existing coupons are untouched.

These are the only product-listing CHECKs in the schema at 0109 (checked
against ``pg_constraint``); widening one never invalidates an existing row.

SEED: reference data only — the 12 car models, the 4 rate cards, the pricing
settings and the 3 rental packages, all with the frontend demo's defaults and
editable by the admin afterwards. NO customers, suppliers, vehicles, drivers
or bookings are seeded.

DOWNGRADE locks the affected tables, then refuses to run while ANY cab data
exists that the downgrade would destroy or orphan: bookings, cab rows in the
shared cancellation / refund / notification tables, coupons restricted to trip
types, suppliers, vehicles, drivers, or reference data an admin has added or
edited since the seed. Non-cab rows in the shared tables are never touched.

HAND-WRITTEN to track the ``CustomerCab*`` models in ``app.models_customer``.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0110_cab_booking"
down_revision: Union[str, None] = "0109_visa_callbacks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEQUENCE = "seq_customer_cab_booking_ref"

CATEGORIES = ("hatchback", "sedan", "suv", "premium")
TRIP_TYPES = ("oneway", "round", "rental", "airport")
BOOKING_STATUSES = (
    "pending", "confirmed", "driver_assigned", "on_trip", "completed", "cancelled", "no_show",
)
SUPPLIER_STATUSES = ("active", "inactive")
VEHICLE_AVAILABILITY = ("available", "on_trip", "maintenance", "inactive")
DRIVER_AVAILABILITY = ("available", "on_trip", "off_duty", "inactive")
ACTORS = ("customer", "admin", "system")
AIRPORT_DIRECTIONS = ("to_airport", "from_airport")

# The shared CHECKs, before and after. Copied from 0089 / 0094 verbatim.
OLD_PRODUCTS = ("flight", "hotel", "package")
NEW_PRODUCTS = OLD_PRODUCTS + ("cab",)
OLD_PAYMENT_TABLES = (
    "customer_booking_payments",
    "customer_hotel_booking_payments",
    "customer_package_booking_payments",
)
NEW_PAYMENT_TABLES = OLD_PAYMENT_TABLES + ("customer_cab_booking_payments",)
# 0097's outbox CHECK, before and after.
OLD_NOTIFICATION_PRODUCTS = ("flight", "hotel", "package")
NEW_NOTIFICATION_PRODUCTS = OLD_NOTIFICATION_PRODUCTS + ("cab",)

# Postgres-only: a comma-separated list of known trip types, no spaces.
TRIP_TYPES_RE = "^(oneway|round|rental|airport)(,(oneway|round|rental|airport))*$"

# Seed reference data: cab-data.js's MODELS, DEFAULT_PRICING and RENTAL_PACKAGES.
SEED_MODELS = (
    # code, name, category, seats, luggage, ac, fuel, exact, mult, rating
    ("wagonr", "Maruti Suzuki WagonR", "hatchback", 4, 1, False, "CNG", False, 0.85, 4.1),
    ("swift", "Maruti Suzuki Swift", "hatchback", 4, 2, True, "Petrol", False, 1.0, 4.3),
    ("tiago", "Tata Tiago", "hatchback", 4, 2, True, "CNG", True, 0.96, 4.2),
    ("aura", "Hyundai Aura", "sedan", 4, 2, False, "CNG", False, 0.88, 4.0),
    ("dzire", "Maruti Suzuki Swift Dzire", "sedan", 4, 3, True, "CNG", False, 1.0, 4.4),
    ("etios", "Toyota Etios", "sedan", 4, 3, True, "Diesel", True, 1.04, 4.5),
    ("ertiga", "Maruti Suzuki Ertiga", "suv", 6, 2, True, "CNG", False, 0.92, 4.3),
    ("innova", "Toyota Innova", "suv", 7, 3, True, "Diesel", False, 1.0, 4.5),
    ("crysta", "Toyota Innova Crysta", "suv", 7, 4, True, "Diesel", True, 1.15, 4.7),
    ("hycross", "Toyota Innova Hycross", "premium", 7, 4, True, "Hybrid", True, 0.9, 4.8),
    ("camry", "Toyota Camry Hybrid", "premium", 4, 3, True, "Hybrid", True, 1.0, 4.8),
    ("eclass", "Mercedes-Benz E-Class", "premium", 4, 3, True, "Diesel", True, 1.45, 4.9),
)
SEED_MODEL_CODES = tuple(r[0] for r in SEED_MODELS)
# category: (base_fare, per_km, driver_allowance, night_charge, toll_per_100km)
SEED_FARES = {
    "hatchback": (250, 11, 300, 200, 150),
    "sedan": (300, 13, 350, 250, 150),
    "suv": (400, 17, 400, 300, 175),
    "premium": (800, 28, 500, 400, 200),
}
SEED_SETTINGS = dict(
    airport_fee=150, min_km_per_day=250, gst_pct=5, night_start_hour=22, night_end_hour=6,
    free_cancel_hours=6, partial_charge_pct=25, no_refund_hours=2,
    min_lead_minutes=60, max_advance_days=90, pricing_version=1,
)
# code: (hours, included_km)
SEED_RENTALS = {"4h40": (4, 40), "8h80": (8, 80), "12h120": (12, 120)}
SEED_RENTAL_CODES = tuple(SEED_RENTALS)

TABLES_IN_CREATE_ORDER = (
    "customer_cab_suppliers",
    "customer_cab_models",
    "customer_cab_vehicles",
    "customer_cab_drivers",
    "customer_cab_fare_rules",
    "customer_cab_pricing_settings",
    "customer_cab_rental_packages",
    "customer_cab_bookings",
    "customer_cab_booking_payments",
    "customer_cab_booking_events",
)

# Reused, never created: the enum 0044 created and 0062 extended.
PAYMENT_STATUS = postgresql.ENUM(
    "pending", "processing", "authorized", "captured",
    "failed", "cancelled", "expired", "refunded",
    name="customer_payment_status_enum", create_type=False,
)


def _in(column: str, values: tuple) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _ts(name: str, nullable: bool = False, default: bool = True) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default else None,
    )


def _money(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Numeric(12, 2), nullable=nullable, server_default=None if nullable else "0")


def _admin_id(name: str) -> sa.Column:
    # Plain integer, NOT a foreign key into users — see 0089.
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _supplier_fk(nullable: bool, ondelete: str) -> sa.Column:
    return sa.Column(
        "supplier_id",
        sa.BigInteger(),
        sa.ForeignKey("customer_cab_suppliers.customer_cab_supplier_id", ondelete=ondelete),
        nullable=nullable,
    )


def _booking_fk() -> sa.Column:
    return sa.Column(
        "cab_booking_id",
        sa.BigInteger(),
        sa.ForeignKey("customer_cab_bookings.customer_cab_booking_id", ondelete="CASCADE"),
        nullable=False,
    )


def upgrade() -> None:
    op.execute(f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE} START WITH 1 INCREMENT BY 1")

    # -- suppliers --------------------------------------------------------
    op.create_table(
        "customer_cab_suppliers",
        sa.Column("customer_cab_supplier_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("contact_name", sa.String(120), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("gstin", sa.String(15), nullable=True),
        sa.Column("commission_pct", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("is_own_fleet", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        _admin_id("created_by_user_id"),
        _admin_id("updated_by_user_id"),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("code", name="uq_customer_cab_suppliers_code"),
        sa.CheckConstraint(_in("status", SUPPLIER_STATUSES), name="ck_customer_cab_suppliers_status"),
        sa.CheckConstraint("gstin IS NULL OR length(gstin) = 15", name="ck_customer_cab_suppliers_gstin"),
        sa.CheckConstraint(
            "commission_pct >= 0 AND commission_pct <= 100", name="ck_customer_cab_suppliers_commission",
        ),
    )

    # -- car models -------------------------------------------------------
    op.create_table(
        "customer_cab_models",
        sa.Column("customer_cab_model_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("seats", sa.SmallInteger(), nullable=False),
        sa.Column("luggage", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("has_ac", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("fuel", sa.String(20), nullable=True),
        sa.Column("is_exact_model", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("fare_multiplier", sa.Numeric(5, 2), nullable=False, server_default="1"),
        sa.Column("rating", sa.Numeric(2, 1), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("code", name="uq_customer_cab_models_code"),
        sa.CheckConstraint(_in("category", CATEGORIES), name="ck_customer_cab_models_category"),
        sa.CheckConstraint("seats BETWEEN 1 AND 12", name="ck_customer_cab_models_seats"),
        sa.CheckConstraint("luggage >= 0", name="ck_customer_cab_models_luggage"),
        sa.CheckConstraint("fare_multiplier > 0", name="ck_customer_cab_models_multiplier"),
        sa.CheckConstraint(
            "rating IS NULL OR (rating >= 0 AND rating <= 5)", name="ck_customer_cab_models_rating",
        ),
    )

    # -- vehicles ---------------------------------------------------------
    op.create_table(
        "customer_cab_vehicles",
        sa.Column("customer_cab_vehicle_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _supplier_fk(nullable=False, ondelete="RESTRICT"),
        sa.Column(
            "model_id",
            sa.BigInteger(),
            sa.ForeignKey("customer_cab_models.customer_cab_model_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("registration_no", sa.String(20), nullable=False),
        sa.Column("registration_norm", sa.String(20), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("seats", sa.SmallInteger(), nullable=False),
        sa.Column("luggage", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("has_ac", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("fuel", sa.String(20), nullable=True),
        sa.Column("colour", sa.String(40), nullable=True),
        sa.Column("year", sa.SmallInteger(), nullable=True),
        sa.Column("availability", sa.String(20), nullable=False, server_default="available"),
        sa.Column("notes", sa.Text(), nullable=True),
        _admin_id("created_by_user_id"),
        _admin_id("updated_by_user_id"),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("registration_norm", name="uq_customer_cab_vehicles_registration"),
        sa.CheckConstraint(_in("category", CATEGORIES), name="ck_customer_cab_vehicles_category"),
        sa.CheckConstraint(
            _in("availability", VEHICLE_AVAILABILITY), name="ck_customer_cab_vehicles_availability",
        ),
        sa.CheckConstraint("seats BETWEEN 1 AND 12", name="ck_customer_cab_vehicles_seats"),
        sa.CheckConstraint("luggage >= 0", name="ck_customer_cab_vehicles_luggage"),
        sa.CheckConstraint(
            "year IS NULL OR (year BETWEEN 1990 AND 2100)", name="ck_customer_cab_vehicles_year",
        ),
    )
    op.create_index("ix_customer_cab_vehicles_supplier", "customer_cab_vehicles", ["supplier_id"])
    op.create_index("ix_customer_cab_vehicles_model", "customer_cab_vehicles", ["model_id"])

    # -- drivers ----------------------------------------------------------
    op.create_table(
        "customer_cab_drivers",
        sa.Column("customer_cab_driver_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _supplier_fk(nullable=False, ondelete="RESTRICT"),
        sa.Column(
            "vehicle_id",
            sa.BigInteger(),
            sa.ForeignKey("customer_cab_vehicles.customer_cab_vehicle_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("licence_no", sa.String(30), nullable=False),
        sa.Column("licence_norm", sa.String(30), nullable=False),
        sa.Column("licence_expiry", sa.Date(), nullable=True),
        sa.Column("experience_years", sa.SmallInteger(), nullable=True),
        sa.Column("languages", sa.String(200), nullable=True),
        sa.Column("rating", sa.Numeric(2, 1), nullable=True),
        sa.Column("availability", sa.String(20), nullable=False, server_default="available"),
        sa.Column("notes", sa.Text(), nullable=True),
        _admin_id("created_by_user_id"),
        _admin_id("updated_by_user_id"),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("licence_norm", name="uq_customer_cab_drivers_licence"),
        sa.CheckConstraint(
            _in("availability", DRIVER_AVAILABILITY), name="ck_customer_cab_drivers_availability",
        ),
        sa.CheckConstraint(
            "experience_years IS NULL OR experience_years >= 0", name="ck_customer_cab_drivers_experience",
        ),
        sa.CheckConstraint(
            "rating IS NULL OR (rating >= 0 AND rating <= 5)", name="ck_customer_cab_drivers_rating",
        ),
    )
    op.create_index("ix_customer_cab_drivers_supplier", "customer_cab_drivers", ["supplier_id"])
    op.create_index("ix_customer_cab_drivers_vehicle", "customer_cab_drivers", ["vehicle_id"])

    # -- fare rules -------------------------------------------------------
    op.create_table(
        "customer_cab_fare_rules",
        sa.Column("customer_cab_fare_rule_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("base_fare", sa.Numeric(10, 2), nullable=False),
        sa.Column("per_km", sa.Numeric(10, 2), nullable=False),
        sa.Column("driver_allowance", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("night_charge", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("toll_per_100km", sa.Numeric(10, 2), nullable=False, server_default="0"),
        _admin_id("updated_by_user_id"),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("category", name="uq_customer_cab_fare_rules_category"),
        sa.CheckConstraint(_in("category", CATEGORIES), name="ck_customer_cab_fare_rules_category"),
        sa.CheckConstraint(
            "base_fare >= 0 AND per_km >= 0 AND driver_allowance >= 0 "
            "AND night_charge >= 0 AND toll_per_100km >= 0",
            name="ck_customer_cab_fare_rules_non_negative",
        ),
    )

    # -- pricing settings (single row) ------------------------------------
    op.create_table(
        "customer_cab_pricing_settings",
        sa.Column("customer_cab_pricing_settings_id", sa.SmallInteger(), primary_key=True,
                  autoincrement=False, server_default="1"),
        sa.Column("airport_fee", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("min_km_per_day", sa.Integer(), nullable=False, server_default="250"),
        sa.Column("gst_pct", sa.Numeric(5, 2), nullable=False, server_default="5"),
        sa.Column("night_start_hour", sa.SmallInteger(), nullable=False, server_default="22"),
        sa.Column("night_end_hour", sa.SmallInteger(), nullable=False, server_default="6"),
        sa.Column("free_cancel_hours", sa.SmallInteger(), nullable=False, server_default="6"),
        sa.Column("partial_charge_pct", sa.Numeric(5, 2), nullable=False, server_default="25"),
        sa.Column("no_refund_hours", sa.SmallInteger(), nullable=False, server_default="2"),
        sa.Column("min_lead_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("max_advance_days", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("pricing_version", sa.Integer(), nullable=False, server_default="1"),
        _admin_id("updated_by_user_id"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "customer_cab_pricing_settings_id = 1", name="ck_customer_cab_pricing_settings_single_row",
        ),
        sa.CheckConstraint(
            "airport_fee >= 0 AND min_km_per_day >= 0", name="ck_customer_cab_pricing_settings_non_negative",
        ),
        sa.CheckConstraint("gst_pct >= 0 AND gst_pct <= 100", name="ck_customer_cab_pricing_settings_gst"),
        sa.CheckConstraint(
            "night_start_hour BETWEEN 0 AND 23 AND night_end_hour BETWEEN 0 AND 23",
            name="ck_customer_cab_pricing_settings_night_hours",
        ),
        sa.CheckConstraint(
            "partial_charge_pct >= 0 AND partial_charge_pct <= 100",
            name="ck_customer_cab_pricing_settings_partial_pct",
        ),
        sa.CheckConstraint(
            "no_refund_hours >= 0 AND free_cancel_hours >= no_refund_hours",
            name="ck_customer_cab_pricing_settings_cancel_window",
        ),
        sa.CheckConstraint(
            "min_lead_minutes >= 0 AND max_advance_days >= 1",
            name="ck_customer_cab_pricing_settings_booking_window",
        ),
    )

    # -- rental packages --------------------------------------------------
    op.create_table(
        "customer_cab_rental_packages",
        sa.Column("customer_cab_rental_package_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("hours", sa.SmallInteger(), nullable=False),
        sa.Column("included_km", sa.Integer(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("code", name="uq_customer_cab_rental_packages_code"),
        sa.CheckConstraint("hours > 0 AND included_km > 0", name="ck_customer_cab_rental_packages_positive"),
    )

    # -- bookings ---------------------------------------------------------
    op.create_table(
        "customer_cab_bookings",
        sa.Column("customer_cab_booking_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("booking_ref", sa.String(20), nullable=False),
        sa.Column(
            "customer_id",
            sa.BigInteger(),
            sa.ForeignKey("customers.customer_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(64), nullable=True),
        # trip
        sa.Column("trip_type", sa.String(20), nullable=False),
        sa.Column("pickup_code", sa.String(40), nullable=True),
        sa.Column("pickup_name", sa.String(150), nullable=False),
        sa.Column("pickup_address", sa.String(400), nullable=True),
        sa.Column("pickup_lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("pickup_lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("drop_code", sa.String(40), nullable=True),
        sa.Column("drop_name", sa.String(150), nullable=True),
        sa.Column("drop_address", sa.String(400), nullable=True),
        sa.Column("drop_lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("drop_lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("airport_direction", sa.String(20), nullable=True),
        sa.Column("pickup_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("return_date", sa.Date(), nullable=True),
        sa.Column("rental_package_code", sa.String(20), nullable=True),
        sa.Column("passengers", sa.SmallInteger(), nullable=False, server_default="1"),
        # car snapshot + assignment
        sa.Column("model_code", sa.String(40), nullable=False),
        sa.Column("model_name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("seats", sa.SmallInteger(), nullable=False),
        _supplier_fk(nullable=True, ondelete="SET NULL"),
        sa.Column(
            "vehicle_id",
            sa.BigInteger(),
            sa.ForeignKey("customer_cab_vehicles.customer_cab_vehicle_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "driver_id",
            sa.BigInteger(),
            sa.ForeignKey("customer_cab_drivers.customer_cab_driver_id", ondelete="SET NULL"),
            nullable=True,
        ),
        # lead passenger
        sa.Column("contact_name", sa.String(120), nullable=False),
        sa.Column("contact_phone", sa.String(30), nullable=False),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        # fare snapshot
        sa.Column("distance_km", sa.Numeric(8, 1), nullable=False, server_default="0"),
        sa.Column("billable_km", sa.Numeric(8, 1), nullable=True),
        sa.Column("duration_min", sa.Integer(), nullable=True),
        _money("base_fare"),
        _money("km_charge"),
        _money("driver_allowance"),
        _money("night_charge"),
        _money("toll_charge"),
        _money("airport_fee"),
        _money("subtotal"),
        sa.Column("gst_pct", sa.Numeric(5, 2), nullable=False, server_default="0"),
        _money("gst"),
        _money("discount"),
        _money("total_amount"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("coupon_code", sa.String(40), nullable=True),
        sa.Column("pricing_version", sa.Integer(), nullable=True),
        sa.Column("fare_breakdown", postgresql.JSONB(), nullable=True),
        sa.Column("cancellation_policy", postgresql.JSONB(), nullable=True),
        # lifecycle
        _ts("confirmed_at", nullable=True, default=False),
        _ts("assigned_at", nullable=True, default=False),
        _ts("started_at", nullable=True, default=False),
        _ts("completed_at", nullable=True, default=False),
        _ts("cancelled_at", nullable=True, default=False),
        sa.Column("cancelled_by", sa.String(20), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("booking_ref", name="uq_customer_cab_bookings_ref"),
        sa.CheckConstraint(_in("status", BOOKING_STATUSES), name="ck_customer_cab_bookings_status"),
        sa.CheckConstraint(_in("trip_type", TRIP_TYPES), name="ck_customer_cab_bookings_trip_type"),
        sa.CheckConstraint(_in("category", CATEGORIES), name="ck_customer_cab_bookings_category"),
        sa.CheckConstraint("passengers BETWEEN 1 AND 7", name="ck_customer_cab_bookings_passengers"),
        sa.CheckConstraint("passengers <= seats", name="ck_customer_cab_bookings_passengers_fit"),
        sa.CheckConstraint(
            "airport_direction IS NULL OR " + _in("airport_direction", AIRPORT_DIRECTIONS),
            name="ck_customer_cab_bookings_airport_direction",
        ),
        sa.CheckConstraint(
            "cancelled_by IS NULL OR " + _in("cancelled_by", ACTORS),
            name="ck_customer_cab_bookings_cancelled_by",
        ),
        sa.CheckConstraint(
            "trip_type = 'rental' OR drop_name IS NOT NULL", name="ck_customer_cab_bookings_drop_required",
        ),
        sa.CheckConstraint(
            "trip_type <> 'rental' OR rental_package_code IS NOT NULL",
            name="ck_customer_cab_bookings_rental_package",
        ),
        sa.CheckConstraint(
            "trip_type <> 'airport' OR airport_direction IS NOT NULL",
            name="ck_customer_cab_bookings_airport_needs_direction",
        ),
        sa.CheckConstraint(
            "return_date IS NULL OR trip_type = 'round'", name="ck_customer_cab_bookings_return_round_only",
        ),
        sa.CheckConstraint(
            "distance_km >= 0 AND base_fare >= 0 AND km_charge >= 0 AND driver_allowance >= 0 "
            "AND night_charge >= 0 AND toll_charge >= 0 AND airport_fee >= 0 AND subtotal >= 0 "
            "AND gst >= 0 AND discount >= 0 AND total_amount >= 0",
            name="ck_customer_cab_bookings_amounts_non_negative",
        ),
        # The fare snapshot must add up (cab-data.js priceFor / withCoupon).
        # With total >= 0 this also caps the discount at subtotal + gst.
        sa.CheckConstraint(
            "subtotal = base_fare + km_charge + driver_allowance + night_charge + toll_charge + airport_fee",
            name="ck_customer_cab_bookings_subtotal_sum",
        ),
        sa.CheckConstraint(
            "total_amount = subtotal + gst - discount", name="ck_customer_cab_bookings_total_sum",
        ),
        sa.CheckConstraint("gst_pct >= 0 AND gst_pct <= 100", name="ck_customer_cab_bookings_gst_pct"),
    )
    op.create_index(
        "ix_customer_cab_bookings_customer_created", "customer_cab_bookings", ["customer_id", "created_at"],
    )
    op.create_index("ix_customer_cab_bookings_status", "customer_cab_bookings", ["status"])
    op.create_index("ix_customer_cab_bookings_pickup_at", "customer_cab_bookings", ["pickup_at"])
    op.create_index("ix_customer_cab_bookings_driver", "customer_cab_bookings", ["driver_id"])
    op.create_index("ix_customer_cab_bookings_vehicle", "customer_cab_bookings", ["vehicle_id"])
    op.create_index("ix_customer_cab_bookings_supplier", "customer_cab_bookings", ["supplier_id"])
    op.create_index(
        "uq_customer_cab_bookings_idempotency", "customer_cab_bookings", ["customer_id", "idempotency_key"],
        unique=True, postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # -- payments (the 0062 shape) ----------------------------------------
    op.create_table(
        "customer_cab_booking_payments",
        sa.Column("customer_cab_booking_payment_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _booking_fk(),
        sa.Column("method", sa.String(30), nullable=False),
        sa.Column("status", PAYMENT_STATUS, nullable=False, server_default="pending"),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("provider", sa.String(40), nullable=True),
        sa.Column("provider_reference", sa.String(120), nullable=True),
        sa.Column("provider_order_id", sa.String(120), nullable=True),
        sa.Column("provider_payment_id", sa.String(120), nullable=True),
        sa.Column("provider_status", sa.String(60), nullable=True),
        sa.Column("idempotency_key", sa.String(64), nullable=True),
        _ts("paid_at", nullable=True, default=False),
        sa.Column("failure_reason", sa.String(255), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("amount >= 0", name="ck_customer_cab_booking_payments_amount"),
    )
    op.create_index(
        "ix_customer_cab_booking_payments_booking", "customer_cab_booking_payments", ["cab_booking_id"],
    )
    op.create_index(
        "uq_customer_cab_booking_payments_provider_payment", "customer_cab_booking_payments",
        ["provider", "provider_payment_id"], unique=True,
        postgresql_where=sa.text("provider_payment_id IS NOT NULL"),
    )
    op.create_index(
        "uq_customer_cab_booking_payments_provider_order", "customer_cab_booking_payments",
        ["provider", "provider_order_id"], unique=True,
        postgresql_where=sa.text("provider_order_id IS NOT NULL"),
    )
    op.create_index(
        "uq_customer_cab_booking_payments_idempotency", "customer_cab_booking_payments",
        ["cab_booking_id", "idempotency_key"], unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # -- timeline ---------------------------------------------------------
    op.create_table(
        "customer_cab_booking_events",
        sa.Column("customer_cab_booking_event_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _booking_fk(),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("from_status", sa.String(20), nullable=True),
        sa.Column("to_status", sa.String(20), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("actor_type", sa.String(20), nullable=False),
        _admin_id("actor_user_id"),
        sa.Column("actor_name", sa.String(120), nullable=True),
        sa.Column("visible_to_customer", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts("created_at"),
        sa.CheckConstraint(_in("actor_type", ACTORS), name="ck_customer_cab_booking_events_actor"),
    )
    op.create_index(
        "ix_customer_cab_booking_events_booking", "customer_cab_booking_events", ["cab_booking_id", "created_at"],
    )

    # -- shared tables ----------------------------------------------------
    op.add_column("customer_coupons", sa.Column("trip_types", sa.String(60), nullable=True))
    op.create_check_constraint(
        "ck_customer_coupons_trip_types", "customer_coupons",
        f"trip_types IS NULL OR (product_type = 'cab' AND trip_types ~ '{TRIP_TYPES_RE}')",
    )
    op.drop_constraint("ck_customer_cancellation_product", "customer_cancellation_requests", type_="check")
    op.create_check_constraint(
        "ck_customer_cancellation_product", "customer_cancellation_requests", _in("product", NEW_PRODUCTS),
    )
    op.drop_constraint("ck_refund_attempt_payment_table", "customer_refund_attempts", type_="check")
    op.create_check_constraint(
        "ck_refund_attempt_payment_table", "customer_refund_attempts",
        _in("payment_table", NEW_PAYMENT_TABLES),
    )
    op.drop_constraint("ck_customer_booking_notification_product", "customer_booking_notifications", type_="check")
    op.create_check_constraint(
        "ck_customer_booking_notification_product", "customer_booking_notifications",
        _in("product", NEW_NOTIFICATION_PRODUCTS),
    )

    _seed()


def _seed() -> None:
    """Reference data only, matching cab-data.js's demo defaults."""
    models = sa.table(
        "customer_cab_models",
        sa.column("code", sa.String), sa.column("name", sa.String), sa.column("category", sa.String),
        sa.column("seats", sa.SmallInteger), sa.column("luggage", sa.SmallInteger),
        sa.column("has_ac", sa.Boolean), sa.column("fuel", sa.String),
        sa.column("is_exact_model", sa.Boolean), sa.column("fare_multiplier", sa.Numeric),
        sa.column("rating", sa.Numeric), sa.column("sort_order", sa.Integer),
    )
    op.bulk_insert(models, [
        dict(code=c, name=n, category=cat, seats=s, luggage=l, has_ac=ac, fuel=f,
             is_exact_model=ex, fare_multiplier=m, rating=r, sort_order=(i + 1) * 10)
        for i, (c, n, cat, s, l, ac, f, ex, m, r) in enumerate(SEED_MODELS)
    ])

    fares = sa.table(
        "customer_cab_fare_rules",
        sa.column("category", sa.String), sa.column("base_fare", sa.Numeric), sa.column("per_km", sa.Numeric),
        sa.column("driver_allowance", sa.Numeric), sa.column("night_charge", sa.Numeric),
        sa.column("toll_per_100km", sa.Numeric),
    )
    op.bulk_insert(fares, [
        dict(category=cat, base_fare=b, per_km=k, driver_allowance=d, night_charge=n, toll_per_100km=t)
        for cat, (b, k, d, n, t) in SEED_FARES.items()
    ])

    settings = sa.table(
        "customer_cab_pricing_settings",
        sa.column("customer_cab_pricing_settings_id", sa.SmallInteger),
        sa.column("airport_fee", sa.Numeric), sa.column("min_km_per_day", sa.Integer),
        sa.column("gst_pct", sa.Numeric), sa.column("night_start_hour", sa.SmallInteger),
        sa.column("night_end_hour", sa.SmallInteger), sa.column("free_cancel_hours", sa.SmallInteger),
        sa.column("partial_charge_pct", sa.Numeric), sa.column("no_refund_hours", sa.SmallInteger),
        sa.column("min_lead_minutes", sa.Integer), sa.column("max_advance_days", sa.Integer),
        sa.column("pricing_version", sa.Integer),
    )
    op.bulk_insert(settings, [dict(customer_cab_pricing_settings_id=1, **SEED_SETTINGS)])

    rentals = sa.table(
        "customer_cab_rental_packages",
        sa.column("code", sa.String), sa.column("hours", sa.SmallInteger),
        sa.column("included_km", sa.Integer), sa.column("sort_order", sa.Integer),
    )
    op.bulk_insert(rentals, [
        dict(code=code, hours=h, included_km=km, sort_order=(i + 1) * 10)
        for i, (code, (h, km)) in enumerate(SEED_RENTALS.items())
    ])


def downgrade() -> None:
    bind = op.get_bind()
    # Hold every table the guard reads until the migration's transaction ends,
    # so nothing can be written between the check and the drops.
    op.execute("LOCK TABLE " + ", ".join(TABLES_IN_CREATE_ORDER) + " IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "LOCK TABLE customer_cancellation_requests, customer_refund_attempts, "
        "customer_booking_notifications, customer_coupons IN SHARE ROW EXCLUSIVE MODE"
    )
    seed_models = ", ".join(f"'{c}'" for c in SEED_MODEL_CODES)
    seed_rentals = ", ".join(f"'{c}'" for c in SEED_RENTAL_CODES)
    in_use = {
        "cab bookings": "SELECT count(*) FROM customer_cab_bookings",
        "cab payments": "SELECT count(*) FROM customer_cab_booking_payments",
        "cab booking events": "SELECT count(*) FROM customer_cab_booking_events",
        "cab cancellation requests":
            "SELECT count(*) FROM customer_cancellation_requests WHERE product = 'cab'",
        "cab refund attempts":
            "SELECT count(*) FROM customer_refund_attempts "
            "WHERE payment_table = 'customer_cab_booking_payments'",
        "cab booking notifications":
            "SELECT count(*) FROM customer_booking_notifications WHERE product = 'cab'",
        "coupons restricted to cab trip types":
            "SELECT count(*) FROM customer_coupons WHERE trip_types IS NOT NULL",
        "cab suppliers": "SELECT count(*) FROM customer_cab_suppliers",
        "cab vehicles": "SELECT count(*) FROM customer_cab_vehicles",
        "cab drivers": "SELECT count(*) FROM customer_cab_drivers",
        # Reference data: seeded rows are disposable, admin work is not.
        "added or edited cab models":
            "SELECT count(*) FROM customer_cab_models "
            f"WHERE code NOT IN ({seed_models}) OR updated_at > created_at",
        "added or edited rental packages":
            "SELECT count(*) FROM customer_cab_rental_packages "
            f"WHERE code NOT IN ({seed_rentals}) OR updated_at > created_at",
        "edited fare rules":
            "SELECT count(*) FROM customer_cab_fare_rules "
            "WHERE updated_at > created_at OR updated_by_user_id IS NOT NULL",
        "edited pricing settings":
            "SELECT count(*) FROM customer_cab_pricing_settings "
            "WHERE pricing_version <> 1 OR updated_by_user_id IS NOT NULL",
    }
    found = {label: bind.execute(sa.text(sql)).scalar_one() for label, sql in in_use.items()}
    blocking = {k: v for k, v in found.items() if v}
    if blocking:
        raise RuntimeError(
            "Refusing to downgrade 0110_cab_booking: cab data exists ("
            + ", ".join(f"{v} {k}" for k, v in blocking.items())
            + "). Export and remove it deliberately first."
        )

    op.drop_constraint("ck_customer_booking_notification_product", "customer_booking_notifications", type_="check")
    op.create_check_constraint(
        "ck_customer_booking_notification_product", "customer_booking_notifications",
        _in("product", OLD_NOTIFICATION_PRODUCTS),
    )
    op.drop_constraint("ck_refund_attempt_payment_table", "customer_refund_attempts", type_="check")
    op.create_check_constraint(
        "ck_refund_attempt_payment_table", "customer_refund_attempts",
        _in("payment_table", OLD_PAYMENT_TABLES),
    )
    op.drop_constraint("ck_customer_cancellation_product", "customer_cancellation_requests", type_="check")
    op.create_check_constraint(
        "ck_customer_cancellation_product", "customer_cancellation_requests", _in("product", OLD_PRODUCTS),
    )
    op.drop_constraint("ck_customer_coupons_trip_types", "customer_coupons", type_="check")
    op.drop_column("customer_coupons", "trip_types")

    # Indexes go with their tables.
    for table in reversed(TABLES_IN_CREATE_ORDER):
        op.drop_table(table)
    op.execute(f"DROP SEQUENCE IF EXISTS {SEQUENCE}")
