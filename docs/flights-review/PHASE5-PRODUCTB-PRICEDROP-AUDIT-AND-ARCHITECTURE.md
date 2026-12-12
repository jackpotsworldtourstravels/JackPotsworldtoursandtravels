# Price Drop Protection (Product B) — Audit & Architecture

Phase 5, Product B. Branch `claude/flights-audit-ui-330cac` (unchanged — no
commit/push/PR/deploy). **This is the audit + architecture deliverable; no
implementation code was written for it yet.** Products C–E not started.

Honest framing (inherited from Product A): Price Drop Protection is an **optional,
paid, capped cash-benefit** product. It is **not** an unlimited refund and **not**
a guaranteed price reduction. Under the default **demo** supplier no real money
moves and **no monitoring runs** — a price drop can only ever be detected from a
real live supplier search, never fabricated.

---

## 0. Preservation check (pre-work state)

Verified present and untouched on `claude/flights-audit-ui-330cac`:
- Phase 2 (`0ad15fe` My Trips + GST), Phase 3A (`12bac25` cancellation+refund),
  Phase 3B (`940088c` rescheduling) — committed above merge-base `6052062`.
- Phase 5 shared foundation (`flight_products_service`, `FlightProductConfig`,
  `b2c.flight_products.*` scopes), Product A (`price_lock_service`,
  `CustomerPriceLock`, `admin_flight_products`), migration `0106`, and all review
  docs — present (24 modified tracked + 25 untracked files). Nothing will be
  reset, stashed, cleaned, committed or switched by Product B work.

---

## 1. Infrastructure audit — what exists, and the reuse contract

**Rule: do not duplicate payment, refund, notification or configuration
infrastructure.** Each row below names the existing component and how Product B
consumes it.

| Area | Existing component (file) | Product B reuses it by… |
|---|---|---|
| Product config (on/off + settings) | `FlightProductConfig` row + `flight_products_service` (`get_config`/`set_config`/`capability`/`mode`) — product code **`price_drop`** already in `PRODUCTS`, label "Price Drop Protection", **not** in `IMPLEMENTED` | Adding `price_drop` to `IMPLEMENTED`; storing all tunables in its `settings` JSON. **No new config table.** |
| Demo/live capability gate | `flight_products_service.mode()` = live only when `active_provider()≠demo` AND `supplier_guard.live_payments_environment()` | Same `capability()` contract gates offer, purchase, monitoring and payout. |
| Flight booking records + fare | `CustomerBooking` (base_fare/taxes/…/total_amount, currency, cabin_class, journey_type, route, travel_date, stops, is_international, supplier_*) + `CustomerBookingSegment` | Eligibility + the **stored original fare** (the comparison baseline) read from here, server-side. |
| Captured payment (benefit ceiling) | `CustomerBookingPayment` (status `captured` is the only success; amount, provider, provider_payment_id) | Benefit can never exceed the eligible **captured** amount; payout refunds against this row. |
| Booking addons | `CustomerBookingAddon` + `CustomerAddonType {baggage,meal,service}` | **Not used** — Product A set the precedent of a dedicated product table, not an addon row. Product B follows suit (a protection is not a fare add-on line). |
| Refund maker-checker (money out) | `customer_refund_service` + `CustomerRefundAttempt` (`initiate_refund`→maker, authorize→checker; amount_minor; `remaining_refundable_minor` = captured − succeeded − processing; in-flight unique index; idempotency) | **The only payout path.** A checker-approved claim creates a `CustomerRefundAttempt` against the original booking's captured payment. **No second refund executor.** See §10 for the anchor decision. |
| Payment reconciliation | `customer_reconciliation_service` (`list_for_reconciliation`, `verify_payment`) + `b2c.refunds.reconcile` | Claim payouts appear as refund attempts → already reconcilable; no new reconciliation surface. |
| Notification outbox | `CustomerNotification` (in-app, always kept), `CustomerBookingNotification` (email/SMS outbox, idempotent per `(ref,channel)`), `CustomerNotificationPreferences` (opt-ins) | Claim/drop events enqueue here; the per-ref unique index prevents duplicate sends. **No new outbox.** |
| Supplier availability + revalidation | `flight_supplier_service` (`active_provider`, `search_flights`, `revalidate_offer`, `duffel_available`/`tbo_available`) | Monitoring re-prices via `search_flights`; demo returns no comparable board, so demo never yields a drop. |
| Fare calendar | `flight_fare_calendar_service` (`capability()` live-supplier-gated, `TTLCache`, per-date independent search, never invents a price/saving) | **Direct precedent for the monitoring pass** — same capability gate, rate-limit cache, and never-fabricate rule. |
| Admin RBAC | `rbac.py` — `b2c.flight_products.view`/`.manage` (config + desks); `b2c.refunds.view`/`.execute`/`.authorize`/`.reconcile` (payout maker-checker) | Reuse verbatim — **no new scopes** (super-admin short-circuits; `b2c.*` absent from role defaults by design). |
| Admin audit | `customer_admin_audit_service.record_in_session` / `list_entries` → `CustomerAdminAuditLog` | Every Product B config/claim write records a B2C admin-audit row atomically, as `admin_flight_products` already does. |
| Admin desk pattern | `admin_flight_products.py` (prefix `/api/admin`, config PUT + read-only holds/audit desks) | Product B adds analogous read-only desks + claim actions on the **same** router/prefix. |
| Customer API pattern | `customer_bookings.py` price-lock endpoints + `price_lock_service` | Product B mirrors the service+router shape (quote/purchase/list/get/claim). |
| Product A service template | `price_lock_service` (config-driven settings, `capability`, date-stamped sequence ref, `FOR UPDATE` row lock, idempotency key, derived lifecycle, minor-units, refund delegated) | Copy the shape for `price_drop_service`. |

**Net new infrastructure Product B must add:** two tables (protection + claim), one
monitoring-run log table, migration `0107`, one service module, customer + admin
API routes, one additive generalisation of the refund anchor (§10), and UI. It
adds **no** new config system, refund executor, notification outbox, reconciliation
surface, or RBAC scope.

---

## 2. Product behaviour (customer-facing, transparent)

An optional purchase attached to an **eligible flight booking**. Before buying the
customer sees, from server-authoritative copy (one `terms()` source, as Product A
does): **protection price**; **what is covered** (a qualifying drop on the *same
equivalent fare*); **how drops are calculated** (§4, plain language); **monitoring
period**; **maximum benefit** (cap); **exclusions**; **claim process**; **full
T&Cs** with a `terms_version` snapshot stored on purchase.

Hard rules: never advertise "unlimited refund" or "guaranteed lower price";
protection is **opt-in, never preselected**; every surface shows the demo banner in
demo mode ("no real payment / monitoring is a demonstration").

---

## 3. Price-drop comparison methodology (server-side, equivalence-strict)

A drop counts **only** when a later live search returns a **materially equivalent**
fare that is cheaper. Equivalence keys (all must match the stored baseline):
same **route** (origin+destination, per segment for multi-city), same **travel
date(s)**, same **trip type**, same **passenger count** (adults/children/infants),
same **cabin**, **comparable fare conditions**, **comparable baggage & cancellation
conditions**, and compared on **total incl. taxes & mandatory fees** (minor units).

- Stored at purchase: the **original booking fare** (baseline, minor units, with the
  equivalence key) as immutable evidence.
- Stored at each detection: the **comparison evidence** (the supplier offer that was
  cheaper — its id, price breakdown, fare/baggage/cancellation descriptors, and the
  equivalence key it matched), so every claim is auditable and no benefit rests on a
  non-equivalent or cheaper-but-different fare.
- **Never** compare across different cabins/fares, and never use a cheaper
  non-equivalent fare to compute a benefit. A supplier result that cannot be proven
  equivalent is discarded, not "best-effort" matched.

---

## 4. Benefit calculation (configurable, capped, never exceeds captured)

Config (in `flight_product_configs['price_drop'].settings`, minor units where money):
`premium_minor`, `currency`, `min_qualifying_drop_minor` **or**
`min_qualifying_drop_pct`, `benefit_type ∈ {percentage, fixed}`,
`benefit_pct`/`benefit_fixed_minor`, `max_benefit_minor` (hard cap),
`monitoring_days`, `min_booking_value_minor`, `eligible_cabins`/`eligible_fare_types`,
`exclusions`, `premium_refundable_on_no_claim` (default false).

Benefit = `min(configured_benefit(drop), max_benefit_minor, eligible_captured_minor)`
where `eligible_captured_minor = remaining_refundable_minor(original booking payment)`.
A drop below `min_qualifying_drop` yields **no** benefit. **The actual payout can
never exceed the configured cap or the eligible captured amount** — enforced
server-side and again by the refund service's `remaining_refundable_minor`.

Payout model: **cash benefit via the existing `CustomerRefundAttempt` maker-checker**
(§10). **No second refund-execution system. No real refund is initiated in
development** (demo claims settle as `demo` and create no live refund).

---

## 5. Monitoring architecture (callable, not a daemon)

There is no always-on scheduler on this platform (confirmed: Product A expiry and
the fare calendar are both on-demand). Monitoring is an **idempotent, rate-limited,
capability-gated callable pass**, modelled on `flight_fare_calendar_service`:

- **Disabled by default**; runs only when `price_drop` is enabled **and**
  `capability.mode == 'live'` (a live, date-capable supplier is configured). In demo
  it is a no-op that records "skipped: demo".
- **Rate-limited / not per-request**: a TTL + a per-protection `last_checked_at` and
  `next_check_at` cap supplier fan-out; one pass batches due protections, never one
  supplier call per customer request.
- **Partial-failure tolerant**: each protection is independent; a supplier error on
  one is recorded and retried next pass, not fatal to the batch.
- **Records every attempt**: a `customer_price_drop_monitor_runs` row per pass
  (started/finished, counts, per-protection result) for the admin "monitoring
  history / failed jobs" view and for reconciliation/retry.
- **Prevents duplicate claims & notifications**: a partial-unique index allows at
  most one open claim per protection; notifications go through the idempotent outbox.
- **Never fabricates**: a drop is recorded only from a real equivalent supplier
  offer. With no live supplier, monitoring stays disabled and no events are created.
- **Invocation**: a capability-gated admin endpoint (`b2c.flight_products.manage`)
  triggers a pass now; production wires an external cron to that endpoint. (No new
  scheduler is introduced.)

---

## 6. Customer interface (black / metallic-gold / cream)

Touchpoints, all opt-in and transparent, reusing the Product A component shape and
the existing design tokens: **eligible flight results** (offer chip), **booking
review** (optional add, not preselected), **My Trips** (protection status +
monitoring period + re-check), **protection detail** (coverage, cap, exclusions,
T&Cs), **claim status & history** (detected drop, evidence summary, benefit, payout
state). Auth-gated bootstrap like the price-lock panel; honest demo labelling.

---

## 7. Admin interface (reuse RBAC, audit, refund maker-checker)

On the existing `admin_flight_products` desk / `/api/admin` router:
- **Config** (`b2c.flight_products.manage`): enable/disable, premium pricing,
  eligibility rules, min qualifying drop, max benefit, monitoring interval,
  exclusions — all via the generic `PUT /flight-products/price_drop` + settings.
- **Read-only desks** (`b2c.flight_products.view`): protections, detected drops,
  **monitoring history + failed jobs**, claims with customer/booking references and
  **audit history**.
- **Claims** approve/reject → the payout rides the existing **`b2c.refunds.*`
  maker-checker** (`execute`=maker, `authorize`=checker, `reconcile`), not a new
  control. Every config/claim write records a `CustomerAdminAuditLog` row atomically.

---

## 8. Database & API design (additive; migration `0107`, down_revision `0106`)

Money in **minor-unit integers**; ownership, concurrency (`FOR UPDATE`) and
server-side eligibility enforced in the service, mirroring Product A. `__table_args__`
mirror the migration so the SQLite test schema enforces the same rules.

**New tables:**
1. `customer_price_drop_protections` — the purchased protection. Columns mirror
   `CustomerPriceLock` (ref, customer FK CASCADE, booking_ref link, equivalence-key
   snapshot, `original_fare_minor`, currency, `premium_minor`, `premium_mode`
   demo/live, `premium_status`, idempotency_key, `status`
   {pending_payment,active,expired,claimed,cancelled}, `monitoring_from`/`_until`,
   `last_checked_at`/`next_check_at`, `terms_version`, timestamps). Partial-unique:
   one active protection per booking; unique premium idempotency key; CHECK
   vocabularies + money `>= 0`.
2. `customer_price_drop_claims` — one detected/claimed drop. (protection FK, claim_ref
   unique, `detected_at`, `comparison_evidence` JSONB, `observed_fare_minor`,
   `drop_minor`, `benefit_minor`, `benefit_mode` demo/live, `status`
   {detected,approved,rejected,paid,failed}, `refund_attempt_link` (§10),
   `decided_by`-via-audit, timestamps). Partial-unique: at most one **open** claim per
   protection.
3. `customer_price_drop_monitor_runs` — the monitoring-pass log (started/finished,
   mode, counts, per-protection JSONB results, error summary).

**APIs (additive):**
- Customer: `GET /api/customer/flight-products/price-drop/quote`,
  `POST …/protections` (purchase, idempotent), `GET …/protections`,
  `GET …/protections/{ref}`, `POST …/protections/{ref}/cancel`,
  `GET …/claims` / `GET …/claims/{ref}`. Ownership-scoped.
- Admin (on `/api/admin`): reuse `PUT /flight-products/price_drop`;
  `GET /flight-products/price-drop/protections`, `/claims`, `/monitor-runs`;
  `POST /flight-products/price-drop/monitor/run` (capability-gated);
  claim approve/reject → existing refund maker-checker endpoints.

**State transitions:** protection `pending_payment → active → (claimed | expired |
cancelled)`; claim `detected → approved → paid` (or `rejected`, or `failed`→retry).
**Idempotency:** purchase by `idempotency_key` + one-active-per-booking index;
monitoring by `next_check_at` gating + one-open-claim index; payout by the refund
service's existing in-flight unique index and idempotency key.

---

## 10. Decision: routing the cash benefit through the refund maker-checker

`customer_refund_service.initiate_refund(db, cancellation_ref, actor, …)` is keyed on
`cancellation_ref` (NOT NULL FK → `customer_cancellation_requests`) and resolves the
payment from that cancellation. A price-drop claim is **not** a cancellation, so it
cannot borrow a `cancellation_ref` without misrepresenting itself.

- **Option A (rejected):** create a `CustomerCancellationRequest` to anchor the
  payout. Rejected — it pollutes the cancellation desk and mislabels a claim as a
  cancellation (dishonest, and `product` CHECK is flight/hotel/package).
- **Option B (rejected):** a second refund executor for claims. Explicitly forbidden
  ("do not create another refund execution system").
- **Option C (recommended):** **additively generalise the refund anchor.** Migration
  `0107` makes `customer_refund_attempts.cancellation_ref` **nullable** and adds a
  `source_type` discriminator (`'cancellation'` default | `'price_drop_claim'`) plus a
  `source_ref`. A thin sibling entry point `initiate_benefit_refund(db, claim_ref, …)`
  reuses **all** of the existing machinery — `remaining_refundable_minor`, the
  in-flight unique guard, attempt numbering, maker-checker approval, provider
  execution, reconciliation — resolving the payment from the **claim's original
  booking** instead of a cancellation. One executor, one attempt table, one audit
  trail; only the anchor resolution is extended.

**Risk & gate:** Option C touches the audited refund core, so it requires re-running
the full refund suite (`test_customer_refunds*`) plus new benefit-refund tests, and
the existing in-flight/one-refund indexes must be re-expressed to key on the payment
row (already their basis) so a cancellation refund and a claim refund on the *same*
payment still cannot double-pay. This is the one place Product B is not purely
additive-by-new-table; it is flagged for explicit sign-off before implementation.

---

## 11. Test plan (no real payments / supplier bookings / refunds)

Eligible vs ineligible bookings; equivalent vs non-equivalent fares (the core
correctness gate); drop calculations; benefit cap + `min_qualifying_drop`; benefit ≤
eligible captured; duplicate claims (one-open-claim index); concurrent claims
(`FOR UPDATE`); captured-payment ceiling; refund approval (maker-checker, and the
Option-C anchor); supplier unavailable (monitoring records + retries, no fabrication);
monitoring retries + partial failure; duplicate notifications (idempotent outbox);
RBAC (403/200 on `flight_products.*` and `refunds.*`); customer ownership scoping;
demo/live separation (demo never pays, never monitors); **Phase 2–4 regression**;
**Product A regression** (the 49-test group must stay green). Service + HTTP + admin +
route-contract layers, mirroring Product A's coverage.

---

## 12. Implementation increments (small, sequenced — not started)

1. Migration `0107` (3 tables + additive refund-anchor generalisation) + model
   `__table_args__`; disposable-PG18 up/down verification.
2. `price_drop_service` — config/capability/quote/terms/purchase (idempotent,
   demo/live), ownership, derived expiry; service tests.
3. Comparison + benefit engine (equivalence-strict, capped) — pure, unit-tested.
4. Monitoring pass (capability-gated, rate-limited, idempotent, run-log) + admin
   trigger endpoint; supplier-unavailable + partial-failure tests.
5. Claim lifecycle + payout via `initiate_benefit_refund` (maker-checker) + audit;
   refund-suite regression.
6. Customer API + UI touchpoints (opt-in, transparent, design tokens).
7. Admin desks (protections/claims/monitor-runs) + route-contract test.
8. Full Phase 2–5 + Product A + Product B regression; final report.

Do **not** begin Product C.

---

## 13. Live dependencies & production limitations (carried)

1. **No live, date-capable supplier + gateway** → in demo, no premium is charged and
   **monitoring is disabled** (no drops can be detected). Live premium collection and
   real monitoring need Duffel/TBO + IP whitelist + a live gateway.
2. **Cash benefit is demo-only until live** — no real refund is initiated in
   development; the live payout path is gated by `capability.mode == 'live'`.
3. **No scheduler** — monitoring is a callable pass; production must wire an external
   cron to the trigger endpoint.
4. **Refund-anchor generalisation (§10 Option C)** requires explicit sign-off and a
   full refund-suite re-run before implementation.
5. Admin/customer surfaces to be click-through-verified once the authenticated stack
   is stood up (same limitation Product A carried).

Constraints honoured: no commit / push / merge / PR / deploy; no real payment,
booking, refund or supplier transaction; all existing work preserved; Product B
**not** implemented yet (audit + architecture only); Product C not started.
