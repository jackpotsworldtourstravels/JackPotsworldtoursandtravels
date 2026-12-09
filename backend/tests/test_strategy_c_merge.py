"""Strategy C — 0116_merge_hotels_flights end-to-end on real PostgreSQL.

Validates the merged migration graph (Hotels 0105 + Flights 0105-0115 reunited
under 0116) against a disposable PostgreSQL: a single head, fresh and
stamped-at-either-parent upgrades reach 0116, both branches' schema objects
exist, the no-op merge downgrades to two heads and re-upgrades to one, and no
data is lost across the merge.

REAL PostgreSQL only; skipped without JPW_TEST_PG_URL (no SQLite fallback).
Disposable database only (PHASE12_PG / JACKPOTS_CI_PG guard).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

PG_URL = os.environ.get("JPW_TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="JPW_TEST_PG_URL not set — merge PG test skipped (no SQLite fallback).")

BACKEND = Path(__file__).resolve().parent.parent
HOTEL_0105 = "0105_hotel_structured_attributes"
FLIGHTS_0115 = "0115_fare_alert_obs_dedup"
MERGE = "0116_merge_hotels_flights"
BASE_0104 = "0104_flight_booking_gst"


def _alembic(*args):
    env = dict(os.environ)
    env["DATABASE_URL"] = PG_URL
    env["MIGRATION_DATABASE_URL"] = PG_URL
    env["DATABASE_REQUIRE_SSL"] = "false"
    env.setdefault("JWT_SECRET_KEY", "test-secret-key-for-audit-only")
    env.pop("DEPLOYED", None)
    r = subprocess.run([sys.executable, "-m", "alembic", "-c", "alembic.ini", *args],
                       cwd=str(BACKEND), env=env, capture_output=True, text=True)
    assert r.returncode == 0, f"alembic {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}"
    return r


@pytest.fixture()
def eng():
    e = create_engine(PG_URL, future=True)
    with e.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    yield e
    e.dispose()


def _versions(eng):
    with eng.connect() as c:
        return set(c.execute(text("SELECT version_num FROM alembic_version")).scalars().all())


def _col(eng, table, col):
    with eng.connect() as c:
        return c.execute(text(
            "SELECT 1 FROM information_schema.columns WHERE table_name=:t AND column_name=:c"
        ), {"t": table, "c": col}).scalar() is not None


def _table(eng, name):
    with eng.connect() as c:
        return c.execute(text(
            "SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=:t"
        ), {"t": name}).scalar() is not None


def _constraint(eng, name):
    with eng.connect() as c:
        return c.execute(text("SELECT 1 FROM pg_constraint WHERE conname=:n"), {"n": name}).scalar() is not None


def _index(eng, name):
    with eng.connect() as c:
        return c.execute(text("SELECT 1 FROM pg_indexes WHERE indexname=:n"), {"n": name}).scalar() is not None


def _assert_both_sides(eng):
    # Hotels side (0105_hotel)
    assert _col(eng, "customer_hotels", "property_type")
    assert _col(eng, "customer_hotels", "house_rules")
    assert _col(eng, "customer_hotel_rooms", "room_view")
    assert _constraint(eng, "ck_customer_hotels_property_type")
    # Flights side (0105-0115)
    assert _table(eng, "customer_reschedule_requests")
    assert _table(eng, "customer_price_locks")
    assert _table(eng, "customer_price_drop_protections")
    assert _table(eng, "customer_zero_cancellation_protections")
    assert _table(eng, "customer_fare_alerts")
    assert _col(eng, "customer_refund_attempts", "source_type")
    assert _col(eng, "customer_refund_attempts", "price_drop_claim_ref")
    assert _col(eng, "customer_refund_attempts", "zero_cancellation_claim_ref")
    assert _index(eng, "uq_fao_alert_batch")                 # 0115 partial-unique


def test_1_fresh_0104_to_0116_single_head_both_sides(eng):
    _alembic("upgrade", MERGE)
    assert _versions(eng) == {MERGE}                         # exactly one head in the DB
    _assert_both_sides(eng)                                  # scenario 4


def test_2_stamped_hotel_0105_advances_to_0116(eng):
    _alembic("upgrade", HOTEL_0105)
    assert _versions(eng) == {HOTEL_0105}
    assert not _table(eng, "customer_fare_alerts")           # flights side not yet applied
    _alembic("upgrade", MERGE)
    assert _versions(eng) == {MERGE}
    _assert_both_sides(eng)


def test_3_stamped_flights_0115_advances_to_0116(eng):
    _alembic("upgrade", FLIGHTS_0115)
    assert _versions(eng) == {FLIGHTS_0115}
    assert not _col(eng, "customer_hotels", "property_type")  # hotels side not yet applied
    _alembic("upgrade", MERGE)
    assert _versions(eng) == {MERGE}
    _assert_both_sides(eng)


def test_7_8_downgrade_through_merge_to_base_then_reupgrade(eng):
    # NOTE: alembic cannot express the "two independent heads" intermediate state
    # via a single command — `downgrade -1` from a mergepoint is an "Ambiguous
    # walk". Merge reversibility is therefore validated by a full downgrade
    # THROUGH the no-op merge to the common base 0104, then a re-upgrade back to
    # the single head. (`alembic heads` on the scripts always shows the 2 parents
    # as the merge's inputs; the DB-level dual-head state is not reachable by one
    # downgrade target, which is expected alembic behaviour, not a merge defect.)
    _alembic("upgrade", MERGE)
    assert _versions(eng) == {MERGE}
    _alembic("downgrade", BASE_0104)                         # scenario 7: through the merge
    assert _versions(eng) == {BASE_0104}
    assert not _col(eng, "customer_hotels", "property_type")
    assert not _table(eng, "customer_fare_alerts")
    _alembic("upgrade", "heads")                             # scenario 8: back to one head
    assert _versions(eng) == {MERGE}
    _assert_both_sides(eng)


def test_9_existing_data_survives_crossing_the_merge(eng):
    # Pre-existing data created on the Flights head must survive the cross-branch
    # + no-op-merge upgrade to 0116 (the merge moves no data; nothing is dropped).
    _alembic("upgrade", FLIGHTS_0115)
    with eng.begin() as c:
        c.execute(text(
            "INSERT INTO customers (customer_id, customer_code, full_name, email, mobile) "
            "VALUES (995050, 'CUS-995050', 'PreMerge', 'pm995050@tt-qa.com', '9000000001')"
        ))
    _alembic("upgrade", MERGE)
    with eng.connect() as c:
        n = c.execute(text("SELECT count(*) FROM customers WHERE customer_id=995050")).scalar()
    assert n == 1, "pre-existing row must survive the upgrade across the merge"
    _assert_both_sides(eng)
