"""Migration 0111 changes ONE production row and is a no-op everywhere else.

Runs the migration's own upgrade()/downgrade() against a throwaway in-memory
SQLite ``users`` table (no app database is touched). Pinned:
  * production's case (user 7 = active super_admin on the old address) is
    changed, and its OTP/reset state cleared; downgrade restores it;
  * a database without user 7 (CI's empty Postgres, staging, dev) migrates
    cleanly with NO change instead of aborting;
  * a different user 7, a wrong role/status, or a taken new address: no change;
  * already applied: no change (idempotent).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

_PATH = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0111_recover_super_admin_email.py"
_spec = importlib.util.spec_from_file_location("m0111", _PATH)
m0111 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0111)

OLD, NEW = m0111.OLD_EMAIL, m0111.NEW_EMAIL


@pytest.fixture
def conn():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as c:
        c.execute(sa.text(
            "CREATE TABLE users (user_id INTEGER PRIMARY KEY, email TEXT, role TEXT, status TEXT,"
            " otp_code_hash TEXT, otp_expires_at TEXT, otp_purpose TEXT, otp_attempts INTEGER,"
            " otp_requested_at TEXT, reset_token_hash TEXT, reset_token_expires_at TEXT)"
        ))
        yield c


def _add(c, uid, email, role="super_admin", status="active"):
    c.execute(sa.text(
        "INSERT INTO users (user_id, email, role, status, otp_code_hash, otp_attempts, reset_token_hash)"
        " VALUES (:u, :e, :r, :s, 'h', 3, 'r')"
    ), {"u": uid, "e": email, "r": role, "s": status})


def _run(c, fn):
    ctx = MigrationContext.configure(c)
    with Operations.context(ctx):
        fn()


def _email(c, uid):
    return c.execute(sa.text("SELECT email FROM users WHERE user_id = :u"), {"u": uid}).scalar()


def test_production_row_is_recovered_and_downgrade_restores(conn):
    _add(conn, 7, OLD)
    _run(conn, m0111.upgrade)
    row = conn.execute(sa.text("SELECT * FROM users WHERE user_id = 7")).mappings().one()
    assert row["email"] == NEW
    assert row["otp_code_hash"] is None and row["otp_attempts"] == 0 and row["reset_token_hash"] is None
    _run(conn, m0111.downgrade)
    assert _email(conn, 7) == OLD


def test_fresh_database_without_user_7_is_a_clean_no_op(conn):
    _add(conn, 1, "admin@example.com")
    _run(conn, m0111.upgrade)  # used to raise RuntimeError
    _run(conn, m0111.downgrade)
    assert _email(conn, 1) == "admin@example.com"


@pytest.mark.parametrize("email, role, status", [
    ("someone@example.com", "super_admin", "active"),  # a different account
    (OLD, "customer", "active"),                        # wrong role
    (OLD, "super_admin", "suspended"),                  # wrong status
])
def test_any_other_user_7_is_left_alone(conn, email, role, status):
    _add(conn, 7, email, role, status)
    _run(conn, m0111.upgrade)
    _run(conn, m0111.downgrade)
    assert _email(conn, 7) == email


def test_new_address_already_taken_changes_nothing(conn):
    _add(conn, 7, OLD)
    _add(conn, 9, NEW, role="admin")
    _run(conn, m0111.upgrade)
    assert _email(conn, 7) == OLD


def test_already_applied_is_idempotent(conn):
    _add(conn, 7, NEW)
    _run(conn, m0111.upgrade)
    assert _email(conn, 7) == NEW
