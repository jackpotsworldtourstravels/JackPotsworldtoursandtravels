'use strict';
/* ===========================================================================
   hotel-structured-filters.test.js — Phase 2.1
   ===========================================================================
   Proves the advanced hotel filters that were inert in Phase 1 now work once
   the search result carries structured data. Loads the REAL filter-engine.js
   and hotel-filters.js (no mocks of the logic under test) into a VM, feeds rows
   shaped exactly as travel-data.js normaliseHotel() produces, and checks:

     - the property-type, house-rules, booking-preference, room-view and
       room-amenity facets become available;
     - their option counts are data-driven and correct;
     - selecting one narrows the result set;
     - two groups combine (AND across groups);
     - a row missing an attribute is excluded by that filter and never crashes;
     - Clear All restores every result.
   =========================================================================== */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');
const ENGINE = read('assets/js/filter-engine.js');
const HOTEL = read('assets/js/hotel-filters.js');

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); };

/* A DOM stub just real enough for FilterEngine.render()/bind() to run headless:
   render() reads document.activeElement (null here) and writes host.innerHTML,
   which is what the count assertions parse. Nothing is actually clicked. */
function makeHost() {
  return {
    innerHTML: '',
    classList: { add() {} },
    contains() { return false; },
    addEventListener() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
}

function makePanel() {
  const host = makeHost();
  const sandbox = {
    module: { exports: {} },
    escapeHtml: s => String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;'),
    CSS: { escape: s => String(s) },
    document: { activeElement: null, addEventListener() {} },
    setTimeout: () => 0, clearTimeout: () => {},
    console, Math, Number, String, Array, Set, Map, Object, Boolean, Infinity, isNaN,
  };
  vm.createContext(sandbox);
  vm.runInContext(ENGINE, sandbox);
  sandbox.FilterEngine = sandbox.module.exports;      // hotel-filters.js reads this global
  sandbox.module = { exports: {} };
  vm.runInContext(HOTEL, sandbox);
  const panel = sandbox.module.exports;               // HotelFilters (the panel)
  panel.mount(host);                                  // bind + enable render()
  return { panel, host };
}

/* Build the rows exactly as the API→normaliseHotel boundary hands them over. */
const ROWS = [
  { id: '1', name: 'Sea Pearl Hotel', stars: 4, location: 'Calangute, Goa', pricePerNight: 5000, guestRating: 4.6,
    amenities: ['Pool'], propertyType: 'Hotel', houseRules: ['Pets allowed', 'Self check-in'], roomViews: ['Sea'], roomAmenities: ['TV', 'Bathtub'] },
  { id: '2', name: 'Palm Villa', stars: 5, location: 'Assagao, Goa', pricePerNight: 12000, guestRating: 4.8,
    amenities: ['Pool'], propertyType: 'Villa', houseRules: ['Pets allowed'], bookingPreferences: ['Star Host', 'Entire property'], roomViews: ['Garden', 'Pool'], roomAmenities: ['Private pool'] },
  { id: '3', name: 'Vista Villa', stars: 4, location: 'Anjuna, Goa', pricePerNight: 9000, guestRating: 4.3,
    amenities: ['Spa'], propertyType: 'Villa', houseRules: ['Alcohol allowed'], roomViews: ['Sea'], roomAmenities: ['TV'] },
  { id: '4', name: 'Grand Resort', stars: 5, location: 'Panjim, Goa', pricePerNight: 7000, guestRating: 4.1,
    amenities: ['Pool'], propertyType: 'Resort', houseRules: ['Self check-in'], roomViews: ['City'], roomAmenities: ['Minibar'] },
  // H5 — no houseRules, no roomAmenities (missing-attribute row).
  { id: '5', name: 'City Stay', stars: 3, location: 'Mapusa, Goa', pricePerNight: 4000, guestRating: 3.9,
    amenities: ['Wi-Fi'], propertyType: 'Hotel', bookingPreferences: ['Instant Book'], roomViews: ['City'] },
  // H6 — no propertyType, no roomViews, no roomAmenities (missing-attribute row).
  { id: '6', name: 'Riverside Inn', stars: 3, location: 'Old Goa, Goa', pricePerNight: 3000, guestRating: 4.0,
    amenities: ['Wi-Fi'], houseRules: ['Pets allowed'] },
];

/* Apply a selection by writing it through the SAME URL path the browser uses —
   readParams() is the public way to set filter values without a real click. */
function filtered(params) {
  const { panel } = makePanel();
  panel.setRows(ROWS);
  panel.readParams(k => (Object.prototype.hasOwnProperty.call(params, k) ? params[k] : null));
  return panel.apply(ROWS).map(r => r.id).sort();
}

/* Parse the rendered option counts for one group out of the panel HTML. */
function facetCounts(groupId) {
  const { panel, host } = makePanel();
  panel.setRows(ROWS);
  const html = host.innerHTML;
  const start = html.indexOf(`data-ff-group="${groupId}"`);
  if (start === -1) return null;
  const end = html.indexOf('</section>', start);
  const block = html.slice(start, end === -1 ? undefined : end);
  const out = {};
  const re = /data-ff-opt="[^"]*"\s+value="([^"]+)"[\s\S]*?ff-count">(\d+)</g;
  let m;
  while ((m = re.exec(block))) out[m[1]] = Number(m[2]);
  return out;
}

/* ---------------------------------------------------------------- *
 * 1. The facets become available (they were inert in Phase 1)
 * ---------------------------------------------------------------- */
{
  const { panel } = makePanel();
  panel.setRows(ROWS);
  const ids = panel.defs();
  ['propertyType', 'houseRules', 'bookingPreferences', 'roomViews', 'roomAmenities'].forEach(id =>
    check(ids.includes(id), `facet '${id}' should be available when rows carry it (defs: ${ids.join(',')})`));
}

/* ---------------------------------------------------------------- *
 * 2. Counts are data-driven and correct
 * ---------------------------------------------------------------- */
{
  const pt = facetCounts('propertyType') || {};
  check(pt.Hotel === 2, `property type Hotel count should be 2, got ${pt.Hotel}`);
  check(pt.Villa === 2, `property type Villa count should be 2, got ${pt.Villa}`);
  check(pt.Resort === 1, `property type Resort count should be 1, got ${pt.Resort}`);

  const hr = facetCounts('houseRules') || {};
  check(hr['Pets allowed'] === 3, `house rule 'Pets allowed' count should be 3, got ${hr['Pets allowed']}`);

  const rv = facetCounts('roomViews') || {};
  check(rv.Sea === 2, `room view Sea count should be 2, got ${rv.Sea}`);
  check(rv.City === 2, `room view City count should be 2, got ${rv.City}`);

  const ra = facetCounts('roomAmenities') || {};
  check(ra.TV === 2, `room amenity TV count should be 2, got ${ra.TV}`);
}

/* ---------------------------------------------------------------- *
 * 3. Each filter narrows; missing-attribute rows are excluded
 * ---------------------------------------------------------------- */
check(JSON.stringify(filtered({ h_propertyType: 'Villa' })) === JSON.stringify(['2', '3']),
  'propertyType=Villa should yield H2,H3 (and exclude the untyped H6)');
check(JSON.stringify(filtered({ h_propertyType: 'Hotel' })) === JSON.stringify(['1', '5']),
  'propertyType=Hotel should yield H1,H5');
check(JSON.stringify(filtered({ h_roomViews: 'Sea' })) === JSON.stringify(['1', '3']),
  'roomViews=Sea should match the multi-valued rows H1,H3');
check(JSON.stringify(filtered({ h_houseRules: 'Pets allowed' })) === JSON.stringify(['1', '2', '6']),
  'houseRules=Pets allowed should yield H1,H2,H6 (and exclude H5 which has none)');
check(JSON.stringify(filtered({ h_roomAmenities: 'TV' })) === JSON.stringify(['1', '3']),
  'roomAmenities=TV should yield H1,H3');

/* ---------------------------------------------------------------- *
 * 4. Groups combine (AND across groups)
 * ---------------------------------------------------------------- */
check(JSON.stringify(filtered({ h_propertyType: 'Villa', h_roomViews: 'Sea' })) === JSON.stringify(['3']),
  'propertyType=Villa AND roomViews=Sea should yield only H3');
check(JSON.stringify(filtered({ h_propertyType: 'Hotel', h_houseRules: 'Pets allowed' })) === JSON.stringify(['1']),
  'propertyType=Hotel AND houseRules=Pets allowed should yield only H1 (H5 has no house rules)');

/* ---------------------------------------------------------------- *
 * 5. Clear All restores every result; no selection keeps all rows
 * ---------------------------------------------------------------- */
check(JSON.stringify(filtered({})) === JSON.stringify(['1', '2', '3', '4', '5', '6']),
  'no filter should keep all six rows (missing-attribute rows included)');
{
  const { panel } = makePanel();
  panel.setRows(ROWS);
  panel.readParams(k => (k === 'h_propertyType' ? 'Villa' : null));
  panel.clear();
  check(panel.apply(ROWS).length === 6, 'Clear All should restore all six rows');
}

/* ---------------------------------------------------------------- */
if (failures.length) {
  console.error('FAIL — hotel-structured-filters.test.js');
  failures.forEach(f => console.error('  • ' + f));
  process.exit(1);
}
console.log('PASS — hotel-structured-filters.test.js (facets + counts + combine + clear + missing-attr)');
