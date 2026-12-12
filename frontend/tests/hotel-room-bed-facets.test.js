'use strict';
/* ===========================================================================
   hotel-room-bed-facets.test.js — Hotels depth (Phase 3)
   ===========================================================================
   The "Room type" and "Bed type" facets were defined in hotel-filters.js but
   DISABLED ("returned by the property details endpoint, not the search
   result"). Now that HotelSearchResult aggregates room_types/bed_types from the
   active rooms (existing name/bed_type columns, no migration), travel-data
   forwards roomTypes/bedTypes and the facets switch on. Loads the REAL
   filter-engine.js + hotel-filters.js into a VM, feeds rows shaped exactly as
   normaliseHotel() produces, and checks availability, counts, narrowing,
   combination, missing-attribute safety and Clear All.
   =========================================================================== */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');
const ENGINE = read('assets/js/filter-engine.js');
const HOTEL = read('assets/js/hotel-filters.js');

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); };

function makeHost() {
  return {
    innerHTML: '', classList: { add() {} }, contains() { return false; },
    addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; },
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
  sandbox.FilterEngine = sandbox.module.exports;
  sandbox.module = { exports: {} };
  vm.runInContext(HOTEL, sandbox);
  const panel = sandbox.module.exports;
  panel.mount(host);
  return { panel, host };
}

/* Shaped exactly as the API -> normaliseHotel() boundary hands them over. */
const ROWS = [
  { id: '1', name: 'Sea Pearl', stars: 4, location: 'Calangute, Goa', pricePerNight: 5000, guestRating: 4.6,
    amenities: ['Pool'], roomTypes: ['Deluxe Room', 'Suite'], bedTypes: ['King Bed'] },
  { id: '2', name: 'Palm Court', stars: 4, location: 'Assagao, Goa', pricePerNight: 7000, guestRating: 4.4,
    amenities: ['Pool'], roomTypes: ['Deluxe Room'], bedTypes: ['Queen Bed'] },
  { id: '3', name: 'Vista Villa', stars: 5, location: 'Anjuna, Goa', pricePerNight: 12000, guestRating: 4.8,
    amenities: ['Spa'], roomTypes: ['Villa'], bedTypes: ['King Bed', 'Twin Beds'] },
  // H4 — no roomTypes, no bedTypes (missing-attribute row).
  { id: '4', name: 'City Stay', stars: 3, location: 'Mapusa, Goa', pricePerNight: 4000, guestRating: 3.9,
    amenities: ['Wi-Fi'] },
];

function filtered(params) {
  const { panel } = makePanel();
  panel.setRows(ROWS);
  panel.readParams(k => (Object.prototype.hasOwnProperty.call(params, k) ? params[k] : null));
  return panel.apply(ROWS).map(r => r.id).sort();
}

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

/* 1. The two facets become available. */
{
  const { panel } = makePanel();
  panel.setRows(ROWS);
  const ids = panel.defs();
  ['roomType', 'bedType'].forEach(id =>
    check(ids.includes(id), `facet '${id}' should be available when rows carry it (defs: ${ids.join(',')})`));
}

/* 2. Counts are data-driven and correct. */
{
  const rt = facetCounts('roomType') || {};
  check(rt['Deluxe Room'] === 2, `roomType 'Deluxe Room' should be 2, got ${rt['Deluxe Room']}`);
  check(rt['Suite'] === 1, `roomType 'Suite' should be 1, got ${rt['Suite']}`);
  check(rt['Villa'] === 1, `roomType 'Villa' should be 1, got ${rt['Villa']}`);

  const bt = facetCounts('bedType') || {};
  check(bt['King Bed'] === 2, `bedType 'King Bed' should be 2, got ${bt['King Bed']}`);
  check(bt['Queen Bed'] === 1, `bedType 'Queen Bed' should be 1, got ${bt['Queen Bed']}`);
  check(bt['Twin Beds'] === 1, `bedType 'Twin Beds' should be 1, got ${bt['Twin Beds']}`);
}

/* 3. Each narrows; the missing-attribute row is excluded. */
check(JSON.stringify(filtered({ h_roomType: 'Deluxe Room' })) === JSON.stringify(['1', '2']),
  'roomType=Deluxe Room should yield H1,H2 (and exclude the typeless H4)');
check(JSON.stringify(filtered({ h_bedType: 'King Bed' })) === JSON.stringify(['1', '3']),
  'bedType=King Bed should yield the multi-valued rows H1,H3');

/* 4. Groups combine (AND across groups). */
check(JSON.stringify(filtered({ h_roomType: 'Deluxe Room', h_bedType: 'Queen Bed' })) === JSON.stringify(['2']),
  'roomType=Deluxe Room AND bedType=Queen Bed should yield only H2');

/* 5. No selection keeps all four rows (missing-attr row included); Clear All restores. */
check(JSON.stringify(filtered({})) === JSON.stringify(['1', '2', '3', '4']),
  'no filter should keep all four rows');
{
  const { panel } = makePanel();
  panel.setRows(ROWS);
  panel.readParams(k => (k === 'h_bedType' ? 'King Bed' : null));
  panel.clear();
  check(panel.apply(ROWS).length === 4, 'Clear All should restore all four rows');
}

if (failures.length) {
  console.error('FAIL — hotel-room-bed-facets.test.js');
  failures.forEach(f => console.error('  • ' + f));
  process.exit(1);
}
console.log('PASS — hotel-room-bed-facets.test.js (roomType + bedType: availability + counts + combine + clear + missing-attr)');
