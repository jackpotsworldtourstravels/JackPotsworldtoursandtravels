"""Focused unit tests for the QA staff/merchant account provisioner
(``qa/scripts/seed_qa_accounts.py``).

They run OFFLINE — no server, no database, no app settings — so they are fast and
are collected by the ordinary ``python -m pytest`` run from ``qa/playwright``.

They lock down the two things that caused the original Playwright staff-auth
failures:
  1. the provisioned e-mails / passwords / roles must match what ``tests/config.py``
     signs in with (credential drift was the whole bug), and
  2. provisioning must be idempotent, so re-running the QA env never duplicates a
     user.

The live behaviour (real ``account_service`` writes, real logins, real RBAC, and a
real double-run idempotency check) is verified against the disposable Postgres by
the QA env itself — this file covers the provisioner's own logic in isolation.
"""
import sys
from pathlib import Path

# qa/scripts holds the module under test; put it on the path (the module then adds
# the repo root + backend itself on import).
_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import seed_qa_accounts as prov  # noqa: E402
from tests import config as suite_config  # noqa: E402

# The login portal each role may open — mirrors PORTAL_ROLES in
# backend/app/routers/auth.py. If that contract changes, these tests should too.
ROLE_PORTAL = {"admin": "admin", "manager": "manager", "merchant_admin": "merchant"}


def test_specs_match_tests_config():
    specs = {s.label: s for s in prov.account_specs()}
    assert set(specs) == {"ADMIN", "ADMIN2", "MANAGER", "MERCHANT"}

    # The Super Admin is NOT provisioned here — the seed migration already makes it.
    assert all(s.email != suite_config.SUPER[0] for s in specs.values())

    expected = {
        "ADMIN": suite_config.ADMIN,
        "ADMIN2": suite_config.ADMIN2,
        "MANAGER": suite_config.MANAGER,
        "MERCHANT": suite_config.MERCHANT,
    }
    for label, (email, password, portal) in expected.items():
        s = specs[label]
        assert (s.email, s.password, s.portal) == (email, password, portal), label


def test_roles_open_their_login_portals():
    for s in prov.account_specs():
        assert ROLE_PORTAL[s.role] == s.portal, f"{s.label}: role {s.role} != portal {s.portal}"
    # merchant_admin is the only merchant-kind account; the rest are staff.
    assert [s.label for s in prov.account_specs() if s.kind == "merchant"] == ["MERCHANT"]
    assert all(s.kind == "staff" for s in prov.account_specs() if s.label != "MERCHANT")


def test_plan_creates_all_on_empty_db():
    specs = prov.account_specs()
    to_create, to_skip = prov.plan_provisioning(specs, existing_emails=set())
    assert [s.label for s in to_create] == ["ADMIN", "ADMIN2", "MANAGER", "MERCHANT"]
    assert to_skip == []


def test_plan_is_idempotent_when_all_exist():
    specs = prov.account_specs()
    existing = {s.email for s in specs}
    to_create, to_skip = prov.plan_provisioning(specs, existing_emails=existing)
    assert to_create == []
    assert len(to_skip) == 4


def test_only_admins_get_b2c_grants():
    # The B2C desk surfaces are grant-only; the suite's admins must be granted them,
    # while manager/merchant are deliberately left without (they must be refused).
    targets = {s.label for s in prov.b2c_grant_targets(prov.account_specs())}
    assert targets == {"ADMIN", "ADMIN2"}


def test_plan_partial_and_case_insensitive():
    specs = prov.account_specs()
    # one account already present, spelled in a different case -> still recognised
    existing = {suite_config.ADMIN[0].upper()}
    to_create, to_skip = prov.plan_provisioning(specs, existing_emails=existing)
    assert [s.label for s in to_skip] == ["ADMIN"]
    assert {s.label for s in to_create} == {"ADMIN2", "MANAGER", "MERCHANT"}
