"""Phase 2.1 — migration 0105 against REAL PostgreSQL (remediation C).

Runs the real Alembic migration on a disposable PostgreSQL database and proves
the parts the SQLite application tests cannot: the PostgreSQL CHECK constraints,
the ``<@`` contained-by array checks, column nullability/defaults, demo-
enrichment idempotency, that supplier-synced rows are untouched, and that a
PRODUCTION-mode run (DEPLOYED=true) adds no fabricated attributes — then
downgrade to 0104 and re-upgrade.

SAFETY: never point this at a production database. The target is read from
``JPW_TEST_PG_URL``; if it is unset the whole module is skipped (it never falls
back to SQLite and never claims PostgreSQL was tested when it was not).

    Bring a disposable PostgreSQL up, e.g.:
        docker run -d --name jpw-pg -e POSTGRES_PASSWORD=audit \\
            -e POSTGRES_USER=audit -e POSTGRES_DB=jpw_mig_test \\
            -p 55432:5432 postgres:18-alpine
    then run from backend/ with:
        JPW_TEST_PG_URL=postgresql+psycopg2://audit:audit@localhost:55432/jpw_mig_test \\
        JWT_SECRET_KEY=test python -m pytest tests/test_migration_0105_postgres.py -q
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

PG_URL = os.environ.get("JPW_TEST_PG_URL")
pytestmark = pytest.mark.skipif(
    not PG_URL, reason="JPW_TEST_PG_URL not set — PostgreSQL migration test skipped (no SQLite fallback)."
)

BACKEND = Path(__file__).resolve().parent.parent
MIG_0104 = "0104_flight_booking_gst"
MIG_0105 = "0105_hotel_structured_attributes"
MIG_PATH = BACKEND / "alembic" / "versions" / "0105_hotel_structured_attributes.py"

SEED_ID, SUPPLIER_ID = 990001, 990002
SEED_ROOM_ID, SUPPLIER_ROOM_ID = 990010, 990020


def _alembic(target: str, *, deployed: bool | None = None) -> None:
    env = dict(os.environ)
    env["DATABASE_URL"] = PG_URL
    env.setdefault("JWT_SECRET_KEY", "test-secret-key-for-audit-only")
    env["MIGRATION_DATABASE_URL"] = PG_URL  # deployed mode refuses DATABASE_URL fallback
    # The disposable Postgres has no TLS; a deployed run would otherwise demand
    # the RDS CA bundle. DATABASE_REQUIRE_SSL=false is the repo's own "deployed,
    # network-isolated, no-TLS" setting (the staging compose stack), so the
    # DEPLOYED flag still drives enrichment-skip while the connection succeeds.
    env["DATABASE_REQUIRE_SSL"] = "false"
    if deployed is None:
        env.pop("DEPLOYED", None)
    else:
        env["DEPLOYED"] = "true" if deployed else "false"
    r = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", target],
        cwd=str(BACKEND), env=env, capture_output=True, text=True,
    )
    assert r.returncode == 0, f"alembic upgrade {target} failed:\n{r.stdout}\n{r.stderr}"


def _alembic_down(target: str) -> None:
    env = dict(os.environ)
    env["DATABASE_URL"] = PG_URL
    env.setdefault("JWT_SECRET_KEY", "test-secret-key-for-audit-only")
    env["MIGRATION_DATABASE_URL"] = PG_URL  # deployed mode refuses DATABASE_URL fallback
    env["DATABASE_REQUIRE_SSL"] = "false"
    r = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "downgrade", target],
        cwd=str(BACKEND), env=env, capture_output=True, text=True,
    )
    assert r.returncode == 0, f"alembic downgrade {target} failed:\n{r.stdout}\n{r.stderr}"


def _load_migration():
    spec = importlib.util.spec_from_file_location("mig_0105_pg", MIG_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def engine():
    eng = create_engine(PG_URL, future=True)
    # Clean slate so the test is reproducible and owns the whole lifecycle.
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    yield eng
    eng.dispose()


def _insert_rows(engine):
    with engine.begin() as c:
        for hid, source in ((SEED_ID, "seed"), (SUPPLIER_ID, "hotelbeds")):
            c.execute(text(
                "INSERT INTO customer_hotels "
                "(customer_hotel_id, name, star_rating, location, price_per_night, amenities, images, is_active, source) "
                "VALUES (:id, :name, 4, 'Calangute, Goa', 5000, '{}', '{}', true, :src)"
            ), {"id": hid, "name": f"AUDIT Phase21 {source}", "src": source})
        for rid, hid in ((SEED_ROOM_ID, SEED_ID), (SUPPLIER_ROOM_ID, SUPPLIER_ID)):
            c.execute(text(
                "INSERT INTO customer_hotel_rooms "
                "(customer_hotel_room_id, hotel_id, code, name, max_guests, base_price_per_night, meal_plan, perks, total_inventory, is_active) "
                "VALUES (:rid, :hid, 'DLX', 'Deluxe', 2, 4500, 'Room only', '{}', 5, true)"
            ), {"rid": rid, "hid": hid})


def test_full_0105_lifecycle_on_postgres(engine):
    # 1. Upgrade base -> 0104, then seed one 'seed' + one 'hotelbeds' hotel.
    _alembic(MIG_0104)
    _insert_rows(engine)

    # 1b. Upgrade 0104 -> 0105 in NON-production mode (enrichment runs).
    _alembic(MIG_0105, deployed=False)

    with engine.connect() as c:
        # 2. Columns, nullability and defaults.
        cols = {r[0]: (r[1], r[2]) for r in c.execute(text(
            "SELECT column_name, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name='customer_hotels' AND column_name IN "
            "('property_type','house_rules','booking_preferences','highlights')"
        ))}
        assert cols["property_type"][0] == "YES" and cols["property_type"][1] is None
        for arr in ("house_rules", "booking_preferences", "highlights"):
            assert cols[arr][0] == "NO", f"{arr} must be NOT NULL"
            assert cols[arr][1] is not None and "{}" in cols[arr][1], f"{arr} must default to empty array"
        rcols = {r[0]: (r[1], r[2]) for r in c.execute(text(
            "SELECT column_name, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name='customer_hotel_rooms' AND column_name IN ('room_view','room_amenities')"
        ))}
        assert rcols["room_view"][0] == "YES" and rcols["room_view"][1] is None
        assert rcols["room_amenities"][0] == "NO" and "{}" in (rcols["room_amenities"][1] or "")

        # 2b. All five CHECK constraints exist.
        checks = {r[0] for r in c.execute(text(
            "SELECT conname FROM pg_constraint WHERE contype='c' AND conname LIKE 'ck_customer_hotel%'"
        ))}
        for name in (
            "ck_customer_hotels_property_type", "ck_customer_hotels_house_rules",
            "ck_customer_hotels_booking_preferences", "ck_customer_hotel_rooms_room_view",
            "ck_customer_hotel_rooms_room_amenities",
        ):
            assert name in checks, f"missing CHECK constraint {name}"

        # 6/7. Enrichment filled the SEED hotel but left the SUPPLIER hotel empty.
        seed = c.execute(text(
            "SELECT property_type, house_rules FROM customer_hotels WHERE customer_hotel_id=:id"
        ), {"id": SEED_ID}).one()
        assert seed[0] == "Hotel" and len(seed[1]) > 0, f"seed hotel should be enriched, got {seed}"
        sup = c.execute(text(
            "SELECT property_type, house_rules FROM customer_hotels WHERE customer_hotel_id=:id"
        ), {"id": SUPPLIER_ID}).one()
        assert sup[0] is None and sup[1] == [], f"supplier hotel must be untouched, got {sup}"
        seed_room = c.execute(text(
            "SELECT room_view, room_amenities FROM customer_hotel_rooms WHERE customer_hotel_room_id=:id"
        ), {"id": SEED_ROOM_ID}).one()
        assert seed_room[0] is not None and len(seed_room[1]) > 0
        sup_room = c.execute(text(
            "SELECT room_view, room_amenities FROM customer_hotel_rooms WHERE customer_hotel_room_id=:id"
        ), {"id": SUPPLIER_ROOM_ID}).one()
        assert sup_room[0] is None and sup_room[1] == []

    # 3/4/5. CHECK constraints: invalid rejected; empty accepted; valid accepted.
    from sqlalchemy.exc import IntegrityError
    with engine.connect() as c:
        tx = c.begin()
        with pytest.raises(IntegrityError):
            c.execute(text(
                "INSERT INTO customer_hotels (customer_hotel_id,name,star_rating,location,price_per_night,amenities,images,is_active,source,property_type) "
                "VALUES (990101,'Bad',3,'X',1,'{}','{}',true,'seed','Castle')"
            ))
        tx.rollback()
        tx = c.begin()
        with pytest.raises(IntegrityError):
            c.execute(text(
                "INSERT INTO customer_hotels (customer_hotel_id,name,star_rating,location,price_per_night,amenities,images,is_active,source,house_rules) "
                "VALUES (990102,'Bad',3,'X',1,'{}','{}',true,'seed','{No such rule}')"
            ))
        tx.rollback()
    with engine.begin() as c:
        c.execute(text(  # empty arrays + null scalar accepted
            "INSERT INTO customer_hotels (customer_hotel_id,name,star_rating,location,price_per_night,amenities,images,is_active,source,house_rules) "
            "VALUES (990103,'Empty OK',3,'X',1,'{}','{}',true,'seed','{}')"
        ))
        c.execute(text(  # valid vocabulary values accepted
            "INSERT INTO customer_hotels (customer_hotel_id,name,star_rating,location,price_per_night,amenities,images,is_active,source,property_type,house_rules) "
            "VALUES (990104,'Valid OK',3,'X',1,'{}','{}',true,'seed','Villa','{Pets allowed,Self check-in}')"
        ))

    # 6. Enrichment is idempotent: running it again changes nothing on the seed row.
    mig = _load_migration()
    with engine.connect() as c:
        before = c.execute(text(
            "SELECT property_type, house_rules, booking_preferences FROM customer_hotels WHERE customer_hotel_id=:id"
        ), {"id": SEED_ID}).one()
        mig._enrich_seed(c)
        c.commit()
        after = c.execute(text(
            "SELECT property_type, house_rules, booking_preferences FROM customer_hotels WHERE customer_hotel_id=:id"
        ), {"id": SEED_ID}).one()
        assert tuple(before) == tuple(after), f"enrichment not idempotent: {before} -> {after}"

    # 9. Downgrade to 0104 drops every new column.
    _alembic_down(MIG_0104)
    with engine.connect() as c:
        remaining = {r[0] for r in c.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name='customer_hotels' "
            "AND column_name IN ('property_type','house_rules','booking_preferences','highlights')"
        ))}
        assert remaining == set(), f"downgrade left columns behind: {remaining}"

    # 8/10. Re-upgrade in PRODUCTION mode (DEPLOYED=true): columns return, but the
    #       seed row gets NO fabricated attributes.
    _alembic(MIG_0105, deployed=True)
    with engine.connect() as c:
        prod = c.execute(text(
            "SELECT property_type, house_rules, booking_preferences FROM customer_hotels WHERE customer_hotel_id=:id"
        ), {"id": SEED_ID}).one()
        assert prod[0] is None and prod[1] == [] and prod[2] == [], (
            f"production-mode migration must NOT fabricate attributes, got {prod}"
        )
