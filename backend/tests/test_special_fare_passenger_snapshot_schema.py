"""Regression guard for Product D (Special Fares) test infrastructure.

Flight checkout (``customer_booking_service.start_checkout``) queries
``customer_booking_passengers`` filtered on ``special_fare_category IS NOT NULL``
to enforce the special-fare eligibility rule at pay time (Product D, migration
0113). Several payment/supplier-guard suites build an EXPLICIT subset of tables
with ``Base.metadata.create_all(engine, tables=[...])``; if the passenger-snapshot
table is left out of that subset, every flight-path guard test fails with
``sqlite3.OperationalError: no such table: customer_booking_passengers`` — not
because a guard is wrong, but because the harness schema is incomplete.

This test pins the contract that the shared ``resume_case`` fixture and the
``pdb`` fixture both materialise the passenger-snapshot table WITH its special-fare
columns, so that regression cannot return silently. It asserts schema only; it
creates no passenger rows and never relaxes the ``special_fare_category`` guard.
"""
from __future__ import annotations

from sqlalchemy import inspect

from tests.test_hdfc_products import pdb  # noqa: F401  (fixture by name)
from tests.test_sandbox_guard_resume_and_hosts import resume_case  # noqa: F401  (fixture by name)

#: The passenger-snapshot columns the Product D checkout path reads (migration 0113).
_REQUIRED_SPECIAL_FARE_COLUMNS = {
    "special_fare_category",
    "special_fare_mode",
    "special_fare_terms_version",
    "special_fare_eligibility",
    "regular_price_minor",
    "special_fare_price_minor",
    "special_fare_supplier_ref",
}


def _assert_snapshot_schema(bind):
    insp = inspect(bind)
    assert "customer_booking_passengers" in insp.get_table_names(), (
        "the passenger-snapshot table (migration 0113) is absent from the test schema"
    )
    cols = {c["name"] for c in insp.get_columns("customer_booking_passengers")}
    missing = _REQUIRED_SPECIAL_FARE_COLUMNS - cols
    assert not missing, f"special-fare columns missing from the test schema: {sorted(missing)}"


def test_resume_case_fixture_materialises_passenger_snapshot(resume_case):
    # Parametrised hotel/flight/package — the flight path is the one that queries it.
    service, db = resume_case[0], resume_case[1]
    _assert_snapshot_schema(db.get_bind())


def test_pdb_fixture_materialises_passenger_snapshot(pdb):
    _assert_snapshot_schema(pdb.get_bind())
