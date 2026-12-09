'use strict';
/* ===========================================================================
   Curated For You (Demo Pack Feature 4) — card/collection rendering.

   hotel-curated.js is a browser IIFE that exposes window.CuratedUI. It is run in
   a VM with a minimal window/document so its render helpers can be checked: a
   card must escape text, link to the existing detail view, and show the price and
   stars; a collection must surface its DEMO logic and a demo badge.

   run:  node --test frontend/tests/curated-for-you.test.js
   =========================================================================== */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function loadCuratedUI() {
  const src = fs.readFileSync(
    path.join(__dirname, '..', 'assets/js/hotel-curated.js'), 'utf8');
  const sandbox = {
    window: {},
    document: { readyState: 'complete', getElementById: () => null, addEventListener: () => {} },
    encodeURIComponent,
    Number, Math, String,
  };
  vm.runInNewContext(src, sandbox);
  assert.ok(sandbox.window.CuratedUI, 'CuratedUI was not exposed');
  return sandbox.window.CuratedUI;
}

const UI = loadCuratedUI();

const HOTEL = { id: '7', name: 'Sea Breeze Resort', city: 'Goa', stars: 5,
                location: 'Calangute, Goa', pricePerNight: 14000 };

test('cardHtml links to the existing detail view with the real id', () => {
  const html = UI.cardHtml(HOTEL);
  assert.match(html, /hotels\?hotel=7/);
  assert.match(html, /data-hotel-id="7"/);
  assert.match(html, /View details/);
});

test('cardHtml shows name, location, stars and a rupee price', () => {
  const html = UI.cardHtml(HOTEL);
  assert.match(html, /Sea Breeze Resort/);
  assert.match(html, /Calangute, Goa/);
  assert.match(html, /★{5}/);              // five filled stars
  assert.match(html, /₹14,000/);           // ₹14,000, en-IN grouped
});

test('cardHtml escapes hostile text (no raw tag reaches the DOM)', () => {
  const html = UI.cardHtml({ id: '1', name: '<img src=x onerror=alert(1)>',
                             city: 'X', stars: 3, location: 'L', pricePerNight: 100 });
  assert.ok(!html.includes('<img src=x'), 'name was not escaped');
  assert.match(html, /&lt;img/);
});

test('collectionHtml surfaces the demo logic and a demo badge', () => {
  const html = UI.collectionHtml({
    key: 'beachfront', label: 'Beachfront stays', description: 'On or beside a beach.',
    logic: 'Demo logic: beach keyword match.', count: 1, hotels: [HOTEL] });
  assert.match(html, /Beachfront stays/);
  assert.match(html, /Demo logic: beach keyword match\./);
  assert.match(html, /cur-demo-badge/);
  assert.match(html, /data-key="beachfront"/);
  assert.match(html, /Sea Breeze Resort/);      // its card is embedded
});

test('render writes an honest empty state when there are no collections', () => {
  const root = { innerHTML: '' };
  UI.render(root, { collections: [] });
  assert.match(root.innerHTML, /No curated collections/i);
});

test('render lays out every returned collection', () => {
  const root = { innerHTML: '' };
  UI.render(root, { collections: [
    { key: 'budget', label: 'Budget-friendly stays', description: 'd', logic: 'l', count: 1, hotels: [HOTEL] },
    { key: 'luxury', label: 'Luxury escapes', description: 'd', logic: 'l', count: 1, hotels: [HOTEL] },
  ] });
  assert.match(root.innerHTML, /Budget-friendly stays/);
  assert.match(root.innerHTML, /Luxury escapes/);
});
