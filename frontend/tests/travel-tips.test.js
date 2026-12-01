'use strict';
/* ===========================================================================
   Travel Tips (Demo Pack Feature 5) — hotel Details rendering.

   The panel is demo editorial content: it must carry a visible DEMO marker,
   tell the reader to verify details before travelling, render the destination
   sections (overview, best time, getting around, nearby attractions, practical
   tips), and show an honest empty state for a destination with no seeded tips.
   The render helpers live inside hotel-details.js's IIFE, so they are lifted
   out and run in a VM with a controllable ``tipState`` — the same technique the
   other UI tests use. The BookingApi wiring is checked structurally so the
   endpoint path cannot drift.

   run:  node --test frontend/tests/travel-tips.test.js
   =========================================================================== */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');

function extractFn(src, sig) {
  const at = src.indexOf(sig);
  assert.notEqual(at, -1, `${sig} not found`);
  const open = src.indexOf('{', at);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') { depth--; if (depth === 0) return src.slice(at, i + 1); }
  }
  throw new Error(`${sig} braces unbalanced`);
}

/* Lift the travel-tips render cluster out of hotel-details.js. */
function buildPanel() {
  const SRC = read('assets/js/hotel-details.js');
  const fns = ['function tipBlock(', 'function tipList(', 'function travelTipsPanel('];
  const body = fns.map(s => extractFn(SRC, s)).join('\n');
  const ctx = {
    tipState: null,
    esc: s => String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;'),
  };
  vm.createContext(ctx);
  vm.runInContext(body + '\n; this.travelTipsPanel = travelTipsPanel;', ctx);
  return ctx;
}

const DEMO_DATA = {
  city: 'Hyderabad', is_demo: true, has_tips: true,
  tips: {
    city: 'Hyderabad', is_demo: true,
    overview: 'A large southern city known for its old quarter.',
    best_time: 'The cooler months are the most comfortable.',
    getting_around: 'Ride-hailing and auto-rickshaws cover the city.',
    nearby_attractions: ['Charminar', 'Golconda Fort'],
    practical: ['Carry a government photo ID at check-in.'],
  },
};

test('a populated panel marks itself DEMO and tells the reader to verify', () => {
  const ctx = buildPanel();
  ctx.tipState = { loading: false, error: null, data: DEMO_DATA };
  const html = ctx.travelTipsPanel();
  assert.match(html, /hd-demo-badge/, 'a visible DEMO badge is rendered');
  assert.match(html, /verify details before you travel/i, 'the note tells the reader to verify');
  assert.match(html, /not a guarantee/i, 'the content is not presented as a guarantee');
});

test('every destination section renders when present', () => {
  const ctx = buildPanel();
  ctx.tipState = { loading: false, error: null, data: DEMO_DATA };
  const html = ctx.travelTipsPanel();
  assert.match(html, /Destination overview/, 'overview heading');
  assert.match(html, /old quarter/, 'overview body');
  assert.match(html, /Best time to visit/, 'best-time heading');
  assert.match(html, /Getting around/, 'transport heading');
  assert.match(html, /Nearby attractions/, 'attractions heading');
  assert.match(html, /Charminar/, 'an attraction name');
  assert.match(html, /Golconda Fort/, 'another attraction name');
  assert.match(html, /Practical tips/, 'practical heading');
  assert.match(html, /government photo ID/, 'a practical tip');
});

test('a section with no content is omitted rather than shown as an empty heading', () => {
  const ctx = buildPanel();
  ctx.tipState = { loading: false, error: null, data: {
    city: 'Testville', is_demo: true, has_tips: true,
    tips: { city: 'Testville', is_demo: true, overview: 'Just an overview.',
      best_time: '', getting_around: '', nearby_attractions: [], practical: [] },
  } };
  const html = ctx.travelTipsPanel();
  assert.match(html, /Destination overview/, 'the populated section renders');
  assert.ok(!/Best time to visit/.test(html), 'an empty best-time section is omitted');
  assert.ok(!/Nearby attractions/.test(html), 'an empty attractions list is omitted');
  assert.ok(!/Practical tips/.test(html), 'an empty practical list is omitted');
});

test('an unknown destination renders an honest empty state, not a blank panel', () => {
  const ctx = buildPanel();
  ctx.tipState = { loading: false, error: null, data: { city: 'Nowhere', is_demo: true, has_tips: false, tips: null } };
  const html = ctx.travelTipsPanel();
  assert.match(html, /No travel tips for Nowhere/, 'the empty state names the destination');
});

test('the loading and error states render before data / on failure', () => {
  const ctx = buildPanel();
  ctx.tipState = { loading: true, error: null, data: null };
  assert.match(ctx.travelTipsPanel(), /Loading travel tips/, 'loading state');
  ctx.tipState = { loading: false, error: 'Could not load travel tips.', data: null };
  const err = ctx.travelTipsPanel();
  assert.match(err, /Could not load travel tips/, 'error text');
  assert.match(err, /data-hd-tip-retry/, 'a retry control');
});

test('BookingApi.hotelTravelTips targets the correct endpoint and is exported', () => {
  const SRC = read('assets/js/booking-api.js');
  assert.match(SRC, /hotelTravelTips\s*=\s*\(hotelId\)\s*=>\s*\n?\s*get\(`\/api\/customer\/hotels\/\$\{encodeURIComponent\(hotelId\)\}\/travel-tips`\)/,
    'hotelTravelTips GETs /api/customer/hotels/{id}/travel-tips');
  assert.match(SRC, /hotelTravelTips,/, 'hotelTravelTips is exported');
});

test('the Travel Tips tab is registered in the Details TABS list', () => {
  const SRC = read('assets/js/hotel-details.js');
  assert.match(SRC, /id:\s*'tips',\s*label:\s*'Travel Tips'/, 'a Travel Tips tab is declared');
});
