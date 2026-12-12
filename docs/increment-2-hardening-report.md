# Product B Increment 2 — Hardening Verification Report

**Date:** 2026-11-27
**Verified by:** Independent session `claude/increment-2-hardening-report-71d738`
**Source branch:** `claude/flights-audit-ui-330cac` — HEAD `940088c`
**Source worktree:** `flights-audit-ui-330cac`
**PostgreSQL:** 18.4 (local, `127.0.0.1:5432`)
**Status:** All work UNCOMMITTED. No commits, pushes, merges, or deploys made.

---

## 1. Migration 0108 — PostgreSQL 18.4 Verification

**Test database:** `pg18_mig0108_test` (disposable, dropped after verification)

### Finding: `down_revision` mismatch (fixed during verification)

Migration 0108 originally declared `down_revision = "0107"`, but 0107's revision ID
is `"0107_price_drop_protection"` (the full slug). Alembic raised `KeyError: '0107'`.
**Fixed in-place** to `down_revision = "0107_price_drop_protection"` before the upgrade
could proceed. This fix is in the uncommitted file; it must be preserved when committing.

### Upgrade through 0108

All 108 migrations ran cleanly on PG 18.4 (exit 0, 0 errors):

```
0001_initial -> ... -> 0106_flight_products_price_lock
-> 0107_price_drop_protection -> 0108_price_drop_snapshot_hardening
```

### 8 new columns on `customer_price_drop_protections`

| Column | Type | Nullable |
|---|---|---|
| `original_return_date` | date | YES |
| `original_fare_family` | character varying(80) | YES |
| `original_baggage_allowance` | character varying(200) | YES |
| `original_cancellation_conditions` | character varying(200) | YES |
| `original_change_conditions` | character varying(200) | YES |
| `original_taxes_minor` | bigint | YES |
| `original_fees_minor` | bigint | YES |
| `original_total_minor` | bigint | YES |

All nullable so existing protections remain valid.

### CHECK constraint on `customer_price_drop_claims.status`

```sql
CHECK (status IN ('detected', 'confirmed', 'demo_confirmed', 'benefit_pending',
                  'benefit_processing', 'benefit_paid', 'rejected', 'expired'))
```

`demo_confirmed` is present in the vocabulary.

### Downgrade to 0107

- 8 columns removed: verified (0 matching columns after downgrade).
- `demo_confirmed` removed from CHECK: verified.
- `alembic_version` = `0107_price_drop_protection`.

### Re-upgrade to 0108

- 8 columns restored: **8/8 PASS**
- `demo_confirmed` in CHECK: **PASS**
- `alembic_version` = `0108`
- All 87 existing tables readable, schema intact.

---

## 2. Refund Calculation — DB-Sourced, Not Caller-Supplied

### Proof chain (code-traced)

1. **`compare_fares(db, protection, new_fare)`** (`price_drop_service.py:418`)
   - Signature has **no** `payment_remaining_minor` parameter.
   - Benefit computed by `_calculate_benefit(db, protection, raw_drop)`.
   - **No payment data at comparison time.**

2. **`_calculate_benefit(db, protection, drop_minor)`** (`price_drop_service.py:695`)
   - Caps: `min(raw, drop_minor)` then `min(benefit, max_benefit_minor)` then `max(benefit, 0)`.
   - **No payment remaining in this function.**

3. **`create_claim(db, protection, customer, comparison)`** (`price_drop_service.py:766`)
   - At line 820: `remaining = _resolve_payment_remaining_minor(db, prot)`.
   - Applies: `benefit = min(benefit, remaining)`.
   - **This is the only place the payment cap enters.**

4. **`_resolve_payment_remaining_minor(db, protection)`** (`price_drop_service.py:973`)
   - Calls `booking_payment_rows(db, booking_ref)` — **DB query**.
   - Finds `CAPTURED` payment row — **DB record**.
   - `captured_minor = int(Decimal(str(row.amount)) * 100)` — **from DB row**.
   - Sums committed refund attempts (`succeeded` + `processing`) — **DB query**.
   - Returns `max(captured_minor - committed, 0)`.

5. **`initiate_benefit_refund(db, claim_ref, actor)`** (`customer_refund_service.py:480`)
   - `benefit_target = int(claim.benefit_minor)` — **from DB claim row**.
   - `already = _claim_committed_minor(db, claim_ref)` — **DB sum**.
   - `_check_against_payment(db, ctx, amount)` — **DB-level check**.

### Signature inspection tests (adversarial)

```
test_cannot_supply_payment_remaining             -> "payment_remaining_minor" not in compare_fares params
test_cannot_supply_payment_remaining_to_calculate -> not in calculate_benefit params
test_claim_capped_by_payment_remaining           -> 200.00 captured, 20000 minor cap applied by DB
```

**Verdict: remaining refundable amount is derived entirely from persisted payment
and refund-attempt records. No caller-supplied value enters the financial path.**

---

## 3. `demo_confirmed` Cannot Enter Any Real Refund or Provider Path

### Gate analysis

The **only** entry point for a price-drop benefit refund is:

```python
# customer_refund_service.py:497
def initiate_benefit_refund(db, claim_ref, actor, ...):
    claim = _lock_claim(db, claim_ref)
    if claim.status not in ("confirmed", "benefit_pending"):
        raise RefundError(...)
```

Since `"demo_confirmed"` is not in `{"confirmed", "benefit_pending"}`, the function
**raises before creating any refund attempt**.

### Downstream functions — no bypass

| Function | Creates attempt? | Bypasses status check? |
|---|---|---|
| `authorize_refund` (line 579) | No — operates on existing attempt | No |
| `dispatch_attempt` (line 607) | No — sends existing attempt to provider | No |
| `record_manual_refund` (line 870) | Yes, but only for `cancellation_ref` | N/A — not reachable for claims |
| `apply_provider_refund` (line 721) | No — records provider result | No |
| `handle_refund_event` (line 1034) | No — correlates webhook | No |

### Claim creation gate

`create_claim()` assigns:
```python
status = "demo_confirmed" if prot.purchase_mode == "demo" else "confirmed"
```

A demo protection's claim is **always** `demo_confirmed`. The refund service **always** rejects it.

### Test coverage

```
test_demo_protection_produces_demo_confirmed  -> cl.status == "demo_confirmed"
test_live_protection_produces_confirmed       -> cl.status == "confirmed"
```

**Verdict: `demo_confirmed` claims are structurally excluded from every real refund
execution and provider dispatch path.**

---

## 4. Strict Fare-Equivalence Tests — Missing Evidence Rejection

### 3-state outcome model

| Outcome | Meaning | `equivalent` property |
|---|---|---|
| `comparable` | All 12 dimensions verified | `True` |
| `not_comparable` | At least 1 confirmed mismatch | `False` |
| `inconclusive` | No mismatches, but mandatory evidence missing | `False` |

Both `not_comparable` and `inconclusive` block claim creation because
`create_claim()` requires `comparison.equivalent` (i.e. `outcome == "comparable"`).

### Missing mandatory evidence produces `inconclusive` (rejected)

| Missing field | Test | Outcome |
|---|---|---|
| Origin + Destination | `test_inconclusive_missing_route` | inconclusive |
| Departure date | `test_inconclusive_missing_departure_date` | inconclusive |
| Return date (round-trip) | `test_round_trip_missing_return_date` | inconclusive |
| Cabin class | `test_inconclusive_missing_cabin` | inconclusive |
| Currency | `test_inconclusive_missing_currency` | inconclusive |
| Fare family | `test_fare_family_missing_inconclusive` | inconclusive |

### Mismatch produces `not_comparable` (rejected)

| Dimension | Test |
|---|---|
| Route | `test_not_comparable_route_mismatch` |
| Return date | `test_round_trip_return_date_mismatch` |
| Fare family | `test_fare_family_mismatch` |
| Baggage | `test_baggage_mismatch` |
| Cancellation conditions | `test_cancellation_conditions_mismatch` |
| Change conditions | `test_change_conditions_mismatch` |
| Negative fare | `test_negative_fare_rejected` |
| Missing fare_minor | `test_missing_fare_minor_rejected` |

### Precedence

`test_not_comparable_beats_inconclusive` — when both a mismatch and missing evidence
exist, `not_comparable` wins (the stricter rejection).

### Headline vs total drop (anti-fraud)

`test_headline_drop_but_total_unchanged` — lower headline fare with unchanged `total_minor`
is **not** a qualifying drop.

**Verdict: all missing mandatory evidence produces `inconclusive` (blocks claims).
All mismatches produce `not_comparable` (blocks claims). No silent pass-through.**

---

## 5. Regression Results

### Full backend suite

| Metric | Value |
|---|---|
| Tests collected | 3353 |
| **Passed** | **3320** |
| **Failed** | **0** |
| Skipped | 33 |
| Errors | 0 |
| Warnings | 41 (all pre-existing deprecation warnings) |
| Duration | 16737.02s (4h 38m 57s) |
| DB guard | `mode=isolated`, 0 real-connection attempts |

**Zero regressions across the entire backend.**

### Targeted suites (individually confirmed)

| Suite | File | Passed | Failed |
|---|---|---|---|
| Cancellation refund | `test_customer_refunds.py` | **58** | 0 |
| Benefit refund | `test_price_drop_benefit_refund.py` | **22** | 0 |
| Price Drop service | `test_price_drop_service.py` | **99** | 0 |
| Price Lock | `test_flight_price_lock.py` | **27** | 0 |
| Frontend | 32 test files | **32** | 0 |

Additional refund-related suites (all passing):
- `test_customer_refunds_http.py`: 11 passed
- `test_flight_cancellation_policy.py`: 11 passed
- `test_phase13_bookings_cancellations_http.py`: 37 passed
- `test_customer_refunds_postgres.py`: 5 skipped (requires live PG, expected)

### New hardening tests: 31

| Class | Count | Covers |
|---|---|---|
| `TestThreeStateOutcome` | 7 | comparable / not_comparable / inconclusive outcomes |
| `TestReturnDate` | 4 | round-trip return date match / mismatch / missing / one-way ignores |
| `TestFareConditions` | 5 | fare_family, baggage, cancellation, change conditions |
| `TestTotalPayableDrop` | 3 | headline drop without total, total drop qualifies, fallback |
| `TestAdversarialInputs` | 10 | negative fare, missing fare, payment_remaining not in API, benefit caps |
| `TestDemoClaimStatus` | 2 | demo produces demo_confirmed, live produces confirmed |

---

## 6. Branch, HEAD, and Work Preservation

### Source worktree: `flights-audit-ui-330cac`

| Item | Value |
|---|---|
| Branch | `claude/flights-audit-ui-330cac` |
| HEAD | `940088c5bfa58c81373a69f805fb6904d6751007` |
| HEAD commit | `feat(flights): Phase 3B — B2C flight rescheduling (demo mode)` |
| Commits ahead of main (`6052062`) | 3 |
| Modified tracked files | 25 |
| Untracked files | 32 |
| Total dirty files | 57 |

### All prior committed work preserved

Verified — all commits present in log, including:
- Phase 2: My Trips overlay + GST-on-Review (`0ad15fe`)
- Phase 3A: cancellation request + refund visibility (`12bac25`)
- Phase 3B: flight rescheduling (`940088c`)
- MMT integration: TBO booking-path, GST invoice, service registry (merged via PR #70)
- All prior main-branch work (PRs #54 through #69)

### No destructive operations performed

- No commits made
- No pushes or merges
- No branch changes
- No file deletions
- No PRs created or deployed
- One in-place fix: migration 0108 `down_revision` corrected (uncommitted)

---

## 7. Issues Found During Verification

### Issue 1: Migration 0108 `down_revision` mismatch (FIXED)

**Severity:** Blocker (migration chain broken)
**File:** `backend/alembic/versions/0108_price_drop_snapshot_hardening.py`
**Problem:** `down_revision = "0107"` but should be `"0107_price_drop_protection"`.
**Fix applied:** Changed to `down_revision = "0107_price_drop_protection"`.
**Verified:** Full up/down/up cycle succeeded after fix.

### No other issues found

---

## 8. What Was NOT Changed

| Item | Status |
|---|---|
| No monitoring scheduler/worker | Confirmed: not implemented |
| No notifications | Confirmed: not implemented |
| No UI | Confirmed: not implemented |
| No commits/pushes/merges | Confirmed: 0 new commits |
| Existing refund maker-checker | Confirmed: untouched |
| `flight_products_service.py` | Confirmed: not modified |
| Price Lock service | Confirmed: not modified |
| No real payments/refunds during development | Confirmed: SQLite in-memory + test-database guard |

---

## Verification Session Metadata

| Item | Value |
|---|---|
| Verifier session | `claude/increment-2-hardening-report-71d738` |
| Verifier HEAD | `6052062` (main merge point) |
| PostgreSQL version | 18.4 (Windows x86_64) |
| Python version | 3.11 |
| Verification date | 2026-11-27 |
| Test database | `pg18_mig0108_test` (created, used, dropped) |

---

**Stopped.** Report complete. Ready for review before Increment 3.
