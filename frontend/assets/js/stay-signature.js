'use strict';
/* ===========================================================================
   stay-signature.js — the Signature hotel flow's arrangement (H1–H7,
   docs/web-redesign/HANDOFF.md §7). Loaded by hotels.html only, last, after
   flow-signature.js (which already puts the header over the photograph,
   dresses the open Modify search card and sizes the photo).
   ===========================================================================
   Presentation only. It never changes what a node says, links to or does,
   and every id stays where hotel-*.js and jw-products.js look for it.

   1. THE HEADLINE. The boards set the heading's last word in gold italic
      ("Stays in *Hyderabad*"). hotel-results.js rewrites #hrHeading on every
      search, so the word is wrapped in <em> each time it does.
   2. THE BOOKING SCREENS (H2–H7, body.hr-booking). The boards put each step
      under the photo hero: an eyebrow (the hotel and where it is) and the
      step's own heading as the headline; then a card holding the stepper
      and a "Step 2 of 6 · Room" line. The hero gets a display copy of the
      visible screen's first heading (aria-hidden: the real one stays where
      it is) and the hotel from the Booking Summary; the line is read from
      the stepper hotel-results.js draws. Repainted whenever a screen redraws.
   =========================================================================== */
(function () {
  const $ = id => document.getElementById(id);

  /* ---------------------------------------------------------- 1. headline */
  function goldLast(h) {
    if (!h || h.querySelector('em')) return;
    const t = h.textContent.trim();
    const i = t.lastIndexOf(' ');
    if (i < 0) return;
    h.textContent = t.slice(0, i + 1);
    const em = document.createElement('em');
    em.textContent = t.slice(i + 1);
    h.appendChild(em);
  }
  function watchHeadline() {
    const h = $('hrHeading');
    if (!h || h.dataset.sgWatched) return;
    h.dataset.sgWatched = '1';
    goldLast(h);
    new MutationObserver(() => goldLast(h)).observe(h, { childList: true, characterData: true, subtree: true });
  }

  /* --------------------------------------------------- 2. booking screens */
  const ROOTS = ['hdRoot', 'hrmRoot', 'hgRoot', 'hvRoot', 'hpRoot', 'hcRoot'];
  const text = el => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
  function paintBooking() {
    const hero = $('siteHero');
    if (!hero) return;
    const root = ROOTS.map($).find(r => r && !r.hidden);
    let head = hero.querySelector('.ss-bkhead');
    if (!root) { if (head) head.hidden = true; hero.classList.remove('ss-hotel-photo'); return; }
    if (!head) {
      head = document.createElement('div');
      head.className = 'wrap ss-bkhead';
      head.innerHTML = '<p class="ss-bkhead__eyebrow"></p><p class="ss-bkhead__title" aria-hidden="true"></p>';
      const band = hero.querySelector('.jp-jh__band');
      hero.insertBefore(head, band || null);
    }
    head.hidden = false;
    const name = text(root.querySelector('.hr-sum-hotel-name'));
    const loc = text(root.querySelector('.hr-sum-hotel-loc'));
    const main = root.querySelector('[id$="Main"]');
    const h = main && main.querySelector('h1, h2');
    const heading = text(h) || name;
    const tt = head.querySelector('.ss-bkhead__title');
    /* H7: the board reads "See you at *Taj Palace*" under the booking
       reference (both read from the confirmation itself); the banner's own
       "Payment Received" gets its italic last word like every headline. */
    const ref = root.id === 'hcRoot' ? root.querySelector('.hr-cf-ref') : null;
    if (ref && name) {
      head.querySelector('.ss-bkhead__eyebrow').textContent = text(ref);
      tt.textContent = 'See you at ';
      const em = document.createElement('em'); em.textContent = name; tt.appendChild(em);
      goldLast(root.querySelector('.hr-cf-title'));
    } else {
      head.querySelector('.ss-bkhead__eyebrow').textContent = [heading === name ? '' : name, loc].filter(Boolean).join(' · ');
      /* The hotel's own name (H2) is set plain on the board; a step heading
         ("Choose your rooms") gets the gold italic last word. */
      const words = heading.split(' ');
      const last = words.length > 1 && heading !== name ? words.pop() : '';
      tt.textContent = words.join(' ') + (last ? ' ' : '');
      if (last) { const em = document.createElement('em'); em.textContent = last; tt.appendChild(em); }
    }
    /* H2: the board sets the stars and the guest rating in the hero, under
       the name (copied from the screen's own .hd-hero, which is then only
       visually hidden). */
    let meta = head.querySelector('.ss-bkhead__meta');
    const hd = root.querySelector('.hd-hero');
    if (hd) {
      if (!meta) { meta = document.createElement('p'); meta.className = 'ss-bkhead__meta'; meta.setAttribute('aria-hidden', 'true'); head.appendChild(meta); }
      const starsEl = hd.querySelector('.hr-stars');
      const n = starsEl ? (starsEl.getAttribute('aria-label') || '').match(/\d/) : null;
      const score = hd.querySelector('.hc-score b');
      const label = hd.querySelector('.hc-score');
      meta.textContent = '';
      if (n) { const s = document.createElement('span'); s.className = 'ss-stars'; s.textContent = '★'.repeat(Number(n[0])); meta.appendChild(s); }
      if (score) {
        const b = document.createElement('b'); b.textContent = text(score); meta.appendChild(b);
        meta.append(text(label.childNodes[1] || null) + ' · guest rating out of 5');
      }
    } else if (meta) meta.remove();
    /* A verified photograph of THIS hotel (never another's) is the hero, as on
       the boards; read from the Booking Summary's thumbnail, else the city's
       photo stays. */
    const own = root.querySelector('.hr-sum-thumb .hp:not(.hp--placeholder) img');
    const src = own && (own.currentSrc || own.src);
    hero.classList.toggle('ss-hotel-photo', !!src);
    if (src) hero.style.setProperty('--ss-hotel-photo', 'url("' + src.replace(/"/g, '%22') + '")');
    /* "Step 2 of 6 · Room", under the stepper. */
    const ol = root.querySelector('.hr-journey');
    let now = root.querySelector('.ss-step-now');
    if (ol) {
      const steps = [...ol.children];
      const i = steps.findIndex(li => li.getAttribute('aria-current') === 'step');
      const want = i > -1 ? 'Step ' + (i + 1) + ' of ' + steps.length + ' · ' + text(steps[i]) : '';
      /* Written only when it changes: it sits inside the observed #spMain. */
      if (now && now.textContent === want) return;
      if (!now) { now = document.createElement('p'); now.className = 'ss-step-now'; ol.after(now); }
      now.textContent = '';
      if (want) {
        now.append('Step ' + (i + 1) + ' of ' + steps.length + ' · ');
        const b = document.createElement('b'); b.textContent = text(steps[i]); now.appendChild(b);
      }
    }
  }
  let queued = false;
  function watchBooking() {
    const main = $('spMain');
    if (!main || main.dataset.sgWatched) return;
    main.dataset.sgWatched = '1';
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; paintBooking(); });
    }).observe(main, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden'] });
    paintBooking();
  }

  function init() { watchHeadline(); watchBooking(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(init, 0), { once: true });
  else setTimeout(init, 0);
  window.addEventListener('load', init, { once: true });
})();
