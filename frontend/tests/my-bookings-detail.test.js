'use strict';
/* ===========================================================================
   My Trips booking-detail overlay — my-bookings.js (MyBookings.detailHtml).

   Loads the module in a VM with a DOM-less stub and renders the flight detail
   overlay, so the sections the customer journey needs cannot silently regress:
   a one-way itinerary, the payment status, a GST party when present, the
   cancellation/refund state, and the booking activity — and never a fabricated
   PNR. detailHtml is exported from the module for exactly this purpose.

   run:  node frontend/tests/my-bookings-detail.test.js
   =========================================================================== */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');
const SRC = read('assets/js/my-bookings.js');

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); };

/* The module only touches `document` at load through its init guard, which
   returns the moment #mbList is absent — so a null-returning stub is enough. */
const sb = {};
sb.document = { addEventListener() {}, readyState: 'complete', getElementById() { return null; } };
/* my-bookings.js reads location.hostname/.port at load for INS_API_BASE (the
   insurance dev-API-base probe merged in from main); a neutral non-localhost
   stub keeps INS_API_BASE = '' , matching the production default. */
sb.location = { hostname: 'example.com', port: '', href: 'https://example.com/my-bookings.html', search: '' };
sb.escapeHtml = s => String(s == null ? '' : s).replace(/[&<>"']/g,
  c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
vm.createContext(sb);
vm.runInContext(SRC + '\nglobalThis.MB = MyBookings;', sb);
check(sb.MB && typeof sb.MB.detailHtml === 'function', 'MyBookings.detailHtml is exported');

const base = {
  id: 'JPB000017', ref: 'JPB000017', kind: 'flight', kindLabel: 'Flight', demo: false,
  title: 'Akasa Air QP 1405', subtitle: 'Hyderabad → Delhi', status: 'Pending', pnr: null,
  originCode: 'HYD', originCity: 'Hyderabad', destinationCode: 'DEL', destinationCity: 'Delhi',
  departure: '06:00', arrival: '08:15', durationLabel: '2h 15m', stops: 0, cabinClass: 'economy',
  travelDate: '2026-12-02', bookedAt: '2026-09-02T05:19:00Z', cancelledAt: null,
  passengers: [{ title: 'Mr', first: 'Harsha', last: 'Vardhan', kind: 'adult', seat: '1F' }],
  seats: ['1F'], addons: [], segments: [],
  payments: [{ method: 'upi', status: 'pending', amount: 5190, at: '2026-09-02T05:19:00Z' }],
  pricing: { lines: [{ label: 'Base fare', amount: 3550 }, { label: 'Taxes & surcharges', amount: 640 },
    { label: 'Seat charges', amount: 1000 }], total: 5190 },
  total: 5190, gst: null,
};

/* ---------- a pending one-way flight ---------- */
{
  const h = sb.MB.detailHtml(base);
  check(/Flight itinerary/.test(h), 'one-way flight detail shows a Flight itinerary section');
  check(h.includes('06:00') && h.includes('08:15'), 'itinerary shows departure and arrival times');
  check(/2h 15m/.test(h) && /Economy/.test(h), 'itinerary shows duration and cabin class');
  check(/Payment/.test(h) && /Pending/.test(h), 'detail shows a Payment section with the pending status');
  check(/not been completed/.test(h), 'an unpaid booking states it is not yet confirmed for travel');
  check(/Booking activity/.test(h), 'detail shows a Booking activity section');
  check(/Pending — issued on ticketing/.test(h), 'the PNR reads as pending, never a fabricated number');
  /* Issue #2 gate: an unpaid flight shows the honest status note in place of a
     Download-ticket CTA, and offers no invoice (there is no captured payment). */
  check(!/tx-btn-primary/.test(h) && /e-ticket will be available/.test(h),
    'an unpaid booking shows the e-ticket status note, not a Download ticket CTA');
  check(!/data-mb="invoice"/.test(h), 'an unpaid booking offers no Download invoice action');
  check(!/Cancellation/.test(h), 'an active booking shows no cancellation panel');
}

/* ---------- a paid, eligible flight: ticket + invoice are offered ---------- */
{
  const eligible = Object.assign({}, base, {
    status: 'Confirmed', eticketEligible: true, invoiceAvailable: true,
    payments: [{ method: 'upi', status: 'captured', amount: 5190, at: '2026-09-02T05:19:00Z' }],
  });
  const h = sb.MB.detailHtml(eligible);
  check(/Download ticket/.test(h) && /tx-btn-primary/.test(h),
    'a paid, eligible booking offers Download ticket as the primary action');
  check(/data-mb="invoice"[^>]*>Download invoice/.test(h),
    'a paid booking offers a Download invoice action');
  check(!/e-ticket will be available/.test(h),
    'an eligible booking shows no not-yet-available note');
}

/* ---------- a cancelled, unpaid flight ---------- */
{
  const cancelled = Object.assign({}, base, { id: 'JPB000001', status: 'Cancelled', cancelledAt: '2026-11-26T00:00:00Z' });
  const h = sb.MB.detailHtml(cancelled);
  check(/Cancellation/.test(h) && /refund/i.test(h), 'a cancelled flight shows a Cancellation & refund section');
  check(/No payment was captured/.test(h), 'a cancelled, unpaid booking states no refund is due, honestly');
  check(/View cancelled ticket/.test(h), 'a cancelled booking relabels the ticket action');
  check(!/tx-btn-primary/.test(h), 'a cancelled booking does not present a primary Download ticket CTA');
  check(/Cancelled on/.test(h), 'a cancelled booking shows when it was cancelled');
}

/* ---------- a GST business booking ---------- */
{
  const gst = Object.assign({}, base, { gst: { gst_number: '29ABCDE1234F1Z5', company_name: 'Acme Travels Pvt Ltd' } });
  const h = sb.MB.detailHtml(gst);
  check(/GST details/.test(h) && h.includes('29ABCDE1234F1Z5'), 'detail shows a GST section when the booking carries GST');
  check(/Acme Travels Pvt Ltd/.test(h), 'the GST section shows the company name');
}

/* ---------- Phase 3: an eligible booking offers "Request cancellation" ---------- */
{
  const h = sb.MB.detailHtml(base);
  check(/data-mb="cancel"[^>]*>Request cancellation/.test(h),
    'an active booking with no open request offers Request cancellation');
}

/* ---------- Phase 3: a booking with an open cancellation request is tracked ---------- */
{
  const withReq = Object.assign({}, base, {
    cancellation: {
      cancellation_ref: 'CXL-20261126-000001', booking_ref: base.id, product: 'flight',
      status: 'requested', status_label: 'Requested — under review',
      reason: 'Change of plans', refund_amount: null, refund: null,
      created_at: '2026-11-26T00:00:00Z', updated_at: '2026-11-26T00:00:00Z',
    },
  });
  const h = sb.MB.detailHtml(withReq);
  check(/Cancellation request/.test(h), 'detail shows a Cancellation request panel when one is open');
  check(h.includes('CXL-20261126-000001'), 'the request panel shows the cancellation reference');
  check(/Requested/.test(h), 'the request panel shows the request status label');
  check(!/data-mb="cancel"[^>]*>Request cancellation/.test(h),
    'no Request-cancellation button is offered while a request is already open');
}

/* ---------- Phase 3B: an eligible flight offers "Request reschedule" ---------- */
{
  const h = sb.MB.detailHtml(base);
  check(/data-mb="reschedule"[^>]*>Request reschedule/.test(h),
    'an active flight with no open request offers Request reschedule');
}

/* ---------- Phase 3B: a booking with an open reschedule request is tracked ---------- */
{
  const withR = Object.assign({}, base, {
    reschedule: {
      reschedule_ref: 'RSH-20261127-000003', booking_ref: base.id, product: 'flight',
      status: 'requested', status_label: 'Requested — under review',
      new_flight_number: 'QP 1405', new_travel_date: '2026-12-24',
      original_flight_number: 'AI 1806', original_travel_date: '2026-12-20',
      amount_payable: 1500, reason: 'Plans changed',
      created_at: '2026-11-27T00:00:00Z', updated_at: '2026-11-27T00:00:00Z',
    },
  });
  const h = sb.MB.detailHtml(withR);
  check(/Reschedule request/.test(h), 'detail shows a Reschedule request panel when one is open');
  check(h.includes('RSH-20261127-000003'), 'the reschedule panel shows the reference');
  check(h.includes('QP 1405'), 'the reschedule panel shows the new flight');
  check(!/data-mb="reschedule"[^>]*>Request reschedule/.test(h),
    'no Request-reschedule button is offered while one is already open');
}

/* ---------- Phase 3: a refunded request shows the refund status ---------- */
{
  const refunded = Object.assign({}, base, {
    cancellation: {
      cancellation_ref: 'CXL-20261126-000002', booking_ref: base.id, product: 'flight',
      status: 'refunded', status_label: 'Refunded', reason: null, refund_amount: 4745,
      refund: { status: 'succeeded', status_label: 'Completed', amount: 4745, currency: 'INR',
        created_at: '2026-11-26T00:00:00Z', completed_at: '2026-11-27T00:00:00Z' },
      created_at: '2026-11-26T00:00:00Z', updated_at: '2026-11-27T00:00:00Z',
    },
  });
  const h = sb.MB.detailHtml(refunded);
  check(/Completed/.test(h), 'a refunded request surfaces the refund status (Completed)');
  check(h.includes('4,745') || h.includes('4745'), 'the refund amount is shown');
}

if (failures.length) {
  console.error('FAIL - my-bookings-detail.test.js');
  for (const f of failures) console.error('  - ' + f);
  process.exit(1);
}
console.log('PASS - my-bookings-detail.test.js');
