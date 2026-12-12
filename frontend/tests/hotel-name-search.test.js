'use strict';
/* ===========================================================================
   Hotel-name search on the Hotels hero card (H3 follow-up fix).

   The hero's destination box (booking-card.js `hDest`, backed by
   destinations.js) used to carry only the 14 seeded cities/regions, so typing a
   property name such as "Taj" offered nothing and submitting it ran no search —
   the page sat on the full catalogue. Two seams were changed:

     * hotel-results.js render() now folds the already-fetched catalogue into
       JPDestinations (JPDestinations.merge), so the box can suggest properties.
     * booking-card.js readDestination() now lets a typed, un-picked property
       name through as the server query instead of discarding it, so the hotels
       backend (GET /api/customer/hotels?q=) can answer it.

   These tests exercise those units directly — JPDestinations is pure and
   exported; the two DOM closures are lifted out of their IIFEs and run in a VM
   against injected fakes, the same way saved-travellers-picker.test.js does.

   run:  node --test frontend/tests/hotel-name-search.test.js
   =========================================================================== */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const JPDestinations = require(path.join(__dirname, '..', 'assets', 'js', 'destinations.js'));

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');

/** Lift `function NAME(...) { ... }` out of a source file by brace-matching. */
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

/* A catalogue in the shape travel-explore hands render() — name + location are
   the only fields merge() and the backend-less units here read. */
const CATALOGUE = [
  { id: 'h1', name: 'Taj Palace',        location: 'Banjara Hills, Hyderabad' },
  { id: 'h2', name: 'Novotel Hyderabad', location: 'HITEC City, Hyderabad' },
  { id: 'h3', name: 'Hyatt Regency',     location: 'Road No. 2, Hyderabad' },
  { id: 'h4', name: 'Taj Exotica Resort', location: 'Benaulim, Goa' },
];

/* A fresh, catalogue-merged JPDestinations for each test — merge() replaces its
   catalogue rows, so re-merging is how the real page re-renders too. */
function merged() {
  JPDestinations.merge(CATALOGUE);
  return JPDestinations;
}

/* ------------------------------------------------------------------ *
 * 1. Hotel-name autocomplete suggestions                             *
 * ------------------------------------------------------------------ */
test('typing a property name offers that property (hotel + resort), not nothing', () => {
  const rows = merged().match('Taj');
  const labels = rows.map(r => r.label);
  assert.ok(labels.includes('Taj Palace'), 'the Taj Palace hotel is suggested');
  assert.ok(labels.includes('Taj Exotica Resort'), 'the Taj Exotica resort is suggested');
  assert.ok(rows.every(r => /taj/i.test(r.label) || /taj/i.test(String(r.sub))),
    'every suggestion is relevant to the query');
  const taj = rows.find(r => r.label === 'Taj Palace');
  assert.equal(taj.kind, 'hotel', 'a property is tagged as a hotel so the UI can label it');
});

/* ------------------------------------------------------------------ *
 * 2. Destination (city/region) suggestions still work                *
 * ------------------------------------------------------------------ */
test('a city query still resolves to the city first, ahead of its hotels', () => {
  const rows = merged().match('Hyderabad');
  const labels = rows.map(r => r.label);
  assert.ok(labels.includes('Hyderabad'), 'the Hyderabad destination is offered');
  const cityAt = labels.indexOf('Hyderabad');
  const firstHotelAt = rows.findIndex(r => r.kind === 'hotel' || r.kind === 'resort');
  assert.ok(firstHotelAt === -1 || cityAt < firstHotelAt,
    'the destination ranks ahead of the properties that merely contain its name');
});

test('the seeded destinations survive a catalogue merge', () => {
  const rows = merged().match('Goa');
  assert.ok(rows.some(r => r.label === 'Goa' && r.kind === 'region'),
    'the seeded Goa region is still offered after merge()');
});

/* ------------------------------------------------------------------ *
 * 5/6. An unmatched name yields nothing; an empty box yields          *
 *      destinations — never a silent dump of every hotel              *
 * ------------------------------------------------------------------ */
test('a query that matches no property or place returns no suggestions', () => {
  assert.deepEqual(merged().match('Zzzqqq'), [],
    'nonsense offers nothing rather than the whole catalogue');
});

test('an empty box offers destinations to pick, not the hotel list', () => {
  const rows = merged().match('');
  assert.ok(rows.length > 0, 'the empty state still suggests somewhere to go');
  assert.ok(rows.every(r => r.kind !== 'hotel' && r.kind !== 'resort'),
    'clearing the box shows destinations, not individual properties');
});

/* ------------------------------------------------------------------ *
 * keyOf: the contract readDestination relies on                      *
 * ------------------------------------------------------------------ */
test('keyOf resolves an exact property name but not a partial one', () => {
  const jp = merged();
  assert.equal(jp.keyOf('Taj Palace'), 'Taj Palace', 'an exact property name resolves to its key');
  assert.equal(jp.keyOf('Taj'), '', 'a partial name does not resolve — it is a free-text search');
  assert.equal(jp.keyOf('Hyderabad'), 'Hyderabad', 'an exact destination still resolves');
});

/* ------------------------------------------------------------------ *
 * 3/4. readDestination — what the hero card submits                  *
 * ------------------------------------------------------------------ */
function makeReadDestination() {
  const SRC = read('assets/js/booking-card.js');
  const fnText = extractFn(SRC, 'function readDestination(');
  /* A fake #hDest the test sets per case; everything else readDestination
     touches is injected. */
  const el = { dataset: {}, value: '' };
  const ctx = {
    JPDestinations,
    $: id => (id === 'hDest' ? el : null),
  };
  vm.createContext(ctx);
  vm.runInContext(`${fnText}; this.readDestination = readDestination;`, ctx);
  return { readDestination: ctx.readDestination, el };
}

test('selecting a hotel suggestion submits the picked key (the server query)', () => {
  merged();
  const { readDestination, el } = makeReadDestination();
  /* A pick writes data-key (search-widgets.js choose()); value is the label. */
  el.value = 'Taj Palace';
  el.dataset.key = 'Taj Palace';
  assert.equal(readDestination(), 'Taj Palace',
    'the picked property name is what the search carries to ?q=');
});

test('typing a property name and submitting without picking still searches it', () => {
  merged();
  const { readDestination, el } = makeReadDestination();
  el.value = 'Taj';        // typed, never selected
  el.dataset.key = '';     // input handler clears the key on every keystroke
  assert.equal(readDestination(), 'Taj',
    'the typed name falls through as the free-text query, not discarded to ""');
});

test('typing an exact destination resolves to its canonical key', () => {
  merged();
  const { readDestination, el } = makeReadDestination();
  el.value = 'hyderabad';
  el.dataset.key = '';
  assert.equal(readDestination(), 'Hyderabad',
    'a typed city resolves to the seeded key, so destination search is unchanged');
});

test('an empty box reports empty, so the validator can ask where to', () => {
  merged();
  const { readDestination, el } = makeReadDestination();
  el.value = '   ';
  el.dataset.key = '';
  assert.equal(readDestination(), '', 'whitespace-only is treated as no destination');
});

/* ------------------------------------------------------------------ *
 * 5. The results page turns any destination into a SERVER query;     *
 *    only an empty box falls back to the whole catalogue             *
 * ------------------------------------------------------------------ */
function makeSearchUnits(dest) {
  const SRC = read('assets/js/hotel-results.js');
  const narrowing = extractFn(SRC, 'function serverNarrowingNeeded(');
  const params = extractFn(SRC, 'function searchParams(');
  const ctx = {
    shell: { dest },
    mapView: { on: false, moveSearch: false, bounds: null },
    backendSort: () => undefined,
    rail: () => null,
    pageSize: () => 24,
  };
  vm.createContext(ctx);
  vm.runInContext(
    `${narrowing}; ${params};
     this.serverNarrowingNeeded = serverNarrowingNeeded;
     this.searchParams = searchParams;`, ctx);
  return ctx;
}

test('a hotel-name destination makes the server the authority and sets ?q=', () => {
  const u = makeSearchUnits('Taj');
  assert.equal(u.serverNarrowingNeeded(), true, 'a query means the server owns the result set');
  assert.equal(u.searchParams(0).q, 'Taj', 'the typed name is sent as the backend query');
});

test('a city destination is sent the same way', () => {
  const u = makeSearchUnits('Hyderabad');
  assert.equal(u.serverNarrowingNeeded(), true);
  assert.equal(u.searchParams(0).q, 'Hyderabad');
});

test('an empty destination does NOT narrow — the full catalogue is the answer', () => {
  const u = makeSearchUnits('');
  assert.equal(u.serverNarrowingNeeded(), false,
    'no query means no request — the fetched catalogue is shown intentionally');
  assert.equal(u.searchParams(0).q, undefined, 'no ?q= is attached to an empty search');
});

/* ------------------------------------------------------------------ *
 * 1 (wiring). render() feeds the fetched catalogue to the picker      *
 * ------------------------------------------------------------------ */
test('render() merges the catalogue into the destination picker', () => {
  const SRC = read('assets/js/hotel-results.js');
  const renderFn = extractFn(SRC, 'function render(allRows, sharedState)');
  assert.match(renderFn, /JPDestinations\.merge\(allRows\)/,
    'render folds the full catalogue it was handed into JPDestinations');
  assert.match(renderFn, /typeof JPDestinations !== 'undefined'/,
    'the merge is guarded so a page without destinations.js is unaffected');
});

/* ------------------------------------------------------------------ *
 * 8. The shared autocomplete keeps its keyboard + ARIA behaviour      *
 *    (search-widgets.js was not touched; guard it stays so)           *
 * ------------------------------------------------------------------ */
test('the shared listbox still carries its ARIA and keyboard wiring', () => {
  const SRC = read('assets/js/search-widgets.js');
  for (const token of [
    "aria-expanded",
    "aria-activedescendant",
    "aria-selected",
    "role=\"option\"",
    "role=\"listbox\"",
    "ArrowDown",
    "ArrowUp",
    "Enter",
    "Escape",
  ]) {
    assert.ok(SRC.includes(token), `search-widgets.js still implements ${token}`);
  }
  const choose = extractFn(SRC, 'const choose = i =>');
  assert.match(choose, /input\.dataset\.key = r\.key/,
    'choosing a row still records its key, so a picked suggestion submits it');
});
