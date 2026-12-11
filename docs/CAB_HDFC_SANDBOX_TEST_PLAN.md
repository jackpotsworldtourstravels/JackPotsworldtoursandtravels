# Cab bookings — HDFC SmartGateway sandbox (UAT) test plan and blocker report

Status on 2026-12-07, branch `feat/b2c-admin-v2-modules`.

**No real HDFC UAT checkout has been made for a cab booking.** Everything in
"Proven" below was run against HDFC's API *faked in-process* (`tests/hdfc_fakes.py`)
or the MOCK provider. Nothing here claims the HDFC browser flow works for cabs.

---

## 1. What exists

| Piece | Where | Notes |
|---|---|---|
| Adapter | `backend/app/services/payments/hdfc_provider.py` | `create_checkout`, `checkout_redirect`, `fetch_order`, `verify_webhook` (Basic auth), `verify_return` (HMAC when `HDFC_SG_RESPONSE_KEY` set), `refund`, `fetch_refund` |
| Sandbox guard | `backend/app/services/payments/sandbox_guard.py` | A deployed host collects through a UAT gateway only with `ALLOW_SANDBOX_PAYMENTS=true` **and** a non-empty `SANDBOX_PAYMENT_CUSTOMER_IDS`; only those customers may open a checkout |
| Readiness check | `backend/scripts/check_hdfc_production.py` | Read-only; prints setting names and verdicts, never values |
| Cab checkout | `POST /api/customer/cab-bookings/{ref}/checkout` | Same idempotent checkout as other products |
| Return URL | `GET /api/payments/hdfc/return` | Shared; resolves the booking by order id (`payment_returns._booking_for` knows cab) |
| Webhook | `POST /api/webhooks/payments/hdfc` | Shared; recorded once per event id, then verified |
| Cab verifier | `backend/app/services/payment_verification_cab_service.py` | Captures only from a verified HDFC Order Status read, exact amount + order id; capture on a cancelled booking → full refund request (D5) |
| Refund | `customer_refund_service` → `get_provider_named(payment.provider)` | Same maker-checker desk as hotels / packages / flights |

## 2. Credentials and configuration found (presence only — no values read out)

Local `backend/.env`:

| Setting | State |
|---|---|
| `PAYMENT_PROVIDER` | `hdfc` |
| `PAYMENT_ENVIRONMENT` | `test` |
| `PAYMENT_MODE` | `real` |
| `HDFC_SG_BASE_URL` | a recognised **UAT** host |
| `HDFC_SG_MERCHANT_ID`, `HDFC_SG_API_KEY`, `HDFC_SG_WEBHOOK_USERNAME`, `HDFC_SG_WEBHOOK_PASSWORD` | set |
| `HDFC_SG_RESPONSE_KEY` | **unset** (return URL unsigned; every payment is still re-read from HDFC) |
| `FRONTEND_BASE_URL` / derived return URL | **the production domain** (`https://jackpotsworldtours.com/...`) |

`check_hdfc_production.py` locally: adapter constructs; 1 blocker for *live*
(`PAYMENT_ENVIRONMENT=test`, expected for sandbox); warnings: UAT host,
`DEPLOYED=false`, no response key.

## 3. Blockers to a genuine UAT browser test

1. **The return URL points at production.** A UAT checkout started from a laptop
   would send the customer back to `jackpotsworldtours.com`, which runs
   `PAYMENT_PROVIDER=none` and does not know the order. Not attempted.
2. **HDFC needs a public HTTPS return and webhook URL.** `localhost` is not
   reachable, and the HDFC dashboard's webhook URL is whatever was registered
   there (not verifiable from this repo).
3. **The staging host (`uat.jackpotsworldtours.com`) is behind on code and
   schema.** It was provisioned at migration head 0098 for the hotel-coupon
   branch; cabs need 0110 (and visa 0109). Deploying there needs your approval.
4. **Staging needs its own sandbox settings**: `ALLOW_SANDBOX_PAYMENTS=true`,
   `SANDBOX_PAYMENT_CUSTOMER_IDS=<test customer ids>`, the HDFC UAT keys,
   `FRONTEND_BASE_URL=https://uat.jackpotsworldtours.com`, and the HDFC dashboard
   webhook pointed at `https://uat.jackpotsworldtours.com/api/webhooks/payments/hdfc`.
5. **HDFC UAT test card / netbanking details** must come from HDFC's UAT
   documentation or the bank; none are stored in this repository.
6. **Two refund-desk staff accounts** on staging: one maker (admin role +
   `b2c.refunds.view`) and a different checker (`refund.authorize`). Refund
   approval threshold should be the production value (0 = always two people).

## 4. Proven without HDFC's network (automated)

| # | Case | Evidence |
|---|---|---|
| 1 | Success → confirmed once | `test_hdfc_cab.py::test_verified_webhook_confirms_once_and_duplicates_change_nothing`; mock: `test_customer_cab_api.py::test_signed_webhook_captures_and_confirms_and_queues_the_confirmation` |
| 2 | Failure recorded, booking stays pending | `test_hdfc_cab.py::test_a_failed_payment_is_recorded_and_confirms_nothing` |
| 3 | Checkout closed (no webhook) | sweep: `test_hdfc_cab.py::test_the_sweep_settles_a_payment_nothing_announced_and_survives_an_outage`; package/flight equivalents in `test_hdfc_products.py` |
| 4 | Refresh during payment | idempotent checkout: `test_customer_cab_api.py` (same order id returned, one payment row) |
| 5 | Duplicate callback | `test_hdfc_cab.py` (same event id → `duplicate`; new id → no second confirmation) |
| 6 | Invalid signature / credentials | `test_hdfc_cab.py::test_a_webhook_with_wrong_credentials_is_refused_before_anything_is_read`; return HMAC: `test_hdfc_provider.py::test_invalid_return_signature`, `test_missing_return_signature` |
| 7 | Underpayment | `test_hdfc_cab.py::test_under_payment_is_refused`; mock: `test_under_payment_does_not_confirm` |
| 8 | Capture after cancellation | `test_hdfc_cab.py::test_capture_after_the_rider_cancelled_opens_a_full_refund_not_a_revival` |
| 9 | Pending (HDFC says not yet charged) | `test_hdfc_cab.py::test_success_claimed_while_hdfc_says_pending_confirms_nothing` |
| 10 | Refund with two-person approval | `test_admin_cab_api.py::test_refund_desk_permission_matrix`, `test_admin_cancel_opens_a_full_refund_that_still_needs_two_people` (fake gateway) |

## 5. UAT procedure (run on staging once §3 is cleared)

Pre-flight on the staging host:
- `docker compose exec app python scripts/check_hdfc_production.py` — expect
  only the "live" blocker and the UAT-host warning.
- Startup log shows `Payments enabled: provider=hdfc environment=test` and the
  sandbox guard allow-list.
- A customer **not** in `SANDBOX_PAYMENT_CUSTOMER_IDS` is refused at checkout.

For each case, record: booking ref, HDFC order id, time, screenshots, the
`/api/customer/cab-bookings/{ref}` JSON, and the admin cab detail. Redact keys.

| # | Steps | Expected |
|---|---|---|
| 1 Success | Book a cab, Pay Now, complete with HDFC's UAT success card | Returned to the cab confirmation; booking `confirmed`, payment `captured`, timeline `payment_captured`, one email + one SMS queued; HDFC dashboard shows CHARGED for the same amount |
| 2 Failure | Pay with HDFC's UAT failure card / decline | Payment `failed`, booking `pending`, customer can retry within the payment window |
| 3 Checkout closed | Open the HDFC page, close the tab | Booking stays `pending`; after the sweep interval the payment is re-read (still pending/expired); no confirmation |
| 4 Refresh | Refresh the HDFC page mid-payment, and press Pay Now twice | One HDFC order id; at most one capture |
| 5 Duplicate callback | Ask HDFC to resend the webhook, or replay the return URL | Second delivery `duplicate` / no-op; still one confirmation |
| 6 Invalid signature | `curl` the webhook with wrong Basic auth; tamper a return-URL parameter (with response key set) | 401 / refused; booking unchanged |
| 7 Underpayment | Not producible through HDFC's hosted page; covered by automated test only | — |
| 8 Capture after cancel | Start payment, cancel the booking in another tab, then complete payment | Booking stays `cancelled`; a full-refund cancellation request appears on the refund desk; nothing auto-refunded |
| 9 Pending | Use an HDFC UAT pending scenario if offered | Booking `pending`; reconcile later settles it |
| 10 Refund | Admin-cancel a paid booking; maker starts the refund; checker approves | Maker sees `awaiting_approval`; maker cannot approve own; checker approves; HDFC refund id recorded; HDFC dashboard shows the refund |

Afterwards: turn `ALLOW_SANDBOX_PAYMENTS` off, stop the staging instance, and
record results in `docs/HDFC_UAT_EVIDENCE.md`.
