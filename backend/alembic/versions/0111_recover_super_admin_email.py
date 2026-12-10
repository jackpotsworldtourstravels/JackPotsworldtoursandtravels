"""recover super admin email — account ID 7

Revision ID: 0111_recover_super_admin_email
Revises: 0110_cab_booking
Create Date: 2026-12-09

The original super admin account (admin@jackpotsworldtours.com) is
unreachable: the domain inbox is not accessible, and every recovery
path (login OTP, forgot-password, admin-management reset) sends to
that address. This migration changes the email to an accessible
company inbox so the account can be recovered through the normal
login flow.

CONDITIONS — all must hold, or the migration changes NOTHING (it logs why and
still advances the revision, so CI, staging and developer databases, where
this account does not exist, migrate cleanly):
  1. User ID 7 exists, has role super_admin, and status active.
  2. Its email is still the old address (already the new one = already done).
  3. The new email is not already registered to another non-deleted user.

APPLIED IN PRODUCTION 2026-12-09 (by hand, from commit 21cb2d9). The
no-op-instead-of-abort behaviour was added afterwards so main can carry this
revision; production's outcome is unchanged and it will not run again there.

WHAT THIS CHANGES:
  - users.email for user_id = 7
  - Clears any stale OTP / password-reset state so a fresh login starts clean.

WHAT THIS DOES NOT CHANGE:
  - password_hash (the owner will change it after login)
  - role, permissions, status, profile, full_name
  - Any other user or table

REVERSIBILITY:
  Downgrade restores the original email. OTP and reset-token columns are
  cleared (zeroed / NULLed) on both upgrade and downgrade; previous OTP or
  reset-token state that may have existed before the upgrade is NOT
  restored, because those values are short-lived authentication artefacts
  that expire within minutes and have no historical significance. This is
  intentional — not a limitation.

REQUIRED ENV VAR (set BEFORE deploying this migration):
  ADMIN_SEED_EMAIL=jackpotsworldtours.travel@gmail.com

Without this, ensure_default_admin() on startup would think the account
is missing and attempt (harmlessly but noisily) to create a duplicate.
"""
from typing import Sequence, Union

import logging

from alembic import op
import sqlalchemy as sa

logger = logging.getLogger("alembic.runtime.migration")

revision: str = "0111_recover_super_admin_email"
down_revision: Union[str, None] = "0110_cab_booking"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TARGET_USER_ID = 7
OLD_EMAIL = "admin@jackpotsworldtours.com"
NEW_EMAIL = "jackpotsworldtours.travel@gmail.com"


def upgrade() -> None:
    conn = op.get_bind()

    # This migration targets ONE row on ONE database (production's super admin,
    # user_id 7, still on the unreachable domain address). Everywhere else —
    # CI's empty Postgres, staging, a developer database — that row does not
    # exist or is a different account, so the migration must be a NO-OP there,
    # never an abort: an abort would block every later migration on that DB.
    # It changes the email only when every condition below holds.
    row = conn.execute(
        sa.text(
            "SELECT user_id, email, role, status "
            "FROM users WHERE user_id = :uid"
        ),
        {"uid": TARGET_USER_ID},
    ).mappings().first()

    if row is None:
        _skip(f"user_id {TARGET_USER_ID} does not exist on this database")
        return
    if row["email"] == NEW_EMAIL:
        return  # already applied (idempotent)
    if row["email"] != OLD_EMAIL:
        _skip(f"user_id {TARGET_USER_ID} is not the {OLD_EMAIL} account")
        return
    if row["role"] != "super_admin" or row["status"] != "active":
        _skip(
            f"user_id {TARGET_USER_ID} has role '{row['role']}' / status "
            f"'{row['status']}', expected an active super_admin"
        )
        return

    # The new address must not already belong to another live account.
    conflict = conn.execute(
        sa.text(
            "SELECT user_id FROM users "
            "WHERE email = :email AND status != 'deleted'"
        ),
        {"email": NEW_EMAIL},
    ).mappings().first()
    if conflict is not None:
        _skip(f"{NEW_EMAIL} is already used by user_id {conflict['user_id']}")
        return

    # --- apply the email change and clear stale auth state ---
    conn.execute(
        sa.text(
            "UPDATE users "
            "SET email = :new_email, "
            "    otp_code_hash = NULL, "
            "    otp_expires_at = NULL, "
            "    otp_purpose = NULL, "
            "    otp_attempts = 0, "
            "    otp_requested_at = NULL, "
            "    reset_token_hash = NULL, "
            "    reset_token_expires_at = NULL "
            "WHERE user_id = :uid AND email = :old_email"
        ),
        {"new_email": NEW_EMAIL, "uid": TARGET_USER_ID, "old_email": OLD_EMAIL},
    )


def _skip(reason: str) -> None:
    """Log why the recovery did not apply here; the revision still advances."""
    logger.warning("0111_recover_super_admin_email: no change (%s).", reason)


def downgrade() -> None:
    """Restore the original email. OTP/reset-token state is cleared, not restored."""
    conn = op.get_bind()

    row = conn.execute(
        sa.text("SELECT email FROM users WHERE user_id = :uid"),
        {"uid": TARGET_USER_ID},
    ).mappings().first()

    if row is None:
        return
    if row["email"] == OLD_EMAIL:
        # Already at the old value.
        return
    if row["email"] != NEW_EMAIL:
        # Not the account this migration changed (e.g. CI / staging): nothing
        # to restore.
        _skip(f"downgrade: user_id {TARGET_USER_ID} does not hold {NEW_EMAIL}")
        return

    # Restore and clear auth state again.
    conn.execute(
        sa.text(
            "UPDATE users "
            "SET email = :old_email, "
            "    otp_code_hash = NULL, "
            "    otp_expires_at = NULL, "
            "    otp_purpose = NULL, "
            "    otp_attempts = 0, "
            "    otp_requested_at = NULL, "
            "    reset_token_hash = NULL, "
            "    reset_token_expires_at = NULL "
            "WHERE user_id = :uid AND email = :new_email"
        ),
        {"old_email": OLD_EMAIL, "uid": TARGET_USER_ID, "new_email": NEW_EMAIL},
    )
