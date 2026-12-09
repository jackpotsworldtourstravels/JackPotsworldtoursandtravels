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

PREREQUISITES — checked by the migration itself, which aborts if any fail:
  1. User ID 7 exists, has role super_admin, and status active.
  2. The new email is not already registered to another non-deleted user.
  3. The old email matches what we expect (guard against running twice).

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

from alembic import op
import sqlalchemy as sa

revision: str = "0111_recover_super_admin_email"
down_revision: Union[str, None] = "0110_cab_booking"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TARGET_USER_ID = 7
OLD_EMAIL = "admin@jackpotsworldtours.com"
NEW_EMAIL = "jackpotsworldtours.travel@gmail.com"


def upgrade() -> None:
    conn = op.get_bind()

    # --- guard 1: the target row exists and is the super admin we expect ---
    row = conn.execute(
        sa.text(
            "SELECT user_id, email, role, status "
            "FROM users WHERE user_id = :uid"
        ),
        {"uid": TARGET_USER_ID},
    ).mappings().first()

    if row is None:
        raise RuntimeError(
            f"ABORT: user_id {TARGET_USER_ID} does not exist. "
            "Verify the target account ID before retrying."
        )
    if row["role"] != "super_admin":
        raise RuntimeError(
            f"ABORT: user_id {TARGET_USER_ID} has role '{row['role']}', "
            "expected 'super_admin'. Wrong account — do not proceed."
        )
    if row["status"] != "active":
        raise RuntimeError(
            f"ABORT: user_id {TARGET_USER_ID} has status '{row['status']}', "
            "expected 'active'. Investigate before proceeding."
        )
    if row["email"] == NEW_EMAIL:
        # Already applied (idempotent).
        return
    if row["email"] != OLD_EMAIL:
        raise RuntimeError(
            f"ABORT: user_id {TARGET_USER_ID} has email '{row['email']}', "
            f"expected '{OLD_EMAIL}'. The account may have been modified "
            "outside this migration."
        )

    # --- guard 2: the new email is not already taken ---
    conflict = conn.execute(
        sa.text(
            "SELECT user_id, role FROM users "
            "WHERE email = :email AND status != 'deleted'"
        ),
        {"email": NEW_EMAIL},
    ).mappings().first()

    if conflict is not None:
        raise RuntimeError(
            f"ABORT: email '{NEW_EMAIL}' is already registered to "
            f"user_id {conflict['user_id']} (role: {conflict['role']}). "
            "Resolve the conflict before retrying."
        )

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
        raise RuntimeError(
            f"ABORT downgrade: user_id {TARGET_USER_ID} has email "
            f"'{row['email']}', expected '{NEW_EMAIL}'. Manual intervention needed."
        )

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
