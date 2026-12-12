// The hotel party on /hotels: the Rooms & Guests label, the address bar and the supplier request agree.
//
// Run:  node --test tests/js/browser/hotel-party.ui.test.mjs      (needs a server at JPW_BASE, default :8000)
//
// The supplier is routed in the browser (provider "mock", catalogue rows as the answer), so this runs the
// same whatever HOTEL_SUPPLIER the server has, and never reaches TBO. What it pins:
//   * 2 rooms / 4 adults / 2 children (5 and 9) reads "2 Rooms • 4 Adults • 2 Children" — from this page's
//     own roomsDetail URL, from the landing card's `pax`, and again after a refresh;
//   * a stale `guests=2` in the link is replaced by adults + children (6), not written back;
//   * the request sends adults=4, children=2, rooms=2 and the per-room pax_rooms with each child's age;
//   * counts alone (3 adults, 2 rooms) are spread 2 + 1 — every adult in a room;
//   * editing the party in the card rewrites the URL to match;
//   * a party the server refuses (children with no ages) shows "Please check your search" with the
//     server's own message and an Edit search action — not "something went wrong", never a stack trace.
import assert from 'node:assert/strict';
import test, { before, after } from 'node:test';
import { Chrome, findChrome } from './cdp.mjs';

const BASE = (process.env.JPW_BASE || 'http://127.0.0.1:8000').replace(/\/$/, '');
let chrome = null; let skipReason = null; let rows = [];
before(async () => {
  if (!findChrome()) { skipReason = 'no Chrome or Edge found (set CHROME_PATH)'; return; }
  const up = await fetch(BASE + '/api/customer/destinations').then(r => r.ok).catch(() => false);
  if (!up) { skipReason = `no server answering at ${BASE} (set JPW_BASE)`; return; }
  rows = await fetch(BASE + '/api/customer/hotels').then(r => r.json()).then(b => (Array.isArray(b) ? b : b.results || b.items || [])).catch(() => []);
  chrome = await Chrome.launch();
});
after(async () => { if (chrome) await chrome.close(); });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

const iso = (days) => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);
const STAY = `dest=Goa&checkIn=${iso(20)}&checkOut=${iso(22)}`;
const DETAIL = [{ adults: 2, children: 1, childAges: [5] }, { adults: 2, children: 1, childAges: [9] }];
const LABEL = '#heroSearchDock #hRoomsField .pax-trigger-text';

/** A page whose supplier answers from the browser. `search` decides the /hotels/search reply. */
async function open(path, search = () => ({ json: { provider: 'mock', currency: 'INR', results: rows } })) {
  const page = await chrome.newPage();
  await page.viewport({ width: 1366, height: 900 });
  page.route(u => /\/api\/customer\/suppliers/.test(u), () => ({ json: { flights: 'demo', hotels: 'mock' } }));
  page.route(u => /\/api\/customer\/hotels\/search/.test(u), search);
  await page.goto(BASE + path);
  await page.waitFor(() => {
    const t = document.querySelector('#heroSearchDock #hRoomsField .pax-trigger-text');
    return !!(t && t.textContent.trim()) && /[?&]rooms=/.test(location.search);
  }, { timeout: 15000, label: 'card + URL' });
  await sleep(400);
  return page;
}
const label = (page) => page.eval(`document.querySelector(${JSON.stringify(LABEL)}).textContent.trim()`);
const url = async (page) => Object.fromEntries(new URLSearchParams(await page.eval('location.search')));
const searchQuery = (page) => {
  const hits = page.requests('/api/customer/hotels/search');
  assert.ok(hits.length, 'the page asked the supplier');
  return Object.fromEntries(new URL(hits[hits.length - 1].url).searchParams);
};

function assertTwoTwoTwo(q, where) {
  assert.equal(q.adults, '4', `${where}: adults`);
  assert.equal(q.children, '2', `${where}: children`);
  assert.equal(q.rooms, '2', `${where}: rooms`);
  assert.deepEqual(JSON.parse(q.pax_rooms).map(r => [r.adults, r.children, r.childAges]),
    [[2, 1, [5]], [2, 1, [9]]], `${where}: pax_rooms`);
}

test('direct link with roomsDetail and a stale guests=2: label, URL and request all say 4 adults + 2 children',
  { timeout: 120000 }, async (t) => {
    if (skipReason) { t.skip(skipReason); return; }
    const path = `/hotels?${STAY}&rooms=2&guests=2&adults=4&children=2&roomsDetail=${encodeURIComponent(JSON.stringify(DETAIL))}`;
    const page = await open(path);
    try {
      assert.equal(await label(page), '2 Rooms • 4 Adults • 2 Children');
      const u = await url(page);
      assert.equal(u.guests, '6', 'guests is adults + children, not the stale 2');
      assert.equal(u.adults, '4'); assert.equal(u.children, '2'); assert.equal(u.rooms, '2');
      assert.deepEqual(JSON.parse(u.roomsDetail), DETAIL);
      assertTwoTwoTwo(searchQuery(page), 'first load');

      /* REFRESH: the rewritten URL must rebuild the same search. */
      await page.goto(BASE + '/hotels' + await page.eval('location.search'));
      await page.waitFor(() => /Children/.test(document.querySelector('#heroSearchDock #hRoomsField .pax-trigger-text')?.textContent || ''),
        { timeout: 15000, label: 'label after refresh' });
      assert.equal(await label(page), '2 Rooms • 4 Adults • 2 Children');
      assert.equal((await url(page)).guests, '6');
      assertTwoTwoTwo(searchQuery(page), 'after refresh');
    } finally { await page.close(); }
  });

test('the landing card\'s compact pax=2:5,2:9 is read back, ages and all', { timeout: 60000 }, async (t) => {
  if (skipReason) { t.skip(skipReason); return; }
  const page = await open(`/hotels?${STAY}&rooms=2&adults=4&children=2&guests=6&pax=2%3A5%2C2%3A9`);
  try {
    assert.equal(await label(page), '2 Rooms • 4 Adults • 2 Children');
    assertTwoTwoTwo(searchQuery(page), 'pax link');
    const u = await url(page);
    assert.equal(u.guests, '6');
    assert.deepEqual(JSON.parse(u.roomsDetail), DETAIL);
  } finally { await page.close(); }
});

test('counts only — 3 adults, 2 rooms — are spread 2 + 1, with no adult dropped', { timeout: 60000 }, async (t) => {
  if (skipReason) { t.skip(skipReason); return; }
  const page = await open(`/hotels?${STAY}&rooms=2&adults=3`);
  try {
    assert.equal(await label(page), '2 Rooms • 3 Adults');
    const q = searchQuery(page);
    assert.equal(q.adults, '3');
    assert.deepEqual(JSON.parse(q.pax_rooms).map(r => r.adults), [2, 1]);
    assert.equal((await url(page)).guests, '3');
  } finally { await page.close(); }
});

test('editing the party in the card rewrites the URL to match', { timeout: 60000 }, async (t) => {
  if (skipReason) { t.skip(skipReason); return; }
  const page = await open(`/hotels?${STAY}&rooms=2&adults=4&children=2&roomsDetail=${encodeURIComponent(JSON.stringify(DETAIL))}`);
  try {
    await page.eval(`(() => { BookingCard.setCollapsed(false);
      document.querySelector('#heroSearchDock #hRoomsField .pax-trigger').click(); })()`);
    await page.waitFor(() => !!document.querySelector('.rooms-pop.is-open [data-room-idx="1"][data-step-key^="adults"][data-delta="1"]'),
      { timeout: 5000, label: 'picker open' });
    await page.eval(`document.querySelector('.rooms-pop.is-open [data-room-idx="1"][data-step-key^="adults"][data-delta="1"]').click()`);
    await page.eval(`document.querySelector('.rooms-pop.is-open [data-rooms-done]')?.click()`);
    assert.equal(await label(page), '2 Rooms • 5 Adults • 2 Children', 'the card shows the edit');
    await page.eval(`document.querySelector('#heroSearchDock .search-go').click()`);
    await page.waitFor(() => new URLSearchParams(location.search).get('adults') === '5', { timeout: 5000, label: 'URL updated' });
    const u = await url(page);
    assert.equal(u.guests, '7'); assert.equal(u.children, '2'); assert.equal(u.rooms, '2');
    assert.deepEqual(JSON.parse(u.roomsDetail),
      [{ adults: 2, children: 1, childAges: [5] }, { adults: 3, children: 1, childAges: [9] }]);
    assert.equal(await label(page), '2 Rooms • 5 Adults • 2 Children');
  } finally { await page.close(); }
});

test('children with no ages: the server\'s 400 is shown as "check your search", with its message', { timeout: 60000 }, async (t) => {
  if (skipReason) { t.skip(skipReason); return; }
  const message = 'Please choose an age for each child: 2 children, 0 ages given.';
  const page = await open(`/hotels?${STAY}&rooms=1&adults=2&children=2`,
    () => ({ status: 400, json: { detail: { code: 'invalid_guests', message } } }));
  try {
    assert.equal(await label(page), '1 Room • 2 Adults • 2 Children');
    const q = searchQuery(page);
    assert.equal(q.children, '2');
    assert.equal(q.pax_rooms, '', 'an unfinished party is not sent as a per-room list');
    assert.equal(q.child_ages, '', 'no age is made up');
    await page.waitFor(() => /check your search/i.test(document.getElementById('hrCards')?.textContent || ''),
      { timeout: 8000, label: 'error state' });
    const text = await page.eval(`document.getElementById('hrCards').textContent.replace(/\\s+/g, ' ')`);
    assert.match(text, /Please check your search/);
    assert.ok(text.includes(message), 'the server message is shown');
    assert.match(text, /Edit search/);
    assert.doesNotMatch(text, /Something went wrong|Traceback|Try again/);
    /* Edit search opens the card that holds the party, so the ages can be filled in. */
    await page.eval(`[...document.querySelectorAll('#hrCards button')].find(b => /Edit search/.test(b.textContent)).click()`);
    await page.waitFor(() => {
      const t = document.querySelector('#heroSearchDock #hRoomsField .pax-trigger');
      return !!t && t.getBoundingClientRect().height > 0;
    }, { timeout: 5000, label: 'card open for editing' });
  } finally { await page.close(); }
});
