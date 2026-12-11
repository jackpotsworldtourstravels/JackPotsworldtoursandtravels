'use strict';
/* ===========================================================================
   flow-signature.js — the Signature flight flow's arrangement (F1–F8,
   docs/web-redesign/HANDOFF.md §6). Loaded by flights.html only, last.
   ===========================================================================
   Presentation only. It moves and marks existing nodes so flow-signature.css
   can lay them out as the boards do; it never changes what a node says, what
   it links to or what it does, and every id stays where travel-explore.js,
   jw-products.js and booking-flows.js look for it.

   1. THE HEADER OVER THE PHOTOGRAPH. jw-header.js decides transparent or
      solid when it is bound, which on this page is before the hero exists,
      so it always chose solid. The hero is marked .jw-hero-over (the class
      jw-header.js looks for) and the bar is put in its over-the-photo state.
   2. THE CARD is booking-card.js's results card, dressed by the shared
      .sg-dock rules (signature-base.css). <body data-card-open> keeps it open
      as the board's "Modify search".
   3. THE HEADLINE. jw-products.js moves the results heading (.tx-head) into
      the hero; the board sets its "to" in gold italic, so the word is wrapped
      in <em> each time travel-explore.js rewrites the heading.
   4. THE RESULTS COLUMN. On the board the date strip and the search/sort bar
      sit at the top of the results column, beside the filters, under a
      "Departures" heading with the Sample schedule badge. They are moved
      there, ids intact.
   5. THE PHOTOGRAPH'S HEIGHT. The board's photo runs 380px and the card
      overlaps its foot. A multi-city search adds its itinerary line under the
      headline, which pushes the card down; the photo grows with it (never
      shrinks below 380px) so the white headline always sits on the photo.
   6. THE BOOKING SHEET (F2–F8, booking-flow.js). The boards put each step
      under a slim photo hero: an eyebrow with the flight and route, and the
      step's own heading as the headline. Then one card holding the flight
      line (#bkItin) and the progress stepper (#bkSteps), the step and its
      summary rail, and a bottom bar that starts with "Back". So: the hero
      gets the results page's photograph and a display copy of the step
      heading (the sheet's h1, the flight, stays for assistive tech); the
      flight line and the stepper are wrapped in one card; Back moves into
      the bottom bar. Ids, handlers and text are untouched.
   =========================================================================== */
(function () {
  const $ = id => document.getElementById(id);
  const root = document.documentElement;

  /* ------------------------------------------------------------ 1. header */
  function headerOver() {
    const hero = $('siteHero');
    const hdr = $('siteHeader');
    if (!hero || !hdr) return;
    hero.classList.add('jw-hero-over');
    if (document.body.classList.contains('bk-inpage')) return;
    hdr.classList.add('is-over');
    hdr.classList.remove('jw-hdr--solid');
    root.classList.remove('jw-hdr-solid-page');
  }

  /* -------------------------------------------------------------- 2. card */
  function dressCard() {
    const dock = $('heroSearchDock');
    if (dock) dock.classList.add('sg-dock');
  }

  /* ---------------------------------------------------------- 3. headline */
  function goldTo(h1) {
    if (!h1 || h1.querySelector('em')) return;
    const t = h1.textContent;
    const i = t.indexOf(' to ');
    if (i < 0) return;
    h1.textContent = '';
    h1.append(t.slice(0, i) + ' ');
    const em = document.createElement('em');
    em.textContent = 'to';
    h1.append(em, ' ' + t.slice(i + 4));
  }
  function watchHeadline() {
    const h1 = $('txFlightsHead');
    if (!h1) return;
    goldTo(h1);
    new MutationObserver(() => goldTo(h1)).observe(h1, { childList: true, characterData: true, subtree: true });
  }

  /* ---------------------------------------------------- 4. results column */
  function arrangeResults() {
    const col = document.querySelector('.tx-results-col');
    if (!col || col.querySelector('.fs-reshead')) return;
    const head = document.createElement('div');
    head.className = 'fs-reshead';
    head.innerHTML = '<h2 class="fs-reshead__title">Departures</h2>';
    const badge = document.querySelector('.tx-head .tx-sample');
    if (badge) head.appendChild(badge);
    const dates = $('fxDates');
    const bar = document.querySelector('.tx-toolbar');
    col.insertBefore(head, col.firstChild);
    if (dates) col.insertBefore(dates, head.nextSibling);
    if (bar) col.insertBefore(bar, (dates || head).nextSibling);
  }

  /* ---------------------------------------------------- 5. photo height */
  let sized = false;
  function sizePhoto() {
    const hero = $('siteHero');
    const dock = $('heroSearchDock');
    if (!hero || !dock) return;
    const fit = () => {
      const top = dock.getBoundingClientRect().top - hero.getBoundingClientRect().top;
      hero.style.setProperty('--fs-media-h', Math.max(380, Math.round(top + 138)) + 'px');
    };
    fit();
    if (sized || typeof ResizeObserver === 'undefined') return;
    sized = true;
    const band = hero.querySelector('.jp-jh__band');
    const ro = new ResizeObserver(fit);
    ro.observe(hero);
    if (band) ro.observe(band);
  }

  /* ----------------------------------------------- 6. the booking sheet */
  function stepHeading() {
    const h = document.querySelector('#bkMain .bkf-h2, #bkMain .bk-step-title, #bkMain h2');
    return h ? h.textContent.trim() : '';
  }
  function paintHead(sheet) {
    const head = sheet.querySelector('.bk-pagehead');
    if (!head) return;
    let eb = head.querySelector('.fs-bk-eyebrow');
    let tt = head.querySelector('.fs-bk-title');
    if (!eb) {
      eb = document.createElement('p');
      eb.className = 'fs-bk-eyebrow';
      tt = document.createElement('p');
      tt.className = 'fs-bk-title';
      tt.setAttribute('aria-hidden', 'true');
      head.append(eb, tt);
      const img = document.querySelector('#siteHero .jp-jh__media img');
      const src = img && (img.currentSrc || img.src);
      if (src) head.style.setProperty('--fs-bk-photo', 'url("' + src.replace(/"/g, '%22') + '")');
    }
    const kicker = head.querySelector('.bk-kicker');
    const title = head.querySelector('.bk-title');
    /* F8: the board reads "You're going to *New Delhi*" under "Booking ID …",
       both read from the confirmation and the flight line on screen; its own
       "Booking confirmed" gets the italic last word like every headline. */
    const done = sheet.querySelector('#bkMain .bk-done');
    const city = done && sheet.querySelector('#bkItin .bkf-leg-end.is-to .bkf-leg-city');
    if (done && city && city.textContent.trim()) {
      const ref = [...done.querySelectorAll('.bk-ref')].find(r => /booking id/i.test(r.textContent));
      eb.textContent = ref ? 'Booking ID ' + ref.querySelector('b').textContent.trim() : (title ? title.textContent.trim() : '');
      tt.textContent = 'You’re going to ';
      const em = document.createElement('em'); em.textContent = city.textContent.trim(); tt.appendChild(em);
      const h = done.querySelector('h2');
      if (h && !h.querySelector('em')) {
        const t = h.textContent.trim(), i = t.lastIndexOf(' ');
        if (i > 0) { h.textContent = t.slice(0, i + 1); const e2 = document.createElement('em'); e2.textContent = t.slice(i + 1); h.appendChild(e2); }
      }
      return;
    }
    eb.textContent = [title && title.textContent.trim(), kicker && kicker.textContent.trim()].filter(Boolean).join(' · ');
    /* The board sets the heading's last word in gold italic. */
    const words = stepHeading().split(' ');
    const last = words.length > 1 ? words.pop() : '';
    tt.textContent = words.join(' ') + (last ? ' ' : '');
    if (last) { const em = document.createElement('em'); em.textContent = last; tt.appendChild(em); }
  }
  function arrangeSheet(sheet) {
    if (!sheet.querySelector('.fs-bkcard')) {
      const itin = sheet.querySelector('#bkItin');
      const steps = sheet.querySelector('#bkSteps');
      if (itin && steps) {
        const card = document.createElement('div');
        card.className = 'fs-bkcard';
        itin.parentNode.insertBefore(card, itin);
        card.append(itin, steps);
      }
    }
    const exit = sheet.querySelector('#bkExit');
    const foot = sheet.querySelector('#bkFoot');
    if (exit && foot && exit.parentNode !== foot) foot.insertBefore(exit, foot.firstChild);
  }
  let sheetSeen = null;
  function watchSheet() {
    const sheet = document.querySelector('.bk-sheet.is-flight');
    if (!sheet || sheet === sheetSeen) return;
    sheetSeen = sheet;
    arrangeSheet(sheet);
    paintHead(sheet);
    const main = sheet.querySelector('#bkMain');
    if (main) new MutationObserver(() => paintHead(sheet)).observe(main, { childList: true });
    const head = sheet.querySelector('.bk-pagehead');
    if (head) new MutationObserver(() => paintHead(sheet)).observe(head.querySelector('.bk-title') || head, { childList: true, characterData: true, subtree: true });
  }

  function init() {
    dressCard();
    headerOver();
    arrangeResults();
    watchHeadline();
    sizePhoto();
    /* The booking sheet is built when a flight is selected, and again for
       each new booking: watch for it. */
    if (!init.sheetWatch) {
      init.sheetWatch = true;
      /* #bkRoot is mounted after the header and filled later, so watch the
         page; the check is one lookup, batched to once a frame. */
      let queued = false;
      new MutationObserver(() => {
        if (queued) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; watchSheet(); });
      }).observe(document.body, { childList: true, subtree: true });
    }
    watchSheet();
  }

  /* jw-products.js builds the journey hero (and moves .tx-head into it) a
     tick after DOMContentLoaded; run after it, and once more on load for a
     slow one. Every step is idempotent. */
  const later = () => setTimeout(init, 0);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', later, { once: true });
  else later();
  window.addEventListener('load', init, { once: true });
})();
