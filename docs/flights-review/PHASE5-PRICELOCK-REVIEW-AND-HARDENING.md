# Price Lock (Product A) — Code Review & Hardening Pass

Branch: `claude/flights-audit-ui-330cac` (unchanged — no commit/push/PR/deploy).
Scope: Internal Price Hold only. Products B–E not started. All Phase 2–5 work
preserved; no worktree reset/stash/clean. No real payment/supplier transaction.

Honest framing inherited from the Phase 5 design: this is an **internal price
hold**, never a guaranteed fare lock. Under the default **demo** supplier no real
money moves; live fee collection and live revalidation remain documented external
dependencies (no live, date-capable supplier + gateway is wired).

---

## 1. Booking conversion & financial correctness

Code read end to end: `price_lock_service.py`, `flight_products_service.py`,
`customer_bookings.py` (price-lock endpoints), `models_customer.py`
(`CustomerPriceLock`, `FlightProductConfig`), migration `0106`.

| # | Requirement | Finding | Status after this pass |
|---|---|---|---|
| 1 | Lock fee collected before it can be credited (live) | In live mode `create` opens the hold as `status='pending_payment'`, `fee_status='pending'`; `convert` requires `status='held'`, so an uncollected fee can never be credited. There is no code path that moves a live lock to `held` (no gateway) — live conversion is simply unreachable, which is safe. | Held. Plus a new **explicit guard** (see below). |
| 2 | A demo fee cannot be treated as captured money | Demo holds carry `fee_mode='demo'`, `fee_provider='demo'`. The literal `fee_status='captured'` is used, but the real/demo discriminator is `fee_mode`. No reconciliation/revenue query counts fees yet; any future one MUST filter `fee_mode='live'`. | Documented caution (§6). No code counts demo fees as money today. |
| 3 | The same fee cannot be credited twice | `convert` flips `status='converted'` and `fee_status='credited'` and guards `status != 'held'`. **Risk:** two concurrent converts both read `held` (no row lock) → double booking + double credit. | **FIXED** — row lock + idempotent replay (see §2 / hardening). |
| 4 | No booking discount without an eligible fee | `convert` previously set `credited_minor = fee_minor` unconditionally. | **FIXED** — credit now applied **only when `fee_status='captured'`**; otherwise `credited_minor=0`, `net_payable=server_total`. |
| 5 | Final booking amount computed server-side | `convert` creates the booking through the existing `customer_booking_service.create_booking` and reads `booking.total_amount` server-side; `net_payable = server_total − credited`. The client's `price_minor` is only the *held* snapshot, never the charged amount. | Held (correct). |
| 6 | Fare revalidation immediately before conversion | `convert` calls `revalidate(...)` before creating the booking. | Held. **Limitation:** the live branch of `_default_revalidate` is a stub that always returns `changed=False` (no live supplier) — see §6. |
| 7 | Customer confirmation required on a fare change | `convert` raises `price_changed` (409) with the new amount unless `confirm_price_change=true`. Tested. | Held (correct). |
| 8 | Booking creation + lock conversion cannot leave inconsistent states | `create_booking` only `flush()`es; the router commits **once** at the end, so booking + lock transition are one transaction. | Held (atomic). |
| 9 | Failed conversion does not silently consume the fee | A `BookingError` propagates before the lock is mutated → full rollback, hold stays `held`, fee untouched. | Held (correct). |
| 10 | Payment retries / duplicate requests idempotent | `create` is idempotent by `idempotency_key` and by quote identity. `convert` was **not** idempotent (a retry after success returned 409). | **IMPROVED** — `convert` now returns the same booking on replay (no second booking, no second notification). |

### Transaction boundaries (as hardened)
- **create:** one transaction. Idempotency by `idempotency_key` (unique partial
  index) and by `(customer_id, quote_hash)` active-hold partial unique; an
  `IntegrityError` on a concurrent insert is caught and the live hold returned.
- **convert:** one transaction, now opened with a `SELECT … FOR UPDATE` on the
  hold row (`_lock_row`). Order: lock row → (idempotent replay if already
  converted) → settle-expiry → status gate → revalidate → create booking →
  credit (only if fee captured) → flush → **router commits once**.
- **cancel:** one transaction, now also `FOR UPDATE`; idempotent on an
  already-cancelled hold.
- **list/get:** settle-on-read may flip `held→expired` and commits only if a row
  changed.

---

## 2. Expiry & concurrency

Derived expiry (no daemon): `is_expired` + `settle_if_expired` + a callable
`sweep`, mirroring `booking_completion_service`. DB protection present in `0106`:
FK→customers (CASCADE), partial unique `uq_price_lock_one_active` on
`status='held'`, partial unique `uq_price_lock_idem` on non-null
`idempotency_key`, CHECK vocabularies for `status`/`fee_status`/`fee_mode`, CHECK
`fee_minor>=0`, `locked_price_minor>=0`.

| Scenario | Before | After hardening |
|---|---|---|
| Convert just before expiry | Works (status `held`, not yet expired). | Works. |
| Convert after expiry | `settle_if_expired` → 409 `expired`. | Works (unchanged). |
| **Two simultaneous conversions** | **Race:** both read `held` → two bookings, fee credited twice. Only an app-level status check, no DB lock. | **FIXED:** `FOR UPDATE` serializes; loser sees `converted` and returns the *same* booking (idempotent replay). One booking, one credit. |
| **Two simultaneous cancellations** | Both set `cancelled` (benign) but unsynchronized. | Serialized by `FOR UPDATE`; second is an idempotent no-op. |
| **Convert racing cancel** | Last-writer-wins on `status` → could book yet forfeit, or cancel yet have a booking. | Serialized: whichever commits first wins; the other sees the terminal status and is refused/replayed. |
| Duplicate create | Idempotent by key + quote hash; DB partial-unique backstop. | Unchanged (already correct). |
| Expired lock reuse | Expired hold has `status='expired'`; not matched by the active-hold query, cannot convert. | Unchanged (correct). |
| Multiple holds for the same quote | Collapsed to one `held` by the partial unique index (verified on PG — §5). | Unchanged (correct). |
| Concurrent admin config changes | `set_config` get-or-create + merge; two simultaneous *first* creates could collide on the PK (one 500). Row exists in practice → last-writer-wins merge (acceptable). | Documented minor (§6); low impact. |

**Database constraints now protect the lifecycle, not just application checks:**
the convert/cancel transitions hold a row lock (`FOR UPDATE`) in addition to the
status gate, matching the house pattern in `customer_refund_service`. On SQLite
(tests) `FOR UPDATE` is a harmless no-op.

---

## 3. Customer experience

Verified the real integration and completed the achievable, honest parts.

**Found & fixed — authentication bug (blocker):** the customer component
authenticated via `window.getCustomerToken`, which is **defined nowhere** in the
frontend. Every price-lock call therefore went out unauthenticated → the
endpoints (which require a customer session) refused them → `mount()` caught the
error and painted nothing. **The offer would never have appeared on the live
flights page.** Fixed to use the real accessor (`getCustomerSession()/
getCustomerAuth().access`, auth.js), with the old name kept as a fallback.

| Requirement | Status |
|---|---|
| See fee + terms before holding | ✅ `renderOffer` shows fee, duration and the honest terms. |
| Expiry clearly displayed | ✅ held card shows "held until …". |
| Customer can revalidate | ✅ **Added** a "Re-check price" action (calls `/revalidate`) on held cards + My Trips. |
| Price changes clearly displayed | ✅ **Added** an inline banner: "was ₹X, now ₹Y". |
| Customer must confirm a changed price | ✅ Backend enforces (`price_changed` 409 unless confirmed); UI shows the change and routes conversion through confirmation. |
| Conversion success/failure understandable | ◐ Partial — see limitation below. |
| Expired/cancelled holds cannot be converted | ✅ UI hides actions off a non-held card; backend refuses regardless. |
| My Trips held-price experience | ✅ **Added** a "Held prices" panel (list + re-check + release), shown only when the customer has holds; auth-gated bootstrap. |

**Remaining customer-experience limitation (documented, not shipped
half-done):** one-click **conversion to a booking** needs the normal
passenger/contact step (`BookingCreate` requires `flight` + `passengers`, which a
hold does not carry). "Book now" therefore re-checks the price and hands off to
the booking flow (`/flights?hold=…`); wiring the final booking submission to call
`/convert` (so the fee is actually credited at checkout) is a booking-flow change
intentionally left for a dedicated increment rather than faked here. Until then,
holds are fully **viewable, re-checkable, and releasable** by customers.

---

## 4. Admin portal

The JSON-only admin API was not a finished interface. Built a **visual desk**
reusing the existing admin SPA (no parallel system): a new
`data-section="b2c-flight-products"` → `initB2CFlightProducts()` in
`admin-b2c-flight-products.js`, loaded after `admin.js` and reusing its
`API_BASE`/`authHeaders`/`escapeHtml`/`fmtDateTime`/`rowsSkeleton`/`showToast`/
`hasPerm`, exactly like `admin-b2c-reschedules.js`.

Delivers every item asked for:
- **Enable/disable** Internal Price Hold; **fixed fee**; **hold duration**;
  **currency**; **expiry policy** (forfeit vs refund on expiry); **eligible fare
  types/routes** (recorded in settings for live activation, honestly labelled as
  not yet enforced in demo). Generated **customer terms** shown read-only.
- **Holds desk:** Active / Converted / Cancelled / Expired buckets (derived
  expiry matches the customer view), with **search** (hold ref, booking ref,
  customer) and **counts** per bucket.
- **Hold detail** drawer: full hold + **customer reference** + the customer
  **activity trail** that mentions the hold.
- **Config change history** (append-only admin audit).

**RBAC & audit reused, not forked:** reads require `b2c.flight_products.view`,
writes `b2c.flight_products.manage` (new codes, absent from role defaults like the
rest of `b2c.*`; super-admin short-circuits). Each config write records a B2C
admin-audit row atomically. **No money action** lives on this desk — a fee refund
rides the existing `b2c.refunds.*` maker-checker.

New read-only backend endpoints added to `admin_flight_products.py` (the JSON API
had no holds/audit reads): `GET …/price-lock/holds`, `GET …/price-lock/holds/{ref}`,
`GET …/config-audit`. Read-only: they derive expiry for display and never settle a
row.

**Verification:** backend endpoints are covered by HTTP tests (RBAC 403/200,
bucket counts, derived-status filter, search, detail + audit, config-audit). A
full authenticated click-through of the rendered page was **not** performed in
this environment (it requires standing up the whole authenticated admin portal +
seeded DB); the JS is syntax-clean and follows the proven section pattern.

---

## 5. PostgreSQL migration 0106 (disposable DB) — PASS

Verified 2026-11-27 on a disposable PostgreSQL **18.4** cluster (prod runs 18.3).

**Docker note.** The `postgres:18-alpine` route was abandoned: the local Docker
Desktop daemon wedged during the image pull — `docker images` / `docker ps` hung
on bounded 25–30 s timeouts (the in-progress pull held the image-store lock).
After diagnosing with bounded waits, pivoted to the locally installed PostgreSQL
18.4 binaries (`C:\Program Files\PostgreSQL\18`) and `initdb`-ed a throw-away
cluster in a scratch directory on **127.0.0.1:55434** — a brand-new data dir,
**never** the shared 5432 server (`jackpots_v2`) and **never** prod RDS. The
cluster was stopped and discarded afterwards.

Sequence run against `jackpots_phase13_test` (owner `phase13_admin`):

1. **`alembic upgrade head`** — all 106 migrations `0001 → 0106` applied cleanly
   (exit 0); `alembic current` = `0106_flight_products_price_lock (head)`.
2. **Schema verified** (catalog read) — matches migration `0106` exactly:
   - Tables `flight_product_configs`, `customer_price_locks`; sequence
     `seq_price_lock_number` present.
   - `flight_product_configs`: PK `product_code`; `enabled` NOT NULL default
     `false`; **`settings` JSONB** nullable; `created_at`/`updated_at` timestamptz
     NOT NULL default `now()`.
   - `customer_price_locks`: PK `price_lock_id` (bigint, sequence default);
     **FK `customer_id → customers.customer_id ON DELETE CASCADE`**; UNIQUE
     `uq_price_lock_ref (lock_ref)`; five CHECKs — `ck_price_lock_fee_nonneg`
     (`fee_minor>=0`), `ck_price_lock_price_nonneg` (`locked_price_minor>=0`),
     and `ck_price_lock_status` / `ck_price_lock_fee_status` /
     `ck_price_lock_fee_mode` (vocabularies); server defaults
     `journey_type='one_way'`, `adults=1`, `children=0`, `infants=0`,
     `currency='INR'`, `fee_minor=0`, `fee_mode='demo'`, `fee_status='pending'`,
     `status='held'`, `locked_at=now()`.
   - Indexes: `ix_price_lock_customer (customer_id)`; **partial unique**
     `uq_price_lock_idem (customer_id, idempotency_key) WHERE idempotency_key IS
     NOT NULL`; **partial unique** `uq_price_lock_one_active (customer_id,
     quote_hash) WHERE status = 'held'`. Both partial predicates preserved on PG.
3. **`alembic downgrade 0105_customer_reschedules`** — clean (exit 0). Both tables
   and the sequence dropped; `alembic_version = 0105_customer_reschedules`.
4. **`alembic upgrade 0106…`** (re-upgrade) — clean (exit 0). Both tables back,
   sequence back, 5 indexes on `customer_price_locks`; `alembic_version = 0106`.

Migration `0106` is **additive, reversible and idempotent** on PostgreSQL 18.

Reproduce (the CI `postgres-migrations` job, or any disposable PG18):
```
export DATABASE_URL="postgresql+psycopg2://<user>:<pw>@127.0.0.1:<port>/<db>"
cd backend && python -m alembic upgrade head \
  && python -m alembic downgrade 0105_customer_reschedules \
  && python -m alembic upgrade 0106_flight_products_price_lock
```

---

## 6. Full regression — PASS (0 failures attributable to Phase 2–5)

All runs 2026-11-27; isolated test-DB guard armed (`mode=isolated`, 0 blocked
real-connection attempts).

| Suite | Result |
|---|---|
| **Backend** (`backend/tests`, 143 files, SQLite-isolated) | **3199 passed, 33 skipped, 0 failed, 0 errors** (41 deprecation warnings), 1055 s |
| **Price Lock group** (service + HTTP + admin RBAC + holds desk + config-audit + concurrency + route-contract) | **49 passed, 0 failed** |
| **Web frontend** (`frontend/tests`, `node --test`, 32 files) | **32 passed, 0 failed** |
| **Mobile-app** (`mobile-app`, jest, 65 suites / 862 tests) | 856 passed, **6 failed** — all pre-existing / environmental (see below) |

**Price Lock group detail (49).** 27 service (`test_flight_price_lock.py` —
availability/quote, idempotency by key + quote, derived expiry + settle + sweep,
convert/revalidate/confirm-on-change, **two-concurrent-converts → one booking**,
fee-credit-only-when-captured, cancel idempotent/forfeit); 13 HTTP + admin-RBAC +
holds-desk + config-audit (`test_flight_price_lock_http.py`); 9 route-contract
(`test_admin_frontend_contract.py`, including
`test_every_frontend_admin_call_has_a_backend_route` — the previously-failing
check, green after the route-contract fix).

**Mobile-app 6 failures — baseline comparison (base = merge-base `6052062`).**
`mobile-app/` is **byte-identical to base** (no committed or working-tree change).
The 5 failing suites were re-run on a fresh base-`6052062` worktree:
- **4 web↔mobile parity assertions** — `info-links.parity` (footer Legal 7-vs-6),
  `home-structure.parity` (footer labels), `gaming.parity` (enquiry wording) —
  **fail identically on base** → genuinely **pre-existing** drift between the
  mobile app and the live web footer/wording. Their sources (`site-footer.js`,
  `gaming-enquiry.js`) are unchanged by Phase 2–5; `gaming-packages.html` differs
  only by a `booking.css?v=` cache-bust token, irrelevant to the asserted text.
- **2 screen render timeouts** — `screens/wishlist`, `screens/flights` (20 s
  limit, with a jest worker-leak warning) — **passed on base** under lighter load
  → **environmental/flaky**, not a code regression (screen code byte-identical to
  base; the HEAD run was under heavy machine load: a wedged Docker pull + a live PG
  cluster + concurrent suites).

**No mobile-app file was modified to make tests pass.** Net Phase 2–5 regressions
in mobile-app: **0**.

## 7. Git diff & work preservation

Branch `claude/flights-audit-ui-330cac`. This verification pass performed no
commit / stash / reset / clean / push — the **only** file it edited is this review
document.

- **Committed above merge-base `6052062`** — 3 commits: Phase 2 (`0ad15fe`, My
  Trips detail + GST-on-Review), Phase 3A (`12bac25`, cancellation + refund
  visibility), Phase 3B (`940088c`, flight rescheduling, demo).
- **Working tree** — 24 tracked files modified (**+985 / −38**) and 25 new
  untracked files, including `price_lock_service.py`, `flight_products_service.py`,
  `admin_flight_products.py`, migration `0106`, `customer_invoice_service.py`,
  `flight_fare_calendar_service.py`, the Price-Hold / fare-calendar / admin JS +
  CSS and their tests, and both Phase 5 review docs.
- **Preservation check** — all Phase 2–5 work present and intact; nothing lost or
  overwritten.

---

## Remaining limitations (to go live)

1. **No live, date-capable supplier + gateway.** Live fee collection
   (`pending_payment → held`) and real revalidation are not wired; the live
   branch of `_default_revalidate` is a stub returning `changed=False`. Price Lock
   is demo-only until a live supplier (Duffel/TBO + IP whitelist) and a gateway
   are configured. Live conversion is currently unreachable **by design** (safe).
2. **Fee credit is recorded on the hold, not yet applied to the booking's
   payable amount.** `net_payable_minor` is returned for display and
   `credited_minor` is stamped on the hold, but the booking's own charge is not
   reduced. Harmless in demo (no real payment); before live, the credit must be
   applied as a booking-level adjustment so the customer actually pays
   `total − fee`.
3. **One-click convert-to-booking UI** not shipped (needs the passenger step —
   §3).
4. **Demo fee uses `fee_status='captured'`;** any future revenue/reconciliation
   query must filter `fee_mode='live'`.
5. **Concurrent first-time admin config create** could 500 on a PK collision
   (vanishingly rare; the row normally exists). Low impact.
6. **No scheduler:** expiry is derived-on-read + a callable `sweep`; production
   needs an external cron to invoke the sweep for housekeeping (functionally
   optional — reads already settle).
7. Admin page + My Trips panel **not** click-through-verified in a live browser
   here (auth-stack setup cost); logic is unit/integration-tested.

---

## Verdict — GO for Product B development (Price Lock not yet production-ready)

**Decision: GO** — begin Product B development on top of this Price Lock
(Product A) foundation. Two separate judgements:

- **Approval to begin Product B development — YES.** The shared Phase 5 base
  (service registry, admin product on/off config, new RBAC scopes) and Product A
  are verified green: backend **3199 passed / 0 failed**, Price Lock group **49
  passed**, web frontend **32 passed**, migration `0106` **reversible on PG18**,
  and the entire Phase 2–5 change set preserved. The mobile-app failures are
  pre-existing / environmental and unrelated. Nothing here blocks building the
  next product.
- **Production readiness of Price Lock — NO (demo-only).** Product A must not be
  advertised or charged for in production until the live-integration gaps below
  close. It is safe today precisely because live conversion is unreachable by
  design.

**Remaining live-integration limitations (must close before Price Lock goes
live):**
1. **No live, date-capable supplier + payment gateway** — live fee collection
   (`pending_payment → held`) and real revalidation are not wired; the live
   `_default_revalidate` branch is a stub returning `changed=False`. Demo-only;
   live conversion unreachable by design (safe).
2. **Fee credit recorded on the hold, not applied to the booking charge** —
   `credited_minor` / `net_payable_minor` are stamped for display; before live the
   credit must become a booking-level adjustment so the customer pays `total − fee`.
3. **One-click convert-to-booking UI not shipped** — needs the passenger/contact
   step; "Book now" currently re-checks price and hands off to the booking flow.
4. **Demo fee uses `fee_status='captured'`** — any revenue/reconciliation query
   must filter `fee_mode='live'`.
5. **Concurrent first-time admin config create** could 500 on a PK collision
   (rare; the row normally exists). Low impact.
6. **No sweep scheduler** — expiry is derived-on-read + a callable `sweep`;
   production wants an external cron (functionally optional; reads already settle).
7. **Admin desk + My Trips panel not click-through-verified** in a live browser
   here (auth-stack setup cost); logic is unit/integration-tested.

Constraints honoured this pass: no commit / push / merge / PR / deploy; no real
payment, booking, refund or supplier transaction; all existing work preserved.
