# Phase 2 — Hotel Platform Integration Report

**Date:** 2026-12-09
**Branch:** `integration/hotel-platform-main-0109` (base `085a6b1`, current production `main` head)
**Worktree:** `../jackpotsworld-hotel-integration` (isolated; nothing here is pushed)
**Outcome:** ✅ Integration complete and validated locally. **STOPPED for approval** — not pushed, no PR, not merged, not deployed.

---

## 1. Summary

The hotel platform stack (`claude/hotels-demo-enhancement-pack` @ `190d3a5`) is merged onto
production `main` @ `085a6b1` using **Strategy C** (merge the single linear hotel stack, add
one no-op merge migration). The 22-file conflict surface is resolved, the Alembic graph has
exactly one head, a disposable PostgreSQL 18 run validates the full chain (fresh, production
path, and fail-closed downgrade), and the **entire test suite is green** after two genuine
integration defects were found and fixed.

| Gate | Result |
|---|---|
| Conflicts resolved (22 files) | ✅ 0 markers, backend compiles, frontend no double-loads |
| Alembic graph | ✅ **1 head**, **134/134 revisions reachable**, no renumber |
| Fresh DB → head (PG18) | ✅ ends at `0127_merge_platform_heads` |
| Production path `0109` → head (PG18) | ✅ single head, both lineages present |
| Fail-closed downgrade guard (`0107`) | ✅ **refuses + rolls back, zero data loss** |
| Frontend tests | ✅ **153 / 153 pass** |
| Backend tests | ✅ **4210 passed, 0 failed, 61 skipped** |
| Full app import / router wiring | ✅ 650 routes, all 10 route families present |

**Commits on the branch (local only):**
- `4444983` — the merge + all 22 conflict resolutions + `0127_merge_platform_heads`
- `b356b7b` — re-stamp `?v=` asset hashes (11 pages) + stub `location` in one VM test
- `49be47a` — fare-calendar gates on `tbo_available()` after Duffel removal (the real 500-bug fix)
- `07c4d24` — this report
- `a04e344` — **admin nav: wire Price Drop Claims + Reschedules into the B2C sidebar (gap #1 below, now resolved)**

---

## 2. Conflict resolution (22 files)

Each conflict was resolved on its merits, never by blanket "take one side".

### Backend (3 files — the high-risk core)

- **`app/auth/public_rate_limit.py`** — additive **union**: kept main's visa/insurance public
  catalogue routes **and** the stack's price-drop quote/terms routes. Verified compiles.
- **`app/auth/rbac.py`** — **union** of the super-admin grant list: main's
  `B2C_VISA_*` / `B2C_INSURANCE_*` **plus** the stack's `B2C_FLIGHT_PRODUCTS_*` /
  `B2C_ADVERTISEMENTS_*`. All enum members verified present.
- **`app/routers/customer_bookings.py`** — kept main's TBO `flight_supplier` search path and
  **dropped the stack's removed-Duffel import block** (Duffel deleted in PR #76); kept **both**
  the `/suppliers` (main) and `/flights/fare-calendar` (stack) routes; kept the
  `CancellationQuote` import (used by the cancellation route). Verified compiles.

`main.py` / `config.py` / `customer_hotel_bookings.py` auto-merged cleanly (no conflict markers);
verified by the full app import below.

### Frontend (19 files)

Resolved per-hunk against a content-hash + asset-diff classification:

- **Take main** (newer asset hashes, signature sheets, or rebuilt real pages): `activities`,
  `buses`, `cabs`, `cruises`, `destination-hotels`, `forex`, `location`, `package`, `trains`,
  `villas`, `packages`, **`insurance` & `visa`** (main rebuilt these as real pages; the stack
  carried a stale marketplace placeholder), and the asset hunks of `hotels`, `flights`, `index`,
  `admin/index`.
- **Take stack** (feature superset, load order preserved): `hotels` H3 block
  (`hotel-map.js` → `hotel-search-runner.js` **before** `hotel-results.js`), `flights`
  flight-product scripts, `my-bookings` price-drop/price-hold scripts.
- **Union** (both add distinct assets): `index`, `hotels` (+`ad-banner.css`), `flights`
  (service-directory + signature), `admin/index` (admin advertisements JS), and `admin.js`
  (additive code, deduped).
- **`admin/index.html` nav markup** — kept **main's production admin IA** (see §6 gap).

Verified: **no conflict markers anywhere**, no script/CSS double-loads, H3 load order correct.

---

## 3. Migration handling

- **Added:** `backend/alembic/versions/0127_merge_platform_heads.py` — a **no-op** merge
  revision, `down_revision = ("0109_visa_callbacks", "0126_ad_banners")`. Both `upgrade()` and
  `downgrade()` are empty, modelled on the repo's existing `0116_merge_hotels_flights`.
- **No renumbering.** Migrations `0100`–`0126` are untouched. The committed **fail-closed**
  `0107_price_drop_protection` downgrade guard is preserved (not the destructive phase-3 variant).
- The two lineages (`0104` → main `0105_supplier_api_calls…0109`; `0104` → stack
  `0105_hotel_structured_attributes…0126`) create **disjoint** schema objects.

**Graph verification (dependency-free parse of the on-disk version files):**
```
total revisions on disk: 134
HEADS: ['0127_merge_platform_heads']   count: 1
reachable: 134 of 134      UNREACHABLE: none
0127 parents: ['0109_visa_callbacks', '0126_ad_banners']
```

---

## 4. PostgreSQL validation (disposable `postgres:18-alpine`, 18.7 — matches prod 18.3 line)

Never touched production RDS. A throwaway container on port 55999, destroyed after.

1. **Fresh → head.** `alembic upgrade head` from an empty DB ran the full combined DAG and
   ended at `0127_merge_platform_heads (head) (mergepoint)`; `alembic heads` = exactly one.
2. **Production path.** On a second fresh DB: `upgrade 0109_visa_callbacks` (reproduces prod),
   then `upgrade head` applied the stack + merge. Exit 0 both steps; single head.
3. **Integrity.** `alembic_version = 0127`; **all 15 probed tables from both lineages present**
   (main: `supplier_api_calls`, `visa_destinations`, `insurance_plans`, `visa_callbacks`;
   stack: `customer_price_locks`, `customer_price_drop_protections`,
   `customer_zero_cancellation_claims`, `customer_fare_alerts`, `customer_hotel_room_inventory`,
   `customer_hotel_rate_plans`, `hotel_experiences`, `hotel_videos`, `loyalty_members`,
   `hotel_ad_banners`, `customer_reschedule_requests`); the stack's price-drop/zero-cancel
   columns applied on `customer_refund_attempts`. **117 tables, 435 indexes.**
4. **Downgrade safety (fail-closed).** Inserted one sentinel `customer_price_drop_protections`
   row, then attempted `alembic downgrade 0106_flight_products_price_lock`:
   > `RuntimeError: Refusing to downgrade migration 0107 (Price Drop Protection):
   > financial/business records exist (protections=1 …). Nothing was dropped…`
   Exit 1. **Afterwards: version still `0127`, sentinel row intact** — the transaction rolled
   back and **no financial data was destroyed.** This is the intended production safety property.

---

## 5. Test execution (every result reported honestly)

### Frontend — `node --test`: **153 / 153 pass**

Two failures appeared first and were fixed as **genuine post-merge gaps** (not silenced):

- `booking-api-exports.test.js` — enforces `?v=` tag == file-content hash. The merge left
  11 pages' tags stale. **Fix:** ran the repo's own `scripts/stamp_asset_versions.py`
  (re-stamp only; no markup change). → commit `b356b7b`.
- `my-bookings-detail.test.js` — `ReferenceError: location is not defined`. Main's `my-bookings.js`
  reads `location.hostname/.port` at load for the insurance dev-API probe; the stack authored
  this VM test when its own module had no `location` ref, so its sandbox stubbed only `document`.
  A browser always provides `location`. **Fix:** added a neutral `location` stub to the sandbox
  (harness gap, not a product bug). → commit `b356b7b`.

### Backend — `pytest` (199 files, SQLite harness with PG-type shims): **4210 passed, 0 failed, 61 skipped**

The first full run was **4207 passed / 3 failed**. All 3 failures were one real integration
defect, now fixed (→ commit `49be47a`):

- **Defect:** `flight_fare_calendar_service.capability()` called `supplier.duffel_available()`,
  but main removed Duffel in PR #76 — `flight_supplier_service` exposes only
  `active_provider()` / `tbo_available()`. The app **imports** fine (the attribute is read only
  when the endpoint is *called*), so the `/api/customer/flights/fare-calendar` route would have
  raised `AttributeError → HTTP 500` in production. **This was a latent 500, caught only by the
  test run — not by import or conflict markers.**
- **Fix:** gate on `supplier.tbo_available()` alone (TBO is the sole live supplier; demo stays
  gated with the honest message). The three tests moved off the removed `duffel_available` onto
  the TBO model — same demo-gated / live-supported behaviour. 13/13 fare-calendar + 31/31
  special_fares now pass.

61 skipped are the suite's own environment/opt-in skips (unchanged from baseline behaviour).

---

## 6. Integration points verified

| Point | Evidence |
|---|---|
| Full app constructs | `from app.main import app` → **650 routes**, clean import |
| Flights (TBO/demo supplier) | route family present; fare-calendar fixed & tested |
| Hotel search + booking | `/api/customer/hotels…` present; migrations + tests pass |
| Suppliers / fare-calendar | both `/suppliers` (main) and `/flights/fare-calendar` (stack) wired |
| RBAC | unioned grant list compiles; permission-matrix tests pass |
| Refund maker-checker | backend refund tests pass; `customer_refund_attempts` columns applied |
| GST (flight + hotel) | `0104` + `0117_hotel_booking_gst` applied; GST tests pass |
| Flight products (price lock / drop / zero-cancel / fares / alerts) | migrations `0106`–`0115` applied; routes present; tests pass |
| Advertisements | `/api/admin/ad-banners` + `/api/customer/ad-banners` (11 routes); nav entry present |
| Loyalty / experiences / videos / travel-tips | tables + routes present |

---

## 7. Known gaps & follow-ups (for the approval decision)

1. **Admin nav — price-drop-claims & reschedules (RESOLVED, commit `a04e344`).** Both desks now
   have a B2C sidebar entry, placed right after **Cancellations & Refunds** so the three
   booking-lifecycle desks sit together, within main's existing IA (no restructuring). Added as
   plain `.nav-item` links (icons from the inline-SVG vocabulary); `admin.js` gained the
   `b2c-price-drop-claims` section title + a `loadSection` dispatch (`return pdcWire()`), while
   `b2c-reschedules` was already wired. **No client-side permission gate** — the portal's
   documented convention is server-enforced refusal (reschedules: `require_b2c_access` +
   `customer.view`; price-drop-claims: `require_b2c_access` + `refund.view`/`execute`/`authorize`,
   the maker-checker model), matching the `b2c-refunds` sibling. Verified: each link renders once
   (no dupes), routes to its existing section, switches section + sets the page title on click,
   and inherits the responsive off-canvas sidebar — confirmed live at 375px via the hamburger
   drawer. Tests: frontend **153/153**; backend reschedules + price-drop desks **88 passed**,
   including the reschedules authorized-vs-403 RBAC test (`test_rbac_permissioned_admin_allowed_others_denied`).
   Because the change is frontend-only (no backend code touched), the full 199-file backend
   suite — already green at 4210/0/61 earlier in Phase 2 — was not re-run; the relevant desk
   tests were.
2. **Cosmetic stale label.** `special_fares_service.py` keeps a `"duffel"` key in its static
   capability map (all categories "unsupported"). No attribute access, tests pass — harmless,
   but a candidate to drop for tidiness.
3. **Line endings.** The resolver wrote LF; git warns it will normalise to CRLF per
   `.gitattributes`. Cosmetic; content is correct.

---

## 8. Strict boundaries respected

Not done (as instructed — awaiting approval): **no push, no PR, no merge into `main`, no
production deploy, no production DB access, no destructive DB operation, no changes to the
original feature branches, no cleanup/deletion of other worktrees.** All work is local
commits on `integration/hotel-platform-main-0109` inside the isolated worktree. The disposable
PostgreSQL container was removed after validation.

## 9. Recommended next steps (on approval)

1. ~~Decide the admin-nav placement for Price Drop Claims & Reschedules~~ — **done** (commit
   `a04e344`); nothing further needed here.
2. Open a PR from `integration/hotel-platform-main-0109` → `main` for review.
3. On merge, production deploy applies exactly one new migration (`0127`, a no-op merge) plus
   the stack's `0105_hotel_*`…`0126` on top of prod's current `0109`; the fail-closed `0107`
   guard protects any existing price-drop data on rollback.
