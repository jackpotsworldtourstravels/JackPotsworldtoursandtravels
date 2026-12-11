# Super Admin Account Recovery — Production Execution Plan

**Target:** Production account `user_id = 7` (super_admin)
**Change:** Email from `admin@jackpotsworldtours.com` to `jackpotsworldtours.travel@gmail.com`
**Migration:** `0111_recover_super_admin_email`

---

## Pre-Flight Checklist

Before running anything on production, confirm all of the following:

- [ ] You have AWS CloudShell / SSM access to the production instance
- [ ] You have access to `jackpotsworldtours.travel@gmail.com` inbox
- [ ] The migration file (`0111_recover_super_admin_email.py`) is committed and pushed to the deployment branch
- [ ] You have a recent database backup (or will take one in Step 1)

---

## Step 1 — Database Backup

Take a backup BEFORE any changes. Run from CloudShell / SSM on the production instance:

```bash
sudo -u root bash -c '
  source /home/ubuntu/app/.env
  TIMESTAMP=$(date +%Y%m%dT%H%M%SZ)
  pg_dump "$DATABASE_URL" \
    --format=custom \
    --file="/home/ubuntu/backups/predeploy-0111-sa-recovery-${TIMESTAMP}.dump"
'
```

Verify the backup file exists and is non-empty:

```bash
ls -lh /home/ubuntu/backups/predeploy-0111-sa-recovery-*.dump
```

---

## Step 2 — Pre-Migration Verification (READ-ONLY)

Confirm the target account state before changing anything:

```bash
sudo -u root bash -c '
  source /home/ubuntu/app/.env
  psql "$DATABASE_URL" -c "
    SELECT user_id, email, role, status, full_name,
           otp_code_hash IS NOT NULL AS has_otp,
           reset_token_hash IS NOT NULL AS has_reset_token
    FROM users
    WHERE user_id = 7;
  "
'
```

**Expected output:**
| user_id | email | role | status | full_name |
|---------|-------|------|--------|-----------|
| 7 | admin@jackpotsworldtours.com | super_admin | active | Platform Administrator |

Check the new email is not already taken:

```bash
sudo -u root bash -c '
  source /home/ubuntu/app/.env
  psql "$DATABASE_URL" -c "
    SELECT user_id, email, role, status
    FROM users
    WHERE email = '\''jackpotsworldtours.travel@gmail.com'\''
      AND status != '\''deleted'\'';
  "
'
```

**Expected output:** 0 rows.

**STOP HERE if either check fails. Do not proceed.**

---

## Step 3 — Record and Update the Environment Variable

Set `ADMIN_SEED_EMAIL` in the production `.env` BEFORE running the migration, so the
next application restart finds the account under its new email.

**Step 3a — Record the original state** (needed for rollback):

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  echo "--- ADMIN_SEED_EMAIL original state ---"
  grep "^ADMIN_SEED_EMAIL=" .env && echo "STATUS: explicitly set" \
    || echo "STATUS: absent (application uses hardcoded default admin@jackpotsworldtours.com)"
  echo "--- end ---"
'
```

**Record the output.** The rollback procedure restores this exact state:
- If the output is `STATUS: absent`, rollback deletes the line entirely.
- If the output is `STATUS: explicitly set`, rollback restores the printed value verbatim.

**Step 3b — Set the new value:**

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app

  # Add or replace the line
  if grep -q "^ADMIN_SEED_EMAIL=" .env; then
    sed -i "s|^ADMIN_SEED_EMAIL=.*|ADMIN_SEED_EMAIL=jackpotsworldtours.travel@gmail.com|" .env
  else
    echo "ADMIN_SEED_EMAIL=jackpotsworldtours.travel@gmail.com" >> .env
  fi

  # Verify
  grep ADMIN_SEED_EMAIL .env
'
```

**Expected output:**
```
ADMIN_SEED_EMAIL=jackpotsworldtours.travel@gmail.com
```

---

## Step 4 — Run the Migration

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  source .env
  cd backend
  python -m alembic upgrade head
'
```

**Expected output:**
```
INFO  [alembic.runtime.migration] Running upgrade 0110_cab_booking -> 0111_recover_super_admin_email, recover super admin email — account ID 7
```

The migration will ABORT with a RuntimeError if any guard fails (wrong user, wrong role,
email already taken, already applied). This is by design — no partial changes.

---

## Step 5 — Post-Migration Verification

Confirm the email was changed:

```bash
sudo -u root bash -c '
  source /home/ubuntu/app/.env
  psql "$DATABASE_URL" -c "
    SELECT user_id, email, role, status, full_name,
           password_hash IS NOT NULL AS has_password,
           otp_code_hash IS NULL AS otp_cleared,
           reset_token_hash IS NULL AS reset_cleared
    FROM users
    WHERE user_id = 7;
  "
'
```

**Expected:**
| user_id | email | role | status | has_password | otp_cleared | reset_cleared |
|---------|-------|------|--------|-------------|-------------|---------------|
| 7 | jackpotsworldtours.travel@gmail.com | super_admin | active | t | t | t |

Confirm the alembic version:

```bash
sudo -u root bash -c '
  source /home/ubuntu/app/.env
  psql "$DATABASE_URL" -c "SELECT version_num FROM alembic_version;"
'
```

**Expected:** `0111_recover_super_admin_email`

---

## Step 6 — Restart the Application

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  docker compose down
  docker compose up -d
'
```

(Or the equivalent restart command for the production deployment — `docker compose` or
`systemctl restart`, depending on the setup.)

Check the application logs for any `ensure_default_admin` warnings:

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  docker compose logs --tail=50 web 2>&1 | grep -i "ensure_default_admin\|ADMIN_SEED\|SECURITY"
'
```

**Expected:** No errors about missing admin or seed failures. You may see the existing
"SECURITY: ... still uses the default admin password" warning — that is expected and
will clear once you change the password after login.

---

## Step 7 — Verify SMTP/OTP Delivery

Before relying on the login flow, confirm that email delivery works to the new address.

**Test the forgot-password flow first** (it is a lighter touch than a full login):

1. Open `https://<production-domain>/forgot-password.html`
2. Enter `jackpotsworldtours.travel@gmail.com`
3. Check the Gmail inbox for the reset link email
4. **Do NOT click the link** — this test only confirms delivery works
5. The reset token expires on its own (per `reset_token_expire_minutes` in settings)

If the email arrives: SMTP is working, proceed to Step 8.
If it does not arrive within 2 minutes: check server logs for SMTP errors, check spam/junk.

---

## Step 8 — Login and Password Change

1. Navigate to `https://<production-domain>/super-admin/`
2. Enter email: `jackpotsworldtours.travel@gmail.com`
3. Enter the existing password (the one currently on the account)
4. The OTP will be emailed to the Gmail inbox — enter it
5. Once signed in, **immediately change the password**:
   - Go to Profile / Change Password
   - Enter the current password and a new strong password
6. Verify the password warning clears on the next application restart

---

## Rollback Instructions

If anything goes wrong, roll back in reverse order:

### Rollback the migration:

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  source .env
  cd backend
  python -m alembic downgrade 0110_cab_booking
'
```

### Restore the env var to its original state:

Refer to the output you recorded in **Step 3a**.

**If the original state was `STATUS: absent`** (the variable was not set):

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  sed -i "/^ADMIN_SEED_EMAIL=/d" .env
  echo "Removed ADMIN_SEED_EMAIL (restoring absent state)"
  grep "^ADMIN_SEED_EMAIL=" .env && echo "FAIL: line still present" || echo "OK: absent"
'
```

**If the original state was `STATUS: explicitly set`** (restore the recorded value verbatim):

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  sed -i "s|^ADMIN_SEED_EMAIL=.*|ADMIN_SEED_EMAIL=<ORIGINAL_VALUE_FROM_STEP_3a>|" .env
  grep "^ADMIN_SEED_EMAIL=" .env
'
```

Replace `<ORIGINAL_VALUE_FROM_STEP_3a>` with the exact value printed during Step 3a.

### Restart:

```bash
sudo -u root bash -c '
  cd /home/ubuntu/app
  docker compose down
  docker compose up -d
'
```

### Full database restore (last resort):

```bash
sudo -u root bash -c '
  source /home/ubuntu/app/.env
  pg_restore -U postgres -h 127.0.0.1 -d jackpotsworldtours \
    --clean --if-exists \
    /home/ubuntu/backups/predeploy-0111-sa-recovery-*.dump
'
```

---

## What Was Preserved

| Item | Status |
|------|--------|
| user_id = 7 | Unchanged |
| role = super_admin | Unchanged |
| permissions | Unchanged |
| password_hash | Unchanged (owner changes after login) |
| full_name | Unchanged |
| status = active | Unchanged |
| profile (JSONB) | Unchanged |
| Audit log entries (audit_logs) | Intact — keyed on user_id, not email |
| Activity log entries (system_logs) | Intact — keyed on user_id |
| Notification history (msg_logs) | Intact — historical recipient field shows old email |

## Reversibility Note

Downgrade (`alembic downgrade 0110_cab_booking`) restores the **email** to its original
value. OTP and reset-token columns (`otp_code_hash`, `otp_expires_at`, `otp_purpose`,
`otp_attempts`, `otp_requested_at`, `reset_token_hash`, `reset_token_expires_at`) are
**cleared on both upgrade and downgrade** — any previous OTP or reset-token state is not
restored. This is intentional: those values are short-lived authentication artefacts that
expire within minutes and have no historical significance. Full database restore from the
Step 1 backup is the only path to byte-identical pre-migration state.
