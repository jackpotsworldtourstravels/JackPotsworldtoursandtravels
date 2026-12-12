/* Admin Fare Alerts desk — Phase 6 render-helper tests (node --test).
 *
 * Proves the pure render helpers build the right structure from REAL data, show
 * empty states, surface the demo-mode warning, never fabricate a trend, and never
 * leak customer identity/contact fields. The module guards every browser global,
 * so it is require-able in node.
 */
const test = require('node:test');
const assert = require('node:assert');
const mod = require('../assets/js/admin-b2c-fare-alerts.js');

const SUMMARY = {
  mode: 'demo', enabled: true, monitoring_enabled: true,
  alerts: { total: 3, active: 2, paused: 1, triggered: 0, expired: 0, deleted: 0, target_hit: 1 },
  monitoring: { checks_completed: 5, failures: 1, comparable: 4, non_comparable: 0, demo: 5, live: 0 },
  triggers: { target_hit: 1, price_drop: 1, total: 2 },
  notifications: { pending: 0, delivered: 0, failed: 0, suppressed: 3, total: 3, demo: 3 },
};

test('faMoney formats minor units and handles null', () => {
  assert.ok(mod.faMoney(250000, 'INR').includes('2,500'));
  assert.equal(mod.faMoney(null), '—');
  assert.ok(mod.faMoney(100000, 'USD').startsWith('USD'));
});

test('demo banner shows only in demo mode', () => {
  assert.ok(mod.faDemoBanner(SUMMARY).includes('DEMO MODE'));
  assert.equal(mod.faDemoBanner({ mode: 'live' }), '');
});

test('KPIs derive from real counts; empty state when no data', () => {
  const html = mod.faRenderKpis(SUMMARY);
  assert.ok(html.includes('Total alerts') && html.includes('>3<'));
  assert.ok(html.includes('Suppressed (demo)') && html.includes('Delivered'));
  assert.ok(mod.faRenderKpis(null).includes('No Fare Alerts data'));
});

test('alerts table renders rows + empty state, no identity leak', () => {
  assert.ok(mod.faRenderAlertsTable({ items: [], total: 0, page: 1 }).includes('No fare alerts'));
  const html = mod.faRenderAlertsTable({ items: [{
    alert_ref: 'JFA-1', customer_name: 'Jane', customer_id: 1, origin: 'HYD', destination: 'DEL',
    departure_date: '2099-01-01', pax: { adults: 1, children: 0, infants: 0 }, track_mode: 'exact',
    baseline_price_minor: 400000, target_price_minor: 300000, currency: 'INR', status: 'active',
    mode: 'demo', last_checked_at: null,
  }], total: 1, page: 1 });
  assert.ok(html.includes('JFA-1') && html.includes('HYD') && html.includes('Jane'));
  assert.ok(!html.includes('email') && !html.includes('mobile') && !html.includes('passport'));
});

test('detail shows baseline/target/difference without fabricating a trend', () => {
  const html = mod.faRenderDetail({
    alert_ref: 'JFA-1', status: 'active', customer_name: 'Jane', customer_id: 1, origin: 'HYD',
    destination: 'DEL', departure_date: '2099-01-01', cabin_class: 'economy', track_mode: 'exact',
    mode: 'demo', currency: 'INR', target_price_minor: 300000, baseline: { price_minor: 400000 },
    latest_comparable_minor: 390000, difference_from_baseline_minor: -10000,
  });
  assert.ok(html.includes('Baseline') && html.includes('Target') && html.includes('JFA-1'));
  assert.ok(html.includes('down'));  // difference direction, not an interpolated chart
});

test('config form exposes supported fields and the live-mode note', () => {
  const html = mod.faRenderConfig({
    product: 'fare_alerts', enabled: true, mode: 'demo', available: true,
    settings: { check_interval_minutes: 360, monitoring_enabled: true, throttle_hours: 24 },
    live_configurable: false,
  });
  assert.ok(html.includes('check_interval_minutes') && html.includes('throttle_hours'));
  assert.ok(html.includes('cannot be enabled here'));  // no live toggle while supplier unavailable
});

test('monitoring panel reflects enabled/mode/failures', () => {
  const html = mod.faRenderMonitoring(SUMMARY);
  assert.ok(html.includes('Monitoring operations') && html.includes('Failures'));
});
