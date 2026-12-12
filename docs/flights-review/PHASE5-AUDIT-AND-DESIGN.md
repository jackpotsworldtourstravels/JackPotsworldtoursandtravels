# Flights — Phase 5: Additional Flight Products — Audit & Architecture Design

Status: **Design only. No code written yet.** This document is the reviewable
foundation requested by section 12 ("First complete the audit and implementation
design. Then implement in small increments, one product at a time.").

Products: **A** Price Lock · **B** Price Drop Protection · **C** Zero Cancellation
· **D** Special Fares · **E** Fare Alerts.

Worktree: `claude/flights-audit-ui-330cac` (unchanged — see §0). Migration head: `0105`.

---

## 0. Preservation & working-tree status

- Branch `claude/flights-audit-ui-330cac`, no switch. Git status at audit start:
  **22 modified, 12 untracked, 0 staged** — identical to the verified Phase 4 state.
- Phase 2/3/4 changes (committed `0ad15fe`/`12bac25`/`940088c` + the uncommitted
  Phase 4 delta) are **untouched**. This document is a new untracked file under
  `docs/` and changes no existing file.
- Nothing committed, pushed, merged, PR'd, or deployed. No real payment/booking/
  refund/supplier call will occur during Phase 5 development.

---

## 1. Infrastructure audit — what already exists (and must be reused, not duplicated)

### 1.1 Supplier gating & the honesty layer — THE central constraint
- `flight_supplier_service`: `active_provider()` → `demo` | `duffel` | `tbo`
  (default **demo**); `duffel_available()` / `tbo_available()` report whether a
  live, configured adapter exists; `search_flights()`, `revalidate_offer()`,
  `revalidate_offer_tbo()` are the only paths to real fares.
- `supplier_guard`: the money-honesty gate. `requires_live_supplier(booking)`,
  `assert_checkout_allowed`, `hold_if_unreserved`, `live_payments_environment()`,
  `assert_live_payment_allowed(booking, provider)` — **live HDFC payment is
  refused for a flight no live supplier stands behind** (`live_payment_demo_supplier`).
- Phase 4's fare calendar already models the correct pattern: `capability()`
  returns `supported:false` under demo with a fixed honest message, and the
  feature turns itself on only when `duffel_available() or tbo_available()`.

> **Design rule inherited:** every Phase 5 product that implies a real fare,
> guarantee, or payout is **gated behind live-supplier capability** and labelled
> honestly in demo. No product may claim a guarantee the supplier contract does
> not provide.

### 1.2 Payment capture & idempotency (`CustomerBookingPayment`, model + 0053/0062)
- `CustomerPaymentStatus`: `CAPTURED` is the *only* terminal success (no "paid").
- Idempotency already first-class: `idempotency_key` (unique per booking →
  one Pay Now), `provider_order_id` / `provider_payment_id` (unique per provider),
  `provider_status` stored verbatim, `paid_at` stamped only by the verified
  webhook path. Reuse this row + conventions for every Phase 5 charge (lock fee,
  protection premium).

### 1.3 Refund / cancellation maker-checker (`CustomerRefundAttempt`, 0094; `CustomerCancellationRequest`, 0089)
- `CustomerRefundAttempt` is "an attempt log, not a ledger, and the only place
  refunded money is counted." It already provides exactly what Phase 5 payouts
  need:
  - **Idempotency:** `uq_refund_attempt_idempotency (provider, idempotency_key)`,
    `uq_refund_attempt_number (cancellation_ref, attempt_number)`.
  - **One-in-flight guard:** partial unique index on `status IN ('pending','processing')`.
  - **Maker-checker:** `approval_required`, `initiated_by_user_id`,
    `approved_by_user_id`, `completed_by_user_id`, `approved_at`, `completed_at`.
  - Minor-unit integer money (`amount_minor`), polymorphic payment ref
    (`payment_table` + `payment_row_id`).
- RBAC codes already exist: `refund.view/execute/authorize/reconcile` and the
  B2C scopes `b2c.refunds.view/execute/authorize/reconcile`.
- Memory of prod reality: `refund.authorize` is held by no role by default and is
  granted by hand (maker vs checker users). **Phase 5 must not override or
  fork this process** — every product payout/refund rides the existing
  maker-checker, reusing `customer_refund_service`.

### 1.4 Coupons & discounts (`CustomerCoupon`, 0099)
- Already route/airline/usage-targeted: `airline` (IATA), `product_type`,
  `international_only`, `min_amount`, `usage_limit`/`times_used`, `valid_from/to`,
  `show_on_website`; validated in `customer_pricing_service.validate_coupon`.
- **Special Fares (D) is a *fare-category* concept, not a coupon** — but admin
  pricing deltas reuse `customer_markup_service`/`admin_pricing_service` shape.

### 1.5 Notifications & dedup
- `CustomerNotification` (in-app, always kept, written only when the event is
  true), `CustomerNotificationPreferences` (booking email/SMS ON, promo OFF —
  opt-in marketing), `CustomerBookingNotification` (outbox + delivery log, **one
  row per `(booking_ref, channel)` = the idempotency/dedup key**), composed via
  `notification_service` + `notification_templates`.
- **Fare Alerts (E)** reuse this outbox-with-dedup pattern to guarantee
  "duplicate notification prevention." Fare-alert mails are **promotional**
  category → respect `promo_email`/`promo_sms`; in-app alert always kept.

### 1.6 Background jobs — **there is NO always-on scheduler** (critical)
- `customer_payment_window`: expiry is **derived from `created_at` on every read**
  — "there is no sweep job." `booking_completion_service` exposes callable
  passes `sweep(db)` and `sweep_once_locked(db)` (row-locked for concurrency),
  invoked on demand / by an external trigger, not a daemon.
- **Consequence for Phase 5:**
  - **Expiry** (Price Lock, Fare Alert) = *derived on read* from timestamps. No
    daemon invents an `expired` row; a lock past its window simply reads as
    expired, and a callable `sweep_once_locked`-style pass does any needed
    reconciliation/cleanup when invoked.
  - **Monitoring** (Fare Alerts, Price Drop) genuinely needs periodic supplier
    polls. Since no scheduler exists **and** the default supplier is demo, both
    are built as **idempotent, rate-limited, capability-gated callable passes**
    (ops/cron-invokable endpoints) that are **disabled by default**. Never a
    per-request supplier hammer; never fabricated price movement.

### 1.7 RBAC (`app/auth/rbac.py`)
- B2C admin uses the **`b2c.*` scope namespace** via `require_scope`, checking
  **explicit per-user grants** (`users.permissions`), never role defaults;
  super-admin short-circuits. `B2C_SCOPES` is the provisioning set.
- Phase 5 adds new `b2c.*` scopes (see §3/§4); financial actions reuse the
  existing `b2c.refunds.*` maker-checker codes rather than minting parallel ones.

### 1.8 Audit logging
- Portal-wide `activity_service` + `CustomerAdminAuditLog` (0095, append-only,
  owner-proof trigger). B2C Base deliberately does **not** FK into `users`;
  actor is a plain user-id snapshot + the activity log carries the name.
  Every Phase 5 financial/admin action logs here.

### 1.9 Data-model conventions to follow
- Customer `Base` is isolated from `models_v2` (`users`); no cross-Base FKs.
- Money: `Numeric(12,2)` on booking/payment rows; **minor-unit integers** on
  refund attempts. PNR NULL until an airline issues it; never generated locally.
- Add-ons: `CustomerBookingAddon` (`addon_type` enum currently baggage/meal/
  service) — a reusable seam for per-booking priced extras.
- `__table_args__` in models mirror the migration so the SQLite test schema
  enforces the same constraints (tests run on SQLite; Postgres suite separate).

---

## 2. Cross-cutting design decisions

1. **Honesty by capability.** One helper, `flight_products_service.capability(product)`,
   derives each product's live/demo/disabled state from `supplier_guard` +
   per-product admin enable flag. UI and APIs render the honest state; no product
   claims a guarantee without live-supplier backing.
2. **Demo/live separation.** In demo, products are *purchasable as internal
   offers only where that is honest* (see per-product), and anything implying a
   real supplier guarantee or payout is shown as "pending activation." No live
   payment for a demo-supplier flight (existing `assert_live_payment_allowed`).
3. **Money moves only through existing rails.** Charges → `CustomerBookingPayment`
   + idempotency; payouts/refunds/credits → `customer_refund_service` +
   `CustomerRefundAttempt` maker-checker. No new money path.
4. **Idempotency & concurrency everywhere.** Every purchase, claim, and payout
   carries an idempotency key and a one-in-flight guard, mirroring 0094.
5. **Ownership.** Customer endpoints resolve the row by `(customer_id, ref)`;
   never trust a client-supplied price, eligibility, or another customer's ref.
6. **Admin enable flags default OFF / monitoring DISABLED**, so nothing goes live
   until the owner configures it with real supplier/partner backing.
7. **Server-authoritative pricing/eligibility.** Lock fees, premiums, benefits,
   and special-fare eligibility are computed server-side from admin config +
   revalidated supplier fares, never from the client.

---

## 3. Per-product design

For each: Existing · Missing · Reuse · DB · APIs · Customer UI · Admin UI ·
Business rules · Supplier/partner dependency · Tests.

### A. Price Lock  (honest label: **internal price-hold offer**, not a guaranteed fare lock)
- **Existing:** fare search/revalidation, payment capture + idempotency, add-on
  seam, booking conversion flow, notifications.
- **Missing:** a hold record, a lock fee charge, expiry/derivation, conversion-
  to-booking that re-quotes at lock time, admin config.
- **Honesty finding:** neither the demo board nor the configured adapters expose
  a contractual fare-hold/guarantee API. Therefore Price Lock is implemented as
  an **internal price-hold**: we hold the *quoted price we showed* for a
  duration, and at conversion we **revalidate**; if the live fare rose, the held
  price is honoured by the business (funded by the lock fee / admin policy) only
  where an admin has funded it — otherwise the customer is shown the new price
  and the lock fee handling follows the refundability rule below. **Never
  labelled "fare guaranteed."**
- **Reuse:** `CustomerBookingPayment` for the fee; `flight_supplier_service.revalidate_offer`
  at conversion; payment-window-style derived expiry; `customer_refund_service`
  for fee refunds.
- **DB (migration 0106):** `customer_price_locks` — `price_lock_id`, `lock_ref`,
  `customer_id`, quote snapshot (route, date, journey_type, cabin, pax, airline,
  flight_no, `locked_price_minor`, currency), `fee_minor`, `status`
  (`pending_payment|held|converted|expired|cancelled`), `locked_at`,
  `expires_at` (derived = locked_at + admin duration, stored for indexing/read),
  `payment_row_id` (lock-fee payment), `converted_booking_ref`,
  idempotency/one-active-per-quote guard (partial unique on
  `(customer_id, quote_hash)` where `status='held'`).
- **APIs:** `POST /api/customer/flights/price-lock/quote` (fee + duration, live-
  gated), `POST …/price-lock` (idempotent create → fee payment),
  `GET …/price-lock/{ref}`, `POST …/price-lock/{ref}/convert` (revalidate →
  booking), `POST …/price-lock/{ref}/cancel`. Expiry derived on read.
- **Customer UI:** an opt-in on **fare selection / booking review** ("Hold this
  price for N hours — ₹X"), with duration, fee, expiry, refundability and the
  honest "internal price-hold, not a guarantee" terms. A "Held prices" list in
  **My Trips**. No change to flight-results density.
- **Admin UI:** enable/disable, lock duration(s), fee rule, fee refundability
  policy, eligible fare types/routes, max concurrent locks.
- **Business rules:** eligibility (live supplier + admin-enabled + eligible
  fare); one active lock per identical quote; lock fee refundable per admin
  policy on conversion/expiry; concurrent attempts collapse via idempotency +
  partial unique; supplier price change handled at convert (revalidate, honour-
  or-reprice per funded policy).
- **Dependency:** live, date-capable supplier. **Demo:** quote/lock shown as
  "price-hold preview — activation pending live fares"; no live fee charge.
- **Tests:** eligibility/gating, fee quote math, create idempotency, duplicate/
  concurrent lock, derived expiry, convert-with-revalidate (fare same / fare
  rose), fee refundability, ownership/RBAC, demo-gated behavior.

### B. Price Drop Protection  (architecture built, **monitoring disabled**)
- **Existing:** booking records, refund/credit rails, notification outbox,
  admin approval.
- **Missing:** an enrolment record, a monitored-price source, a benefit
  calculation, a claim + approval + payout path.
- **Honesty finding:** there is **no live price-history source** and the default
  supplier is demo. Per the brief, build the architecture but **keep monitoring
  disabled**; never auto-promise cash. Benefit is delivered as **travel credit
  by default** (funded model required), cash refund only where an admin funds and
  approves it through maker-checker.
- **Reuse:** `customer_refund_service`/`CustomerRefundAttempt` for any cash
  payout; a new credit ledger only if credits are chosen (see open question);
  notification outbox for claim updates.
- **DB (0107):** `customer_price_drop_enrolments` (booking_ref, customer_id,
  baseline_price_minor, monitor_from/until, status, premium payment ref,
  max_benefit_minor, exclusions snapshot) and `customer_price_drop_claims`
  (enrolment ref, observed_price_minor, source, benefit_minor, status
  `open|approved|rejected|paid`, maker/checker ids, idempotency).
- **APIs:** enrol (at/after booking, premium charge idempotent), list/get,
  `claim` (evidence), admin review/approve/reject, payout via refund maker-
  checker. A **disabled** monitoring pass endpoint (capability-gated).
- **Customer UI:** optional enrol on **booking review/payment**; status + claims
  in **My Trips**. Clear benefit cap, exclusions, funded-credit-vs-cash wording.
- **Admin UI:** enable/disable, monitoring window, benefit formula + cap,
  exclusions, price-source config, **claims queue + approval**, payout records,
  failed-job view.
- **Business rules:** which bookings qualify, what counts as a drop (threshold),
  which source sets the new price, cap/exclusions, fraud checks (one claim per
  window, evidence, same-itinerary only), admin approval before any money.
- **Dependency:** a funded business model + a live price source. **Demo/initial:
  monitoring OFF; enrolment allowed but marked "monitoring pending activation."**
- **Tests:** eligibility, premium charge idempotency, benefit math + cap,
  exclusions, claim dedup/fraud, maker-checker approval, payout idempotency,
  monitoring-disabled behavior, RBAC/ownership.

### C. Zero Cancellation  (honest coverage only; **does not override maker-checker**)
- **Existing:** `flight_cancellation_policy`, `CustomerCancellationRequest`,
  refund maker-checker, reschedule infra.
- **Missing:** an optional protection product (premium), coverage definition,
  claim → refund-calculation that layers the product benefit on top of the
  supplier penalty, reconciliation.
- **Honesty finding:** a booking may be labelled "zero cancellation" **only when
  the product genuinely funds the covered cancellation amount**. Since demo has
  no real supplier penalty and no funded cover, demo shows the product as an
  **illustrative/"pending activation"** add-on. The product **adds** a benefit; it
  **never bypasses** the existing cancellation/refund approval.
- **Reuse:** existing cancellation request + `customer_refund_service`
  maker-checker; `flight_cancellation_policy` for the base penalty; add-on seam
  for the premium.
- **DB (0108):** `customer_cancel_protection` (booking_ref, customer_id,
  premium_minor, payment ref, coverage snapshot — covered reasons, window,
  cap, excluded reasons, status). Claims flow through the **existing**
  `customer_cancellation_requests` + `customer_refund_attempts`, with the
  protection benefit recorded as an additional, separately-audited refund
  component (not a second refund path).
- **APIs:** purchase (premium, idempotent, before purchase deadline),
  get/status; cancellation itself uses existing customer cancellation endpoints;
  the desk sees the protection and the benefit in the refund calc.
- **Customer UI:** opt-in on **booking review/payment** with premium, covered/
  excluded reasons, window, cap, terms; status in **My Trips**; existing cancel
  flow shows the enhanced refund.
- **Admin UI:** enable/disable, eligible fare types, purchase deadline, premium
  rule, covered/excluded reasons, coverage cap; claims visible in the existing
  cancellation/refund desk with the benefit broken out; reconciliation.
- **Business rules:** eligibility + purchase deadline; premium math; cancellation
  window; covered vs excluded reasons; refund = base policy refund **+** funded
  product benefit (capped); supplier penalty vs product benefit reconciled;
  **all money via existing maker-checker.**
- **Dependency:** funded cover + (for live) real supplier penalties.
  **Demo:** illustrative, no live premium charge, labelled pending activation.
- **Tests:** eligibility/deadline, premium math, covered/excluded reasons,
  refund calc (base + benefit, capped), maker-checker unchanged, reconciliation,
  idempotency, RBAC/ownership, demo gating, **Phase 3 cancellation regression**.

### D. Special Fares  (expose only supplier-supported categories; never invent)
- **Existing:** fare search/revalidation, passenger model with DOB/type, pricing
  services, admin pricing/markup.
- **Missing:** fare-category selection, passenger eligibility validation,
  document capture, verification/rejection workflow — **all conditional on the
  configured supplier actually supporting the category**.
- **Honesty finding:** **only categories the configured supplier supports may be
  exposed.** The demo board and current adapters advertise no special-fare
  classes, so in demo **no special-fare categories are offered** (the section is
  hidden or shown as "not available with the current supplier"). Categories
  appear automatically when a live adapter reports support. Never invent
  student/senior/defence discounts or eligibility.
- **Reuse:** supplier capability reporting (extend adapter capability surface);
  traveller/passenger DOB + type; document seam (passport OCR/document services
  exist); admin pricing.
- **DB (0109):** `flight_special_fare_categories` (admin config: code, label,
  eligibility rule, required documents, enabled, supplier-supported flag) and a
  per-booking `customer_booking_special_fare` record (category, passenger index,
  document ref, verification status `pending|verified|rejected`, verifier id).
- **APIs:** list supported categories (capability-gated), apply category at fare
  selection (server validates passenger eligibility), upload eligibility
  document, admin verify/reject.
- **Customer UI:** a fare-category chooser on **fare selection** *only when
  supported*, with eligibility + document requirements and honest unavailability
  text otherwise.
- **Admin UI:** configure categories (within supplier support), eligibility
  rules, required docs, **verification/rejection queue**.
- **Business rules:** category offered ⇔ supplier supports **and** admin enabled;
  passenger-specific validation (age/role); document required/verified before
  ticketing; rejection workflow; never trust client eligibility.
- **Dependency:** live supplier that exposes special-fare classes. **Demo: none
  offered.**
- **Tests:** capability gating (supported/unsupported), passenger eligibility
  (age boundaries), document required/verify/reject, pricing, RBAC/ownership,
  demo = no categories.

### E. Fare Alerts  (alerts always creatable; **monitoring honest about availability**)
- **Existing:** notification infra (in-app + prefs + outbox dedup), search
  params, rate-limit groups (`public_rate_limit`), capability gating.
- **Missing:** an alert record, a controlled monitoring pass, alert lifecycle
  (pause/resume/delete/expiry), history.
- **Honesty finding:** customers may always **create** alerts; **monitoring runs
  only when a live supplier is configured**, via a controlled, rate-limited,
  idempotent pass — never a per-request or uncontrolled supplier hammer, never a
  fabricated price change. In demo, alerts are created and clearly marked
  "monitoring pending — activates with live fares."
- **Reuse:** `CustomerNotification` (always) + prefs (`promo_*`) + an outbox-
  style dedup to prevent duplicate sends; `public_rate_limit` for both the
  customer CRUD endpoints and the supplier-poll budget; the `sweep_once_locked`
  callable-pass pattern.
- **DB (0110):** `customer_fare_alerts` (customer_id, route, travel dates,
  journey_type, pax, cabin, target_price_minor OR drop_threshold_pct, frequency,
  channels, status `active|paused|expired`, expires_at, last_checked_at,
  last_notified_price_minor) and `customer_fare_alert_events` (alert ref,
  observed_price_minor, checked_at, notified bool — the **dedup/history** key:
  unique `(alert_ref, observed_price bucket)` or last-notified comparison).
- **APIs:** create/list/get/update/pause/resume/delete (owned by customer);
  an ops/cron-invokable, capability-gated, rate-limited `monitor` pass
  (disabled in demo). Expiry derived on read.
- **Customer UI:** "Create fare alert" from **flight results / My Trips**; an
  **alert list** in profile/My Trips with pause/resume/delete and honest
  monitoring status; respects notification preferences.
- **Admin UI:** enable/disable monitoring, poll schedule/budget, per-route caps,
  **failed-job view**, alert volume/performance.
- **Business rules:** target price or drop threshold; frequency; expiry;
  pause/resume/delete; **duplicate-notification prevention** via events dedup;
  **supplier rate limits + controlled schedule**; one notification per real
  qualifying drop.
- **Dependency:** live supplier for monitoring. **Demo: create yes, monitor no
  (clearly marked).**
- **Tests:** CRUD + ownership, target/threshold logic, dedup (no double-send),
  pause/resume/delete, expiry, monitoring-disabled-in-demo, rate-limit/budget,
  notification-preference respect, notification-failure handling, RBAC.

---

## 4. Database & migrations plan (additive only; one per product)

| Migration | Adds | Notes |
|-----------|------|-------|
| 0106 | `customer_price_locks` | derived expiry; partial-unique active-lock guard |
| 0107 | `customer_price_drop_enrolments`, `customer_price_drop_claims` | monitoring disabled |
| 0108 | `customer_cancel_protection` | claims reuse 0089/0094; no new money path |
| 0109 | `flight_special_fare_categories`, `customer_booking_special_fare` | supplier-capability gated |
| 0110 | `customer_fare_alerts`, `customer_fare_alert_events` | events table = dedup/history |

All migrations: additive, append-only where audited, `__table_args__` mirrored
into the models for the SQLite test schema, PostgreSQL-18 compatible, full
up/down. RBAC additions (new `b2c.*` scopes for product admin + claims; reuse
`b2c.refunds.*` for payouts) land as **codes first, role/grant assignment
separate**, matching the Phase 4 refund-code convention.

---

## 5. Proposed execution order (small increments, one product at a time)

Each increment = backend rules + customer workflow + admin controls + tests +
honest demo/live behavior, and a Phase 2–4 regression run before moving on.

1. **Shared foundation** — `flight_products_service.capability()`, new `b2c.*`
   admin scopes, admin product enable/disable config table + UI shell. (Small.)
2. **A — Price Lock** (most self-contained; exercises fee charge + derived expiry
   + revalidation-at-convert).
3. **C — Zero Cancellation** (builds on cancellation/refund maker-checker; highest
   reuse).
4. **E — Fare Alerts** (notification + controlled-pass; no money).
5. **D — Special Fares** (supplier-capability + document/verification).
6. **B — Price Drop Protection** (most dependency-heavy; monitoring disabled).
7. **Full Phase 2–5 regression** (backend SQLite suite + both frontend suites +
   live Flights page handoff), exact counts reported.

---

## 6. Demo/live limitations & remaining external dependencies

- **Default supplier is demo**; HDFC live payment is already refused for demo-
  supplier flights. In demo: Price Lock = price-hold preview (no live fee);
  Price Drop = enrol allowed, **monitoring off**; Zero Cancellation = illustrative,
  no live premium; Special Fares = **none offered**; Fare Alerts = create yes,
  **monitor off** — all clearly labelled.
- **No always-on scheduler** on this platform → monitoring/expiry are
  derived-on-read + callable rate-limited passes, invoked by ops/external cron;
  no daemon is introduced.
- **Remaining dependencies to go live:** (1) a live, date-capable flight supplier
  (Duffel/TBO creds + IP whitelist) for A/B/D/E monitoring and real fares;
  (2) a **funded business model** for Price Drop benefit and Zero Cancellation
  cover (finance/partner decision — not a code task); (3) a live price-history
  source for Price Drop; (4) supplier confirmation of which special-fare classes
  are actually sold; (5) an external scheduler/cron to drive the monitoring
  passes in production.

### Open questions for the owner (do not block design)
1. Price-drop/Zero-cancellation benefit: **travel credit** (needs a credit
   ledger) vs **cash refund via maker-checker** (no new table) — default assumed
   *cash via existing refund maker-checker*, credit only if a ledger is wanted.
2. Price Lock fee: fixed vs %-of-fare, and refundable-on-conversion vs forfeited.
3. Which special-fare categories to prepare config for, pending supplier support.

---

*Next step: on approval of this design, implement increment 1 (shared
foundation) then Product A, with tests, preserving all Phase 2–4 work.*
