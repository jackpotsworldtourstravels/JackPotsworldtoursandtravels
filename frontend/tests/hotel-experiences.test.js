'use strict';
/* ===========================================================================
   Activities & Experiences (Demo Pack Feature 1) — hotel Details rendering.

   The panel is demo content: it must carry a visible DEMO marker, label prices
   as indicative, show highlights and same-category "related" links, and render
   an honest empty state. These render helpers live inside hotel-details.js's
   IIFE, so they are lifted out and run in a VM with a controllable ``expState``,
   the same technique the other UI tests use. The BookingApi wiring is checked
   structurally so the endpoint path cannot drift.

   run:  node --test frontend/tests/hotel-experiences.test.js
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

/* Lift the experiences render cluster + its one const out of hotel-details.js. */
function buildPanel() {
  const SRC = read('assets/js/hotel-details.js');
  const constMatch = SRC.match(/const EXP_CATEGORY_CLASS = \{[\s\S]*?\};/);
  assert.ok(constMatch, 'EXP_CATEGORY_CLASS not found');
  const fns = ['function expFlat(', 'function expTile(', 'function expPrice(',
               'function expDetail(', 'function expCard(', 'function expGroupHtml(',
               'function experiencesPanel('];
  const body = constMatch[0] + '\n' + fns.map(s => extractFn(SRC, s)).join('\n');
  const ctx = {
    expState: null,
    esc: s => String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;'),
    rupees: n => '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN'),
  };
  vm.createContext(ctx);
  vm.runInContext(body + '\n; this.experiencesPanel = experiencesPanel;', ctx);
  return ctx;
}

const DEMO_DATA = {
  city: 'Hyderabad', is_demo: true, count: 3,
  groups: [{
    category: 'sightseeing', label: 'Sightseeing Tours',
    experiences: [
      { experience_id: 1, category: 'sightseeing', name: 'Charminar Walk',
        description: 'A guided walk.', duration: '3 hours', location: 'Old City',
        indicative_price_inr: '899.00', highlights: ['Charminar up close', 'Laad Bazaar'], is_demo: true },
      { experience_id: 2, category: 'sightseeing', name: 'Golconda Fort',
        description: 'Fort tour.', duration: '2 hours', location: 'Golconda',
        indicative_price_inr: '650.00', highlights: [], is_demo: true },
    ],
  }, {
    category: 'spa', label: 'Spa & Wellness',
    experiences: [
      { experience_id: 3, category: 'spa', name: 'Ayurvedic Spa',
        description: 'Relax.', duration: '2 hours', location: 'City', indicative_price_inr: null,
        highlights: ['Massage'], is_demo: true },
    ],
  }],
};

test('a populated panel marks itself DEMO and labels prices indicative', () => {
  const ctx = buildPanel();
  ctx.expState = { loading: false, error: null, data: DEMO_DATA, openId: null };
  const html = ctx.experiencesPanel();
  assert.match(html, /hd-demo-badge/, 'a visible DEMO badge is rendered');
  assert.match(html, /not bookable here/, 'the note says it is not bookable');
  assert.match(html, /Sightseeing Tours/, 'category groups are labelled');
  assert.match(html, /₹899\s*<small>indicative/, 'the price is shown and labelled indicative');
  assert.ok(!/View details[\s\S]*Charminar up close/.test(html),
    'highlights are hidden until a card is expanded');
});

test('expanding a card reveals its highlights and same-category related links', () => {
  const ctx = buildPanel();
  ctx.expState = { loading: false, error: null, data: DEMO_DATA, openId: '1' };
  const html = ctx.experiencesPanel();
  assert.match(html, /Charminar up close/, 'highlights show when open');
  assert.match(html, /Related activities/, 'a related section appears');
  assert.match(html, /data-hd-exp-open="2"/, 'the other sightseeing item is offered as related');
  assert.ok(!/data-hd-exp-open="3"/.test(html), 'a different category is NOT offered as related');
  assert.match(html, /Hide details/, 'the open card toggles to Hide details');
});

test('a price-less experience omits the price rather than showing zero', () => {
  const ctx = buildPanel();
  ctx.expState = { loading: false, error: null, data: DEMO_DATA, openId: '3' };
  const html = ctx.experiencesPanel();
  // Experience 3 has indicative_price_inr null — no ₹0 anywhere for it.
  assert.ok(!/₹0\b/.test(html), 'a null price is not rendered as ₹0');
});

test('an empty destination renders an honest empty state, not a blank panel', () => {
  const ctx = buildPanel();
  ctx.expState = { loading: false, error: null, data: { city: 'Nowhere', is_demo: true, count: 0, groups: [] }, openId: null };
  const html = ctx.experiencesPanel();
  assert.match(html, /No activities listed for Nowhere/, 'the empty state names the destination');
});

test('the loading and error states render before data / on failure', () => {
  const ctx = buildPanel();
  ctx.expState = { loading: true, error: null, data: null, openId: null };
  assert.match(ctx.experiencesPanel(), /Loading activities/, 'loading state');
  ctx.expState = { loading: false, error: 'Could not load activities.', data: null, openId: null };
  const err = ctx.experiencesPanel();
  assert.match(err, /Could not load activities/, 'error text');
  assert.match(err, /data-hd-exp-retry/, 'a retry control');
});

test('BookingApi.hotelExperiences targets the correct endpoint', () => {
  const SRC = read('assets/js/booking-api.js');
  assert.match(SRC, /hotelExperiences\s*=\s*\(hotelId\)\s*=>\s*\n?\s*get\(`\/api\/customer\/hotels\/\$\{encodeURIComponent\(hotelId\)\}\/experiences`\)/,
    'hotelExperiences GETs /api/customer/hotels/{id}/experiences');
  assert.match(SRC, /hotelExperiences,/, 'hotelExperiences is exported');
});
