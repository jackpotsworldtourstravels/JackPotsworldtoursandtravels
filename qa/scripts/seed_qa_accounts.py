"""Provision the Playwright suite's expected STAFF/MERCHANT test accounts into a
DISPOSABLE QA database — idempotently, through the same ``account_service`` the
API uses. QA tooling only; it refuses to run against anything that is not a
throwaway local database (same gate as ``check_db_safety.py``).

WHY THIS EXISTS
``alembic upgrade head`` seeds only the Super Admin (``admin@jackpotsworldtours.com``)
and two merchant administrators. The Playwright suite (``qa/playwright``, via
``tests/config.py``) ALSO signs in as an Admin, a second Admin, a Manager and a
demo Merchant. On a freshly migrated QA database those four do not exist, so every
staff-authentication spec gets a 401 ("Invalid email or password") and the whole
authorization / portal-boot / operations surface of the suite fails or errors.

This script creates exactly those four accounts, reading their e-mail addresses
and passwords from ``tests/config.py`` — the SAME source of truth the suite logs
in with — so a provisioned credential can never drift from what a test expects.
The Super Admin is intentionally NOT created here: the seed migration already
makes it (and it is the actor every created row is attributed to).

HOW
Each account is created through ``account_service.create_admin`` /
``account_service.create_merchant_user`` — the identical code the admin console
calls — so the password is hashed the same way, the e-mail-uniqueness rule is the
same rule, the role/permission wiring is the same, and an audit entry is written.
A script that INSERTed into ``users`` directly would drift from all of that.

IDEMPOTENT
An account that already exists (matched by e-mail, ignoring soft-deleted rows) is
left untouched. Re-running ``start_test_env`` therefore never duplicates a user.

NOT A PRODUCTION PATH
These credentials live only in ``tests/config.py`` and are never added to a
migration. The script aborts unless ``DATABASE_URL`` points at a local throwaway
database whose name looks disposable, and unless ``DEPLOYED`` is false.
"""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path

# --- import paths: repo root, backend (for app.*), here (for the sibling
#     check_db_safety module). Kept light: nothing heavy is imported at module top
#     so the pure helpers below can be unit-tested without a DB or app settings.
_HERE = Path(__file__).resolve().parent              # qa/scripts
_REPO = _HERE.parents[1]                             # repo root
_BACKEND = _REPO / "backend"
for _p in (str(_REPO), str(_BACKEND), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_suite_config():
    """Load the repo-root ``tests/config.py`` by explicit path.

    It must come from the repo-root ``tests/`` package, but ``backend/`` is on
    ``sys.path`` (for ``app.*``) and ships its own ``backend/tests`` package, which
    would shadow a bare ``from tests import config``. Loading the file directly
    sidesteps the name clash and keeps this import light (config.py imports only
    ``os`` at module level).
    """
    cfg_path = _REPO / "tests" / "config.py"
    spec = importlib.util.spec_from_file_location("jpw_suite_config", cfg_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


suite_config = _load_suite_config()


@dataclass(frozen=True)
class AccountSpec:
    """One account the Playwright suite expects to be able to sign in as.

    ``role`` is the ``UserRole`` *value* (a plain string) so this module — and the
    spec itself — can be imported and asserted without pulling in the app/DB layer.
    ``portal`` is the login portal the suite opens the account against, straight
    from ``tests/config.py`` (so a portal/role mismatch is caught by the test).
    """

    label: str
    email: str
    password: str
    full_name: str
    role: str                 # UserRole value: "admin" | "manager" | "merchant_admin"
    portal: str               # "admin" | "manager" | "merchant"
    kind: str                 # "staff" | "merchant"


def account_specs() -> list[AccountSpec]:
    """The four accounts to provision, derived from ``tests/config.py``.

    The Super Admin (``suite_config.SUPER``) is deliberately excluded — the seed
    migration already creates it. Each config entry is ``(email, password, portal)``.
    """
    admin_email, admin_pw, admin_portal = suite_config.ADMIN
    admin2_email, admin2_pw, admin2_portal = suite_config.ADMIN2
    mgr_email, mgr_pw, mgr_portal = suite_config.MANAGER
    mer_email, mer_pw, mer_portal = suite_config.MERCHANT
    return [
        AccountSpec("ADMIN", admin_email, admin_pw, "Priya Raghavan",
                    role="admin", portal=admin_portal, kind="staff"),
        AccountSpec("ADMIN2", admin2_email, admin2_pw, "Ops Desk",
                    role="admin", portal=admin2_portal, kind="staff"),
        AccountSpec("MANAGER", mgr_email, mgr_pw, "Manager Desk",
                    role="manager", portal=mgr_portal, kind="staff"),
        AccountSpec("MERCHANT", mer_email, mer_pw, "Demo Merchant",
                    role="merchant_admin", portal=mer_portal, kind="merchant"),
    ]


def plan_provisioning(
    specs: list[AccountSpec], existing_emails: set[str]
) -> tuple[list[AccountSpec], list[AccountSpec]]:
    """Partition ``specs`` into (to_create, to_skip) given the e-mails already in
    the database. Pure — no DB, no app imports — so idempotency is unit-testable.
    """
    existing = {e.lower() for e in existing_emails}
    to_create = [s for s in specs if s.email.lower() not in existing]
    to_skip = [s for s in specs if s.email.lower() in existing]
    return to_create, to_skip


def b2c_grant_targets(specs: list[AccountSpec]) -> list[AccountSpec]:
    """The accounts that must be granted the B2C desk scopes.

    The B2C admin surfaces (``/api/admin/customers`` and the rest) are guarded by
    ``require_scope`` with grant-only codes that NO role confers by default (see
    rbac.B2C_SCOPES). The suite signs in as an Admin and expects to reach them, so
    every ``admin``-role test account is provisioned as a fully B2C-capable admin
    through the same audited grant path the admin console uses. Manager and
    merchant accounts are intentionally left without these grants — the suite
    asserts they are refused the admin-only surfaces. Pure, so it is unit-testable.
    """
    return [s for s in specs if s.role == "admin"]


# ---------------------------------------------------------------------------
# DB-touching helpers (heavy imports are local, so the pure helpers above stay
# import-light and testable without app settings or a database).
# ---------------------------------------------------------------------------
def _existing_emails(db) -> set[str]:
    from sqlalchemy import select
    from app.models_v2 import User, UserStatus

    rows = db.execute(
        select(User.email).where(User.status != UserStatus.DELETED)
    ).scalars().all()
    return {e for e in rows}


def _find_super_admin(db):
    from sqlalchemy import select
    from app.models_v2 import User, UserRole

    return db.execute(
        select(User).where(User.role == UserRole.SUPER_ADMIN)
    ).scalars().first()


def _find_merchant_id(db) -> int | None:
    from sqlalchemy import select
    from app.models_v2 import Merchant

    return db.execute(
        select(Merchant.merchant_id).order_by(Merchant.merchant_id)
    ).scalars().first()


def _user_by_email(db, email: str):
    from sqlalchemy import select
    from app.models_v2 import User, UserStatus

    return db.execute(
        select(User).where(User.email == email, User.status != UserStatus.DELETED)
    ).scalars().first()


def _grant_b2c_scopes(db, actor, specs: list[AccountSpec]) -> list[str]:
    """Grant every ``admin`` account the full B2C desk scope set, through the same
    audited ``set_admin_extra_permissions`` the admin console uses. Idempotent: the
    service REPLACES the extra grants, so re-running sets the same set (a no-op in
    effect) and self-heals a half-provisioned account. Returns the e-mails granted.
    """
    from app.auth.rbac import B2C_SCOPES
    from app.services import account_service

    codes = sorted(B2C_SCOPES)
    granted: list[str] = []
    for spec in b2c_grant_targets(specs):
        user = _user_by_email(db, spec.email)
        if user is None:
            continue
        account_service.set_admin_extra_permissions(db, actor, user.user_id, codes)
        granted.append(spec.email)
    return granted


def provision(db, *, actor, merchant_id: int, specs: list[AccountSpec] | None = None) -> dict:
    """Create the missing test accounts through ``account_service``; skip those
    that already exist; then ensure every admin holds the B2C desk scopes.

    Returns ``{"created": [...], "skipped": [...], "b2c_granted": [...]}``.
    """
    from app.models_v2 import UserRole
    from app.services import account_service

    specs = specs if specs is not None else account_specs()
    to_create, to_skip = plan_provisioning(specs, _existing_emails(db))

    created: list[str] = []
    for spec in to_create:
        if spec.kind == "merchant":
            account_service.create_merchant_user(
                db, actor, merchant_id=merchant_id,
                full_name=spec.full_name, email=spec.email, phone=None,
                role=UserRole(spec.role), password=spec.password,
            )
        else:
            account_service.create_admin(
                db, actor, full_name=spec.full_name, email=spec.email,
                phone=None, password=spec.password, role=UserRole(spec.role),
            )
        created.append(spec.email)

    # Grant B2C desk scopes to the admins (applies to created AND already-present
    # admins, so a re-run converges a partially-provisioned database). Idempotent.
    granted = _grant_b2c_scopes(db, actor, specs)

    db.commit()
    return {"created": created, "skipped": [s.email for s in to_skip], "b2c_granted": granted}


def _safety_gate() -> str:
    """Reuse the project's DB safety gate. Returns the (validated) DATABASE_URL."""
    import os

    import check_db_safety  # sibling module, qa/scripts on sys.path
    from app.config import settings

    if str(os.environ.get("DEPLOYED", "")).strip().lower() in ("1", "true", "yes"):
        print("refusing: DEPLOYED is set — this is QA-only tooling.", file=sys.stderr)
        raise SystemExit(2)

    url = settings.database_url
    problems = check_db_safety.check(url)
    if problems:
        print("refusing: DATABASE_URL is not a throwaway local QA database:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        raise SystemExit(2)
    return url


def main() -> int:
    _safety_gate()

    from app.database.session import SessionLocal

    db = SessionLocal()
    try:
        actor = _find_super_admin(db)
        if actor is None:
            print("refusing: no super admin on this database (run 'alembic upgrade head' first).",
                  file=sys.stderr)
            return 2

        merchant_id = _find_merchant_id(db)
        if merchant_id is None:
            print("refusing: no merchant on this database to attach the demo merchant to.",
                  file=sys.stderr)
            return 2

        summary = provision(db, actor=actor, merchant_id=merchant_id)
    finally:
        db.close()

    for email in summary["created"]:
        print(f"created  {email}")
    for email in summary["skipped"]:
        print(f"exists   {email}  (left untouched)")
    for email in summary["b2c_granted"]:
        print(f"granted  {email}  (B2C desk scopes)")
    print(f"\nQA accounts: {len(summary['created'])} created, "
          f"{len(summary['skipped'])} already present, "
          f"{len(summary['b2c_granted'])} admin(s) granted B2C scopes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
