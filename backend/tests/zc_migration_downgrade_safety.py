"""PostgreSQL migration test for 0112 — Zero Cancellation downgrade safety.

WHY THIS IS A SCRIPT, NOT A pytest MODULE. Migrations in this repo are run as a
shell/alembic step (the CI ``postgres-migrations`` job runs ``alembic upgrade``),
not through pytest — the unit-suite test-database guard (``tests/_db_guard.py``)
deliberately blocks real PostgreSQL connections, and ``alembic`` must re-read
``DATABASE_URL`` in a fresh process to target a database. So this verification
drives ``alembic`` via a subprocess (fresh env each call) and checks the schema
and rows with its own engine. The filename has NO ``test_`` prefix, so pytest
does not collect it and the guard is never engaged.

It is SAFE: it only ever runs against the disposable URL you pass, never a shared
or production database. It proves migration 0112's FAIL-CLOSED downgrade:

  Case A — empty schema:        downgrade 0112 -> 0111 SUCCEEDS, schema reverts.
  Case B — protection exists:   downgrade is BLOCKED; protection + schema intact.
  Case C — claim exists:        downgrade is BLOCKED; claim + protection intact.
  Case D — ZC refund attempt:   downgrade is BLOCKED; attempt + claim + protection intact.
  Case E — Product A/B + cancellation refund records are unchanged throughout.

Usage (against a disposable PostgreSQL ONLY):
    python -m tests.zc_migration_downgrade_safety \
        postgresql://user:pw@localhost:55432/zc_verify
or set ZC_MIGRATION_TEST_POSTGRES_URL.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[1]
V_0111 = "0111_pd_notifications"
V_0112 = "0112_zero_cancellation"


class CaseFailure(AssertionError):
    pass


def _alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    """Run alembic in a fresh subprocess so env.py reads THIS url."""
    env = dict(os.environ)
    env["DATABASE_URL"] = url
    env["JWT_SECRET_KEY"] = env.get("JWT_SECRET_KEY", "migration-test-secret-not-real")
    env["DATABASE_REQUIRE_SSL"] = "false"
    env["DEPLOYED"] = "false"
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(BACKEND), env=env, capture_output=True, text=True,
    )


def _version(engine) -> str | None:
    with engine.connect() as c:
        return c.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _count(engine, sql: str) -> int:
    with engine.connect() as c:
        return int(c.execute(text(sql)).scalar() or 0)


def _has_table(engine, name: str) -> bool:
    with engine.connect() as c:
        return bool(c.execute(text("SELECT to_regclass(:n)"), {"n": name}).scalar())


def _seed_baseline(engine) -> None:
    """Product A/B + cancellation + both existing refund sources (Case E baseline)."""
    with engine.begin() as c:
        c.execute(text("""
            INSERT INTO customers (customer_id, customer_code, full_name, email, mobile, created_at)
            VALUES (910001, 'CUST-ZCD', 'ZC Downgrade', 'zcd@example.test', '9000009100', now())
        """))
        c.execute(text("""
            INSERT INTO customer_cancellation_requests
              (cancellation_id, cancellation_ref, customer_id, product, booking_ref, status, refund_amount)
            VALUES (910001, 'CXL-ZCD-1', 910001, 'flight', 'JPH-ZCD-1', 'approved', 5000.00)
        """))
        c.execute(text("""
            INSERT INTO customer_price_drop_protections
              (protection_id, protection_ref, customer_id, booking_ref, product, purchase_mode,
               purchase_fee_minor, currency, purchase_status, max_benefit_minor, monitoring_window_hours,
               original_fare_minor, expires_at, created_at, updated_at)
            VALUES (910001, 'JPD-ZCD-1', 910001, 'JPH-ZCD-1', 'flight', 'demo',
               29900, 'INR', 'active', 500000, 72, 1000000, now(), now(), now())
        """))
        c.execute(text("""
            INSERT INTO customer_price_drop_claims
              (claim_id, claim_ref, protection_id, customer_id, status, comparison_fare_minor,
               drop_amount_minor, benefit_minor, comparison_at, created_at, updated_at)
            VALUES (910001, 'JPDC-ZCD-1', 910001, 910001, 'benefit_paid', 900000,
               100000, 50000, now(), now(), now())
        """))
        c.execute(text("""
            INSERT INTO customer_refund_attempts
              (refund_attempt_id, source_type, cancellation_ref, attempt_number, payment_table,
               payment_row_id, provider, idempotency_key, amount_minor, currency, status, approval_required)
            VALUES (910001, 'cancellation', 'CXL-ZCD-1', 1, 'customer_booking_payments',
               111, 'razorpay', 'rfnd-zcd-canc-1', 500000, 'INR', 'succeeded', true)
        """))
        c.execute(text("""
            INSERT INTO customer_refund_attempts
              (refund_attempt_id, source_type, price_drop_claim_ref, attempt_number, payment_table,
               payment_row_id, provider, idempotency_key, amount_minor, currency, status, approval_required)
            VALUES (910002, 'price_drop_benefit', 'JPDC-ZCD-1', 1, 'customer_booking_payments',
               111, 'razorpay', 'rfnd-zcd-pdp-1', 50000, 'INR', 'succeeded', true)
        """))


def _ab_intact(engine) -> bool:
    return (
        _count(engine, "SELECT count(*) FROM customer_refund_attempts WHERE source_type='cancellation'") == 1
        and _count(engine, "SELECT count(*) FROM customer_refund_attempts WHERE source_type='price_drop_benefit'") == 1
        and _count(engine, "SELECT count(*) FROM customer_price_drop_claims") == 1
        and _count(engine, "SELECT count(*) FROM customer_price_drop_protections") == 1
    )


def _insert_zc_protection(engine) -> None:
    with engine.begin() as c:
        c.execute(text("""
            INSERT INTO customer_zero_cancellation_protections
              (protection_id, protection_ref, customer_id, booking_ref, product, purchase_mode,
               purchase_fee_minor, currency, purchase_status, created_at, updated_at)
            VALUES (910001, 'JZC-ZCD-1', 910001, 'JPH-ZCD-1', 'flight', 'demo',
               49900, 'INR', 'active', now(), now())
        """))


def _insert_zc_claim(engine) -> None:
    with engine.begin() as c:
        c.execute(text("""
            INSERT INTO customer_zero_cancellation_claims
              (claim_id, claim_ref, protection_id, customer_id, cancellation_ref, status,
               covered_loss_minor, benefit_minor, currency, created_at, updated_at)
            VALUES (910001, 'JZCC-ZCD-1', 910001, 910001, 'CXL-ZCD-1', 'approved',
               200000, 150000, 'INR', now(), now())
        """))


def _insert_zc_refund(engine) -> None:
    with engine.begin() as c:
        c.execute(text("""
            INSERT INTO customer_refund_attempts
              (refund_attempt_id, source_type, zero_cancellation_claim_ref, attempt_number, payment_table,
               payment_row_id, provider, idempotency_key, amount_minor, currency, status, approval_required)
            VALUES (910003, 'zero_cancellation_benefit', 'JZCC-ZCD-1', 1, 'customer_booking_payments',
               111, 'razorpay', 'rfnd-zcd-zc-1', 150000, 'INR', 'pending', true)
        """))


def _attempt_blocked_downgrade(engine, url: str, label: str) -> None:
    """Downgrade MUST fail and leave version 0112 with everything intact."""
    r = _alembic(url, "downgrade", V_0111)
    if r.returncode == 0:
        raise CaseFailure(f"{label}: downgrade SUCCEEDED but should have been blocked")
    blob = (r.stdout + r.stderr)
    if "Refusing to downgrade" not in blob:
        raise CaseFailure(f"{label}: downgrade failed for the wrong reason:\n{blob[-800:]}")
    if _version(engine) != V_0112:
        raise CaseFailure(f"{label}: version moved off 0112 after a blocked downgrade")
    for tbl in ("customer_zero_cancellation_protections", "customer_zero_cancellation_claims"):
        if not _has_table(engine, tbl):
            raise CaseFailure(f"{label}: {tbl} was dropped despite the block")
    with engine.connect() as c:
        cols = c.execute(text(
            "SELECT 1 FROM information_schema.columns WHERE table_name='customer_refund_attempts' "
            "AND column_name='zero_cancellation_claim_ref'"
        )).scalar()
    if not cols:
        raise CaseFailure(f"{label}: refund anchor column was dropped despite the block")
    if not _ab_intact(engine):
        raise CaseFailure(f"{label}: Product A/B or cancellation records changed")


def run(url: str) -> int:
    engine = create_engine(url)
    results: list[str] = []

    # Baseline: migrate to 0111, seed existing records, upgrade to 0112.
    assert _alembic(url, "upgrade", V_0111).returncode == 0, "upgrade to 0111 failed"
    _seed_baseline(engine)
    assert _alembic(url, "upgrade", V_0112).returncode == 0, "upgrade to 0112 failed"
    assert _ab_intact(engine), "baseline A/B/cancellation seed not intact after upgrade"

    # ── Case A — empty schema: downgrade SUCCEEDS and reverts cleanly ───────
    assert _count(engine, "SELECT count(*) FROM customer_zero_cancellation_protections") == 0
    r = _alembic(url, "downgrade", V_0111)
    assert r.returncode == 0, f"Case A: empty downgrade failed:\n{(r.stdout + r.stderr)[-800:]}"
    assert _version(engine) == V_0111, "Case A: version did not return to 0111"
    assert not _has_table(engine, "customer_zero_cancellation_protections"), "Case A: ZC table still present"
    with engine.connect() as c:
        col = c.execute(text(
            "SELECT 1 FROM information_schema.columns WHERE table_name='customer_refund_attempts' "
            "AND column_name='zero_cancellation_claim_ref'"
        )).scalar()
    assert not col, "Case A: refund anchor column still present after downgrade"
    assert _ab_intact(engine), "Case A: Product A/B or cancellation records changed"
    results.append("Case A (empty schema): downgrade SUCCEEDED and reverted to 0111; A/B intact — PASS")

    # Re-upgrade for the data cases.
    assert _alembic(url, "upgrade", V_0112).returncode == 0, "re-upgrade to 0112 failed"

    # ── Case B — protection exists: downgrade BLOCKED ──────────────────────
    _insert_zc_protection(engine)
    _attempt_blocked_downgrade(engine, url, "Case B")
    assert _count(engine, "SELECT count(*) FROM customer_zero_cancellation_protections") == 1
    results.append("Case B (protection exists): downgrade BLOCKED; protection + schema intact — PASS")

    # ── Case C — claim exists: downgrade BLOCKED ───────────────────────────
    _insert_zc_claim(engine)
    _attempt_blocked_downgrade(engine, url, "Case C")
    assert _count(engine, "SELECT count(*) FROM customer_zero_cancellation_claims") == 1
    assert _count(engine, "SELECT count(*) FROM customer_zero_cancellation_protections") == 1
    results.append("Case C (claim exists): downgrade BLOCKED; claim + protection intact — PASS")

    # ── Case D — ZC refund attempt exists: downgrade BLOCKED ───────────────
    _insert_zc_refund(engine)
    _attempt_blocked_downgrade(engine, url, "Case D")
    assert _count(engine, "SELECT count(*) FROM customer_refund_attempts WHERE source_type='zero_cancellation_benefit'") == 1
    assert _count(engine, "SELECT count(*) FROM customer_zero_cancellation_claims") == 1
    assert _count(engine, "SELECT count(*) FROM customer_zero_cancellation_protections") == 1
    results.append("Case D (ZC refund attempt): downgrade BLOCKED; refund + claim + protection intact — PASS")

    # ── Case E — Product A/B + cancellation records unchanged throughout ───
    assert _ab_intact(engine), "Case E: Product A/B or cancellation records changed"
    results.append("Case E (Product A/B compatibility): Price Drop + cancellation refund records unchanged — PASS")

    engine.dispose()
    print("\n".join(results))
    print("ALL CASES PASSED")
    return 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1] or ZC_MIGRATION_TEST_POSTGRES_URL).")
        raise SystemExit(2)
    raise SystemExit(run(target))
