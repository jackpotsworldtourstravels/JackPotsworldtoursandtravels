"""structured property & room attributes on the B2C hotel catalogue — Phase 2.1.

Gives ``customer_hotels`` and ``customer_hotel_rooms`` the columns the advanced
MakeMyTrip-style filters need real data to populate: a property TYPE, HOUSE
RULES, BOOKING PREFERENCES and editorial HIGHLIGHTS on the property; a ROOM VIEW
and room-level AMENITIES on the room.

PURELY ADDITIVE AND SAFE ON EXISTING INVENTORY. The scalar columns are NULLABLE
(an existing property with no recorded type stays sellable); the array columns
are ``NOT NULL DEFAULT '{}'`` so every existing row reads as "none recorded"
without a backfill. Nothing existing is rewritten, no other table is touched,
and Flights/Villas are untouched.

VALIDATION LIVES IN THE DATABASE TOO. A CHECK constraint per column mirrors the
vocabularies in ``app.hotel_attributes`` (the API validators read the same
vocabularies), so a bad value is refused whether it arrives through the admin
API or a direct write. The array checks use ``<@`` (contained-by): an empty
array passes, and every element must be in the allowed set.

DEMO/SEED ENRICHMENT, DETERMINISTIC AND SEED-ONLY. So the new filters can be
demonstrated, ``source='seed'`` rows (the curated catalogue) are given realistic
values — property type from the property's own name, the rest spread
deterministically by id so the facets have variety. Supplier-synced rows
(``source='hotelbeds'``) are NEVER touched: the sync owns them. The enrichment
only fills values still at their empty default, so re-running is a no-op.
"""
import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import String, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0105_hotel_structured_attributes"
down_revision: Union[str, None] = "0104_flight_booking_gst"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# -- Vocabularies, snapshotted here (a migration is a historical record). These
#    match app.hotel_attributes at the time of writing; a later vocabulary
#    change ships as its own migration rather than editing this one. -----------
_PROPERTY_TYPES = ("Hotel", "Apartment", "Villa", "Resort", "Homestay")
_HOUSE_RULES = (
    "Self check-in", "Smoking allowed", "All-male groups allowed",
    "Unmarried couples allowed", "Alcohol allowed", "Pets allowed",
)
_BOOKING_PREFERENCES = ("Caretaker", "Instant Book", "Entire property", "Star Host")
_ROOM_VIEWS = ("Garden", "City", "Sea", "Pool")
_ROOM_AMENITIES = (
    "Air conditioning", "TV", "Minibar", "Balcony", "Bathtub", "Jacuzzi",
    "Kitchenette", "Fireplace", "Private pool", "Coffee maker", "Safe", "Workspace",
)


def _in_list(values: tuple[str, ...]) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


def _array_literal(values: tuple[str, ...]) -> str:
    return "ARRAY[" + _in_list(values) + "]::varchar[]"


def upgrade() -> None:
    # -- Columns -------------------------------------------------------------
    op.add_column("customer_hotels", sa.Column("property_type", sa.String(length=20), nullable=True))
    op.add_column(
        "customer_hotels",
        sa.Column("house_rules", ARRAY(sa.String(length=40)), nullable=False, server_default="{}"),
    )
    op.add_column(
        "customer_hotels",
        sa.Column("booking_preferences", ARRAY(sa.String(length=40)), nullable=False, server_default="{}"),
    )
    op.add_column(
        "customer_hotels",
        sa.Column("highlights", ARRAY(sa.String(length=160)), nullable=False, server_default="{}"),
    )
    op.add_column("customer_hotel_rooms", sa.Column("room_view", sa.String(length=20), nullable=True))
    op.add_column(
        "customer_hotel_rooms",
        sa.Column("room_amenities", ARRAY(sa.String(length=60)), nullable=False, server_default="{}"),
    )

    # -- CHECK constraints (mirror app.hotel_attributes) ---------------------
    op.create_check_constraint(
        "ck_customer_hotels_property_type", "customer_hotels",
        f"property_type IS NULL OR property_type IN ({_in_list(_PROPERTY_TYPES)})",
    )
    op.create_check_constraint(
        "ck_customer_hotels_house_rules", "customer_hotels",
        f"house_rules <@ {_array_literal(_HOUSE_RULES)}",
    )
    op.create_check_constraint(
        "ck_customer_hotels_booking_preferences", "customer_hotels",
        f"booking_preferences <@ {_array_literal(_BOOKING_PREFERENCES)}",
    )
    op.create_check_constraint(
        "ck_customer_hotel_rooms_room_view", "customer_hotel_rooms",
        f"room_view IS NULL OR room_view IN ({_in_list(_ROOM_VIEWS)})",
    )
    op.create_check_constraint(
        "ck_customer_hotel_rooms_room_amenities", "customer_hotel_rooms",
        f"room_amenities <@ {_array_literal(_ROOM_AMENITIES)}",
    )

    # Demo enrichment is NON-PRODUCTION ONLY. It writes fabricated,
    # id-deterministic attributes to source='seed' rows so the new filters
    # can be demonstrated; on a deployed host those seed rows ARE the real
    # curated catalogue, so running it there would publish invented facts.
    # Gated on the app's own DEPLOYED flag (app.config.settings.deployed);
    # any doubt about the environment fails safe and SKIPS. The schema and
    # CHECK constraints above always run, in every environment.
    if _demo_enrichment_allowed():
        _enrich_seed(op.get_bind())


#: Falsey spellings of DEPLOYED, matching how pydantic-settings parses
#: app.config.Settings.deployed. ONLY these allow demo enrichment.
_DEPLOYED_FALSE = {"false", "0", "no", "off", "f", "n"}


def _demo_enrichment_allowed() -> bool:
    """Allow demo enrichment ONLY when DEPLOYED is EXPLICITLY a false value
    — the deliberate non-production signal. Everything else SKIPS: a
    DEPLOYED=true host (production), a MISSING DEPLOYED, and any
    unrecognised, empty or unreadable value — so fabricated hotel facts can
    never reach a real catalogue by default or by accident.

    Read from the raw DEPLOYED environment variable rather than
    ``app.config.settings.deployed``: that parsed boolean DEFAULTS to False,
    so it cannot tell an UNSET DEPLOYED (which must skip) apart from an
    explicit DEPLOYED=false (which must allow), and those differ here.
    DEPLOYED is the app's existing flag — deploy/docker-compose sets it in
    the process environment on every deployed host — so reading it raw is
    authoritative and introduces NO new setting. The env-var name is matched
    case-insensitively, as pydantic-settings matches it.
    """
    try:
        raw = None
        for key, value in os.environ.items():
            if key.upper() == "DEPLOYED":
                raw = value
                break
        if raw is None:
            return False
        return raw.strip().lower() in _DEPLOYED_FALSE
    except Exception:
        return False


def _enrich_seed(bind) -> None:
    """Fill realistic demo values on ``source='seed'`` rows only, idempotently."""
    hotel_update = text(
        "UPDATE customer_hotels SET "
        "property_type = COALESCE(property_type, :pt), "
        "house_rules = CASE WHEN house_rules = '{}' THEN :hr ELSE house_rules END, "
        "booking_preferences = CASE WHEN booking_preferences = '{}' THEN :bp ELSE booking_preferences END "
        "WHERE customer_hotel_id = :id"
    ).bindparams(bindparam("hr", type_=ARRAY(String)), bindparam("bp", type_=ARRAY(String)))

    room_update = text(
        "UPDATE customer_hotel_rooms SET "
        "room_view = COALESCE(room_view, :view), "
        "room_amenities = CASE WHEN room_amenities = '{}' THEN :am ELSE room_amenities END "
        "WHERE customer_hotel_room_id = :id"
    ).bindparams(bindparam("am", type_=ARRAY(String)))

    hotels = bind.execute(text(
        "SELECT customer_hotel_id, name, star_rating FROM customer_hotels WHERE source = 'seed'"
    )).fetchall()
    for hid, name, stars in hotels:
        nm = (name or "").lower()
        stars = stars or 0
        if "villa" in nm:
            ptype = "Villa"
        elif "resort" in nm:
            ptype = "Resort"
        elif "apartment" in nm or "suite" in nm:
            ptype = "Apartment"
        elif "homestay" in nm or "hostel" in nm or "gostops" in nm or "hostal" in nm:
            ptype = "Homestay"
        else:
            ptype = "Hotel"

        rules = ["Self check-in"]
        rules.append("Pets allowed" if hid % 2 == 0 else "Unmarried couples allowed")
        if hid % 3 == 0:
            rules.append("Alcohol allowed")

        prefs = []
        if hid % 2 == 0:
            prefs.append("Instant Book")
        if hid % 3 == 0:
            prefs.append("Caretaker")
        if ptype in ("Villa", "Apartment"):
            prefs.append("Entire property")
        if stars >= 5:
            prefs.append("Star Host")
        if not prefs:
            prefs.append("Instant Book")

        bind.execute(hotel_update, {"pt": ptype, "hr": rules, "bp": prefs, "id": hid})

    rooms = bind.execute(text(
        "SELECT r.customer_hotel_room_id FROM customer_hotel_rooms r "
        "JOIN customer_hotels h ON h.customer_hotel_id = r.hotel_id WHERE h.source = 'seed'"
    )).fetchall()
    for (rid,) in rooms:
        view = _ROOM_VIEWS[rid % len(_ROOM_VIEWS)]
        amenities = ["Air conditioning", "TV"]
        if rid % 2 == 0:
            amenities += ["Minibar", "Balcony"]
        if rid % 3 == 0:
            amenities.append("Bathtub")
        if rid % 5 == 0:
            amenities += ["Jacuzzi", "Private pool"]
        bind.execute(room_update, {"view": view, "am": amenities, "id": rid})


def downgrade() -> None:
    op.drop_constraint("ck_customer_hotel_rooms_room_amenities", "customer_hotel_rooms", type_="check")
    op.drop_constraint("ck_customer_hotel_rooms_room_view", "customer_hotel_rooms", type_="check")
    op.drop_constraint("ck_customer_hotels_booking_preferences", "customer_hotels", type_="check")
    op.drop_constraint("ck_customer_hotels_house_rules", "customer_hotels", type_="check")
    op.drop_constraint("ck_customer_hotels_property_type", "customer_hotels", type_="check")

    op.drop_column("customer_hotel_rooms", "room_amenities")
    op.drop_column("customer_hotel_rooms", "room_view")
    op.drop_column("customer_hotels", "highlights")
    op.drop_column("customer_hotels", "booking_preferences")
    op.drop_column("customer_hotels", "house_rules")
    op.drop_column("customer_hotels", "property_type")
