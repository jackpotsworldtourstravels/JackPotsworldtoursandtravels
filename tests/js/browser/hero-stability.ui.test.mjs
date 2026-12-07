// The landing hero (the Signature design, docs/web-redesign/HANDOFF.md §5): a photograph that stays put as the
// page scrolls and as the card changes tab, a headline that is never covered, and a booking card that overlaps
// the foot of the hero, the same width and position on every one of its eleven tabs.
//
// CONTRACT (index.html .sg-hero + home-signature.css):
//   * at every viewport, on first load: the headline is on the first screen, below the header, and above the
//     card; the top of the card is on the first screen too; the card overlaps the hero's foot;
//   * the card has all eleven service tabs, and switching between them does not move the card, change its
//     width, transform it, or move or rescale the photograph's frame;
//   * every tab's first field is inside the card and laid out;
//   * at every scroll position the photograph's frame covers the hero exactly and neither it nor the card is
//     scaled or moved by scroll (the Ken Burns drift is on the <img> inside the frame and is not measured);
//   * nothing overflows sideways.
//
// HISTORY: this file used to test the cinematic hero (.cine-hero, #cineStage, home-cinema.css), which the
// Signature landing page replaced on 6 Dec 2026.
import assert from 'node:assert/strict';
import test, { before, after } from 'node:test';
import { Chrome, findChrome } from './cdp.mjs';

const BASE = (process.env.JPW_BASE || 'http://127.0.0.1:8000').replace(/\/$/, '');
let chrome = null; let skipReason = null;
before(async () => {
  if (!findChrome()) { skipReason = 'no Chrome or Edge found (set CHROME_PATH)'; return; }
  const up = await fetch(BASE + '/api/customer/destinations').then(r => r.ok).catch(() => false);
  if (!up) { skipReason = `no server answering at ${BASE} (set JPW_BASE)`; return; }
  chrome = await Chrome.launch();
});
after(async () => { if (chrome) await chrome.close(); });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

// the ten requested sizes, then intermediate widths (and the widths browser zoom of 125-200% produces)
const VIEWPORTS = [[1920, 1080], [1600, 900], [1440, 900], [1366, 768], [1024, 768], [820, 1180], [768, 1024], [430, 932], [390, 844], [375, 812],
  [1280, 720], [1100, 800], [960, 700], [700, 900], [600, 900], [500, 900]];

// Each tab, in the order the card draws them, and the first field of its panel.
const TABS = {
  flights: 'fFrom', hotels: 'hDest', villas: 'svc-villas-destination', packages: 'pType',
  trains: 'svc-trains-from', buses: 'svc-buses-from', cabs: 'svc-cabs-pickup', activities: 'svc-activities-destination',
  visa: 'vDest', forex: 'svc-forex-city', insurance: 'svc-insurance-destination',
};
const ID = /^(none|matrix\(1, 0, 0, 1, 0, 0\))$/;

const cardInfo = (page, tab) => page.eval(`(async () => {
  window.scrollTo(0, 0);
  document.querySelector('.search-tab[data-tab="${tab}"]').click();
  await new Promise(r => setTimeout(r, 400));
  const c = document.querySelector('#heroSearchDock .search-card'), b = c.getBoundingClientRect();
  /* A native <select> can be dressed by jw-select.js; its visible stand-in is what a visitor sees. */
  let f = document.getElementById('${TABS[tab]}');
  if (f && f.getBoundingClientRect().width === 0 && f.closest('.field')) f = f.closest('.field');
  const fb = f.getBoundingClientRect();
  const frame = document.querySelector('.sg-hero__media').getBoundingClientRect();
  return { top: Math.round(b.top + scrollY), left: Math.round(b.left), w: Math.round(b.width), h: Math.round(b.height),
    transform: getComputedStyle(c).transform,
    fieldVisible: fb.width > 0 && fb.height > 0 && fb.left >= b.left - 1 && fb.right <= b.right + 1,
    fieldInCard: fb.top >= b.top - 1 && fb.bottom <= b.bottom + 1,
    hScroll: document.documentElement.scrollWidth > innerWidth + 1,
    frame: [Math.round(frame.left), Math.round(frame.top + scrollY), Math.round(frame.width), Math.round(frame.height)].join(',') };
})()`);

test('the Signature hero: headline clear of the card, photograph still across tabs and scroll, at every viewport', { timeout: 900000 }, async (t) => {
  if (skipReason) { t.skip(skipReason); return; }
  const problems = [];
  for (const [w, h] of VIEWPORTS) {
    const page = await chrome.newPage();
    try {
      await page.viewport({ width: w, height: h, mobile: w < 600 });
      await page.goto(BASE + '/');
      await page.eval('sessionStorage.clear(); localStorage.removeItem("jp_search_tab"); localStorage.removeItem("jw-home-theme")');
      await page.goto(BASE + '/');
      await page.waitFor(() => !!document.querySelector('#heroSearchDock .search-card') && typeof BookingCard !== 'undefined', { timeout: 8000, label: 'the card' });
      // the card rises in (opacity and a translate); measure once it has landed
      await page.waitFor(() => { const d = document.querySelector('.sg-dock'); return getComputedStyle(d).opacity === '1' && /^(none|matrix\(1, 0, 0, 1, 0, 0\))$/.test(getComputedStyle(d).transform); },
        { timeout: 10000, label: 'the rise-in' }).catch(() => {});
      await sleep(1200);
      const at = ` @${w}x${h}`;

      // the first screen, as it opens
      const first = await page.eval(`(() => {
        const R = (s) => document.querySelector(s).getBoundingClientRect();
        const title = R('.sg-hero__title'), card = R('#heroSearchDock .search-card'), hero = R('.sg-hero');
        const bar = document.querySelector('#siteHeader .jw-hdr__bar');
        return { titleTop: Math.round(title.top), titleBottom: Math.round(title.bottom), cardTop: Math.round(card.top),
          heroBottom: Math.round(hero.bottom), barH: bar ? bar.offsetHeight : 0, vh: innerHeight,
          tabs: [...document.querySelectorAll('#heroSearchDock .search-tab')].map(b => b.dataset.tab).join(',') }; })()`);
      if (first.tabs !== Object.keys(TABS).join(',')) problems.push('the card does not carry the eleven services in order' + at + ': ' + first.tabs);
      if (first.titleTop < first.barH - 2) problems.push('the headline is under the header' + at + `: title ${first.titleTop}, header ${first.barH}`);
      if (first.titleBottom > first.cardTop + 2) problems.push('the card covers the headline' + at + `: title ends ${first.titleBottom}, card ${first.cardTop}`);
      if (first.cardTop >= first.vh) problems.push('the card is below the first screen' + at + `: ${first.cardTop} of ${first.vh}`);
      if (first.cardTop >= first.heroBottom) problems.push('the card does not overlap the hero' + at);

      // every tab: same card box, same photograph frame, its first field laid out inside the card
      const info = {};
      for (const tab of Object.keys(TABS)) info[tab] = await cardInfo(page, tab);
      const all = Object.values(info);
      if (new Set(all.map(i => i.w)).size > 1) problems.push('card width differs between tabs' + at + ': ' + all.map(i => i.w).join('/'));
      if (new Set(all.map(i => i.left)).size > 1) problems.push('card alignment differs between tabs' + at);
      const tops = all.map(i => i.top);
      if (Math.max(...tops) - Math.min(...tops) > 3) problems.push('card moves between tabs' + at + ': ' + tops.join('/'));
      if (new Set(all.map(i => i.frame)).size > 1) problems.push('the photograph frame moves or rescales between tabs' + at + ': ' + [...new Set(all.map(i => i.frame))].join(' | '));
      for (const [tab, i] of Object.entries(info)) {
        if (!ID.test(i.transform)) problems.push(`${tab} card is transformed` + at + ': ' + i.transform);
        if (!i.fieldVisible || !i.fieldInCard) problems.push(`${tab}: its first field is not inside the card` + at);
        if (i.hScroll) problems.push(`${tab}: horizontal scroll` + at);
      }

      // scroll through the hero and check the frame and the card at several positions
      await page.eval(`document.querySelector('.search-tab[data-tab="hotels"]').click()`);
      for (const frac of [0, 0.25, 0.5, 0.75, 1]) {
        await page.eval(`window.scrollTo(0, ${Math.round(h * frac)})`);
        await sleep(500);
        const s = await page.eval(`(() => { const R = (e) => e.getBoundingClientRect();
          const heroEl = document.querySelector('.sg-hero'), hero = R(heroEl), md = document.querySelector('.sg-hero__media'), mdR = R(md),
            dk = document.querySelector('.sg-dock');
          return { inset: [Math.round(mdR.left - hero.left), Math.round(hero.right - mdR.right), Math.round(mdR.top - hero.top), Math.round(hero.bottom - mdR.bottom)],
            mediaTf: getComputedStyle(md).transform, heroTf: getComputedStyle(heroEl).transform, dockTf: getComputedStyle(dk).transform }; })()`);
        const where = ` @${w}x${h} scroll ${Math.round(frac * 100)}%`;
        if (s.inset.some(v => Math.abs(v) > 1)) problems.push('the photograph frame does not cover the hero' + where + ': ' + s.inset);
        if (!ID.test(s.mediaTf) || !ID.test(s.heroTf) || !ID.test(s.dockTf)) problems.push('hero/photo/card is scaled or moved by scroll' + where + `: ${s.heroTf} | ${s.mediaTf} | ${s.dockTf}`);
      }
    } finally { page.close(); }
  }
  assert.deepEqual(problems, [], 'hero stability problems');
});
