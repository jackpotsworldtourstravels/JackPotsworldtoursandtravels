/* Phase 5 Product A — Internal Price Hold render (pure, data -> HTML).

   Checks the honesty + correctness the component exists to keep:
     - it is labelled "Internal Price Hold" and NEVER "guaranteed";
     - an unavailable product shows the server's message, not a live offer;
     - the fee and held price come from the server (minor units -> ₹), never invented;
     - demo mode states plainly that no real payment is taken;
     - held / converted / expired / cancelled states render honestly, and the
       converted state shows the fee credited toward the booking.

   run:  node frontend/tests/flight-price-hold.test.js
*/
const FPH = require('../assets/js/flight-price-hold.js');

const failures = [];
const check = (c, m) => { if (!c) failures.push(m); };

// --- unavailable ------------------------------------------------------------
const off = FPH.renderOffer({ available: false, message: 'Internal Price Hold is not currently available.' });
check(/Internal Price Hold/.test(off), 'unavailable: carries the honest label');
check(/not currently available/.test(off), 'unavailable: shows the server message');
check(!/Hold this price/.test(off), 'unavailable: offers no hold button');

// --- available offer (demo) -------------------------------------------------
const quote = {
  available: true, mode: 'demo', label: 'Internal Price Hold',
  fee_minor: 19900, currency: 'INR', duration_hours: 48,
  fee_refundable_on_expiry: false,
  terms: [
    'This is an Internal Price Hold, not a guaranteed fare lock — we hold the price we showed, not an airline guarantee.',
    'The hold fee is ₹199 and holds the price for 48 hours.',
  ],
};
const offer = FPH.renderOffer(quote);
check(/Internal Price Hold/.test(offer), 'offer: labelled Internal Price Hold');
check(!/guaranteed fare lock(?!,)/.test(offer.replace(/not a guaranteed fare lock/g, '')), 'offer: never promises a guaranteed lock');
check(/₹199/.test(offer), 'offer: shows the server fee (minor units -> ₹199)');
check(/48 hours/.test(offer), 'offer: shows the duration');
check(/no real payment is taken/i.test(offer), 'offer(demo): states no real payment is taken');
check(/data-fph-hold/.test(offer), 'offer: renders the hold action');

// --- held state -------------------------------------------------------------
const held = FPH.renderHeld({
  lock_ref: 'JPL-1', status: 'held', expired: false, from: 'HYD', to: 'CJB',
  locked_price_minor: 500000, currency: 'INR', fee_minor: 19900,
  expires_at: '2099-01-20T10:00:00Z',
});
check(/HYD → CJB/.test(held), 'held: shows the route');
check(/₹5,000/.test(held), 'held: shows the held price from the server');
check(/data-fph-convert="JPL-1"/.test(held), 'held: offers Book now');
check(/data-fph-cancel="JPL-1"/.test(held), 'held: offers Release hold');
check(/data-fph-revalidate="JPL-1"/.test(held), 'held: offers Re-check price');

// --- re-check (revalidate) banner ------------------------------------------
const bSame = FPH.renderRevalBanner({ changed: false, held_price_minor: 500000, new_price_minor: 500000, currency: 'INR' });
check(/still stands/.test(bSame) && /₹5,000/.test(bSame), 'reval(same): shows the held price still stands');
const bUp = FPH.renderRevalBanner({ changed: true, held_price_minor: 500000, new_price_minor: 560000, currency: 'INR' });
check(/changed/.test(bUp) && /₹5,600/.test(bUp) && /confirm/.test(bUp), 'reval(changed): shows the new price and that confirmation is needed');
// A held card carrying a change banner shows both.
const heldChanged = FPH.renderHeld(
  { lock_ref: 'JPL-9', status: 'held', from: 'HYD', to: 'CJB', locked_price_minor: 500000, currency: 'INR', expires_at: '2099-01-20T10:00:00Z' },
  { changed: true, held_price_minor: 500000, new_price_minor: 560000, currency: 'INR' });
check(/fph-reval--changed/.test(heldChanged), 'held+reval: renders the change banner inline');

// --- converted shows the credit --------------------------------------------
const conv = FPH.renderHeld({
  lock_ref: 'JPL-2', status: 'converted', converted_booking_ref: 'JPB000777',
  credited_minor: 19900, currency: 'INR', locked_price_minor: 500000,
});
check(/JPB000777/.test(conv), 'converted: names the booking');
check(/₹199/.test(conv) && /credited/.test(conv), 'converted: shows the fee credited toward the booking');

// --- expired / cancelled ----------------------------------------------------
const exp = FPH.renderHeld({ lock_ref: 'JPL-3', status: 'held', expired: true,
  from: 'HYD', to: 'DEL', locked_price_minor: 400000, currency: 'INR', expires_at: '2000-01-01T00:00:00Z' });
check(/expired/.test(exp) && !/data-fph-convert/.test(exp), 'expired: no actions, marked expired');

// --- list -------------------------------------------------------------------
const list = FPH.renderHeldList([]);
check(/no held prices/i.test(list), 'list: empty state is honest');

// --- money helper -----------------------------------------------------------
check(FPH._money(19900, 'INR') === '₹199', 'money: 19900 paise -> ₹199');
check(FPH._money(0, 'INR') === '₹0', 'money: zero -> ₹0 (never blank)');

if (failures.length) {
  console.error('FAIL — flight-price-hold.test.js');
  failures.forEach(f => console.error('  x ' + f));
  process.exit(1);
}
console.log('PASS — flight-price-hold.test.js (label, honesty, fee, states, credit, re-check)');
