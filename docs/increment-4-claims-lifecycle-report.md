# JackpotsWorld — Product B, Increment 4: Claims Lifecycle and Payout Workflow

**Branch:** `claude/flights-audit-ui-330cac`  
**HEAD:** `940088c` (unchanged — no commits made)  
**Status:** ALL FILES UNCOMMITTED (per instruction)  
**Date:** 2026-11-28

---

## 1. Architecture Audit

Before writing any code, the existing claim workflow was traced end-to-end:

| Step | Source | Key finding |
|------|--------|-------------|
| Claim creation | `price_drop_service.create_claim()` | Assigns `demo_confirmed` for demo, `confirmed` for live. Caps benefit by payment remaining. Idempotent via partial unique index. |
| Benefit refund entry | `customer_refund_service.initiate_benefit_refund()` | Requires claim.status in `("confirmed", "benefit_pending")`. Creates RefundAttempt with `source_type="price_drop_benefit"`. |
| Maker-checker | `customer_refund_service.authorize_refund()` | Enforces `initiated_by ≠ approver`, requires `refund.authorize`. |
| Dispatch | `customer_refund_service.dispatch_attempt()` | Resolves payment from correct source (claim or cancellation), re-checks balance, commits as processing, calls provider. |
| Finalise | `customer_refund_service._finalise_benefit_success()` | Marks claim `benefit_paid` if full benefit disbursed. |
| Payment resolution | `price_drop_service._resolve_payment_remaining_minor()` | DB-sourced, never caller-supplied. |
| Demo gate | `demo_confirmed` status | Structurally excluded from `initiate_benefit_refund` (requires `confirmed` or `benefit_pending`). |

**Gap identified:** No pre-refund review/approval workflow exists. Claims go straight from `confirmed` → `benefit_pending` → refund service. Increment 4 fills this gap with `pending_review` → `approved` states.

---

## 2. Claim Lifecycle

```
detected → confirmed → pending_review → approved → benefit_pending → benefit_processing → benefit_paid
                                       ↘ rejected
                      ↘ rejected

demo_confirmed → (terminal, no payout possible)
```

### New statuses added
- **`pending_review`** — maker has submitted the claim for review; validation passed.
- **`approved`** — checker has approved; benefit recalculated from stored data; ready for payout.

### Existing statuses preserved
`detected`, `confirmed`, `demo_confirmed`, `benefit_pending`, `benefit_processing`, `benefit_paid`, `rejected`, `expired` — all unchanged.

---

## 3. Schema Changes — Migration 0110

**File:** `backend/alembic/versions/0110_claim_lifecycle.py`  
**Revision chain:** `0109_price_drop_monitoring` → `0110_claim_lifecycle`

### Columns added to `customer_price_drop_claims`

| Column | Type | Nullable | Purpose |
|--------|------|----------|---------|
| `reviewed_by_user_id` | BigInteger | Yes | Admin who submitted claim for review |
| `reviewed_at` | DateTime(tz) | Yes | Timestamp of review submission |
| `approved_at` | DateTime(tz) | Yes | Timestamp of approval |
| `approved_by_user_id` | BigInteger | Yes | Admin who approved (must ≠ reviewer) |
| `rejection_reason` | String(500) | Yes | Mandatory reason when rejecting |
| `refund_initiated_at` | DateTime(tz) | Yes | When payout was initiated |
| `paid_at` | DateTime(tz) | Yes | When benefit was fully paid |

### CHECK constraint updated
```sql
-- Before (0108):
status IN ('detected', 'confirmed', 'demo_confirmed', 'benefit_pending',
           'benefit_processing', 'benefit_paid', 'rejected', 'expired')

-- After (0110):
status IN ('detected', 'confirmed', 'demo_confirmed', 'pending_review', 'approved',
           'benefit_pending', 'benefit_processing', 'benefit_paid', 'rejected', 'expired')
```

### PG18 migration verification — PASSED
**Verified on local PostgreSQL 18.4** (x86_64-windows, msvc-19.44.35226) using a disposable database (`increment4_mig_test_disposable`), created and dropped within the test run. The application database was not used or modified.

| Step | Result |
|------|--------|
| `alembic upgrade head` (0001→0110) | PASS — head = `0110_claim_lifecycle` |
| 7/7 new columns present | PASS — all nullable, correct types |
| CHECK constraint includes `pending_review` + `approved` | PASS |
| Insert claims across all 10 statuses | 4/10 inserted (6 blocked by partial unique index `uq_price_drop_one_active_claim` — expected: only one active claim per protection) |
| CHECK rejects invalid status | PASS |
| `alembic downgrade` to `0109_price_drop_monitoring` | PASS — 0/7 columns remain, CHECK reverted |
| `alembic upgrade` to `0110_claim_lifecycle` | PASS — 7/7 columns restored, CHECK restored |
| Cancellation + benefit refund regression (135 tests) | PASS — 135 passed, 0 failed |

Column verification detail:
```
approved_at:          timestamp with time zone (nullable=YES)
approved_by_user_id:  bigint                   (nullable=YES)
paid_at:              timestamp with time zone (nullable=YES)
refund_initiated_at:  timestamp with time zone (nullable=YES)
rejection_reason:     character varying        (nullable=YES)
reviewed_at:          timestamp with time zone (nullable=YES)
reviewed_by_user_id:  bigint                   (nullable=YES)
```

---

## 4. Claim Review and Validation Service

**File:** `backend/app/services/price_drop_claim_service.py` (~370 lines)

### Core functions

| Function | Permission | Description |
|----------|-----------|-------------|
| `validate_claim(db, claim)` | — | 10-gate eligibility check: demo status, protection validity, evidence completeness, benefit amount, payment verification, already-paid, remaining refundable |
| `recalculate_benefit(db, claim)` | — | Recalculates from stored data applying configured caps, payment remaining, already-paid deductions. Never trusts caller. |
| `submit_for_review(db, claim_ref, actor)` | `refund.execute` | confirmed → pending_review. Validates claim before accepting. |
| `approve_claim(db, claim_ref, actor)` | `refund.authorize` | pending_review → approved. Maker-checker enforced. Re-validates. Recalculates benefit. |
| `reject_claim(db, claim_ref, actor, reason)` | `refund.execute` or `refund.authorize` | Mandatory reason. Blocks on `benefit_paid` and `benefit_processing`. |
| `initiate_payout(db, claim_ref, actor, audit)` | `refund.execute` | approved → benefit_pending, then delegates to `refund_svc.initiate_benefit_refund()`. |
| `get_claim(db, claim_ref)` | — | Single claim lookup |
| `get_claim_detail(db, claim_ref)` | — | Full detail with protection, evidence, refund attempts, monitor runs, validation |
| `list_claims(db, ...)` | — | Paginated with filters |
| `claim_history(db, claim_ref)` | — | Refund attempt audit trail |

### Validation gates (10 checks)

1. Demo claims cannot be approved for payout
2. Claim status must be `confirmed` or `pending_review`
3. Protection must exist
4. Protection must be `active` or `claimed` (settle_if_expired applied)
5. Protection must not be `demo` mode
6. Comparison evidence must exist with route and departure date
7. Comparison outcome must be `comparable`
8. Benefit must be > 0
9. Must have a captured payment on the booking
10. Must not be already fully paid

### Benefit recalculation

- Sources benefit from stored claim data, never from caller
- Applies configured caps (percentage or fixed mode)
- Caps by protection's max_benefit_minor
- Caps by payment remaining (DB-sourced)
- Deducts already-paid (succeeded + processing refund attempts)
- Integer minor units throughout

---

## 5. Maker-Checker Enforcement

The claim lifecycle enforces maker-checker at TWO levels:

### Level 1 — Claim review
- **Maker (reviewer):** Submits claim for review (`submit_for_review`, requires `refund.execute`)
- **Checker (approver):** Approves claim (`approve_claim`, requires `refund.authorize`)
- **Guard:** `claim.reviewed_by_user_id ≠ actor.user_id` enforced at approval time
- **Error:** `ClaimError("self_approval", ...)` with HTTP 403

### Level 2 — Refund maker-checker (existing)
- After claim approval, `initiate_payout` delegates to the existing `initiate_benefit_refund`
- The existing refund service enforces its own maker-checker at the refund level
- No second refund engine was created

---

## 6. Refund Integration

### Design: reuse, not replace
The claim service does NOT:
- Create a second refund engine
- Import payment providers directly
- Call live payment-provider refund APIs
- Dispatch real refunds

It DOES:
- Transition claim to `benefit_pending` before calling the existing refund service
- Delegate to `refund_svc.initiate_benefit_refund(db, claim_ref, actor, audit=audit)`
- Trust the refund service's own guards (FOR UPDATE locking, payment verification, one-in-flight)

### Safety chain
```
initiate_payout(claim_ref)
  → verify claim.status == "approved"
  → set claim.status = "benefit_pending"
  → commit
  → refund_svc.initiate_benefit_refund(claim_ref)
      → lock claim FOR UPDATE
      → verify claim.status in ("confirmed", "benefit_pending")
      → resolve payment from booking
      → verify remaining_refundable > 0
      → create RefundAttempt(source_type="price_drop_benefit")
      → dispatch to provider (or manual_required for TrustBrick)
```

---

## 7. Financial Safety Guarantees

| Guarantee | How enforced |
|-----------|-------------|
| Demo claims never produce real refund attempts | `demo_confirmed` excluded from `initiate_benefit_refund` status check |
| Benefit amount DB-sourced | `recalculate_benefit` reads from claim + protection + settings, never caller |
| Payment remaining DB-sourced | `_resolve_payment_remaining_minor(db, protection)` |
| No double-payout | Partial unique index `uq_refund_attempt_one_claim_in_flight` |
| Maker ≠ checker | `reviewed_by_user_id ≠ actor.user_id` at claim level |
| No direct provider bypass | Service does not import `payments` module |
| All transitions validated | Each function checks claim status before modifying |
| Idempotent operations | Already-in-target-state returns without error |

---

## 8. Customer and Admin APIs

### Admin API — `backend/app/routers/admin_price_drop_claims.py`

| Method | Path | Permission | Description |
|--------|------|-----------|-------------|
| GET | `/api/admin/price-drop-claims` | `refund.view` | List claims with filters |
| GET | `/api/admin/price-drop-claims/{ref}` | `refund.view` | Detail with evidence |
| GET | `/api/admin/price-drop-claims/{ref}/history` | `refund.view` | Refund attempts |
| POST | `/api/admin/price-drop-claims/{ref}/submit-review` | `refund.execute` | Maker submits |
| POST | `/api/admin/price-drop-claims/{ref}/approve` | `refund.authorize` | Checker approves |
| POST | `/api/admin/price-drop-claims/{ref}/reject` | `refund.execute` or `refund.authorize` | Reject with reason |
| POST | `/api/admin/price-drop-claims/{ref}/payout` | `refund.execute` | Initiate benefit refund |

All endpoints audited via `b2c_audit.record_independently()`.  
All endpoints gated by `require_b2c_access`.

### Customer API — `backend/app/routers/customer_price_drop_claims.py`

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/api/customer/price-drop-claims` | Customer | List my claims |
| GET | `/api/customer/price-drop-claims/{ref}` | Customer | My claim details (admin fields stripped) |
| GET | `/api/customer/price-drop-claims/{ref}/status` | Customer | Simplified status + refund history |

Customer endpoints:
- Strip `validation`, `monitor_runs`, `initiated_by_user_id`, `approved_by_user_id`, `failure_reason`
- Enforce `claim.customer_id == authenticated_customer.customer_id`
- Read-only — customers cannot approve, reject, or initiate refunds

---

## 9. Audit Trail

Every admin action is recorded via the existing B2C audit system:

| Action | Outcome | Entity |
|--------|---------|--------|
| `price_drop_claim.submit_review` | SUCCESS/FAILURE | `customer_price_drop_claim` |
| `price_drop_claim.approve` | SUCCESS/FAILURE | `customer_price_drop_claim` |
| `price_drop_claim.reject` | SUCCESS/FAILURE | `customer_price_drop_claim` |
| `price_drop_claim.payout` | SUCCESS/FAILURE | `customer_price_drop_claim` |

Payout uses `b2c_audit.success_hook()` for the refund attempt, following the same Approach C pattern as `admin_cancellations.py`.

---

## 10. Test Coverage

### New test file: `backend/tests/test_price_drop_claim_service.py`

**44 tests across 12 test classes:**

| Class | Tests | Coverage |
|-------|-------|----------|
| `TestSubmitForReview` | 4 | confirmed → pending_review, idempotent, wrong state, permission |
| `TestApproval` | 4 | pending_review → approved, idempotent, wrong state, permission |
| `TestMakerChecker` | 3 | initiator cannot approve, different person can, repeated approval idempotent |
| `TestRejection` | 6 | with reason, without reason, idempotent, already paid, processing refund, rejected cannot enter pipeline |
| `TestValidation` | 7 | valid eligible, demo ineligible, expired protection, missing evidence, zero benefit, no captured payment, incomparable fare |
| `TestRecalculation` | 3 | from stored data, respects max cap, deducts already paid |
| `TestRefundSafety` | 4 | uses existing service, demo cannot payout, duplicate prevented, no direct provider bypass |
| `TestProviderOutcomes` | 5 | success, failure, timeout/uncertain, manual_required, awaiting_approval |
| `TestClaimQueries` | 5 | get detail, list filtered, claim history, nonexistent claim, nonexistent detail |
| `TestAlreadyPaid` | 1 | validation flags already-paid |
| `TestPermissions` | 2 | reject requires permission, payout requires refund.execute |
| **Total** | **44** | |

### Test infrastructure
- SQLite in-memory (`create_engine("sqlite://")`)
- Test-database guard: `mode=isolated`
- No real provider calls
- No real database connections
- Mocked: `_has` (permission), `pds.settle_if_expired`, `pds.settings`, `pds._resolve_payment_remaining_minor`, `refund_svc.initiate_benefit_refund`

---

## 11. Regression Results

### Targeted regression suites

| Suite | Passed | Skipped | Failed |
|-------|--------|---------|--------|
| Price drop benefit refund | 22 | 0 | 0 |
| Price drop service | 102 | 0 | 0 |
| Price drop monitoring | 34 | 0 | 0 |
| Customer refunds | 55 | 0 | 0 |
| **Targeted total** | **213** | **0** | **0** |

### Full backend suite

| Metric | Value |
|--------|-------|
| Collected | 3431 |
| Passed | 3398 |
| Skipped | 33 |
| Failed | 0 |
| Errors | 0 |
| Duration | 352.27s (5:52) |
| Warnings | 41 (all pre-existing deprecation) |

### Delta from Increment 3
| | Increment 3 | Increment 4 | Delta |
|-|-------------|-------------|-------|
| Passed | 3354 | 3398 | +44 |
| Skipped | 33 | 33 | 0 |
| Failed | 0 | 0 | 0 |

The +44 exactly matches the 44 new Increment 4 tests. Zero regressions.

---

## 12. Files Modified/Created

### Increment 4 — new files (5)

| File | Lines | Purpose |
|------|-------|---------|
| `backend/alembic/versions/0110_claim_lifecycle.py` | ~90 | Migration: 7 columns + CHECK update |
| `backend/app/services/price_drop_claim_service.py` | ~370 | Claim lifecycle service |
| `backend/app/routers/admin_price_drop_claims.py` | ~230 | Admin API (7 endpoints) |
| `backend/app/routers/customer_price_drop_claims.py` | ~104 | Customer API (3 endpoints) |
| `backend/tests/test_price_drop_claim_service.py` | ~790 | 44 tests across 12 classes |

### Increment 4 — modified files (2)

| File | Change |
|------|--------|
| `backend/app/models_customer.py` | 7 new Mapped columns on CustomerPriceDropClaim + CHECK constraint updated |
| `backend/app/main.py` | 2 new router imports + 2 router registrations |

### Worktree totals

| Category | Count |
|----------|-------|
| Modified tracked files | 25 |
| Untracked files | 43 |
| **Total dirty** | **68** |

---

## 12b. Payout Flow Safety Audit

Each property was verified by reading the source code at the exact lines listed.

### Property 1: Claim approval does NOT automatically dispatch a refund

**CONFIRMED.** `approve_claim()` (line 244–296 of `price_drop_claim_service.py`) sets `claim.status = "approved"` and commits. It does NOT call `initiate_payout()` or `initiate_benefit_refund()`. An explicit, separate `POST .../payout` call is required.

### Property 2: Maker-checker authorisation is required

**CONFIRMED at two levels:**

1. **Claim level** (Increment 4): `approve_claim()` requires `refund.authorize` permission (line 250), which is distinct from `submit_for_review()`'s `refund.execute` (line 212). Different permission scopes enforce separation.

2. **Refund level** (existing): `initiate_benefit_refund()` creates the attempt with `approval_required=True` when `amount >= refund_approval_threshold_minor` (line 543, calling `approval_required()` at line 244). When `approval_required` is True, the function returns `"awaiting_approval"` (line 572) instead of calling `dispatch_attempt()`. A separate `authorize_refund()` call (line 579) is needed, requiring `refund.authorize` permission.

### Property 3: The initiator cannot authorise their own refund

**CONFIRMED at two levels:**

1. **Claim level**: `approve_claim()` line 264: `if claim.reviewed_by_user_id == actor_id: raise ClaimError("self_approval", ...)`.

2. **Refund level**: `authorize_refund()` line 596: `if attempt.initiated_by_user_id == actor.user_id: raise RefundError("self_approval", ...)`.

Both raise HTTP 403 and prevent execution.

### Property 4: Demo claims cannot reach real refund execution

**CONFIRMED via structural exclusion chain:**

1. `validate_claim()` line 98–100: Returns `{eligible: False}` immediately for `demo_confirmed`.
2. `submit_for_review()` line 224–229: Calls `validate_claim()` and rejects if ineligible.
3. `initiate_benefit_refund()` line 497: Status gate requires `("confirmed", "benefit_pending")` — `demo_confirmed` is blocked.
4. `demo_confirmed` has no transition path to `confirmed` or `pending_review` in any service function.

A demo claim cannot progress past `demo_confirmed` through any code path.

### Property 5: Provider success, not merely submission, is required to mark a claim paid

**CONFIRMED.** `_finalise_benefit_success()` (line 838–865 of `customer_refund_service.py`) is the ONLY code that sets `claim.status = "benefit_paid"`. It is called from exactly two locations:

1. `dispatch_attempt()` line 768: Only when `refund.status == P_REFUNDED` (the provider confirmed success).
2. `record_manual_refund()` line 939: Only when an operator verifies the refund was completed externally.

Both require actual confirmation of payment completion. Neither submission (`initiate_benefit_refund`) nor claim approval (`approve_claim`) sets `benefit_paid`.

---

## 13. What Was NOT Done (per instruction)

- ❌ Customer UI
- ❌ Admin UI
- ❌ WhatsApp, SMS or email notifications
- ❌ Production scheduler
- ❌ Real refund dispatch
- ❌ Live payment-provider integration
- ❌ Product C, D or E
- ❌ No commit, push, merge, PR or deploy
- ❌ No credentials, payment secrets or sensitive passenger data logged
- ❌ No fabricated payment captures
- ❌ No demo claims treated as payable
- ❌ No live execution path enabled

---

## 14. Stop Conditions

| Condition | Status |
|-----------|--------|
| All new tests pass | ✅ 44/44 |
| Zero regressions in full backend suite | ✅ 3398 passed, 0 failed |
| No real money movement | ✅ Structurally impossible (demo gate + no provider imports) |
| No real refund dispatched | ✅ All provider calls mocked in tests |
| No production configuration changed | ✅ No config files touched |
| Migration verified on PG18.4 | ✅ PASS — up/down/up cycle verified on local PG 18.4, disposable DB |
| Nothing committed | ✅ All files uncommitted |
| Payout flow audit (5 properties) | ✅ All 5 confirmed in source |
