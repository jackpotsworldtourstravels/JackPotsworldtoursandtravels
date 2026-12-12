// The hotel party (rooms / adults / children / child ages), as logic — no browser, no network.
//
// Run:  node --test tests/js/hotel-party.test.mjs
//
// WHAT THIS PINS
//   rooms-selector.js  spread(): rebuilding rooms from party totals puts every adult in exactly one
//                      room (3 adults / 2 rooms is 2 + 1), spreads children with their ages in order,
//                      and leaves an age that was never given as null — never a made-up number.
//                      summary(): "2 Rooms • 4 Adults • 2 Children".
//   travel-data.js     a 400 whose detail is {code, message} becomes an error of kind 'invalid'
//                      carrying the server's message; every other failure stays 'http' and its body
//                      is never surfaced.
// The page-level behaviour (label, URL, refresh, direct link, edit) is
// tests/js/browser/hotel-party.ui.test.mjs.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const JS = path.resolve(process.env.JPW_JS || path.join(HERE, '../../frontend/assets/js')) + path.sep;
const RoomsSelector = createRequire(import.meta.url)(JS + 'rooms-selector.js');

const adultsOf = list => list.map(r => r.adults);

/* ============================================================ spread() */
test('2 rooms, 4 adults, 2 children aged 5 and 9: one child (and age) per room', () => {
  const list = RoomsSelector.spread(2, 4, 2, [5, 9]);
  assert.deepEqual(list, [
    { adults: 2, children: 1, childAges: [5] },
    { adults: 2, children: 1, childAges: [9] },
  ]);
  assert.equal(RoomsSelector.summary(list), '2 Rooms • 4 Adults • 2 Children');
});

test('3 adults in 2 rooms is 2 + 1 — no adult dropped, none duplicated', () => {
  const list = RoomsSelector.spread(2, 3, 0, []);
  assert.deepEqual(adultsOf(list), [2, 1]);
  assert.equal(RoomsSelector.totals(list).adults, 3);
});

for (const [n, adults, want] of [[2, 5, [3, 2]], [3, 7, [3, 2, 2]], [4, 5, [2, 1, 1, 1]], [4, 9, [3, 2, 2, 2]], [1, 1, [1]]]) {
  test(`uneven: ${adults} adults over ${n} rooms is ${want.join(' + ')}`, () => {
    const list = RoomsSelector.spread(n, adults, 0, []);
    assert.deepEqual(adultsOf(list), want);
    assert.equal(RoomsSelector.totals(list).adults, adults);
  });
}

test('uneven children keep their ages in order: 3 children over 2 rooms is [4,7] + [11]', () => {
  const list = RoomsSelector.spread(2, 3, 3, [4, 7, 11]);
  assert.deepEqual(list.map(r => r.childAges), [[4, 7], [11]]);
});

test('an age never given stays null (unchosen), so the picker asks rather than guesses', () => {
  const list = RoomsSelector.spread(2, 4, 2, []);
  assert.deepEqual(list.map(r => r.childAges), [[null], [null]]);
  assert.equal(RoomsSelector.isComplete(list), false);
  assert.equal(RoomsSelector.missingAges(list).length, 2);
});

test('every room keeps at least one adult, and rooms are capped at the picker limit', () => {
  assert.deepEqual(adultsOf(RoomsSelector.spread(3, 1, 0, [])), [1, 1, 1]);
  assert.equal(RoomsSelector.spread(9, 9, 0, []).length, RoomsSelector.MAX_ROOMS);
  assert.deepEqual(adultsOf(RoomsSelector.spread(undefined, undefined, 0, [])), [2]);
});

test('summary leaves out zero children', () => {
  assert.equal(RoomsSelector.summary(RoomsSelector.spread(1, 1, 0, [])), '1 Room • 1 Adult');
});

/* ===================================================== travel-data errors */
const noop = () => {};
function travelData(fetchImpl) {
  const ctx = vm.createContext({
    console, setTimeout, clearTimeout, URLSearchParams, Date, Math, JSON, Promise, AbortController,
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    sessionStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    window: { addEventListener: noop },
    document: { addEventListener: noop, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] },
    location: { search: '' },
    fetch: fetchImpl,
  });
  vm.runInContext(fs.readFileSync(JS + 'travel-data.js', 'utf8'), ctx, { filename: 'travel-data.js' });
  return vm.runInContext('TravelData', ctx);
}
const reply = (status, body) => ({ ok: status < 400, status, json: async () => body });
const mockSupplier = (search) => async (url) =>
  (url.includes('/suppliers') ? reply(200, { flights: 'demo', hotels: 'mock' }) : search(url));

test('a guests 400 {code, message} reaches the page as kind "invalid" with the message', async () => {
  let asked = '';
  const TD = travelData(mockSupplier(url => {
    asked = url;
    return reply(400, { detail: { code: 'invalid_guests', message: 'Please choose an age for each child: 2 children, 0 ages given.' } });
  }));
  await assert.rejects(TD.hotels({ destination: 'Goa', adults: 2, children: 2 }), err => {
    assert.equal(err.kind, 'invalid');
    assert.equal(err.code, 'invalid_guests');
    assert.equal(err.status, 400);
    assert.match(err.message, /^Please choose an age for each child/);
    return true;
  });
  assert.match(asked, /\/api\/customer\/hotels\/search\?/);
});

test('a plain-string 400, a 500 and a non-JSON 400 stay kind "http" and never carry the body', async () => {
  for (const r of [
    reply(400, { detail: 'TBO hotel site-search needs resolved hotel_codes' }),
    reply(500, { detail: { code: 'x', message: 'Traceback (most recent call last)' } }),
    { ok: false, status: 400, json: async () => { throw new SyntaxError('not json'); } },
  ]) {
    const TD = travelData(mockSupplier(() => r));
    await assert.rejects(TD.hotels({ destination: 'Goa' }), err => {
      assert.equal(err.kind, 'http');
      assert.doesNotMatch(err.message, /TBO|Traceback/);
      return true;
    });
  }
});
