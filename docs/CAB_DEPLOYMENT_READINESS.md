# Cab booking — deployment readiness checklist

Branch `feat/b2c-admin-v2-modules`, 2026-12-07. **Nothing here has been pushed
or deployed.** No production command has been run. Each box is for the owner
(or whoever runs the deploy) to tick.

## 0. Verdict

**Not ready to deploy yet.** Three gates come first:

1. **Merge with `origin/main`.** Main gained `7f521b6` and `e381242` (site
   redesign) on 2026-12-07. A dry merge conflicts in 8 files (`booking-card.js`,
   `cabs.html`, `cruises.html`, `flights.html`, `hotels.html`, `index.html`,
   `package.html`, `packages.html`), mostly `?v=` asset stamps. After resolving,
   re-stamp from the LF blob hashes and re-run the suite.
2. **Confirm the production migration head.** The last confirmed production
   deploy was `1ac9591` (2026-12-05), at Alembic head **0106**. This branch needs
   0107 → 0110 (insurance, insurance plans, visa callbacks, cab). Read the real
   head on the server before planning: `alembic current` inside the app
   container (read-only).
3. **A real HDFC UAT cab payment**, or an explicit decision to launch cabs with
   checkout closed (production runs `PAYMENT_PROVIDER=none`). See
   `docs/CAB_HDFC_SANDBOX_TEST_PLAN.md`.

## 1. Commits to ship (cab + supporting)

| Commit | What |
|---|---|
| `aeb7015` | Cab frontend demo + My Bookings |
| `4a78cee` | Cab models + migration 0110 |
| `ae22684` | Customer cab APIs + payment verifier |
| `615b9e9` | Admin cab APIs + fleet + RBAC |
| `0038a88` | Rate-limit guard test fix |
| `4b561ab` | Frontend ↔ API integration (demo store removed) |
| `b1a1822` | Refund-desk link fix + permission-matrix tests |
| `eb708bb` | HDFC cab tests + UAT plan (tests/docs only) |
| `40f7b53` | Visa page loads current `booking-pay.js` |

## 2. Database

- [ ] Server's `alembic current` read and recorded.
- [ ] RDS snapshot taken immediately before the deploy.
- [ ] `backend/.env.migration` on the host holds a real owner-role
      `MIGRATION_DATABASE_URL` (it held placeholders on 2026-11-20; `redeploy.sh`
      step 3b fails closed without it).
- [ ] Migrations 0107–0110 reviewed. 0110 creates `customer_cab_*` tables,
      adds nullable `customer_coupons.trip_types`, and widens three CHECKs
      (`ck_customer_cancellation_product`, `ck_refund_attempt_payment_table`,
      `ck_customer_booking_notification_product`). It seeds editable reference
      fares only, with no bookings or customers. Its downgrade refuses while any
      cab data exists.
- [ ] 0110 was proven upgrade → downgrade → upgrade on a throwaway DB and is
      applied to the LOCAL `jackpots_v2` only. Not on staging or production.

## 3. Backend and frontend

- [ ] Image built for the merged commit (`build-image.yml` is manual:
      `gh workflow run build-image.yml -f git_ref=<sha>`).
- [ ] `deploy/redeploy.sh` with `HEALTH_TIMEOUT=300`, run per
      `docs/HDFC_STAGING_CLOUDSHELL.md` / the SSM procedure.
- [ ] Frontend is served from the image. Verify the deploy from public `?v=`
      tags: `cabs.js` / `booking-api.js` / `booking-pay.js` / `admin-cab.js`
      on `/cabs`, `/my-bookings`, `/admin/index.html` match the merged blobs.

## 4. Environment and payment configuration

- [ ] No new environment variables for cabs.
- [ ] `PAYMENT_PROVIDER` left as it is on the server (read on 2026-11-07:
      `none`, so checkout is closed). Do **not** switch payment settings as part
      of this deploy.
- [ ] `REFUND_APPROVAL_THRESHOLD_MINOR` confirmed (0 = two people for every
      refund).
- [ ] `python scripts/check_hdfc_production.py` output saved (read-only).

## 5. Authentication and RBAC

- [ ] Grant `b2c.cabs.view` / `b2c.cabs.manage` per admin (Super Admin →
      Admin Management). Cab scopes do **not** admit anyone to the refund desk.
- [ ] Cab price edits need `b2c.cabs.manage` **and** `b2c.pricing.manage`.
- [ ] Refund makers: admin role + a non-cab B2C scope (e.g.
      `b2c.refunds.view`). Checkers: explicit `refund.authorize`, a different
      person.
- [ ] Owner decision pending: any non-cab `b2c.*` scope (including
      `b2c.pricing.manage`) makes an admin-role user a refund maker, because
      `refund.execute` is an admin-role default. That is existing behaviour,
      pinned by a test.

## 6. Health checks and smoke tests (after deploy)

- [ ] `GET /api/health` returns healthy; app container healthy.
- [ ] `GET /api/customer/cabs/locations` returns 200 (public). `GET
      /api/admin/cabs/bookings` returns 401 without a token.
- [ ] Customer: `/cabs` search shows priced cars. Booking requires sign-in.
      With checkout closed, Pay Now is withheld, not faked.
- [ ] Customer: `/my-bookings` lists cab bookings for that customer only.
- [ ] Admin with a cab scope: the dashboard, bookings, drivers, vehicles,
      suppliers and pricing pages load. A super admin sees the refund position
      read-only and no "Open refund desk" link.
- [ ] Admin without a cab scope: the cab pages show "no access", not data.

## 7. Payment and refund verification

- [ ] Only after the UAT run in the sandbox plan passes, or with checkout kept
      closed.
- [ ] One admin-cancelled paid booking: maker starts the refund and sees
      `awaiting_approval`; the maker cannot approve it; a different checker
      approves.

## 8. Rollback

- Code: `redeploy.sh` refuses a detached HEAD. Roll back with
  `git checkout <previous sha>`, then redeploy that commit's ECR image (tag = the
  40-char SHA), `up -d`.
- Schema: 0110's downgrade works only while there are no cab bookings, fleet or
  edited fares. With 0110 applied, old code still runs: the new tables are
  unused and the widened CHECKs only add values. So **roll back the code and
  keep the schema**. Restore the pre-deploy RDS snapshot only for a data
  incident.
- Frontend assets come from the image, so the code rollback restores them.
