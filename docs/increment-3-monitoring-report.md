# Product B Increment 3 — Automated Price Drop Monitoring Engine Report

**Date:** 2026-11-27
**Implemented by:** Session `claude/increment-2-hardening-report-71d738`
**Source branch:** `claude/flights-audit-ui-330cac` — HEAD `940088c`
**Source worktree:** `flights-audit-ui-330cac`
**PostgreSQL:** 18.4 (local, `127.0.0.1:5432`)
**Status:** All work UNCOMMITTED. No commits, pushes, merges, or deploys made.

---

## 1. What Was Built

A callable monitoring service (`price_drop_monitor_service.py`) that checks active Price
Drop Protections for fare changes. It is NOT an always-on worker or scheduler — an external
trigger (cron, Cloud Scheduler, admin endpoint) calls `run_monitoring_pass()` periodically.

### New files

| File | Purpose | Size |
|---|---|---|
| `backend/app/services/price_drop_monitor_service.py` | Monitoring engine | 25,108 bytes |
| `backend/alembic/versions/0109_price_drop_monitoring.py` | Schema migration | 4,522 bytes |
| `backend/tests/test_price_drop_monitor_service.py` | 34 tests covering 22 scenarios | 29,878 bytes |

### Modified files

| File | Change |
|---|---|
| `backend/app/models_customer.py` | Added 3 columns to Protection, 9 columns to MonitorRun, new MonitorBatch model |

---

## 2. Architecture

### Entry point

```python
result = run_monitoring_pass(db, batch_size=50, trigger_source="manual", now=utcnow())
```

Returns a `MonitorBatchResult` with aggregate statistics and per-protection results.

### Processing flow

1. **Gate check**: `monitoring_enabled(db)` requires `capability(db).available == True`
   AND `settings(db).monitoring_enabled == True`. Returns early if either is false.
2. **Find due protections**: `SELECT ... WHERE purchase_status='active' AND expires_at > now
   AND (next_check_at IS NULL OR next_check_at <= now) ... FOR UPDATE SKIP LOCKED`.
   Bounded by `batch_size` (default 50).
3. **Per-protection check**: Dispatches to `_check_demo` or `_check_live` based on
   `capability(db).mode`.
4. **Demo path**: Calls `price_drop_service.demo_compare(db, prot)` — no supplier call,
   no fare fabrication. If a qualifying drop is detected, calls `create_claim()`.
5. **Live path**: Fetches fare from `flight_supplier_service.search_flights()` with retry
   (up to 2 retries, 2s exponential backoff), then calls `price_drop_service.live_compare()`.
6. **Claim creation**: Via `_safe_create_claim()` — idempotent (catches `IntegrityError`
   from the partial unique index), zero-benefit claims skipped.
7. **Timestamps**: After each check, `last_checked_at = now` and
   `next_check_at = now + check_interval_minutes`.
8. **Batch statistics**: Tallied per outcome and persisted to `customer_price_drop_monitor_batches`.
9. **Partial failure**: One protection's failure does not stop the batch. Failed checks
   are recorded as `supplier_failure` with sanitized error details.

### Reused Increment 2 functions

| Function | Location | Reuse |
|---|---|---|
| `demo_compare(db, prot)` | `price_drop_service.py:874` | Demo monitoring path |
| `live_compare(db, prot, fare)` | `price_drop_service.py:939` | Live monitoring path |
| `create_claim(db, prot, customer, comparison)` | `price_drop_service.py:766` | Claim creation |
| `settle_if_expired(db, prot, now)` | `price_drop_service.py:360` | Expiry enforcement |
| `capability(db)` | `price_drop_service.py:111` | Mode detection |
| `settings(db)` | `price_drop_service.py:103` | Configuration |
| `search_flights(params)` | `flight_supplier_service.py:84` | Supplier fare lookup |
| `active_provider()` | `flight_supplier_service.py:49` | Provider identification |

---

## 3. Schema Changes — Migration 0109

### New columns on `customer_price_drop_protections`

| Column | Type | Nullable | Default | Purpose |
|---|---|---|---|---|
| `last_checked_at` | TIMESTAMP WITH TIME ZONE | YES | — | When last checked |
| `next_check_at` | TIMESTAMP WITH TIME ZONE | YES | — | When next check is due |
| `check_interval_minutes` | INTEGER | YES | 60 | Per-protection check frequency |

### New columns on `customer_price_drop_monitor_runs`

| Column | Type | Nullable | Default | Purpose |
|---|---|---|---|---|
| `run_ref` | VARCHAR(40) | YES | — | Unique run reference (MR-…) |
| `batch_id` | BIGINT | YES | — | FK to batch row |
| `outcome` | VARCHAR(30) | YES | — | Monitoring outcome |
| `comparison_outcome` | VARCHAR(20) | YES | — | Fare comparison result |
| `drop_amount_minor` | BIGINT | YES | — | Detected drop in minor units |
| `benefit_minor` | BIGINT | YES | — | Calculated benefit in minor units |
| `claim_ref` | VARCHAR(40) | YES | — | Claim created (if any) |
| `retry_count` | INTEGER | YES | 0 | Number of supplier retries |
| `supplier_response_ms` | INTEGER | YES | — | Supplier response latency |

### New table: `customer_price_drop_monitor_batches`

14 columns tracking batch-level monitoring statistics:
`batch_id` (PK), `batch_ref` (unique), `trigger_source`, `started_at`, `completed_at`,
`status` (CHECK: running/completed/partial/failed), `total_considered`, `checked_ok`,
`drops_found`, `inconclusive`, `supplier_failures`, `skipped`, `retries`, `error_summary`.

All new columns are nullable so existing protections and runs remain valid.

---

## 4. Monitoring States

| Outcome | Meaning | Run status |
|---|---|---|
| `no_drop` | Fare comparable, no drop | completed |
| `drop_detected` | Qualifying drop, claim created | completed |
| `inconclusive` | Missing mandatory evidence | completed |
| `not_comparable` | Fare mismatch | completed |
| `supplier_failure` | Supplier timeout or error | failed |
| `expired` | Protection expired | skipped |
| `cancelled` | Protection cancelled | skipped |
| `already_claimed` | Active claim exists | skipped |
| `supplier_unavailable` | Unknown mode | skipped |

---

## 5. Safety Guarantees

### Demo protections

- `_check_demo` calls only `pds.demo_compare(db, prot)` — **no supplier call**, **no fare fabrication**.
- Claims get `demo_confirmed` status, which the refund service structurally rejects
  (`initiate_benefit_refund` requires status in `("confirmed", "benefit_pending")`).
- Verified by test: `test_demo_compare_called_without_simulated_fare`.

### No refund dispatch

- The monitoring module does NOT import `customer_refund_service`.
- It cannot call `initiate_benefit_refund`, `authorize_refund`, or `dispatch_attempt`.
- Verified by test: `test_monitoring_module_never_imports_refund_service`.

### Error sanitization

- `_sanitize_error()` strips credentials, tokens, keys, and passwords from error messages.
- Error details truncated to 500 characters.
- Verified by tests: `test_credentials_stripped`, `test_error_truncated`.

### Concurrency

- `SELECT ... FOR UPDATE SKIP LOCKED` prevents overlapping processing (PostgreSQL).
- Idempotent claim creation via partial unique index (`uq_price_drop_one_active_claim`).
- One protection's failure does not stop the batch.

### Claims boundary

The monitoring engine may:
- Detect fare drops
- Create claims via `create_claim()`

The monitoring engine does NOT:
- Approve claims
- Initiate refunds
- Authorize refunds
- Dispatch payments
- Send customer notifications

---

## 6. Test Results

### New monitoring engine tests: 34 passed

| Class | Count | Covers |
|---|---|---|
| `TestFindDueProtections` | 3 | Null next_check, past due, batch size |
| `TestSkipFutureDue` | 1 | Future next_check excluded |
| `TestExpiredCancelled` | 3 | Expired/cancelled protection handling |
| `TestSupplierDisabled` | 2 | Monitoring disabled / settings off |
| `TestDemoLiveSeparation` | 3 | Demo vs live dispatch, no cross-calls |
| `TestNoDrop` | 1 | Comparable fare, no price drop |
| `TestQualifyingDrop` | 1 | Drop detected, claim created |
| `TestInconclusive` | 1 | Inconclusive fare evidence |
| `TestFareMismatch` | 1 | Not comparable fare |
| `TestSupplierErrors` | 2 | Timeout recorded, error distinct from no-drop |
| `TestPartialBatchFailure` | 1 | One failure does not stop batch |
| `TestRetryBehaviour` | 1 | Retries on transient failure |
| `TestRateLimiting` | 1 | Batch size limits |
| `TestDuplicateProcessing` | 1 | Already-claimed protection skipped |
| `TestIdempotentClaimCreation` | 2 | Duplicate claim prevented, zero-benefit skipped |
| `TestMonitoringRunStats` | 1 | Run recorded with all fields |
| `TestTimestamps` | 2 | last_checked_at updated, next_check_at calculated |
| `TestNoRealRefund` | 2 | No refund service import, demo_confirmed status |
| `TestNoFabricatedFares` | 1 | demo_compare called without simulated fare |
| `TestBatchStatistics` | 1 | Batch tallies correct |
| `TestErrorSanitization` | 2 | Credentials stripped, error truncated |
| `TestFullPassEndToEnd` | 1 | Full monitoring pass demo no-drop |

### Targeted regression suites

| Suite | File | Passed | Failed |
|---|---|---|---|
| Cancellation refund | `test_customer_refunds.py` | **58** | 0 |
| Benefit refund | `test_price_drop_benefit_refund.py` | **22** | 0 |
| Price Drop service | `test_price_drop_service.py` | **99** | 0 |
| Price Lock | `test_flight_price_lock.py` | **27** | 0 |
| Frontend | 32 test files | **32** | 0 |
| **Monitoring engine** | `test_price_drop_monitor_service.py` | **34** | 0 |

### Full backend suite

| Metric | Value |
|---|---|
| Tests collected | 3354 |
| **Passed** | **3354** |
| **Failed** | **0** |
| Skipped | 33 |
| Errors | 0 |
| Warnings | 41 (all pre-existing deprecation warnings) |
| Duration | 365.71s (6m 5s) |
| DB guard | mode=isolated, 0 real-connection attempts |

**Zero regressions across the entire backend, including 34 new monitoring tests.**

---

## 7. PostgreSQL 18.4 Migration 0109 Verification

**Test database:** `pg18_mig0109_test` (disposable, dropped after verification)

### Upgrade through 0109

All 109 migrations ran cleanly on PG 18.4 (exit 0, 0 errors).

### Post-upgrade verification

| Item | Count |
|---|---|
| New protection columns | 3/3 |
| New monitor run columns | 9/9 |
| Batch table columns | 14/14 |
| Total tables | 88 |
| `alembic_version` | `0109_price_drop_monitoring` |

### Downgrade to 0108

| Item | Verified |
|---|---|
| Protection columns removed | 0 remaining |
| Monitor run columns removed | 0 remaining |
| Batch table dropped | Table not found |
| `alembic_version` | `0108` |

### Re-upgrade to 0109

| Item | Count |
|---|---|
| Protection columns restored | 3/3 |
| Monitor run columns restored | 9/9 |
| Batch table restored | 14/14 |
| Total tables | 88 |
| `alembic_version` | `0109_price_drop_monitoring` |

---

## 8. Branch, HEAD, and Work Preservation

### Source worktree: `flights-audit-ui-330cac`

| Item | Value |
|---|---|
| Branch | `claude/flights-audit-ui-330cac` |
| HEAD | `940088c5bfa58c81373a69f805fb6904d6751007` |
| HEAD commit | `feat(flights): Phase 3B — B2C flight rescheduling (demo mode)` |
| Commits ahead of main (`6052062`) | 3 |
| Modified tracked files | 25 |
| Untracked files | 37 (was 33 before Increment 3; +4 new files) |
| Total dirty files | 62 |

### New Increment 3 files (untracked)

1. `backend/alembic/versions/0109_price_drop_monitoring.py`
2. `backend/app/services/price_drop_monitor_service.py`
3. `backend/tests/test_price_drop_monitor_service.py`
4. `docs/increment-3-monitoring-report.md`

### Modified for Increment 3

1. `backend/app/models_customer.py` — added 3 Protection cols, 9 MonitorRun cols, MonitorBatch model

### All prior work preserved

- Phase 2: My Trips overlay + GST-on-Review (`0ad15fe`)
- Phase 3A: cancellation request + refund visibility (`12bac25`)
- Phase 3B: flight rescheduling (`940088c`)
- Increment 2 hardening report and Increment 2 price-drop hardening report
- Migration 0108 `down_revision` fix (uncommitted)

---

## 9. What Was NOT Built (Stop Conditions)

| Item | Status |
|---|---|
| Production scheduler / always-on worker | NOT implemented |
| Customer UI | NOT implemented |
| Admin UI | NOT implemented |
| Notification delivery | NOT implemented |
| Claim approval interface | NOT implemented |
| Refund execution changes | NOT implemented |
| Product C, D, or E | NOT implemented |
| No commits/pushes/merges | Confirmed: 0 new commits |
| No real payments/refunds during development | Confirmed: SQLite in-memory + test-database guard |

---

## 10. Verification Session Metadata

| Item | Value |
|---|---|
| Session | `claude/increment-2-hardening-report-71d738` |
| Session HEAD | `6052062` (main merge point) |
| PostgreSQL version | 18.4 (Windows x86_64) |
| Python version | 3.11 |
| Verification date | 2026-11-27 |
| Test database | `pg18_mig0109_test` (created, used, dropped) |

---

**Stopped.** Report complete. Ready for review before Increment 4.
