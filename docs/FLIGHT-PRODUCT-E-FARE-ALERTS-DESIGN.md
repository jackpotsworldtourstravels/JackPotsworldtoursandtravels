# Flight Product E — Fare Alerts — Discovery, Architecture & Design

**Phase 1: discovery and design only. No application code, model, migration, test, config, scheduler or
worker was written or changed. One document produced.**

Worktree `.claude/worktrees/flights-audit-ui-330cac`, branch `claude/flights-audit-ui-330cac`, HEAD `940088c`.
Dirty state at inspection: **39 modified, 93 untracked** (Products A/B/C/D + Phase 2–5 flight work) — all
preserved; nothing reset/stashed/cleaned/reverted. Products A/B/C/D are untouched by this phase.

### Evidence legend
- **[CONFIRMED]** — verified in source on this branch (file · symbol cited).
- **[PROPOSED]** — recommended new design (not built).
- **[UNVERIFIED]** — stated in a doc/comment or plausible but not proven in code / not exercised.
- **[BUSINESS DECISION]** — needs approval before build; no value invented here.

---

## 1. Executive summary

Fare Alerts lets a signed-in customer create a **standing price watch** on a route/date/party and be
**notified** when the fare drops or hits a target. It is the fifth and lightest Phase-5 flight product:
**it moves no money, creates no claim, and triggers no refund** — it only *observes* prices and *notifies*.
It must **never** reserve a fare, guarantee availability, or present a demo price as a real market move.

The design is almost entirely **reuse**. Product B (Price Drop Protection) already ships a monitoring
engine, a per-check observation record, a fair like-for-like comparison, a deduplicating notification
outbox, customer channel preferences, the demo/live capability gate, admin RBAC and append-only audit, and
the cron-driven-sweep operating model this platform uses instead of a daemon. Fare Alerts reuses all of
these and adds **three small tables** (alert config, price observations, trigger events), a customer CRUD
API, a monitoring sweep that **batches alerts by identical search criteria** to respect supplier limits, and
a read-only admin desk. v1 is **demo-only and fail-closed**: live monitoring stays disabled until an
authorized supplier (TBO) is actually available (it is not — see §16).

---

## 2. Existing architecture findings

All paths **[CONFIRMED]** on `940088c`.

### 2.1 Flight search / results / supplier abstraction
- `routers/customer_bookings.py::search_flights` → `flight_supplier_service.search_flights(params)`.
- `services/flight_supplier_service.py`: `active_provider()` ∈ `demo|duffel|tbo` (default **demo**),
  `search_flights`, `revalidate_offer`(+`revalidate_offer_tbo` FareQuote re-price), `seat_map`, `fare_rules`;
  `tbo_available()` only with a live provider **and** configured credentials. A single seam to add a
  supplier behind; Fare Alerts must call through it, never a provider directly.
- `services/demo_flight_board.py`: a demo fare is a deterministic formula of flight number + duration — the
  demo price source; "a live supplier prices" in live.

### 2.2 Flight-products config + capability gate (the product chassis)
- `services/flight_products_service.py`: `PRODUCTS` **already contains `"fare_alerts"`** with
  `LABELS["fare_alerts"]="Fare Alerts"`; `IMPLEMENTED={price_lock, price_drop, special_fares}` — **`fare_alerts`
  is absent**, so it reports `built:false` until it ships. `capability(db, code)` →
  `available = built AND enabled`; `mode()` is `live` only with a non-DEMO supplier **and** a live payments
  environment, else `demo`. **This is the single honest offer/mode gate Fare Alerts must use.**
- `models_customer.py::FlightProductConfig`: one row per `product_code` (PK), `enabled` default FALSE
  (`server_default false()`), `settings` JSONB — **the config home for `fare_alerts`; no new config table.**

### 2.3 Product B monitoring engine — the pattern to mirror
- `services/price_drop_monitor_service.py` **[CONFIRMED]**: `monitoring_enabled(db)`, `_check_interval(prot)`
  (per-item cadence), `find_due_protections(...)` (a due batch), `check_protection(...)`, `_check_demo`
  (`pds.demo_compare` — *no supplier call, no fabrication*), `_check_live` (`_fetch_supplier_fare` +
  `pds.live_compare`, only when `mode=="live"`), `_select_best_match`, `_batch_ref`/`_run_ref`. **Demo and
  live are strictly separated at the engine level.**
- `models_customer.py::CustomerPriceDropMonitorRun` **[CONFIRMED]** (`customer_price_drop_monitor_runs`):
  `run_id` PK, `protection_id` FK, `status`, `supplier_queried`, `fare_found_minor`, `fare_equivalent`
  (the like-for-like flag), `drop_detected`, `error_detail`, `started_at`/completed. **This is exactly the
  price-observation record shape Fare Alerts needs.**

### 2.4 Notifications (the delivery pipeline)
- `models_customer.py::CustomerEventNotification` **[CONFIRMED]**: a general-purpose outbox with
  `delivery_channel` and `idempotency_key(64)` → per-`(idempotency_key, channel)` dedup, demo suppression,
  `process_outbox()`. `CustomerNotification` (in-app, always kept). `CustomerNotificationPreferences`
  (`booking_channels_allowed`, transactional, fail-open). `services/price_drop_notification_service.py` is
  the per-product template that enqueues through the outbox; `services/notification_service.py::notify_admins`
  for ops alerts.
- Channel senders: `email_service.py` **[CONFIRMED]**, `sms_service.py` **[CONFIRMED]**, in-app via
  `CustomerNotification` **[CONFIRMED]**. **WhatsApp**: present as a *chat / admin-communication* channel
  (`models_v2.py`, `customer_communication_admin_service.py`, chat services) but **no transactional
  WhatsApp sender for product notifications** — **[UNVERIFIED]** for Fare Alerts delivery.
- `services/notification_templates.py` for message bodies.

### 2.5 Scheduling / background jobs
- **No Celery / APScheduler / job daemon for product monitoring** — the grep hits are Redis in the chat
  broker and refund config, not a monitoring scheduler. The platform's convention is a **callable sweep
  invoked by an external cron hitting an admin endpoint**: `routers/admin_price_drop_notifications.py::process_outbox`
  and `admin_cancellations.py → reconcile_pending_refunds` are **[CONFIRMED]** examples. **Fare Alerts
  monitoring follows the same cron-driven-sweep model — no new scheduler infra.**

### 2.6 Auth, RBAC, audit, migrations
- Customer auth: `app/auth/customer_deps.py::get_current_customer` **[CONFIRMED]**; ownership enforced
  server-side.
- Admin RBAC: `auth/rbac.py` `b2c.flight_products.view`/`.manage`, `b2c.audit.view`; `require_scope`
  (explicit per-user grant; super-admin short-circuit; absent from role defaults) **[CONFIRMED]**.
- Audit: `CustomerAdminAuditLog` (migration 0095, append-only, owner-proof) via
  `customer_admin_audit_service` **[CONFIRMED]**.
- Migrations: additive, nullable-by-default, `__table_args__` mirrored for the SQLite test schema,
  `sqlite_where` on partial indexes, revision id ≤ 32 chars (`alembic_version.version_num VARCHAR(32)`),
  verified up/down on PostgreSQL 18 (0106–0113) **[CONFIRMED]**.

### 2.7 TBO / live supplier reality
- `docs/TEKTRAVELS_INTEGRATION_STATUS.md` **[CONFIRMED]**: TBO adapter built but **dormant** — no sandbox
  hosts, no IP whitelist, no credentials; the booking path **fails closed**; default `FLIGHT_SUPPLIER=demo`.
  Search is wired; there are no documented supplier rate limits in the repo. **Live Fare Alerts cannot be
  built or verified until TBO go-live; v1 is demo-only.**

### 2.8 Price-history / monitoring today
- The only price-observation mechanism is Product B's `CustomerPriceDropMonitorRun` (per-protection check
  runs) **[CONFIRMED]**. There is **no general route-level price-history store** — Fare Alerts adds one
  (its observations table), modelled on the monitor-run shape.

---

## 3. Confirmed reusable components

| Need | Reuse (CONFIRMED) | How |
|---|---|---|
| On/off + settings + mode | `flight_products_service` + `FlightProductConfig['fare_alerts']` | add `fare_alerts` to `IMPLEMENTED`; settings JSONB holds cadence/limits/retention |
| Supplier access | `flight_supplier_service` (+ `demo_flight_board`) | search/revalidate through the one seam; never a provider directly |
| Monitoring engine shape | `price_drop_monitor_service` | mirror `find_due → check → demo_compare/live_compare → observation` |
| Observation record shape | `CustomerPriceDropMonitorRun` | model the new observations table on it (`fare_found_minor`, `fare_equivalent`, `error_detail`) |
| Fair comparison | `price_drop_service.demo_compare/live_compare` + `fare_equivalent` | like-for-like only; reuse the equivalence flag semantics |
| Notification delivery | `CustomerEventNotification` outbox + `process_outbox` + `price_drop_notification_service` pattern | enqueue alert events; dedup per `(idempotency_key, channel)`; demo suppressed |
| Channel senders | `email_service`, `sms_service`, in-app `CustomerNotification` | reuse; WhatsApp is **[UNVERIFIED]** |
| Channel preferences | `CustomerNotificationPreferences` | respect `booking_channels_allowed` |
| Admin alerts | `notification_service.notify_admins` | repeated supplier/job failures |
| Config desk + RBAC + audit | `admin_flight_products` + `b2c.flight_products.*` + `CustomerAdminAuditLog` | reuse the generic config PUT + audited writes |
| Scheduling | cron → sweep endpoint (`process_outbox`/`reconcile_*` pattern) | no Celery; external cron drives the monitoring sweep |
| Migration conventions | 0106–0113 | additive nullable, mirrored `__table_args__`, PG18 up/down |

**Net-new:** three tables (§8), one alert CRUD service, one monitoring service (mirrors Product B), a
customer router, a read-only admin desk, notification templates, and `fare_alerts` added to `IMPLEMENTED`.
**No** new config system, outbox, scheduler, channel sender, RBAC scope or audit store.

---

## 4. Customer-side features [PROPOSED]

- **Create from a search result** — the result's origin/destination/dates/cabin/pax/flight-id seed the alert;
  the customer adds a target price. **Create manually** — origin + destination + dates + pax + target.
- **Journey** one-way or round-trip; **departure (+ return)** dates; **passenger count + types** (adult/child/
  infant); **target price** (minor units, the alert's own currency).
- **Track mode**: *exact flight* (a specific flight number/id) vs *comparable flights* (cheapest like-for-like
  on the route/date) — mirrors Product B's exact-vs-comparable semantics.
- **Flexible dates** (optional, ± a configured window) — **[BUSINESS DECISION]** whether offered in v1 and the
  window size (it multiplies supplier calls; see §4-rate).
- **View current tracked price** and **historical price changes** (from the observations table).
- **Edit / Pause / Resume / Delete**; **view triggered + expired** alerts and **notification history**.
- **Return to search on trigger**: the alert and each notification carry a **deep link back to flight search**
  prefilled with the alert's criteria (origin/dest/dates/pax/cabin) so one tap re-runs the live search; the
  notification states the observed price and that **it is not reserved and availability is not guaranteed**.
- **Honest framing** (inherited from A–D): an alert **watches and notifies**; it never holds a fare, never
  guarantees a seat, and a demo alert is labelled demonstration-only.

Customer journey (text):
```
1. From a search result OR a manual form, set route/journey/dates/pax/cabin/target/track-mode/flexible.
2. Save → alert ACTIVE (one active alert per identical criteria per customer; a duplicate returns the existing one).
3. The monitoring sweep observes prices on the alert's cadence; each check writes an observation.
4. A genuine, like-for-like drop at/below the last price OR at/below the target → ONE notification per
   (alert, observation, channel), via the customer's allowed channels (demo: in-app only, labelled demo).
5. The notification + the alert detail deep-link back to flight search, prefilled → the customer re-runs the
   LIVE search and books through the normal flow. Nothing is reserved.
6. Alerts expire at their end date (or after N idle days); expired/triggered/paused/deleted are all visible.
```

---

## 5. Admin-side features [PROPOSED]

A read-only **Fare Alerts** desk on the existing B2C admin portal (reusing `admin_flight_products` + a new
`admin_fare_alerts` router), plus the generic config PUT for enable/cadence/limits.
- **Overview dashboard**: totals by status (active / paused / triggered / expired), monitoring jobs (last
  sweep, due count), supplier availability + mode, API errors + failed jobs (last N), notification delivery
  status (sent / failed / suppressed, from the outbox).
- **Customer alert search** (by customer, route, status) · **alert detail** (config + observations + triggers
  + notifications) · **pause/resume** a specific alert (ops action).
- **Product enable/disable**, **monitoring frequency**, **rate limits**, **notification config**, **retention**
  — all in `FlightProductConfig['fare_alerts'].settings` via the generic PUT.
- **Audit history** of every config change and admin pause/resume (via `CustomerAdminAuditLog`).

RBAC: **read** = `b2c.flight_products.view`; **config + pause/resume** = `b2c.flight_products.manage`; **audit
read** = `b2c.audit.view`. No new scope. Super-admin short-circuits; `b2c.*` are per-user grants.

---

## 6. Monitoring architecture [PROPOSED] (mirrors Product B; no new infra)

- **Schedule**: an **external cron** calls an authenticated admin/system sweep endpoint
  `POST /api/admin/fare-alerts/monitor` (the `process_outbox`/`reconcile_*` model) — **no Celery/daemon**.
- **Due selection + grouping**: `find_due_alerts()` selects ACTIVE alerts whose `next_check_at` ≤ now, then
  **groups them by identical search key** `(origin, destination, journey_type, dep/ret date(s) [± flex],
  cabin, pax-signature)` so **one supplier search serves every alert on that key** — the single most
  important control against excessive supplier requests.
- **Rate limits** **[BUSINESS DECISION]** (no documented TBO limits in repo, so defaulted conservatively and
  config-driven): a per-sweep **max supplier-calls budget**, a **per-route min re-query interval**, and a
  per-alert cadence (default: ACTIVE alerts checked every **6 h**, flexible-date alerts **12 h** because they
  fan out). Each is in `settings`; **do not assume unlimited supplier access.**
- **Comparison**: demo → `demo_compare` (synthetic, labelled, no supplier call); live → one supplier search
  per group → compare **like-for-like** (§7). A **genuine drop** = a comparable observation strictly below
  the last comparable observed price; a **target hit** = comparable observed ≤ target. Currency: a single
  currency per alert; **no cross-currency comparison**; a differing-currency fare is `not comparable`.
- **Pax / cabin / fare family / baggage**: the supplier is queried for the alert's exact pax-count/types and
  cabin; an observation is **comparable only when cabin + fare family + refundability + baggage + pax match**
  the alert's basis (mirrors Product B's `fare_equivalent`). **Exact-flight** tracking matches the flight id;
  **comparable** tracks the cheapest equivalent.
- **Supplier errors / timeouts / unavailable**: recorded on the observation (`status`, `error_detail`),
  **fail-closed** (no notification), retried next sweep; repeated failures → `notify_admins`.
- **Duplicate jobs / notifications**: the alert row is taken `FOR UPDATE` during its check and an
  **one-check-in-flight partial-unique** guard prevents concurrent double-processing (mirrors the refund/claim
  one-in-flight indexes); each notification carries an **idempotency key** `fa-{alert_ref}-{observation_id}-{kind}`
  so the outbox dedups per `(idempotency_key, channel)` — **no duplicate notification**.
- **Expiry / paused / deleted**: a lazy settle marks ACTIVE alerts past their end-date (or idle > N days)
  `expired`; `paused`/`deleted` alerts are excluded from `find_due`. Expiry sweep is idempotent.

---

## 7. Price-comparison rules [PROPOSED]

Each observation stores: **observed price (minor)**, **currency**, **supplier**, **flight id**, **departure
(+return) date**, **cabin**, **fare family**, **baggage / included services**, **comparable flag**,
**observed_at**. Rules:
1. **Only meaningful comparisons trigger.** An observation is `comparable` only when cabin + fare family +
   refundability + baggage + pax-basis + currency match the alert's basis (and the exact flight id, for
   exact-flight mode). A non-comparable observation is recorded but **never** triggers a drop.
2. **Never compare a refundable fare with a non-refundable fare** as equivalent — refundability is part of the
   equivalence key.
3. **Genuine drop** = comparable observed < the previous comparable observed for the same alert; **target
   hit** = comparable observed ≤ `target_price_minor`.
4. **Never fabricate a live price.** Demo observations come from `demo_flight_board` and are flagged `demo`;
   live observations come only from an authorized supplier. Demo is never described as a real market move.
5. Money in **minor-unit integers**; no cross-currency; rounding floors so a reported drop is never overstated.

---

## 8. Database schema proposal [PROPOSED] — no migration/model change in this phase

Three new tables; **reuse** `FlightProductConfig` (config) and `CustomerEventNotification`+`CustomerNotification`
(delivery) — **no new config or notification table**. All money in minor-unit integers; ownership, `FOR UPDATE`
and server-side validation in the service; `__table_args__` to mirror the (future) migration.

### 8.1 `customer_fare_alerts` — alert configuration
| Column | Type | Notes |
|---|---|---|
| `alert_id` | BigInteger PK | |
| `alert_ref` | String(40) | unique (`uq_fa_ref`) |
| `customer_id` | BigInteger FK→`customers` CASCADE | owner |
| `origin_code` / `destination_code` | String(10) | route |
| `journey_type` | String(12) | CHECK `IN ('one_way','round_trip')` |
| `departure_date` / `return_date` | Date / Date NULL | return required iff round_trip |
| `flexible_dates` | Boolean | ± window (window in config) |
| `adults`/`children`/`infants` | Integer | pax counts; `infants ≤ adults` (service) |
| `child_ages` | JSONB NULL | array of child ages (integer years), length = `children`; needed to reproduce child pricing (§R1.1-1). NON-identifying — ages only, never DOB/name/document |
| `cabin_class` | String(20) | |
| `track_mode` | String(12) | CHECK `IN ('exact','comparable')` |
| `flight_id` | String(80) NULL | required iff `exact` |
| `target_price_minor` | BigInteger | `> 0` |
| `currency` | String(3) | single currency |
| **baseline (captured at creation — §R1.1-2)** | | |
| `baseline_price_minor` | BigInteger NULL | the fare at creation (the drop-from basis) |
| `baseline_fare_family` | String(60) NULL | fare family at creation |
| `baseline_refundable` | Boolean NULL | refundability at creation |
| `baseline_baggage` | String(60) NULL | included baggage at creation |
| `baseline_included` | JSONB NULL | other included services at creation |
| `baseline_flight_id` | String(80) NULL | the exact flight the baseline was read from (exact mode) |
| `baseline_captured_at` | DateTime(tz) NULL | when the baseline was established |
| `status` | String(12) | CHECK `IN ('active','paused','triggered','expired','deleted')`, default `active` |
| `mode` | String(10) | CHECK `IN ('demo','live')` — the mode the alert runs in |
| `last_price_minor` | BigInteger NULL | last comparable observation |
| `last_checked_at` / `next_check_at` | DateTime(tz) NULL | cadence |
| `expires_at` | DateTime(tz) NULL | derived from dates / idle policy |
| `terms_version` | String(20) NULL | |
| `idempotency_key` | String(80) NULL | create idempotency |
| `created_at`/`updated_at` | DateTime(tz) | |

Indexes: `ix_fa_customer(customer_id)`, `ix_fa_due(status, next_check_at)`, a **route/criteria key** index for
grouping, partial-unique **one ACTIVE alert per identical criteria per customer** (`uq_fa_one_active` on
`(customer_id, origin_code, destination_code, journey_type, departure_date, return_date, cabin_class, adults,
children, infants, track_mode)` **WHERE `status = 'active'`** — see §R1.1-3: a *paused* alert must NOT occupy
the slot, so only `active` is constrained), unique `(customer_id, idempotency_key)` WHERE key not null.
Retention: `deleted` soft-removed then purged after a configured period; `expired`/`triggered` kept for history.

### 8.2 `customer_fare_alert_observations` — price history (models `CustomerPriceDropMonitorRun`)
`observation_id` PK · `alert_id` FK→alerts RESTRICT · `batch_ref` String(40) · `status` String(20)
(`observed|not_found|error|skipped`) · `supplier` String(40) · `mode` String(10) · `flight_id` String(80) NULL ·
`observed_price_minor` BigInteger NULL · `currency` String(3) · `cabin_class` String(20) NULL ·
`fare_family` String(60) NULL · `refundable` Boolean NULL · `baggage` String(60) NULL · `comparable` Boolean
default false · `drop_detected` Boolean default false · `error_detail` Text NULL · `observed_at` DateTime(tz).
Indexes: `ix_fao_alert(alert_id, observed_at)`, `ix_fao_batch(batch_ref)`. Retention: prune observations older
than N days (config; keep the few that produced triggers). CHECK `observed_price_minor IS NULL OR >= 0`.

### 8.3 `customer_fare_alert_triggers` — trigger events
`trigger_id` PK · `alert_id` FK→alerts RESTRICT · `observation_id` FK→observations RESTRICT ·
`kind` String(16) CHECK `IN ('price_drop','target_hit')` · `trigger_price_minor` BigInteger ·
`target_price_minor` BigInteger · `currency` String(3) · `notified` Boolean default false · `triggered_at`
DateTime(tz). Indexes: `ix_fat_alert(alert_id, triggered_at)`. Partial-unique **one open trigger per alert per
observation** to prevent duplicates. Notification delivery itself is **the reused `CustomerEventNotification`
outbox** keyed `fa-{alert_ref}-{observation_id}-{kind}` — no new notification table.

**Separation of records** (as the brief asks): config = `customer_fare_alerts`; observations =
`customer_fare_alert_observations`; trigger events = `customer_fare_alert_triggers`; delivery =
`CustomerEventNotification` (reused). Migration id (future) e.g. `0114_fare_alerts` (≤ 32 chars).

---

## 9. API specifications [PROPOSED]

**Customer** (under `get_current_customer`, ownership-scoped; errors as `*Error(code,message,http_status)` →
`HTTPException(detail={code,message})`, the house pattern):

| Method · URL | Purpose | Body | Auth · RBAC | Validation / idempotency |
|---|---|---|---|---|
| `POST /api/customer/fare-alerts` | create (from search or manual) | route/journey/dates/pax/cabin/target/track_mode/flight_id?/flexible/`idempotency_key?` | customer | product available; `target>0`; dates sane; `infants≤adults`; **one-active-per-criteria** + idem key → returns existing |
| `GET /api/customer/fare-alerts` | list mine (filter status) | — | customer | ownership |
| `GET /api/customer/fare-alerts/{ref}` | detail + current price + search deep-link | — | customer | ownership (404 else) |
| `GET /api/customer/fare-alerts/{ref}/history` | price observations | — | customer | ownership |
| `GET /api/customer/fare-alerts/{ref}/notifications` | notification history | — | customer | ownership; customer-safe fields |
| `PATCH /api/customer/fare-alerts/{ref}` | edit (dates/target/pax/cabin/track/flexible) | partial | customer | re-validate; editing resets `next_check_at` |
| `POST /api/customer/fare-alerts/{ref}/pause` · `/resume` | pause/resume | — | customer | state transition |
| `DELETE /api/customer/fare-alerts/{ref}` | delete (soft) | — | customer | ownership |
| `GET /api/customer/fare-alerts/capability` | which modes/limits are available | — | customer | honest demo/live banner |

**Admin** (reuse `admin_flight_products` + new `admin_fare_alerts`):

| Method · URL | Purpose | RBAC |
|---|---|---|
| `GET/PUT /api/admin/flight-products[/fare_alerts]` | enable/disable + cadence/limits/retention/notification config | view / **manage** |
| `GET /api/admin/fare-alerts` (filter customer/route/status) | alert queue/search | `refund.view`? **No** — `b2c.flight_products.view` |
| `GET /api/admin/fare-alerts/{ref}` | detail (config+observations+triggers+notifications) | `b2c.flight_products.view` |
| `GET /api/admin/fare-alerts/dashboard` | counts + jobs + supplier + errors + delivery | `b2c.flight_products.view` |
| `POST /api/admin/fare-alerts/{ref}/pause` · `/resume` | ops pause/resume | `b2c.flight_products.manage` |
| `POST /api/admin/fare-alerts/monitor` | the cron-driven monitoring sweep | `b2c.flight_products.manage` (or a system token) |

Every admin write records a `CustomerAdminAuditLog` row (`entity_type="customer_fare_alert"`). Idempotency: the
monitoring sweep is idempotent (one-check-in-flight + outbox dedup); create carries an idempotency key.

---

## 10. Security and RBAC [PROPOSED]

- **Ownership**: every customer endpoint resolves the alert by `(alert_ref, customer_id)`; 404 otherwise
  (never confirm another customer's alert). One passenger-independent concern does not apply (no pax identity
  stored beyond counts/types — Fare Alerts stores **no identity documents**).
- **Admin RBAC**: `b2c.flight_products.view` (read), `.manage` (config + pause/resume + run the sweep),
  `b2c.audit.view` (audit). No new scope; identity from the authenticated admin only; no caller-supplied id.
- **Rate limiting**: per-customer **max active alerts** cap; per-customer create rate limit (reuse the public
  rate-limit middleware pattern in `auth/public_rate_limit.py`); per-sweep supplier-call budget + per-route
  re-query interval.
- **Input validation**: route codes, date sanity, `target>0`, `infants≤adults`, cabin/track enums, currency.
- **Job locking**: alert row `FOR UPDATE` + one-check-in-flight partial-unique (mirror refund/claim locking),
  under READ COMMITTED (the engine's isolation — `database/session.py`).
- **Idempotency / retries / recovery**: outbox idempotency key + delivery attempts/status + retry policy
  (reuse `CustomerEventNotification`/`process_outbox`); a failed observation is retried next sweep; an
  uncertain supplier result is recorded and **never** triggers.
- **Audit + retention**: config/pause/resume audited; observations pruned after N days; triggers/expired kept;
  deleted purged after a configured period. **Operational alerts** via `notify_admins` on repeated supplier or
  delivery failures.

---

## 11. Demo / live separation [PROPOSED] (supplier-agnostic)

- The **capability gate** (`flight_products_service.capability/mode`) decides demo vs live. The engine branches
  exactly like Product B: **demo** → `demo_flight_board`/`demo_compare`, observations flagged `demo`, **no real
  notifications** (in-app only, labelled "demonstration"; outbox suppresses external channels in demo). **live**
  → prices only from an **authorized supplier** via `flight_supplier_service`; **no fabricated availability or
  fares**; respects supplier rate limits/terms; **stays disabled until supplier access + capability are
  verified** (TBO is not — §16).
- **Supplier-agnostic**: the engine calls `flight_supplier_service` (demo/duffel/tbo) — adding TBO or another
  supplier later is a supplier-adapter concern, **not** a monitoring-engine change. The engine never imports a
  provider directly.
- Demo records are distinguishable (`mode='demo'` on alert + observations) so a future live cutover is clean.

---

## 12. Background jobs [PROPOSED]

- **Monitoring sweep** (`POST /api/admin/fare-alerts/monitor`, cron-driven): find due → group by criteria →
  per group one supplier (or demo) query → write observations → detect comparable drop/target → create triggers
  → enqueue outbox notifications. Idempotent; one-check-in-flight per alert; supplier-call budget per run.
- **Outbox processing**: reuse `process_outbox` (existing endpoint) — Fare Alerts events flow through it.
- **Expiry sweep**: mark due-expired alerts `expired` (idempotent, callable).
- **Retention sweep**: prune old observations + purge soft-deleted alerts (config cadence).
- All are **callable sweeps** invoked by the platform's external cron — **no new scheduler/worker**. Monitoring
  frequency and the cron cadence are config/ops decisions (§16).

---

## 13. Testing strategy (for future implementation) [PROPOSED]

- **Unit**: criteria grouping key; comparable-vs-not (cabin/fare-family/refundability/baggage/pax/currency);
  drop detection; target-hit; expiry; cadence; demo synthesis; fail-closed on missing/uncertain supplier data.
- **API**: CRUD + ownership (404 cross-customer); duplicate-create protection + idempotency; validation errors;
  pause/resume/delete transitions; capability banner; admin RBAC 403/200.
- **Integration**: end-to-end demo sweep (create → observe → drop → trigger → outbox enqueue → in-app
  notification; external channels suppressed in demo); edit resets cadence; expiry.
- **Concurrency (PostgreSQL)**: two concurrent sweeps on the same due alert → exactly one observation/trigger
  (FOR UPDATE + one-in-flight); duplicate notification prevented (outbox idempotency); grouped supplier call
  made once per key.
- **PostgreSQL**: migration up/down/re-up on PG18; partial-unique (one-active-per-criteria, one-check-in-flight)
  enforced; retention prune; `__table_args__` parity with the migration.
- **Negative**: never trigger on a non-comparable observation; never trigger/notify in demo to a real channel;
  never fabricate a live price; live path fail-closed with no supplier.

---

## 14. Implementation phases [PROPOSED]

1. **Config + capability**: add `fare_alerts` to `IMPLEMENTED` (behind the built flag); settings schema
   (cadence/limits/retention/channels); admin PUT validation + audit; capability gate. (No migration.)
2. **Schema**: migration `0114_fare_alerts` (3 tables) + models with mirrored `__table_args__`; PG18 up/down.
3. **Alert CRUD service + customer API**: create/list/get/edit/pause/resume/delete/history/notifications;
   ownership; duplicate + idempotency; validation. Tests.
4. **Monitoring engine (demo)**: `fare_alert_monitor_service` mirroring Product B; grouping; demo observations;
   drop/target detection; triggers; one-in-flight; expiry. Sweep endpoint. Tests + PG concurrency.
5. **Notifications**: templates + enqueue through `CustomerEventNotification` outbox; preferences; demo
   suppression; dedup. Tests.
6. **Admin desk**: dashboard + search + detail + pause/resume (read-mostly), reusing `admin_flight_products`
   RBAC/audit; admin UI on the flight-products screen. Tests.
7. **Live supplier (gated, future)**: live_compare through `flight_supplier_service`; rate-limit adherence;
   enable only after TBO go-live is verified. Fail-closed until then.
8. **E2E + regression**: Product A/B/C/D + booking + refund/cancellation + TBO adapter stay green.

Each phase: backend rules + customer/admin surface + tests + honest demo/live, with an A–D + booking + refund
regression run before moving on. **Do not begin any phase now.**

---

## 15. (covered inline above — security §10, RBAC §10, demo/live §11)

---

## 16. Dependencies and blockers

- **[BLOCKER — live]** TBO go-live is unavailable (no sandbox hosts / IP whitelist / credentials; booking path
  fails closed) — `docs/TEKTRAVELS_INTEGRATION_STATUS.md`. **Live Fare Alerts cannot be built or verified; v1
  is demo-only, live disabled.**
- **[UNVERIFIED]** Supplier **rate limits / terms** for repeated fare searches are not documented in the repo —
  the monitoring cadence and per-run supplier-call budget must be set conservatively and confirmed with the
  supplier before live.
- **[UNVERIFIED]** **WhatsApp** has no transactional sender for product notifications (only chat/admin-comms) —
  a sender would be needed to offer WhatsApp as a fare-alert channel; email + SMS + in-app are confirmed.
- **[CONFIRMED]** No job scheduler/daemon — Fare Alerts relies on the platform's **external cron → sweep
  endpoint** model; the cron must be configured operationally.
- **[DEPENDENCY]** Migration `0114_fare_alerts` (Phase 2) after the schema is approved.

---

## 17. Open business decisions [BUSINESS DECISION]

1. **Monitoring frequency** per alert (default proposed: active 6 h, flexible 12 h) and the **cron cadence**.
2. **Per-sweep supplier-call budget** and **per-route re-query interval** (depends on the supplier contract).
3. **Max active alerts per customer** and **create rate limit**.
4. **Flexible-date** support in v1 and the **± window** (it multiplies supplier calls).
5. **Retention**: how long to keep observations / triggered / expired / soft-deleted records.
6. **Channels offered** to customers (email / SMS / in-app confirmed; **WhatsApp** pending a sender) and
   default opt-ins.
7. ~~Trigger policy / re-notify throttling~~ — **RESOLVED in §R1.1-4** (notify on both target-hit and a new
   lower comparable drop; target-hit auto-pauses; per-alert ≥24 h throttle + only-on-new-low; idempotent).
   Remaining knob: the exact throttle window (default 24 h) is a tunable **[BUSINESS DECISION]**.
8. **Alert lifetime** expiry: departure date vs an idle-days policy. (The "triggered auto-pauses vs keeps
   watching" half is **RESOLVED in §R1.1-4**: target-hit auto-pauses; drop keeps watching, throttled.)
9. **Terms copy** (the honest "watch-only, not reserved, availability not guaranteed" wording) and its version.
10. **Monitoring-sweep authentication** mechanism for the external cron — **RESOLVED (recommendation) in
    §R1.1-7**: a provisioned service account holding only `b2c.flight_products.manage`; the alternative
    shared-secret header remains a **[BUSINESS DECISION]** if a credential-less cron is preferred.
11. **Child-age uniqueness**: whether two alerts that differ only in child ages are "identical criteria"
    (the `uq_fa_one_active` key uses counts, not ages — §R1.1-1/-3). **[BUSINESS DECISION]**, low impact.

---

## R1.1 — Design clarifications (2026-11-29)

Design-only. Resolves four areas + three extra questions the review raised. Where this conflicts with a
section above, **R1.1 wins**; the schema (§8), monitoring (§6), comparison (§7), admin (§5) and
business-decision (§17) sections were updated in step with it. Still demo-only, fail-closed, supplier-agnostic.

### R1.1-1 Passenger composition
- **Preserve** `adults` / `children` / `infants` counts **[PROPOSED]**.
- **Child ages are required to reproduce supplier pricing** — airline/GDS child fares depend on the child's
  age, and the TBO Air search takes per-child age; without it the monitored price would not match the fare the
  customer saw. So the alert stores **`child_ages`** (a JSON array of **integer ages**, length = `children`).
  **[UNVERIFIED]** against a live TBO call (TBO dormant), but it is the standard requirement and the demo
  engine honours it. **[BUSINESS DECISION]** none — ages are derivable from what the search already collected.
- **Minimum, non-identifying data only**: counts + child ages + cabin + route + dates. **No DOB, name, passport
  or any identity document** is stored on an alert (Fare Alerts never books; it only searches).
- **Monitoring reproduces the composition** by passing the stored `adults`/`children(+child_ages)`/`infants`
  and `cabin_class` to `flight_supplier_service.search_flights(params)` for every check, so each observation is
  priced for the **same party** the baseline was priced for. Alerts that share the identical composition key
  are grouped so one search serves them all (§6).

### R1.1-2 Fare-comparison baseline
- At **creation**, the alert captures an immutable **baseline** from the originating search result (or a first
  observation): `baseline_price_minor`, `baseline_fare_family`, `baseline_refundable`, `baseline_baggage`,
  `baseline_included`, `currency`, the **passenger composition** (counts + `child_ages`), `cabin_class`, and —
  for exact mode — `baseline_flight_id` (+ `baseline_captured_at`). **[PROPOSED]**
- **Exact-flight** alerts: the comparison basis is that specific `baseline_flight_id`'s fare under the baseline
  attributes; an observation must be the **same flight** AND match the baseline family/refundability/baggage/
  pax/currency. **Comparable-flight** alerts: the basis is the baseline attribute set; an observation is the
  cheapest flight that **matches the baseline family/refundability/baggage/pax/currency** on the route/date.
- **An observation can trigger a drop ONLY if it matches the saved baseline** (the `comparable` flag is set
  exactly when cabin + fare family + refundability + baggage + pax-composition + currency match the baseline;
  exact mode additionally requires the same flight id). A non-matching observation is recorded but **never**
  triggers — never compare a refundable baseline against a non-refundable observation, etc.
- **Insufficient supplier data** (missing fare family / refundability / baggage, a different currency, no
  result, timeout, or error): the observation is stored with `comparable=false` and an `error_detail`/`status`,
  and it **fails closed** — no drop, no target-hit, no notification. Repeated insufficiency → `notify_admins`.
  The baseline itself is never overwritten by an unreliable observation.

### R1.1-3 Paused-alert duplicates
- **Policy [BUSINESS DECISION → RESOLVED]:** **one ACTIVE alert per customer per identical criteria**; a
  **paused** alert does **NOT** occupy the slot, so a customer may create a new active alert on the same
  criteria while an old one sits paused.
- **Constraint:** `uq_fa_one_active` is a **partial unique index WHERE `status = 'active'`** (NOT
  `IN ('active','paused')`). This enforces the policy at the database, lets any number of `paused`/`expired`/
  `deleted`/`triggered` rows coexist, and makes concurrent create-active race-safe (the loser hits the index
  and resolves to the winner, mirroring the refund/claim one-in-flight pattern).
- **Resume with an existing active duplicate:** resuming a paused alert transitions it to `active`, which would
  violate `uq_fa_one_active` if an active duplicate already exists. The service **checks first and refuses**
  with a clear `active_duplicate_exists` (409) — "an active alert for these criteria already exists; edit or
  delete it first" — rather than silently merging. The DB index is the backstop if the check races.

### R1.1-4 Trigger & notification lifecycle
- **Target hit → auto-pause [RESOLVED]:** when a comparable observation is **≤ target**, the alert fires a
  `target_hit` notification and transitions to **`paused`** (goal met; stop pestering). It does **not** delete —
  the customer can resume or reset.
- **Monitoring after notification:** for a **price-drop** (new comparable low, target not yet met) the alert
  **keeps monitoring** (stays `active`); for a **target-hit** it **stops** (auto-paused) until the customer acts.
- **Repeated notifications:** a price-drop notifies **only when the new comparable price is strictly below the
  last NOTIFIED price** (not merely below the previous observation), so a sawtooth does not spam. A target-hit
  notifies **once** (then auto-pause prevents repeats).
- **Throttling + idempotency:** at most **one notification per alert per throttle window** (default **24 h**,
  config) across all channels; each notification carries idempotency key `fa-{alert_ref}-{observation_id}-{kind}`
  so the reused `CustomerEventNotification` outbox dedups per `(idempotency_key, channel)` — a retried sweep or
  multi-channel fan-out never double-sends. `customer_fare_alert_triggers.notified` + a `last_notified_at` on
  the alert enforce the window.
- **Reset target & resume:** the customer `PATCH`es `target_price_minor` (and/or dates) — which re-validates,
  clears the trigger state, sets `status='active'` and resets `next_check_at` — or calls `.../resume` (subject
  to R1.1-3). Editing a paused/triggered alert is the single "reset and watch again" path.

### R1.1-5 Admin desk — read-mostly WITH audited pause/resume
- The desk is **read-mostly but NOT read-only**: it supports **audited pause/resume** of a specific alert as an
  **operator action** (e.g. to stop a misbehaving/abusive alert), gated by **`b2c.flight_products.manage`**, and
  every pause/resume writes a `CustomerAdminAuditLog` row (`entity_type="customer_fare_alert"`, actor from the
  authenticated admin). All dashboards/search/detail are `b2c.flight_products.view`. No money, no customer PII
  beyond the alert's own non-identifying fields. **[PROPOSED]**

### R1.1-6 Monitoring-sweep authentication
- The sweep endpoint `POST /api/admin/fare-alerts/monitor` requires **`b2c.flight_products.manage`** and is
  gated by `require_scope` exactly like every other B2C-admin write. **Recommended:** the external cron
  authenticates as a **provisioned service account** — a `User` holding **only** `b2c.flight_products.manage`
  (an explicit per-user grant; no role default carries it) — using the platform's normal bearer-token auth, so
  no new secret or auth path is introduced and every sweep is attributable in the audit log. **Alternative
  [BUSINESS DECISION]:** a credential-less internal cron via a shared-secret header on an internal-only route —
  only if a tokenless scheduler is required; it needs its own secret handling and is **not** recommended.

### R1.1-7 Child ages & baseline in the schema
- `customer_fare_alerts` now carries **`child_ages` JSONB** (integer-age array) and the **`baseline_*`** columns
  listed in §8.1 (`baseline_price_minor`, `baseline_fare_family`, `baseline_refundable`, `baseline_baggage`,
  `baseline_included`, `baseline_flight_id`, `baseline_captured_at`). Each **observation**
  (`customer_fare_alert_observations`) already records the comparison attributes (`fare_family`, `refundable`,
  `baggage`, `comparable`, `observed_price_minor`, `currency`, `flight_id`) so a trigger's provenance is fully
  auditable against the baseline. All additive/nullable; the uniqueness key uses pax **counts** (not ages) — see
  §17.11. No migration/model change is made in this phase.

---

## Deliverable summary & stop condition

This is the Phase-1 discovery-and-design deliverable: **one document**. Confirmed existing functionality,
proposed new design, unverified items and business decisions are tagged inline. **No source code, model,
migration, test, config, scheduler or worker was created or changed; Products A/B/C/D are untouched; nothing
was committed, pushed, merged or deployed.** Implementation has **not** begun. Stop and wait for approval.
