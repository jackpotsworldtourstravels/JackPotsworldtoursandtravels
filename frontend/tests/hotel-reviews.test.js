'use strict';
/* Guest Reviews tab on hotel Details (Phase H1, P4 / HV-06).
 *
 * hotel-details.js is a DOM-driven IIFE; its ``__test`` surface exposes the
 * pure review renderers and a state setter so the loading / empty / error /
 * populated states and the correct rendering of approved reviews can be
 * asserted without a browser. Navigation is covered by the TABS registration
 * (the reviews tab is always offered). Data integrity (approved-only, scoping,
 * aggregate, pagination, moderation) is owned by the backend suite
 * (test_hotel_reviews.py). */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { test } = require('node:test');
const assert = require('node:assert');

function load() {
  const src = fs.readFileSync(path.join(__dirname, '..', 'assets/js/hotel-details.js'), 'utf8')
    .replace(/\r\n/g, '\n') + '\nmodule.exports = HotelDetails;';
  const sandbox = { module: { exports: {} }, console };
  vm.createContext(sandbox);
  vm.runInContext(src, sandbox);
  return sandbox.module.exports.__test;
}

const T = load();

const SUMMARY = { count: 3, average: 4.3, distribution: { 1: 0, 2: 0, 3: 1, 4: 0, 5: 2 } };
const ITEMS = [
  { user_name: 'Asha Rao', rating: 5, comment: 'Spotless rooms and warm staff.', created_at: '2026-03-01T00:00:00Z' },
  { user_name: 'Vikram S', rating: 3, comment: 'Fine for a night.', created_at: '2026-02-01T00:00:00Z', admin_reply: 'Thanks for staying!' },
];

test('the reviews tab is always offered (navigation)', () => {
  const ids = T.TABS.map(t => t.id);
  assert.ok(ids.includes('reviews'), 'reviews tab registered');
  const tab = T.TABS.find(t => t.id === 'reviews');
  assert.strictEqual(tab.has(), true, 'offered even with no reviews (empty state carries it)');
});

test('loading state renders a busy placeholder', () => {
  T.setReviewState({ loading: true, summary: null, items: [], error: null });
  const html = T.reviewsPanel();
  assert.match(html, /aria-busy="true"/);
});

test('empty state is honest and never borrows a rating', () => {
  T.setReviewState({ loading: false, summary: { count: 0, average: null, distribution: {} }, items: [], error: null });
  const html = T.reviewsPanel();
  assert.match(html, /No guest reviews yet/);
  assert.doesNotMatch(html, /\b[0-5]\.[0-9]\b/, 'no average number shown when there are none');
});

test('error state shows a message and a retry control', () => {
  T.setReviewState({ loading: false, summary: null, items: [], error: 'Network down' });
  const html = T.reviewsPanel();
  assert.match(html, /couldn.t load reviews/i);
  assert.match(html, /data-hd-review-retry/);
  assert.match(html, /Network down/);
});

test('populated state renders the real average, count and reviews', () => {
  T.setReviewState({ loading: false, summary: SUMMARY, items: ITEMS, offset: 2, done: true, error: null });
  const html = T.reviewsPanel();
  assert.match(html, /4\.3/, 'average shown');
  assert.match(html, /Based on 3 guest reviews/);
  assert.match(html, /Asha Rao/);
  assert.match(html, /Spotless rooms and warm staff\./);
  assert.match(html, /Response from JackpotsWorld/, 'admin reply shown when present');
  assert.doesNotMatch(html, /Show more reviews/, 'no load-more when done');
});

test('a not-done page shows a Show-more control', () => {
  T.setReviewState({ loading: false, summary: { count: 25, average: 4.0, distribution: {} }, items: ITEMS, offset: 2, done: false, error: null });
  assert.match(T.reviewsPanel(), /data-hd-review-more/);
});

test('distribution bars reflect the approved counts', () => {
  const html = T.distributionHtml(SUMMARY);
  // 2 of 3 are five-star -> 67%; 1 of 3 is three-star -> 33%.
  assert.match(html, /width:67%/);
  assert.match(html, /width:33%/);
});

test('a review comment is HTML-escaped (no injection)', () => {
  const html = T.reviewItemHtml({ user_name: '<b>x</b>', rating: 4, comment: '<script>alert(1)</script>' });
  assert.doesNotMatch(html, /<script>alert/);
  assert.doesNotMatch(html, /<b>x<\/b>/);
  assert.match(html, /&lt;script&gt;/);
});

console.log('PASS — hotel-reviews.test.js');
