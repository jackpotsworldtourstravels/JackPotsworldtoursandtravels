'use strict';
/* Customer Fare Alerts (Product E, Phase 9) — frontend render + logic tests.

   Pure-function tests: require the module and assert on the HTML strings and
   decisions its exported helpers return (no DOM needed), the same style as
   flight-price-drop.test.js. Covers the honesty guarantees the UI exists to
   keep: fail-closed capability, demo labelling, never calling a suppressed or
   failed message "delivered", no fabricated price chart, immutable baseline,
   and the exact create payload the backend accepts.

   run:  node --test frontend/tests/fare-alerts.test.js
*/
const test = require('node:test');
const assert = require('node:assert');
const FA = require('../assets/js/fare-alerts.js');

const alert = (over) => Object.assign({
  alert_ref: 'FA-ABC123', status: 'active', mode: 'demo',
  origin: 'HYD', destination: 'DEL', journey_type: 'one_way',
  departure_date: '2099-03-15', return_date: null, flexible_dates: false,
  adults: 2, children: 1, infants: 0, child_ages: [5], cabin_class: 'economy',
  track_mode: 'comparable', flight_id: null, target_price_minor: 500000, currency: 'INR',
  baseline_price_minor: 620000, baseline_flight_id: null, baseline_captured_at: '2099-01-01T10:00:00Z',
  last_price_minor: null, last_checked_at: null, next_check_at: null, expires_at: null,
  created_at: '2099-01-01T10:00:00Z', updated_at: '2099-01-01T10:00:00Z'
}, over || {});

// ---- helpers / formatting --------------------------------------------------
test('esc escapes HTML (XSS safety)', () => {
  assert.strictEqual(FA._esc('<script>'), '&lt;script&gt;');
  assert.strictEqual(FA._esc('"x"\''), '&quot;x&quot;&#39;');
  assert.strictEqual(FA._esc(null), '');
});
test('money formats minor units and handles null', () => {
  assert.strictEqual(FA._money(620000, 'INR'), '₹6,200');
  assert.strictEqual(FA._money(0, 'INR'), '₹0');
  assert.strictEqual(FA._money(null), '—');
});

// ---- capability: enabled / disabled / failure ------------------------------
test('capability enabled allows create, no notice', () => {
  const cap = { available: true, enabled: true, built: true, mode: 'demo' };
  assert.strictEqual(FA.canCreate(cap), true);
  assert.strictEqual(FA.capabilityNotice(cap), '');
});
test('capability disabled: fail closed, no create, honest notice', () => {
  const cap = { available: false, enabled: false, built: true, mode: 'demo' };
  assert.strictEqual(FA.canCreate(cap), false);
  assert.match(FA.capabilityNotice(cap), /switched off/);
});
test('capability request failure (null) fails closed', () => {
  assert.strictEqual(FA.canCreate(null), false);
  assert.match(FA.capabilityNotice(null), /unavailable/);
});

// ---- list / empty ----------------------------------------------------------
test('alert list renders a card per alert with route, baseline, target', () => {
  const html = FA.renderList([alert(), alert({ alert_ref: 'FA-2', destination: 'BOM' })]);
  assert.match(html, /HYD/); assert.match(html, /DEL/); assert.match(html, /BOM/);
  assert.match(html, /Baseline fare/); assert.match(html, /₹6,200/);
  assert.match(html, /Target/); assert.match(html, /₹5,000/);
  assert.strictEqual((html.match(/fa-card/g) || []).length >= 2, true);
});
test('empty state is honest and offers create', () => {
  const html = FA.renderEmpty();
  assert.match(html, /No fare alerts yet/);
  assert.match(html, /data-fa="create"/);
  assert.doesNotMatch(html, /₹[0-9]/);  // no invented prices
});
test('KPI counts come from the alerts, not invented', () => {
  const c = FA._counts([alert({ status: 'active' }), alert({ status: 'paused' }), alert({ status: 'triggered' }), alert({ status: 'active' })]);
  assert.deepStrictEqual({ a: c.active, p: c.paused, done: c.completed }, { a: 2, p: 1, done: 1 });
  assert.match(FA.renderStats(c), /Target hit<\/dt><dd>1/);
});

// ---- create payload + validation -------------------------------------------
test('buildCreatePayload sends ONLY allowed fields (no baseline evidence)', () => {
  const body = FA.buildCreatePayload({
    origin: 'hyd', destination: 'del', journey_type: 'one_way', cabin_class: 'economy',
    departure_date: '2099-03-15', adults: '2', children: '1', child_ages: '5', target_price: '5000', flexible_dates: true
  });
  assert.strictEqual(body.origin, 'HYD');
  assert.strictEqual(body.destination, 'DEL');
  assert.strictEqual(body.target_price_minor, 500000);
  assert.strictEqual(body.track_mode, 'comparable');
  assert.deepStrictEqual(body.child_ages, [5]);
  // must NOT contain any baseline / price-evidence fields
  ['baseline_price_minor', 'baseline_fare_family', 'baseline_refundable', 'baseline_baggage', 'last_price_minor', 'currency']
    .forEach(k => assert.strictEqual(k in body, false, 'leaked field ' + k));
});
test('round-trip payload includes return_date; one-way omits it', () => {
  const rt = FA.buildCreatePayload({ origin: 'A', destination: 'B', journey_type: 'round_trip', departure_date: '2099-03-01', return_date: '2099-03-10', adults: '1', target_price: '100' });
  assert.strictEqual(rt.return_date, '2099-03-10');
  const ow = FA.buildCreatePayload({ origin: 'A', destination: 'B', journey_type: 'one_way', departure_date: '2099-03-01', adults: '1', target_price: '100' });
  assert.strictEqual('return_date' in ow, false);
});
test('client validation catches same O/D, missing date, bad target, child-age mismatch', () => {
  assert.match(FA.validateCreate({ origin: 'DEL', destination: 'DEL', departure_date: '2099-03-01', adults: '1', target_price: '100' }).errors.route, /must differ/);
  assert.match(FA.validateCreate({ origin: 'A', destination: 'B', adults: '1', target_price: '100' }).errors.departure_date, /departure date/);
  assert.match(FA.validateCreate({ origin: 'A', destination: 'B', departure_date: '2099-03-01', adults: '1', target_price: '0' }).errors.target_price, /at least 1/);
  assert.match(FA.validateCreate({ origin: 'A', destination: 'B', departure_date: '2099-03-01', adults: '1', children: '2', child_ages: '5', target_price: '100' }).errors.child_ages, /exactly 2/);
  assert.strictEqual(FA.validateCreate({ origin: 'A', destination: 'B', departure_date: '2099-03-01', adults: '1', target_price: '100' }).ok, true);
});
test('round-trip without return date is rejected client-side', () => {
  const v = FA.validateCreate({ origin: 'A', destination: 'B', journey_type: 'round_trip', departure_date: '2099-03-01', adults: '1', target_price: '100' });
  assert.match(v.errors.return_date, /return date is required/);
});

// ---- server validation + conflict + auth errors ----------------------------
test('server 422 surfaces the backend message', () => {
  assert.strictEqual(FA.errorMessage({ status: 422, data: { detail: { code: 'invalid_dates', message: 'The departure date cannot be in the past.' } } }), 'The departure date cannot be in the past.');
});
test('duplicate active alert (409) is explained', () => {
  assert.match(FA.errorMessage({ status: 409, data: { detail: { code: 'active_duplicate_exists', message: 'An active alert for these criteria already exists; edit or delete it first.' } } }), /already exists/);
});
test('authentication failure (401) prompts sign-in', () => {
  assert.match(FA.errorMessage({ status: 401 }), /sign in/i);
});

// ---- detail / actions / edit -----------------------------------------------
test('detail shows immutable baseline, target, ref, and criteria-are-fixed note', () => {
  const html = FA.renderDetail(alert(), '/flights.html?from=HYD');
  assert.match(html, /Immutable baseline/);
  assert.match(html, /₹6,200/);
  assert.match(html, /FA-ABC123/);
  assert.match(html, /fixed for this alert/);
  assert.match(html, /Re-run this search/);
});
test('actions: active alert offers pause (not resume) + edit + delete', () => {
  const html = FA.renderActions(alert({ status: 'active' }));
  assert.match(html, /data-fa="pause"/); assert.doesNotMatch(html, /data-fa="resume"/);
  assert.match(html, /data-fa="edit"/); assert.match(html, /data-fa="delete"/);
});
test('actions: paused alert offers resume (not pause)', () => {
  const html = FA.renderActions(alert({ status: 'paused' }));
  assert.match(html, /data-fa="resume"/); assert.doesNotMatch(html, /data-fa="pause"/);
});
test('edit form exposes ONLY target price + flexible dates (criteria immutable)', () => {
  const html = FA.renderEditForm(alert());
  assert.match(html, /name="target_price"/);
  assert.match(html, /name="flexible_dates"/);
  ['origin', 'destination', 'departure_date', 'adults', 'cabin_class'].forEach(n => assert.doesNotMatch(html, new RegExp('name="' + n + '"')));
});
test('triggered alert shows "Target hit" and offers resume', () => {
  const html = FA.renderDetail(alert({ status: 'triggered' }));
  assert.match(html, /Target hit/);
  assert.match(FA.renderActions(alert({ status: 'triggered' })), /data-fa="resume"/);
});

// ---- history (no fabricated chart) -----------------------------------------
test('observation history is a factual LIST, never a chart', () => {
  const html = FA.renderHistory([
    { status: 'observed', mode: 'demo', observed_price_minor: 610000, currency: 'INR', comparable: true, drop_detected: true, observed_at: '2099-02-01T09:00:00Z' },
    { status: 'observed', mode: 'demo', observed_price_minor: 700000, currency: 'INR', comparable: false, drop_detected: false, observed_at: '2099-02-02T09:00:00Z' }
  ]);
  assert.doesNotMatch(html, /<canvas|<svg|chart/i);        // no fabricated chart
  assert.match(html, /not a projected price trend/);
  assert.match(html, /Comparable/); assert.match(html, /Not comparable/);
  assert.match(html, /Drop/);
});
test('difference() only computed from a comparable last price; null otherwise', () => {
  assert.strictEqual(FA._difference(alert({ last_price_minor: null })), null);
  const d = FA._difference(alert({ last_price_minor: 600000, baseline_price_minor: 620000 }));
  assert.strictEqual(d.direction, 'down');
});
test('empty history is honest', () => {
  assert.match(FA.renderHistory([]), /No price observations yet/);
});

// ---- notifications: delivery honesty ---------------------------------------
test('suppressed demo email is NEVER shown as delivered', () => {
  const ds = FA._deliveryState({ source: 'event', channel: 'email', status: 'suppressed', is_demo: true });
  assert.strictEqual(ds.delivered, false);
  assert.match(ds.label, /Suppressed \(demo\)/);
});
test('failed/pending are not "delivered"; sent and in-app are', () => {
  assert.strictEqual(FA._deliveryState({ source: 'event', channel: 'sms', status: 'failed' }).delivered, false);
  assert.strictEqual(FA._deliveryState({ source: 'event', channel: 'email', status: 'queued' }).delivered, false);
  assert.strictEqual(FA._deliveryState({ source: 'event', channel: 'email', status: 'sent' }).delivered, true);
  assert.strictEqual(FA._deliveryState({ source: 'in_app' }).delivered, true);
});
test('notification list renders delivery state honestly, never "delivered" for suppressed', () => {
  const html = FA.renderNotifications([
    { source: 'in_app', title: 'Target hit', message: 'A comparable fare reached your target.', created_at: '2099-02-01T09:00:00Z', is_demo: true },
    { source: 'event', event_type: 'fare_alert.target_hit', channel: 'email', status: 'suppressed', is_demo: true, created_at: '2099-02-01T09:00:00Z' }
  ]);
  assert.match(html, /In-app/);
  assert.match(html, /Suppressed \(demo\)/);
  assert.doesNotMatch(html, /Email · Sent/);
});
test('empty notifications states email/SMS not sent in demo', () => {
  assert.match(FA.renderNotifications([]), /email and SMS are not sent/);
});

// ---- demo labels -----------------------------------------------------------
test('demo mode is labelled on cards, banner, and prices', () => {
  assert.match(FA.renderAlertCard(alert({ mode: 'demo' })), /fa-chip--demo/);
  assert.match(FA.demoBanner({ mode: 'demo' }), /Demonstration mode/);
  assert.match(FA.demoBanner({ mode: 'demo' }), /no real email, SMS or WhatsApp/i);
  assert.strictEqual(FA.demoBanner({ mode: 'live' }), '');
});
test('card XSS: a malicious ref/route cannot break out', () => {
  const html = FA.renderAlertCard(alert({ alert_ref: '"><img src=x onerror=alert(1)>', origin: '<b>' }));
  assert.doesNotMatch(html, /<img src=x/);
  assert.match(html, /&lt;b&gt;/);
});
