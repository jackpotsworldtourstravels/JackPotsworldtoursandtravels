"""Phase 2.1 remediation A — the demo-enrichment environment guard on 0105.

Fast, DB-free unit tests of ``_demo_enrichment_allowed()`` in
``0105_hotel_structured_attributes``. They prove the DECISION exactly as the
requirement states it:

    DEPLOYED=true           -> skip
    DEPLOYED=false          -> allow (the intended non-production signal)
    DEPLOYED missing        -> skip
    invalid / empty / weird -> skip
    unreadable environment  -> skip

The DATA-level behaviour (idempotency, supplier rows untouched, production-mode
adds nothing) is proven end-to-end against real PostgreSQL in
``test_migration_0105_postgres.py``.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_MIG = (
    Path(__file__).resolve().parent.parent
    / "alembic" / "versions" / "0105_hotel_structured_attributes.py"
)


def _load():
    """Load the migration module by path (its name starts with a digit)."""
    spec = importlib.util.spec_from_file_location("mig_0105", _MIG)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_missing_deployed_skips(monkeypatch):
    """The key correction: an UNSET DEPLOYED must SKIP (not run)."""
    monkeypatch.delenv("DEPLOYED", raising=False)
    assert _load()._demo_enrichment_allowed() is False


def test_deployed_true_skips(monkeypatch):
    monkeypatch.setenv("DEPLOYED", "true")
    assert _load()._demo_enrichment_allowed() is False


def test_deployed_false_allows(monkeypatch):
    monkeypatch.setenv("DEPLOYED", "false")
    assert _load()._demo_enrichment_allowed() is True


@pytest.mark.parametrize("value,expected", [
    ("false", True), ("False", True), ("FALSE", True), ("0", True),
    ("no", True), ("off", True), ("f", True), ("n", True),
    ("true", False), ("1", False), ("yes", False), ("on", False),
    ("", False), ("  ", False), ("maybe", False), ("prod", False), ("2", False),
])
def test_recognised_spellings(monkeypatch, value, expected):
    monkeypatch.setenv("DEPLOYED", value)
    assert _load()._demo_enrichment_allowed() is expected


def test_case_insensitive_env_name(monkeypatch):
    """pydantic-settings matches the var name case-insensitively; so do we."""
    monkeypatch.delenv("DEPLOYED", raising=False)
    monkeypatch.setenv("deployed", "false")
    assert _load()._demo_enrichment_allowed() is True


def test_unreadable_environment_fails_safe(monkeypatch):
    """If the environment cannot be read, assume production and skip.

    Patches the migration module's own ``os`` reference (not the real,
    process-wide ``os`` that pytest itself relies on) with a stand-in whose
    ``environ.items()`` raises."""
    mod = _load()

    class _FakeOs:
        class environ:
            @staticmethod
            def items():
                raise RuntimeError("environ unavailable")

    monkeypatch.setattr(mod, "os", _FakeOs)
    assert mod._demo_enrichment_allowed() is False


def test_schema_builder_helpers_are_environment_independent():
    """The guard governs ONLY enrichment; the constraint/vocab helpers that
    build the schema must behave identically regardless of environment."""
    mod = _load()
    assert "Hotel" in mod._in_list(mod._PROPERTY_TYPES)
    assert mod._array_literal(mod._ROOM_VIEWS).startswith("ARRAY[")
    assert mod._array_literal(mod._ROOM_VIEWS).endswith("::varchar[]")
