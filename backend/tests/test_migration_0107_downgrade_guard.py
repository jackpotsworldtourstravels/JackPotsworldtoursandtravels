"""Migration 0107 — fail-closed downgrade guard (Price Drop Protection).

Proves the hardened ``0107_price_drop_protection.downgrade()`` NEVER destroys
Price Drop financial/business history: it counts protections, claims and
price-drop benefit refund attempts BEFORE any DDL and raises if any exist, so
(with PostgreSQL transactional DDL) the whole run rolls back and the version
stays at 0107. When no such records exist the downgrade proceeds normally.

REAL PostgreSQL only. The target is read from ``JPW_TEST_PG_URL``; without it the
module is skipped — it never falls back to SQLite and never claims PostgreSQL
coverage it did not run. Use a disposable database only (see the project's
PHASE12_PG / JACKPOTS_CI_PG guard in backend/tests/_db_guard.py).

    docker run -d --name jpw-pg -e POSTGRES_USER=phase12_admin \\
        -e POSTGRES_PASSWORD=phase12 -e POSTGRES_DB=jackpots_phase12_test \\
        -p 55432:5432 postgres:18-alpine
    cd backend
    $u="postgresql+psycopg2://phase12_admin:phase12@127.0.0.1:55432/jackpots_phase12_test"
    JPW_TEST_PG_URL=$u DATABASE_URL=$u PHASE12_PG=1 JWT_SECRET_KEY=test \\
        python -m pytest tests/test_migration_0107_downgrade_guard.py -q
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

PG_URL = os.environ.get("JPW_TEST_PG_URL")
pytestmark = pytest.mark.skipif(
    not PG_URL, reason="JPW_TEST_PG_URL not set — PostgreSQL 0107 downgrade test skipped (no SQLite fallback)."
)

BACKEND = Path(__file__).resolve().parent.parent
R_0106 = "0106_flight_products_price_lock"
R_0107 = "0107_price_drop_protection"
R_0112 = "0112_zero_cancellation"
R_0111 = "0111_pd_notifications"
GUARD_MSG = "Refusing to downgrade migration 0107"
ZC_GUARD_MSG = "Refusing to downgrade migration 0112"


def _run(cmd_tail):
    env = dict(os.environ)
    env["DATABASE_URL"] = PG_URL
    env["MIGRATION_DATABASE_URL"] = PG_URL
    env["DATABASE_REQUIRE_SSL"] = "false"
    env.setdefault("JWT_SECRET_KEY", "test-secret-key-for-audit-only")
    env.pop("DEPLOYED", None)
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", *cmd_tail],
        cwd=str(BACKEND), env=env, capture_output=True, text=True,
    )


def _up(target):
    r = _run(["upgrade", target])
    assert r.returncode == 0, f"upgrade {target} failed:\n{r.stdout}\n{r.stderr}"


def _down_expect_ok(target):
    r = _run(["downgrade", target])
    assert r.returncode == 0, f"downgrade {target} should succeed:\n{r.stdout}\n{r.stderr}"


def _down_expect_blocked(target, message):
    r = _run(["downgrade", target])
    assert r.returncode != 0, f"downgrade {target} should have been BLOCKED but succeeded:\n{r.stdout}"
    assert message in (r.stdout + r.stderr), f"expected guard message {message!r}; got:\n{r.stdout}\n{r.stderr}"


@pytest.fixture()
def eng():
    e = create_engine(PG_URL, future=True)
    with e.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    yield e
    e.dispose()


def _version(eng):
    with eng.connect() as c:
        return c.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _tables(eng, names):
    with eng.connect() as c:
        rows = c.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
        )).scalars().all()
    return {n: (n in rows) for n in names}


def _has_column(eng, table, col):
    with eng.connect() as c:
        return c.execute(text(
            "SELECT 1 FROM information_schema.columns WHERE table_name=:t AND column_name=:col"
        ), {"t": table, "col": col}).scalar() is not None


# ── row builders (minimal valid rows; FKs + CHECKs satisfied) ────────────────
def _customer(eng, cid=970001):
    with eng.begin() as c:
        c.execute(text(
            "INSERT INTO customers (customer_id, customer_code, full_name, email, mobile) "
            "VALUES (:id, :code, 'PD Test', :email, '9000000000')"
        ), {"id": cid, "code": f"CUS-{cid}", "email": f"pd{cid}@tt-qa.com"})
    return cid


def _protection(eng, cid, pid=970101, ref="PDP-TEST-1"):
    with eng.begin() as c:
        c.execute(text(
            "INSERT INTO customer_price_drop_protections "
            "(protection_id, protection_ref, customer_id, booking_ref, purchase_fee_minor, "
            " max_benefit_minor, monitoring_window_hours, original_fare_minor, expires_at) "
            "VALUES (:pid, :ref, :cid, 'BKG-PD-1', 0, 100000, 72, 500000, "
            " TIMESTAMPTZ '2027-01-01 00:00:00+00')"
        ), {"pid": pid, "ref": ref, "cid": cid})
    return pid


def _claim(eng, cid, pid, clid=970201, ref="PDC-TEST-1"):
    with eng.begin() as c:
        c.execute(text(
            "INSERT INTO customer_price_drop_claims "
            "(claim_id, claim_ref, protection_id, customer_id, comparison_fare_minor, "
            " drop_amount_minor, benefit_minor, comparison_at) "
            "VALUES (:clid, :ref, :pid, :cid, 400000, 100000, 100000, "
            " TIMESTAMPTZ '2027-01-02 00:00:00+00')"
        ), {"clid": clid, "ref": ref, "pid": pid, "cid": cid})
    return ref


def _pd_refund(eng, claim_ref):
    with eng.begin() as c:
        c.execute(text(
            "INSERT INTO customer_refund_attempts "
            "(cancellation_ref, attempt_number, payment_table, payment_row_id, provider, "
            " idempotency_key, amount_minor, source_type, price_drop_claim_ref) "
            "VALUES (NULL, 1, 'customer_booking_payments', 1, 'demo', 'idem-pd-1', 100000, "
            " 'price_drop_benefit', :claim_ref)"
        ), {"claim_ref": claim_ref})


def _zc_protection(eng, cid, pid=970301, ref="ZCP-TEST-1"):
    with eng.begin() as c:
        c.execute(text(
            "INSERT INTO customer_zero_cancellation_protections "
            "(protection_id, protection_ref, customer_id, booking_ref, purchase_fee_minor) "
            "VALUES (:pid, :ref, :cid, 'BKG-ZC-1', 0)"
        ), {"pid": pid, "ref": ref, "cid": cid})


# ═══════════════════════════════════ cases ══════════════════════════════════
def test_01_and_09_empty_downgrade_succeeds_then_reupgrades(eng):
    _up(R_0107)
    assert _tables(eng, ["customer_price_drop_protections"])["customer_price_drop_protections"]
    assert _has_column(eng, "customer_refund_attempts", "source_type")
    _down_expect_ok(R_0106)                              # case 1
    t = _tables(eng, ["customer_price_drop_protections", "customer_price_drop_claims",
                      "customer_price_drop_monitor_runs"])
    assert not any(t.values()), f"price-drop tables should be gone: {t}"
    assert not _has_column(eng, "customer_refund_attempts", "source_type")
    assert not _has_column(eng, "customer_refund_attempts", "price_drop_claim_ref")
    _up(R_0107)                                          # case 9
    assert _tables(eng, ["customer_price_drop_claims"])["customer_price_drop_claims"]


def test_02_06_07_08_protection_blocks_and_everything_intact(eng):
    _up(R_0107)
    cid = _customer(eng)
    _protection(eng, cid)
    _down_expect_blocked(R_0106, GUARD_MSG)              # case 2
    assert _version(eng) == R_0107                       # case 7 (version unchanged)
    with eng.connect() as c:                             # case 6 (records unchanged)
        assert c.execute(text("SELECT count(*) FROM customer_price_drop_protections")).scalar() == 1
    t = _tables(eng, ["customer_price_drop_protections", "customer_price_drop_claims",
                      "customer_price_drop_monitor_runs"])
    assert all(t.values())                               # case 8 (tables intact)
    assert _has_column(eng, "customer_refund_attempts", "source_type")
    assert _has_column(eng, "customer_refund_attempts", "price_drop_claim_ref")


def test_03_claim_records_block(eng):
    _up(R_0107)
    cid = _customer(eng)
    pid = _protection(eng, cid)
    _claim(eng, cid, pid)
    _down_expect_blocked(R_0106, GUARD_MSG)
    assert _version(eng) == R_0107
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM customer_price_drop_claims")).scalar() == 1


def test_04_price_drop_refund_records_block(eng):
    _up(R_0107)
    cid = _customer(eng)
    pid = _protection(eng, cid)
    ref = _claim(eng, cid, pid)
    _pd_refund(eng, ref)
    _down_expect_blocked(R_0106, GUARD_MSG)
    assert _version(eng) == R_0107
    with eng.connect() as c:
        assert c.execute(text(
            "SELECT count(*) FROM customer_refund_attempts WHERE source_type='price_drop_benefit'"
        )).scalar() == 1


def test_05_combined_records_block(eng):
    _up(R_0107)
    cid = _customer(eng)
    pid = _protection(eng, cid)
    ref = _claim(eng, cid, pid)
    _pd_refund(eng, ref)
    r = _run(["downgrade", R_0106])
    assert r.returncode != 0
    out = r.stdout + r.stderr
    assert "protections=1" in out and "claims=1" in out and "attempts=1" in out, out


def test_10_downgrade_from_0112_blocked_at_0107_when_pricedrop_exists(eng):
    _up(R_0112)
    cid = _customer(eng)
    _protection(eng, cid)                                # price-drop record, NO zero-cancellation
    _down_expect_blocked(R_0106, GUARD_MSG)              # 0112 guard passes (no ZC), 0107 blocks
    # whole multi-revision downgrade rolled back atomically → still at 0112 head
    assert _version(eng) == R_0112
    t = _tables(eng, ["customer_zero_cancellation_protections", "customer_price_drop_protections"])
    assert all(t.values()), f"atomic rollback should keep all tables: {t}"


def test_11_zero_cancellation_fail_closed_still_intact(eng):
    _up(R_0112)
    cid = _customer(eng)
    _zc_protection(eng, cid)
    _down_expect_blocked(R_0111, ZC_GUARD_MSG)           # 0112's own guard fires first
    assert _version(eng) == R_0112
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM customer_zero_cancellation_protections")).scalar() == 1
