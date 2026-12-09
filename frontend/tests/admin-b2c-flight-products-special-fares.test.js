/* Product D — admin Special Fares config UI render test.

   Proves the admin flight-products screen exposes the required Product D
   controls (enable/disable product + per-category enable/disable + student
   min/max age + senior min age + demo discount %) and the honest demo-only /
   supplier-unverified indicators, without implying a live category is available.

   run:  node frontend/tests/admin-b2c-flight-products-special-fares.test.js
*/
globalThis.escapeHtml = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
  .replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const mod = require('../assets/js/admin-b2c-flight-products.js');
const { renderSpecialFaresConfig, fprodState } = mod;

const failures = [];
const check = (c, m) => { if (!c) failures.push(m); };

fprodState.canManage = true;

const sf = {
  product: 'special_fares', label: 'Special Fares', enabled: true,
  settings: { categories: {
    student: { enabled: true, min_age: 12, max_age: 30, demo_discount_pct: 15 },
    senior: { enabled: true, min_age: 60, demo_discount_pct: 20 },
    promotional: { enabled: true, demo_discount_pct: 10 },
    corporate: { enabled: false },
  } },
  capability: { available: true, enabled: true, built: true, mode: 'demo', message: 'Special Fares — demonstration mode.' },
};

const html = renderSpecialFaresConfig(sf);

// Required controls
for (const id of ['sfEnabled', 'sfStudentEnabled', 'sfStudentMin', 'sfStudentMax', 'sfStudentPct',
                  'sfSeniorEnabled', 'sfSeniorMin', 'sfSeniorPct', 'sfPromoEnabled', 'sfPromoPct',
                  'sfCorpEnabled']) {
  check(html.includes(`id="${id}"`), `control present: ${id}`);
}
check(/data-sf-save/.test(html), 'save button present (manage access)');

// Category labels
for (const label of ['Student', 'Senior citizen', 'Promotional', 'Corporate']) {
  check(html.includes(label), `category labelled: ${label}`);
}

// Pre-filled values round-trip
check(html.includes('value="12"') && html.includes('value="30"'), 'student ages pre-filled');
check(html.includes('value="60"'), 'senior min age pre-filled');
check(html.includes('value="20"') && html.includes('value="15"'), 'discounts pre-filled');

// Honest indicators: demo-only + supplier-unverified, corporate supplier-only,
// and NO claim that a live category is available.
check(/demonstration-only/i.test(html), 'demo-only indicator shown');
check(/no category goes live/i.test(html), 'live-unavailable indicator shown');
check(/Supplier-only/.test(html), 'corporate marked supplier-only');
check(/Demonstration|Off/.test(html), 'capability badge rendered');

// View-only: no save button when canManage is false
fprodState.canManage = false;
const roHtml = renderSpecialFaresConfig(sf);
check(!/data-sf-save/.test(roHtml), 'no save button in view-only mode');
check(/view-only access/.test(roHtml), 'view-only notice shown');
fprodState.canManage = true;

// Empty input renders nothing
check(renderSpecialFaresConfig(null) === '', 'no panel when product missing');

if (failures.length) {
  console.error('FAIL:\n  ' + failures.join('\n  '));
  process.exit(1);
}
console.log('admin Special Fares config UI: all checks passed');
