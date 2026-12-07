// Getting to a service from the landing page, in a real browser (the Signature design, docs/web-redesign/).
//
// THE HEADER'S PRODUCT LINKS (Flights, Hotels, Tour Packages) must open the matching tab of the landing page's
// booking card and show the hero scene WHOLE: the "The world, arranged for you." headline visible below the
// header, the card below it and not covered, no sideways scroll. On the landing page those links live in the
// drawer (tablet and phone); on a desktop the landing page's bar carries no nav at all, because the card's
// eleven service tabs are the navigation there. From any other page the links lead to the landing page with
// that tab open.
//
// THE LANDING PAGE'S OWN WAYS IN: a "Popular flights from Hyderabad" route fills the Flights tab, and a service
// tab with no booking backend (trains, insurance…) hands what was typed to that service's own page.
//
//     JPW_BASE=http://127.0.0.1:8000 node --test tests/js/browser/service-nav.ui.test.mjs
//
// HISTORY: until 6 Dec 2026 this file tested the cinematic landing page (.cine-hero, "The World Awaits You.",
// the header nav on a desktop) and a Gaming Tour Packages header link. The Signature page replaced the first;
// the Gaming link had already left the header and the card (it is disabled business scope), so its tests
// went with it. The enquiry page itself is still checked below.
import assert from 'node:assert/strict';
import test, { before, after } from 'node:test';
import { Chrome, findChrome } from './cdp.mjs';

const BASE = (process.env.JPW_BASE || 'http://127.0.0.1:8000').replace(/\/$/, '');
let chrome = null;
let skipReason = null;
before(async () => {
  if (!findChrome()) { skipReason = 'no Chrome or Edge found (set CHROME_PATH)'; return; }
  const up = await fetch(BASE + '/api/customer/destinations').then(r => r.ok).catch(() => false);
  if (!up) { skipReason = `no server answering at ${BASE} (set JPW_BASE)`; return; }
  chrome = await Chrome.launch();
});
after(async () => { if (chrome) await chrome.close(); });

function ui(name, fn) {
  test(name, { timeout: 120000 }, async (t) => {
    if (skipReason) { t.skip(skipReason); return; }
    const page = await chrome.newPage();
    try { await fn(page, t); } finally { page.close(); }
  });
}

const LINKS = [
  ['/flights', 'flights', 'Flights'],
  ['/hotels', 'hotels', 'Hotels'],
  ['/packages', 'packages', 'Tour Packages'],
];
const SERVICES = ['flights', 'hotels', 'villas', 'packages', 'trains', 'buses', 'cabs', 'activities', 'visa', 'forex', 'insurance'];
const DESKTOP = { width: 1366, height: 768, mobile: false };
const PHONE = { width: 390, height: 844, mobile: true };
const TABLET = { width: 820, height: 1180, mobile: false, drawer: true };   // the bar shows the burger below 1100px
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

async function open(page, viewport, path = '/', needCard = true) {
  await page.viewport(viewport);
  await page.goto(BASE + path);
  await page.eval('sessionStorage.clear(); localStorage.removeItem("jp_search_tab"); localStorage.removeItem("jw-home-theme")');
  if (!needCard) return;
  await page.waitFor(() => !!document.querySelector('.search-card') && typeof BookingCard !== 'undefined', { label: 'the booking card' });
  // the headline and the card rise in; let them land
  await page.waitFor(() => getComputedStyle(document.querySelector('.sg-dock')).opacity === '1', { label: 'the rise-in', timeout: 6000 }).catch(() => {});
}

/** Click a header link the way a visitor does: in the drawer when the bar shows a burger, in the bar otherwise. */
async function clickHeader(page, href, viewport) {
  if (viewport.mobile || viewport.drawer) {
    // a drawer still closing from the last link swallows the next burger click; a visitor waits for it
    await page.waitFor(() => { const d = document.getElementById('jwDrawer'); return !d || (d.hidden && !d.classList.contains('is-open')); },
      { label: 'the drawer to close', timeout: 4000 }).catch(() => {});
    await sleep(150);
    await page.eval(`document.querySelector('.jw-hdr__burger').click()`);
    await page.waitFor(() => { const d = document.getElementById('jwDrawer'); return d && !d.hidden && d.classList.contains('is-open'); }, { label: 'the drawer' });
    await page.eval(`document.querySelector('#jwDrawer a[href="${href}"]').click()`);
  } else {
    await page.eval(`document.querySelector('.jw-hdr__nav a[href="${href}"]').click()`);
  }
}

/** Wait until the card has stopped moving: the scroll has landed. */
async function settled(page) {
  let last = null; let same = 0;
  for (let i = 0; i < 80 && same < 5; i++) {
    const y = await page.eval(`Math.round(document.querySelector('.search-card').getBoundingClientRect().top)`);
    same = (y === last) ? same + 1 : 0; last = y;
    await sleep(80);
  }
}

const state = (page) => page.eval(`(() => {
  const h1 = document.querySelector('.sg-hero__title'); const hb = h1.getBoundingClientRect();
  const card = document.querySelector('#heroSearchDock .search-card').getBoundingClientRect();
  const bar = document.querySelector('#siteHeader .jw-hdr__bar');
  return { svc: document.documentElement.classList.contains('svc-nav'), tab: BookingCard.tab,
    onTab: (document.querySelector('.search-tab.is-on') || {}).dataset.tab,
    titleDisplay: getComputedStyle(h1).display, titleBox: h1.getClientRects().length, titleTop: Math.round(hb.top), titleBottom: Math.round(hb.bottom),
    cardTop: Math.round(card.top), cardBottom: Math.round(card.bottom), cardRight: Math.round(card.right), cardLeft: Math.round(card.left),
    barH: bar ? bar.offsetHeight : 0, scrollY: Math.round(scrollY), vw: innerWidth, vh: innerHeight,
    hScroll: document.documentElement.scrollWidth > innerWidth + 1,
    heroH: Math.round(document.querySelector('.sg-hero').getBoundingClientRect().height) }; })()`);

function assertHeroAndCard(s, tab, label) {
  const where = `(header ${s.barH}px, scrollY ${s.scrollY}, title ${s.titleTop}-${s.titleBottom}, card ${s.cardTop}-${s.cardBottom}, viewport ${s.vh})`;
  assert.equal(s.svc, false, label + ': no hidden-hero state');
  assert.equal(s.tab, tab, label + ': BookingCard is on ' + tab);
  assert.equal(s.onTab, tab, label + ': the visible tab is ' + tab);
  assert.notEqual(s.titleDisplay, 'none', label + ': the headline is shown');
  assert.ok(s.titleBox > 0, label + ': the headline has a layout box');
  assert.ok(s.titleTop >= s.barH - 2 && s.titleBottom <= s.vh, `${label}: the headline is fully visible, below the header ${where}`);
  assert.ok(s.titleBottom <= s.cardTop + 2, `${label}: the headline does not overlap the card ${where}`);
  assert.ok(s.cardTop >= s.barH && s.cardTop < s.vh, `${label}: the card starts below the header and on screen ${where}`);
  assert.ok(s.cardLeft >= 0 && s.cardRight <= s.vw + 1, label + ': the card is within the viewport width');
  assert.ok(s.heroH >= 500, `${label}: the hero keeps its height (${s.heroH}px)`);
  assert.equal(s.hScroll, false, label + ': no horizontal scroll');
}

for (const [name, viewport] of [['desktop 1366', DESKTOP], ['tablet 820', TABLET], ['phone 390', PHONE]]) {
  ui(`a plain visit shows the Signature hero and the eleven-service card (${name})`, async (page) => {
    await open(page, viewport);
    const s = await state(page);
    assert.equal(s.svc, false, 'no service view on a plain visit');
    assert.ok(s.titleBox > 0, 'the headline is laid out');
    assert.match(await page.eval(`document.querySelector('.sg-hero__title').textContent.replace(/\\s+/g, ' ').trim()`), /^The world, arranged for you\.$/);
    assert.ok(s.titleTop >= s.barH - 2 && s.titleBottom <= s.cardTop + 2, 'the headline sits between the header and the card');
    assert.ok(s.cardTop < s.vh, 'the card starts on the first screen');
    assert.equal(s.hScroll, false, 'no horizontal scroll');
    assert.deepEqual(await page.eval(`[...document.querySelectorAll('#heroSearchDock .search-tab')].map(b => b.dataset.tab)`), SERVICES);
  });
}

ui('on a desktop the landing bar has no nav: the card tabs are the way in, and each opens its panel', async (page) => {
  await open(page, DESKTOP);
  assert.equal(await page.eval(`getComputedStyle(document.querySelector('.jw-hdr__nav')).display`), 'none', 'the bar nav is hidden on the landing page');
  for (const tab of SERVICES) {
    const s = await page.eval(`(async () => { document.querySelector('.search-tab[data-tab="${tab}"]').click(); await new Promise(r => setTimeout(r, 150));
      const p = document.querySelector('.search-panel[data-panel="${tab}"]');
      return { on: BookingCard.tab, shown: !!p && !p.hidden && p.getBoundingClientRect().height > 0, url: location.pathname }; })()`);
    assert.equal(s.url, '/', tab + ': choosing the tab stays on the landing page');
    assert.equal(s.on, tab, tab + ': the card is on that tab');
    assert.ok(s.shown, tab + ': its panel is shown');
  }
});

for (const [name, viewport] of [['tablet 820', TABLET], ['phone 390', PHONE]]) {
  for (const [href, tab, label] of LINKS) {
    ui(`${label} in the drawer on the landing page: tab active, headline visible, card clear of the header (${name})`, async (page) => {
      await open(page, viewport);
      await clickHeader(page, href, viewport);
      await settled(page);
      assertHeroAndCard(await state(page), tab, label);
    });
  }
}

for (const [name, viewport] of [['desktop 1366', DESKTOP], ['tablet 820', TABLET], ['phone 390', PHONE]]) {
  for (const [href, tab, label] of LINKS) {
    ui(`${label} link from another page lands on the hero with its card on the right tab (${name})`, async (page) => {
      await open(page, viewport, '/about', false);
      await page.waitFor(() => !!document.querySelector('.jw-hdr__nav'), { label: 'the header' });
      await clickHeader(page, href, viewport);
      await page.waitFor(() => /(^|\/)(index\.html)?$/.test(location.pathname) && !!document.querySelector('.search-card'), { label: 'the landing page' });
      await page.waitFor(() => typeof BookingCard !== 'undefined' && !!document.querySelector('.search-tab.is-on'));
      await sleep(900);
      await settled(page);
      assertHeroAndCard(await state(page), tab, label + ' (arrival)');
      assert.equal(await page.eval(`new URLSearchParams(location.search).has('tab')`), false, '?tab is dropped from the address');
    });
  }
}

ui('repeated navigation between services in the drawer keeps the right tab, and the headline stays', async (page) => {
  await open(page, TABLET);
  for (const [href, tab, label] of [...LINKS, LINKS[1], LINKS[0]]) {
    await clickHeader(page, href, TABLET);
    await settled(page);
    assertHeroAndCard(await state(page), tab, 'again: ' + label);
  }
});

ui('the card stays usable after a header link: validation intact, hotels and packages panels work', async (page) => {
  await open(page, TABLET);
  await clickHeader(page, '/flights', TABLET);
  await settled(page);
  // validation: the same airport at both ends is still refused by the card
  const refused = await page.eval(`(async () => {
    const set = (id, key, text) => { const e = document.getElementById(id); e.value = text; e.dataset.key = key; };
    set('fFrom', 'DEL', 'Delhi (DEL)'); set('fTo', 'DEL', 'Delhi (DEL)');
    document.querySelector('.search-panel.active .search-go, .search-go').click(); await new Promise(r => setTimeout(r, 300));
    return location.pathname.endsWith('/flights') ? 'navigated' : 'stayed'; })()`);
  assert.notEqual(refused, 'navigated', 'an invalid search did not run');
  for (const [href, tab, panelField] of [['/hotels', 'hotels', 'hDest'], ['/packages', 'packages', 'pType']]) {
    await clickHeader(page, href, TABLET);
    await settled(page);
    const f = await page.eval(`(() => { let e = document.getElementById('${panelField}'); if (e.getBoundingClientRect().width === 0) e = e.closest('.field');
      const r = e.getBoundingClientRect(); return { shown: r.width > 0 && r.height > 0, top: r.top, active: BookingCard.tab }; })()`);
    assert.equal(f.active, tab);
    assert.ok(f.shown && f.top >= 0, tab + ': its main field is on screen and not under the header');
  }
});

ui('a plain visit after using the header links is the normal homepage', async (page) => {
  await open(page, TABLET);
  await clickHeader(page, '/hotels', TABLET);
  await settled(page);
  await page.goto(BASE + '/');                                   // the logo / a fresh visit
  await page.waitFor(() => !!document.querySelector('.sg-hero__title'));
  const s = await state(page);
  assert.equal(s.svc, false);
  assert.ok(s.titleBox > 0);
});

ui('clicked while scrolled far down the page, a header link brings the headline and card back into view', async (page) => {
  await open(page, TABLET);
  await page.eval('window.scrollTo(0, 2400)');
  await sleep(600);
  assert.ok(await page.eval('scrollY') > 1500, 'the page really is scrolled down');
  await clickHeader(page, '/hotels', TABLET);
  await settled(page);
  assertHeroAndCard(await state(page), 'hotels', 'from far down');
});

// ===========================================================================
// The landing page's own ways in: popular routes, and the service hand-off
// ===========================================================================
for (const [name, viewport] of [['desktop 1366', DESKTOP], ['phone 390', PHONE]]) {
  ui(`a popular route fills the Flights tab and brings the card on screen (${name})`, async (page) => {
    await open(page, viewport);
    await page.eval(`document.querySelector('.search-tab[data-tab="hotels"]').click()`);
    await page.eval(`document.querySelector('#sgRoutes [data-route-to="DXB"]').scrollIntoView({ block: 'center' })`);
    await page.eval(`document.querySelector('#sgRoutes [data-route-to="DXB"]').click()`);
    await settled(page);
    const s = await page.eval(`(() => { const c = document.querySelector('#heroSearchDock .search-card').getBoundingClientRect();
      const bar = document.querySelector('#siteHeader .jw-hdr__bar');
      return { tab: BookingCard.tab, from: document.getElementById('fFrom').dataset.key, to: document.getElementById('fTo').dataset.key,
        cardTop: c.top, cardBottom: c.bottom, barH: bar ? bar.offsetHeight : 0, vh: innerHeight }; })()`);
    assert.equal(s.tab, 'flights');
    assert.equal(s.from, 'HYD');
    assert.equal(s.to, 'DXB');
    assert.ok(s.cardBottom > s.barH && s.cardTop < s.vh, 'the card is on screen');
  });
}

ui('a service tab hands what was typed to that service page (Trains)', async (page) => {
  await open(page, DESKTOP);
  await page.eval(`(() => {
    document.querySelector('.search-tab[data-tab="trains"]').click();
    document.querySelectorAll('[data-panel="trains"] .bc-pill')[1].click();          // Tatkal
    document.getElementById('svc-trains-from').value = 'Hyderabad';
    document.getElementById('svc-trains-to').value = 'Bengaluru';
    document.getElementById('svc-trains-class').value = 'AC 3 Tier (3A)';
    document.querySelector('[data-svc-go="trains"]').click(); })()`);
  await page.waitFor(() => location.pathname === '/trains' && !!document.getElementById('mkt-from'), { label: 'the trains page' });
  await sleep(500);
  const f = await page.eval(`({ from: document.getElementById('mkt-from').value, to: document.getElementById('mkt-to').value,
    cls: document.getElementById('mkt-class').value, quota: document.getElementById('mkt-quota').value })`);
  assert.deepEqual(f, { from: 'Hyderabad', to: 'Bengaluru', cls: 'AC 3 Tier (3A)', quota: 'Tatkal' });
});

ui('the Gaming Tour Packages enquiry page still loads with its form', async (page) => {
  await open(page, DESKTOP, '/gaming-packages', false);
  await page.waitFor(() => !!document.querySelector('form') && document.querySelectorAll('form input, form select, form textarea').length >= 4, { label: 'the form fields' });
  assert.equal(await page.eval(`!!document.querySelector('form button[type="submit"], form [type="submit"]')`), true, 'it can still be submitted');
});
