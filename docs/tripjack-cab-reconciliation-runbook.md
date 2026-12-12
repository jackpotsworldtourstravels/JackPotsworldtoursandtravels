# TripJack cab booking — manual reconciliation runbook

For a booking stuck in one of the two states the automatic sweep (Phase 2)
will never touch on its own: **`booking_creation_unknown`** or
**`payment_unknown`**. Both mean the same thing: a write to TripJack timed
out or the connection failed, so we genuinely do not know whether TripJack's
side completed it. Guessing is not allowed — resolve it with TripJack
directly, then record the outcome with one of the two actions below.

## 1. Gather what TripJack support will ask for

- Our booking reference (`booking_ref`, e.g. `JPC000123`)
- Pickup date/time and journey type (airport transfer / outstation / local)
- The passenger's name and phone number
- Roughly when the call was made (`customer_cab_tripjack_attempts.started_at`
  for the `started`/`timeout` row on this booking)

## 2. Ask TripJack support

> "Our system sent a booking/payment request for \[pickup date/time,
> passenger name, route\] around \[time\] and never received a response. Can
> you confirm whether a booking was created on your side, and if so, its
> booking ID and current status?"

## 3. Record the outcome

**If TripJack confirms nothing was created** (safe to let the normal path
try again):

```python
from app.services import tripjack_cab_booking_lifecycle as lifecycle
lifecycle.clear_to_retry(db, booking, admin_name="<your name>", note="TripJack support (ticket #...) confirmed nothing was created.")
```

**If TripJack confirms a booking DOES exist** (recover it rather than risk a
duplicate):

```python
lifecycle.attach_known_vendor_id(
    db, booking, vendor_booking_id="<TripJack's booking id>",
    admin_name="<your name>", note="TripJack support (ticket #...) confirmed booking <id> exists.",
)
```

This re-fetches `get_booking_details` to recover the real `totalPrice` and
runs the same price check a normal response would have — if TripJack's price
increased beyond tolerance, the booking lands in
`price_increase_pending_consent` exactly as it would have otherwise (see
below).

A `payment_unknown` booking is resolved the same way, except the first step
is always `lifecycle.check_payment_status_only(db, booking)` — a read-only
call that never risks a second debit — before ever considering a retry.

## 4. A vendor price increase (`price_increase_pending_consent`)

TripJack's confirmed total came back higher than the vendor fare the
customer's quote was based on. **Nothing may authorize an extra charge
automatically, not even an admin's approval alone** — only a recorded
customer consent, or giving up, moves this forward:

```python
# The customer agreed to pay the difference (collected separately — this
# function does not itself charge anything; see Phase 5):
lifecycle.approve_price_increase_with_consent(
    db, booking, admin_name="<your name>",
    consent_note="Customer agreed by phone on <date> to pay the extra ₹<amount>.",
)

# Or, if they didn't:
lifecycle.abandon_booking(db, booking, admin_name="<your name>", reason="Customer declined the higher price.")
```

## 5. Confirming a payment manually (`payment_awaiting_manual_verification`)

TripJack's Payment API response shape is **not documented** — nothing here
ever infers "paid" from it automatically. Verify directly with TripJack
(support call, or their own portal if one exists), then:

```python
lifecycle.mark_paid_confirmed(db, booking, admin_name="<your name>", note="Confirmed paid via TripJack support, ticket #...")
```

This is currently the *only* way a booking reaches `paid`.
