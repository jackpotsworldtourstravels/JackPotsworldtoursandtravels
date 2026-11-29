/* Increment 5 — Admin Price Drop Claims Panel render tests.

   Pure render function tests: pdcRowHtml, pdcListHtml, pdcDetailHtml, pdcPill.
   The admin panel reuses admin.js helpers (escapeHtml, moneyStr, etc.),
   so we shim those here.

   run:  node frontend/tests/admin-price-drop-claims-panel.test.js
*/

// Shim admin.js globals the panel expects
globalThis.escapeHtml = s => String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
globalThis.moneyStr = v => {
  if (v == null) return '—';
  return '₹' + Number(v / 100).toLocaleString('en-IN', { maximumFractionDigits: 0 });
};
globalThis.API_BASE = '';
globalThis.PAGE_SIZE = 25;
globalThis.authHeaders = () => ({});
globalThis.rowsSkeleton = n => '<div class="skeleton"></div>';
globalThis.renderPagination = () => '';
globalThis.fmtDateTime = v => v;

const { pdcRowHtml, pdcListHtml, pdcDetailHtml, pdcPill, protRowHtml, protListHtml } = require('../assets/js/admin-price-drop-claims-panel.js');

const failures = [];
const check = (c, m) => { if (!c) failures.push(m); };

// === pdcPill =================================================================
const pillDetected = pdcPill('detected');
check(/pending/.test(pillDetected), 'pill(detected): pending tone');
check(/Detected/.test(pillDetected), 'pill(detected): labelled Detected');

const pillPaid = pdcPill('benefit_paid');
check(/refunded/.test(pillPaid), 'pill(benefit_paid): refunded tone');
check(/Benefit paid/.test(pillPaid), 'pill(benefit_paid): labelled Benefit paid');

const pillRejected = pdcPill('rejected');
check(/cancelled/.test(pillRejected), 'pill(rejected): cancelled tone');
check(/Rejected/.test(pillRejected), 'pill(rejected): labelled Rejected');

const pillReview = pdcPill('pending_review');
check(/Under review/.test(pillReview), 'pill(pending_review): labelled Under review');

// === pdcRowHtml ==============================================================
const row = pdcRowHtml({
  claim_ref: 'JPC-TEST-001', protection_ref: 'JPD-TEST-001',
  customer_id: 42, status: 'pending_review',
  benefit_minor: 80000, drop_amount_minor: 80000,
  created_at: '2026-11-27T08:00:00Z',
});
check(/JPC-TEST-001/.test(row), 'row: shows claim ref');
check(/JPD-TEST-001/.test(row), 'row: shows protection ref');
check(/42/.test(row), 'row: shows customer id');
check(/Under review/.test(row), 'row: shows status pill');
check(/₹800/.test(row), 'row: shows benefit amount');
check(/data-pdc-ref="JPC-TEST-001"/.test(row), 'row: has data-pdc-ref for clicks');

// === pdcListHtml =============================================================
const emptyList = pdcListHtml([]);
check(/No claims found/.test(emptyList), 'list(empty): shows empty message');
check(/<thead/.test(emptyList), 'list(empty): has table header');

const fullList = pdcListHtml([
  { claim_ref: 'JPC-1', protection_ref: 'JPD-1', customer_id: 1, status: 'detected',
    benefit_minor: 50000, drop_amount_minor: 50000, created_at: '2026-11-27T08:00:00Z' },
  { claim_ref: 'JPC-2', protection_ref: 'JPD-2', customer_id: 2, status: 'benefit_paid',
    benefit_minor: 100000, drop_amount_minor: 120000, created_at: '2026-11-27T09:00:00Z' },
]);
check(/JPC-1/.test(fullList), 'list: contains first claim');
check(/JPC-2/.test(fullList), 'list: contains second claim');
check(!/No claims found/.test(fullList), 'list: no empty message when items exist');

// === pdcDetailHtml ===========================================================
const detail = pdcDetailHtml({
  claim_ref: 'JPC-DET-001', protection_ref: 'JPD-DET-001',
  customer_id: 99, status: 'pending_review',
  benefit_minor: 80000, drop_amount_minor: 80000,
  detected_fare_minor: 450000, created_at: '2026-11-27T08:00:00Z',
  comparison_evidence: { outcome: 'comparable', drop_minor: 80000 },
  refund_attempts: [],
});
check(/JPC-DET-001/.test(detail), 'detail: shows claim ref');
check(/JPD-DET-001/.test(detail), 'detail: shows protection ref');
check(/₹800/.test(detail), 'detail: shows benefit');
check(/comparable/.test(detail), 'detail: shows comparison evidence');
check(/data-pdc-action="approve"/.test(detail), 'detail(pending_review): has approve button');
check(/data-pdc-action="reject"/.test(detail), 'detail(pending_review): has reject button');
check(!/data-pdc-action="submit-review"/.test(detail), 'detail(pending_review): no submit-review button');
check(!/data-pdc-action="payout"/.test(detail), 'detail(pending_review): no payout button');

// Detail for approved claim
const detailApproved = pdcDetailHtml({
  claim_ref: 'JPC-APR-001', protection_ref: 'JPD-APR-001',
  customer_id: 42, status: 'approved',
  benefit_minor: 100000, drop_amount_minor: 100000,
  detected_fare_minor: 400000, created_at: '2026-11-27T08:00:00Z',
  refund_attempts: [],
});
check(/data-pdc-action="payout"/.test(detailApproved), 'detail(approved): has payout button');
check(!/data-pdc-action="approve"/.test(detailApproved), 'detail(approved): no approve button');

// Detail for detected claim
const detailDetected = pdcDetailHtml({
  claim_ref: 'JPC-DET-002', status: 'detected',
  customer_id: 1, benefit_minor: 50000, drop_amount_minor: 50000,
  detected_fare_minor: 450000, created_at: '2026-11-27T08:00:00Z',
  refund_attempts: [],
});
check(/data-pdc-action="submit-review"/.test(detailDetected), 'detail(detected): has submit-review button');
check(!/data-pdc-action="approve"/.test(detailDetected), 'detail(detected): no approve button');

// Detail with refund attempts
const detailWithAttempts = pdcDetailHtml({
  claim_ref: 'JPC-REF-001', status: 'benefit_paid',
  customer_id: 1, benefit_minor: 80000, drop_amount_minor: 80000,
  detected_fare_minor: 420000, created_at: '2026-11-27T08:00:00Z',
  refund_attempts: [
    { attempt_number: 1, status: 'succeeded', amount_minor: 80000,
      provider: 'trustbrick', created_at: '2026-11-27T12:00:00Z' },
  ],
});
check(/Refund attempts/.test(detailWithAttempts), 'detail(with attempts): shows refund section');
check(/trustbrick/.test(detailWithAttempts), 'detail(with attempts): shows provider');
check(/succeeded/.test(detailWithAttempts), 'detail(with attempts): shows attempt status');

// === XSS ESCAPING ===========================================================
const xssRow = pdcRowHtml({
  claim_ref: '<script>alert(1)</script>',
  protection_ref: '"><img onerror=evil>',
  customer_id: 42, status: 'detected',
  benefit_minor: 0, drop_amount_minor: 0,
  created_at: '2026-11-27T08:00:00Z',
});
check(!/<script>alert/.test(xssRow), 'XSS: claim_ref is escaped in row');
check(!/<img onerror/.test(xssRow), 'XSS: protection_ref is escaped in row');


// === PROTECTION OVERVIEW =====================================================

check(typeof protRowHtml === 'function', 'exports protRowHtml');
check(typeof protListHtml === 'function', 'exports protListHtml');

const protRow = protRowHtml({
  protection_ref: 'JPD-TEST-001', booking_ref: 'JWF-TEST-001',
  customer_id: 7, purchase_status: 'active', purchase_mode: 'demo',
  purchase_fee_minor: 29900, created_at: '2026-11-27T08:00:00Z',
});
check(/JPD-TEST-001/.test(protRow), 'protRow: shows protection ref');
check(/JWF-TEST-001/.test(protRow), 'protRow: shows booking ref');
check(/active/.test(protRow), 'protRow: shows active status badge');
check(/demo/.test(protRow), 'protRow: shows purchase mode');
check(/₹299/.test(protRow), 'protRow: shows fee from minor units');

const emptyProtList = protListHtml([]);
check(/No protections found/.test(emptyProtList), 'protList(empty): shows empty message');
check(/<thead/.test(emptyProtList), 'protList(empty): has table header');

const fullProtList = protListHtml([
  { protection_ref: 'JPD-1', booking_ref: 'B-1', customer_id: 1, purchase_status: 'active',
    purchase_mode: 'demo', purchase_fee_minor: 29900, created_at: '2026-11-27T08:00:00Z' },
  { protection_ref: 'JPD-2', booking_ref: 'B-2', customer_id: 2, purchase_status: 'expired',
    purchase_mode: 'live', purchase_fee_minor: 29900, created_at: '2026-11-27T09:00:00Z' },
]);
check(/JPD-1/.test(fullProtList), 'protList: contains first protection');
check(/JPD-2/.test(fullProtList), 'protList: contains second protection');
check(!/No protections found/.test(fullProtList), 'protList: no empty message when items exist');

// XSS in protection row
const xssProtRow = protRowHtml({
  protection_ref: '<script>alert(1)</script>', booking_ref: '"><img onerror=evil>',
  customer_id: 42, purchase_status: 'active', purchase_mode: 'live',
  purchase_fee_minor: 29900, created_at: '2026-11-27T08:00:00Z',
});
check(!/<script>alert/.test(xssProtRow), 'XSS: protection_ref is escaped in protRow');
check(!/<img onerror/.test(xssProtRow), 'XSS: booking_ref is escaped in protRow');

// === REPORT ==================================================================
if (failures.length) {
  console.error('FAILED (' + failures.length + '):');
  failures.forEach(f => console.error('  ✗ ' + f));
  process.exit(1);
} else {
  console.log('admin-price-drop-claims-panel.test.js — all checks passed.');
  process.exit(0);
}
