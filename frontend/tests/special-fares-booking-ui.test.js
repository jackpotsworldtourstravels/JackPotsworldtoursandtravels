'use strict';
/* ===========================================================================
   Product D — customer Special Fares booking UI (booking-products.js) + the
   corrected search tiles (booking-card.js).

   Extracts bkfSpecialFareField and runs it in a VM (the gst-booking.test.js
   pattern), and makes source-level assertions that the field value is read into
   the passenger draft and sent to the booking API as special_fare_category. No
   client price/discount/eligibility/supplier-ref is sent.

   run:  node frontend/tests/special-fares-booking-ui.test.js
   =========================================================================== */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');
const SRC = read('assets/js/booking-products.js');
const CARD = read('assets/js/booking-card.js');

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); };

function extractFn(src, sig) {
  const at = src.indexOf(sig);
  if (at === -1) { failures.push(`${sig} not found`); return ''; }
  const open = src.indexOf('{', at);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') { depth--; if (depth === 0) return src.slice(at, i + 1); }
  }
  failures.push(`${sig} braces unbalanced`);
  return '';
}

// --- run the real selector renderer in a VM -------------------------------
const FIELD = extractFn(SRC, 'function bkfSpecialFareField(');
check(FIELD !== '', 'bkfSpecialFareField extracted from booking-products.js');
const ESC = `function esc(v){return String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}`;
const sb = {};
vm.createContext(sb);
const SF_LABELS = "const _SF_LABELS = { student: 'Student (demo)', senior: 'Senior citizen (demo)' };";
vm.runInContext(`${ESC}\n${SF_LABELS}\n${FIELD}\nthis.render = bkfSpecialFareField;`, sb);

// CAPABILITY-AWARE VISIBILITY --------------------------------------------
// Not loaded / product disabled / none available → NO selector (ordinary booking works).
check(sb.render(0, {}) === '', 'no selector before availability loads');
check(sb.render(0, { specialFares: [] }) === '', 'no selector when product disabled / none available');
// Backend must not be able to force out-of-scope categories into the UI.
check(sb.render(0, { specialFares: ['corporate', 'armed', 'marine'] }) === '',
  'out-of-scope categories are never shown even if returned');

// Both available → Regular + Student + Senior
const html0 = sb.render(0, { specialFares: ['student', 'senior'] });
const html1 = sb.render(1, { specialFares: ['student', 'senior'],
                             passengers: [{}, { specialFareCategory: 'senior' }] });
check(html0.includes('id="p0_sfcat"'), 'passenger 0 selector id p0_sfcat');
check(html1.includes('id="p1_sfcat"'), 'passenger 1 selector id p1_sfcat');
check(/value=""[^>]*>Regular fare</.test(html0), 'Regular (empty value) offered');
check(html0.includes('value="student"'), 'Student offered when available');
check(html0.includes('value="senior"'), 'Senior offered when available');
check(!/armed|marine|corporate/i.test(html0), 'no Armed Forces / Marine / Corporate option');

// Only the ENABLED category appears
const onlySenior = sb.render(0, { specialFares: ['senior'] });
check(onlySenior.includes('value="senior"') && !onlySenior.includes('value="student"'),
  'only Senior shown when only Senior is available (Student hidden)');
const onlyStudent = sb.render(0, { specialFares: ['student'] });
check(onlyStudent.includes('value="student"') && !onlyStudent.includes('value="senior"'),
  'only Student shown when only Student is available (Senior hidden)');

// Per-passenger independence: p1 pre-selects senior from its own ctx entry
check(/value="senior" selected/.test(html1), 'passenger-1 senior selection reflected independently');

// Honest demo communication: not applied to payable, no supplier confirmation, no amount
check(/demonstration only/i.test(html0), 'labelled demonstration only');
check(/not.{0,40}applied to the amount you pay/i.test(html0),
  'states the demo discount is NOT applied to the payable amount');
check(/no\s+supplier has confirmed/i.test(html0), 'states no supplier confirmed a discounted fare');
check(!/₹|discount of|save ₹|off\b/i.test(html0), 'shows NO discounted amount');

// --- data path (source-level): field → draft → booking API payload --------
check(/specialFareCategory:\s*pick\('sfcat'/.test(SRC),
  'readInto reads the sfcat selector into the passenger draft');
check(/special_fare_category:\s*p\.specialFareCategory\s*\|\|\s*null/.test(SRC),
  'flightPax sends special_fare_category (and never a client price/discount/supplier ref)');
// No client-side price/discount/supplier ref is put on the payload
check(!/special_fare_price|special_fare_supplier_ref\s*:/.test(FIELD),
  'selector never emits a client price or supplier reference');

// Capability fetch is wired into the Traveller step mount and is fail-safe.
check(/bkfLoadSpecialFares\(ctx\)/.test(SRC), 'mount loads Special Fares availability');
check(/BookingApi\.specialFareCategories/.test(SRC), 'availability comes from the backend categories endpoint');
check(/c\.available\s*&&\s*\(c\.category === 'student' \|\| c\.category === 'senior'\)/.test(SRC),
  'only backend-available Student/Senior are kept for display');
check(/catch\s*\(\)\s*=>\s*\{\s*_sfPending = false; ctx\.specialFares = \[\]/.test(SRC)
  || /ctx\.specialFares = \[\];/.test(SRC),
  'fetch failure leaves no selector (ordinary booking unaffected)');

// --- corrected search tiles (booking-card.js) -----------------------------
const tiles = CARD.slice(CARD.indexOf('const SPECIAL_FARES'), CARD.indexOf('];', CARD.indexOf('const SPECIAL_FARES')) + 2);
check(!/id:\s*'armed'/.test(tiles), 'search tiles: Armed Forces removed');
check(!/id:\s*'marine'/.test(tiles), 'search tiles: Marine Fare removed');
check(!/Up to ₹\s*600 off/.test(tiles), 'search tiles: fabricated ₹600 discount removed');
check(/id:\s*'student'/.test(tiles) && /id:\s*'senior'/.test(tiles) && /id:\s*'regular'/.test(tiles),
  'search tiles keep Regular/Student/Senior');

if (failures.length) {
  console.error('FAIL:\n  ' + failures.join('\n  '));
  process.exit(1);
}
console.log('customer Special Fares booking UI: all checks passed');
