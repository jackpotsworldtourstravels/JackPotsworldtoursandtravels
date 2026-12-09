/* Increment 5 — Price Drop Protection (Product B) render tests.

   Checks the honesty + correctness the component exists to keep:
     - it is labelled "Price Drop Protection" and NEVER "guaranteed fare reduction";
     - an unavailable product shows the server's message, not a purchase offer;
     - the fee, benefit, and monitoring window come from the server, never invented;
     - demo mode states plainly via a Demo chip;
     - terms are listed and require the backend's terms;
     - protection statuses (active / expired / cancelled / claimed) render honestly;
     - claim statuses render honestly with correct benefit and drop amounts;
     - claim refund history renders attempt-level detail;
     - empty states are honest (no fake claims);
     - XSS escaping works on all user-controlled fields.

   run:  node frontend/tests/flight-price-drop.test.js
*/
const FPD = require('../assets/js/flight-price-drop.js');

const failures = [];
let total = 0;
const check = (c, m) => { total++; if (!c) failures.push(m); };

// === HELPERS ================================================================
check(typeof FPD._esc === 'function', 'exports _esc');
check(FPD._esc('<script>') === '&lt;script&gt;', '_esc escapes <script>');
check(FPD._esc('"test"') === '&quot;test&quot;', '_esc escapes quotes');
check(FPD._esc(null) === '', '_esc(null) -> empty string');
check(FPD._money(29900, 'INR') === '₹299', '_money: 29900 minor -> ₹299');
check(FPD._money(500000, 'INR') === '₹5,000', '_money: 500000 minor -> ₹5,000');
check(FPD._money(0) === '₹0', '_money: zero');
check(FPD._money(null) === '—', '_money(null) -> dash');
check(typeof FPD._fmtWhen === 'function', 'exports _fmtWhen');

// === OFFER — unavailable ====================================================
const off = FPD.renderOffer({ available: false, message: 'Price Drop Protection is not available right now.' });
check(/Price Drop Protection/.test(off), 'unavailable: carries the server message');
check(/not available/.test(off), 'unavailable: shows "not available"');
check(/fpd--off/.test(off), 'unavailable: has off class');
check(!/data-fpd-purchase/.test(off), 'unavailable: no purchase button');

// null quote shows default message
const offNull = FPD.renderOffer(null);
check(/not currently available/.test(offNull), 'null quote: shows default unavailable message');
check(/fpd--off/.test(offNull), 'null quote: has off class');

// undefined quote
const offUndef = FPD.renderOffer(undefined);
check(/fpd--off/.test(offUndef), 'undefined quote: has off class');

// === OFFER — available (demo) ===============================================
const quote = {
  available: true, mode: 'demo', label: 'Price Drop Protection',
  fee_minor: 29900, currency: 'INR', monitoring_hours: 72,
  max_benefit_minor: 500000,
  terms: [
    'Price Drop Protection — if the fare drops after you book, we pay the difference.',
    'The protection fee is ₹299, paid once at purchase.',
    'We monitor the fare for 72 hours after purchase.',
  ],
};
const offer = FPD.renderOffer(quote);
check(/Price Drop Protection/.test(offer), 'offer: labelled Price Drop Protection');
check(!/guaranteed fare reduction/i.test(offer), 'offer: never promises a guaranteed fare reduction');
check(/₹299/.test(offer), 'offer: shows the server fee from minor units');
check(/₹5,000/.test(offer), 'offer: shows the max benefit from minor units');
check(/Demo/.test(offer), 'offer(demo): shows Demo chip');
check(/demo/.test(offer.toLowerCase()), 'offer(demo): demo messaging present');
check(/data-fpd-purchase/.test(offer), 'offer: renders purchase button');
check(/fpd-terms/.test(offer), 'offer: renders terms');
check(/72 hours/.test(offer), 'offer: terms mention 72 hours');

// === OFFER — live mode ======================================================
const liveQuote = Object.assign({}, quote, { mode: 'live' });
const liveOffer = FPD.renderOffer(liveQuote);
check(!/Demo<\/span>/.test(liveOffer), 'offer(live): no Demo chip');
check(/data-fpd-purchase/.test(liveOffer), 'offer(live): has purchase button');

// === PROTECTION — active ====================================================
const activeProt = {
  protection_ref: 'PDP-20261127-000001', booking_ref: 'JPB000042',
  status: 'active', mode: 'demo', fee_minor: 29900, currency: 'INR',
  max_benefit_minor: 500000, monitoring_hours: 72,
  expires_at: '2099-01-20T10:00:00Z',
};
const prot = FPD.renderProtection(activeProt);
check(/JPB000042/.test(prot), 'protection(active): shows the booking ref');
check(/₹5,000/.test(prot), 'protection(active): shows the max benefit');
check(/72h/.test(prot), 'protection(active): shows monitoring hours');
check(/data-fpd-cancel="PDP-20261127-000001"/.test(prot), 'protection(active): offers cancel button with ref');
check(/Demo/.test(prot), 'protection(active/demo): shows Demo chip');
check(/fpd-state--active/.test(prot), 'protection(active): has active badge');

// === PROTECTION — expired ===================================================
const expProt = Object.assign({}, activeProt, { status: 'expired',
  expires_at: '2026-11-26T10:00:00Z' });
const exp = FPD.renderProtection(expProt);
check(/fpd-state--expired/.test(exp), 'protection(expired): has expired badge');
check(!/data-fpd-cancel/.test(exp), 'protection(expired): no cancel button');
check(/Monitoring ended/.test(exp), 'protection(expired): shows ended message');

// === PROTECTION — cancelled =================================================
const canProt = Object.assign({}, activeProt, { status: 'cancelled' });
const can = FPD.renderProtection(canProt);
check(/fpd-state--cancelled/.test(can), 'protection(cancelled): has cancelled badge');
check(!/data-fpd-cancel/.test(can), 'protection(cancelled): no cancel button');
check(/cancelled/.test(can.toLowerCase()), 'protection(cancelled): shows cancelled message');

// === PROTECTION — claimed ===================================================
const claimedProt = Object.assign({}, activeProt, { status: 'claimed', mode: 'live' });
const claimed = FPD.renderProtection(claimedProt);
check(/fpd-state--claimed/.test(claimed), 'protection(claimed): has claimed badge');
check(!/data-fpd-cancel/.test(claimed), 'protection(claimed): no cancel button');
check(/price drop was detected/i.test(claimed), 'protection(claimed): directs to claims');

// === PROTECTION — live mode =================================================
const liveProt = Object.assign({}, activeProt, { mode: 'live' });
const liveProtHtml = FPD.renderProtection(liveProt);
check(!/Demo/.test(liveProtHtml), 'protection(live): no Demo chip');
check(/fpd-state--active/.test(liveProtHtml), 'protection(live): has active badge');

// === PROTECTION — null ======================================================
check(FPD.renderProtection(null) === '', 'renderProtection(null) -> empty');
check(FPD.renderProtection(undefined) === '', 'renderProtection(undefined) -> empty');

// === PROTECTION LIST ========================================================
const emptyList = FPD.renderProtectionList([]);
check(/No protections yet/i.test(emptyList), 'list(empty): honest empty state');

const fullList = FPD.renderProtectionList([activeProt, expProt]);
check(/Price Drop Protections/.test(fullList), 'list: shows the heading');
check(/JPB000042/.test(fullList), 'list: contains active protection');
check(/fpd-state--expired/.test(fullList), 'list: contains expired protection');

// === CLAIM — benefit_paid ===================================================
const paidClaim = {
  claim_ref: 'CLM-20261127-000001', status: 'benefit_paid', currency: 'INR',
  drop_amount_minor: 80000, benefit_minor: 80000,
  created_at: '2026-11-27T08:00:00Z',
  refund_history: [
    { attempt_number: 1, status: 'benefit_paid', amount_minor: 80000,
      created_at: '2026-11-27T12:00:00Z', completed_at: '2026-11-27T12:30:00Z' },
  ],
};
const paidHtml = FPD.renderClaim(paidClaim);
check(/CLM-20261127-000001/.test(paidHtml), 'claim(paid): shows the ref');
check(/fpd-state--paid/.test(paidHtml), 'claim(paid): has paid badge');
check(/₹800/.test(paidHtml), 'claim(paid): shows benefit (80000 minor -> ₹800)');
check(/Refund History/.test(paidHtml), 'claim(paid): shows refund history');
check(/#1/.test(paidHtml), 'claim(paid): shows attempt number');
check(/Benefit paid.*confirmed by provider/i.test(paidHtml), 'claim(paid): confirms benefit paid');

// === CLAIM — pending_review =================================================
const reviewClaim = {
  claim_ref: 'CLM-20261127-000002', status: 'pending_review', currency: 'INR',
  drop_amount_minor: 150000, benefit_minor: 150000,
  created_at: '2026-11-27T09:00:00Z', refund_history: [],
};
const reviewHtml = FPD.renderClaim(reviewClaim);
check(/fpd-state--pending/.test(reviewHtml), 'claim(pending_review): has pending badge');
check(/Under Review/.test(reviewHtml), 'claim(pending_review): labelled "Under Review"');
check(!/Refund History/.test(reviewHtml), 'claim(pending_review): no refund history when empty');

// === CLAIM — rejected =======================================================
const rejClaim = { claim_ref: 'CLM-REJ', status: 'rejected', currency: 'INR',
  drop_amount_minor: 50000, benefit_minor: 0, created_at: '2026-11-27T09:00:00Z',
  refund_history: [], rejection_reason: 'Fare comparison inconclusive' };
const rejHtml = FPD.renderClaim(rejClaim);
check(/fpd-state--cancelled/.test(rejHtml), 'claim(rejected): has cancelled badge');
check(/Rejected/.test(rejHtml), 'claim(rejected): labelled "Rejected"');
check(/Fare comparison inconclusive/.test(rejHtml), 'claim(rejected): shows rejection reason');

// === CLAIM — demo_confirmed =================================================
const demoClaim = { claim_ref: 'CLM-DEMO', status: 'demo_confirmed', currency: 'INR',
  benefit_minor: 80000, drop_amount_minor: 100000, refund_history: [] };
const demoHtml = FPD.renderClaim(demoClaim);
check(/Demo Confirmed/.test(demoHtml), 'claim(demo_confirmed): labelled "Demo Confirmed"');
check(/demo/i.test(demoHtml), 'claim(demo_confirmed): mentions demo');

// === CLAIM — null ===========================================================
check(FPD.renderClaim(null) === '', 'renderClaim(null) -> empty');

// === CLAIM LIST (empty) =====================================================
const emptyHistory = FPD.renderClaimList([]);
check(/No claims yet/i.test(emptyHistory), 'claim list(empty): honest empty state');

// === CLAIM LIST (with claims) ===============================================
const history = FPD.renderClaimList([paidClaim, reviewClaim]);
check(/Price Drop Claims/.test(history), 'claim list: has heading');
check(/CLM-20261127-000001/.test(history), 'claim list: contains paid claim');
check(/CLM-20261127-000002/.test(history), 'claim list: contains review claim');

// === XSS ESCAPING ===========================================================
const xssProt = Object.assign({}, activeProt, {
  booking_ref: '<img onerror=alert(1)>',
  protection_ref: '"><script>alert(1)</script>',
});
const xssHtml = FPD.renderProtection(xssProt);
check(!/<img onerror/.test(xssHtml), 'XSS: booking_ref is escaped');
check(!/<script>alert/.test(xssHtml), 'XSS: protection_ref is escaped in cancel attr');
check(/&lt;img/.test(xssHtml), 'XSS: tags are entity-encoded in booking_ref');

const xssClaim = { claim_ref: '<script>evil</script>', status: 'detected', currency: 'INR',
  created_at: '2026-11-27T09:00:00Z', refund_history: [] };
const xssClaimHtml = FPD.renderClaim(xssClaim);
check(!/<script>evil/.test(xssClaimHtml), 'XSS: claim ref is escaped');

const xssRejection = Object.assign({}, rejClaim, { rejection_reason: '<img src=x onerror=alert(1)>' });
const xssRejHtml = FPD.renderClaim(xssRejection);
check(!/<img src=x/.test(xssRejHtml), 'XSS: rejection reason is escaped');

// === STATUS TONE MAPS =======================================================
check(FPD._STATUS_TONE.active === 'active', 'STATUS_TONE: active');
check(FPD._STATUS_TONE.expired === 'expired', 'STATUS_TONE: expired');
check(FPD._STATUS_TONE.cancelled === 'cancelled', 'STATUS_TONE: cancelled');
check(FPD._CLAIM_TONE.detected === 'pending', 'CLAIM_TONE: detected = pending');
check(FPD._CLAIM_TONE.benefit_paid === 'paid', 'CLAIM_TONE: benefit_paid = paid');
check(FPD._CLAIM_TONE.rejected === 'cancelled', 'CLAIM_TONE: rejected = cancelled');
check(FPD._CLAIM_TONE.pending_review === 'pending', 'CLAIM_TONE: pending_review = pending');
check(FPD._CLAIM_LABEL.pending_review === 'Under Review', 'CLAIM_LABEL: pending_review = Under Review');
check(FPD._CLAIM_LABEL.benefit_paid === 'Paid', 'CLAIM_LABEL: benefit_paid = Paid');
check(FPD._CLAIM_LABEL.rejected === 'Rejected', 'CLAIM_LABEL: rejected = Rejected');

// === REPORT =================================================================
if (failures.length) {
  console.error('FAILED (' + failures.length + ' of ' + total + '):');
  failures.forEach(f => console.error('  ✗ ' + f));
  process.exit(1);
} else {
  console.log('flight-price-drop.test.js — all ' + total + ' checks passed.');
  process.exit(0);
}
