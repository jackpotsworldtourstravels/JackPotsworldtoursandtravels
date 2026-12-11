'use strict';
/* ===========================================================================
   ins-signature.js — the Signature arrangement of Travel Insurance
   (docs/web-redesign/HANDOFF.md §10 part 12; boards Ins*). Loaded last by
   insurance.html.
   ===========================================================================
   Presentation only. insurance-flow.js redraws #mktRoot on every click; this
   re-arranges each new drawing so ins-signature.css can lay it out as the
   boards do. It never changes what a control says or does, and every id and
   data-act stays where insurance-flow.js looks for it.

   1. THE HEADER OVER THE PHOTOGRAPH. jw-header.js decides transparent or
      solid when it is bound, before insurance-flow.js has drawn a hero, so it
      chose solid. The bar is put in its over-the-photo state.
   2. THE PHOTOGRAPH. The hero shows the destination being insured when the
      site has a photo of it (--ins-photo on #mktRoot); otherwise the dark
      ground alone.
   3. THE STEP HEAD (plans, traveller details, payment, policy issued). The
      boards put the step's title in the photo and hang a card over its foot
      holding the search facts (plans) and the progress rail. A .ins-sg-hero
      is built with an eyebrow written from what the page already shows (the
      destination, the insurer and plan, or the Booking ID) and the step's
      own <h1> moved into it, its last word in gold italic as every Signature
      headline; the bar and the stepper are moved into a .ins-sg-card under
      it. If the <h1> had focus (insurance-flow.js focuses it on each step)
      it gets it back.
   =========================================================================== */
(function () {
  const body = document.body;
  if (!body.classList.contains('sig-ins')) return;
  const root = document.getElementById('mktRoot');
  if (!root) return;
  const $ = (s, r = root) => r.querySelector(s);

  /* ------------------------------------------------------------ 1. header */
  function headerOver() {
    const hdr = document.getElementById('siteHeader');
    if (!hdr) return;
    hdr.classList.add('is-over');
    hdr.classList.remove('jw-hdr--solid');
    document.documentElement.classList.remove('jw-hdr-solid-page');
  }

  /* ------------------------------------------------------- 2. the photo */
  const PHOTOS = {
    'Thailand': 'thailand', 'United Arab Emirates': 'dubai', 'Singapore': 'singapore', 'Malaysia': 'malaysia',
    'Indonesia (Bali)': 'bali', 'Maldives': 'maldives', 'Sri Lanka': 'sri-lanka', 'Schengen countries': 'france',
    'United Kingdom': 'uk', 'United States': 'usa', 'Australia': 'australia',
  };
  const text = el => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
  function destNow() {
    const pick = $('[data-act="dest-toggle"] .ins-field__value');
    if (pick) return text(pick);
    const h = $('.ins-page > h1, .ins-sg-hero h1');
    if (h && /^Plans for /.test(text(h))) return text(h).replace(/^Plans for /, '');
    const box = $('.ins-sum__box');
    if (box) { const s = box.querySelectorAll('span')[2]; if (s) return text(s).split(' · ')[0]; }
    const cov = [...root.querySelectorAll('.ins-facts > div')].find(d => /coverage/i.test(text(d.querySelector('span'))));
    if (cov) return text(cov.querySelector('b')).split(' · ')[0];
    return '';
  }
  function paintPhoto() {
    const key = PHOTOS[destNow()];
    const url = key ? 'url("/assets/destinations/' + key + '-1600.webp")' : 'none';
    if (root.style.getPropertyValue('--ins-photo') !== url) root.style.setProperty('--ins-photo', url);
  }

  /* -------------------------------------------------- 3. the step head */
  function lastWordGold(h) {
    if (h.querySelector('em')) return;
    const t = text(h), i = t.lastIndexOf(' ');
    if (i < 1) return;
    h.textContent = t.slice(0, i + 1);
    const em = document.createElement('em');
    em.textContent = t.slice(i + 1);
    h.appendChild(em);
  }
  function stepHead() {
    const stepper = $(':scope > nav.ins-stepper');
    const page = $(':scope > .ins-page, :scope > .ins-done');
    if (!stepper || !page || $(':scope > .ins-sg-hero')) return;
    const h1 = page.querySelector('h1');
    const hadFocus = h1 && document.activeElement === h1;

    const hero = document.createElement('section');
    hero.className = 'ins-sg-hero';
    const inner = document.createElement('div');
    inner.className = 'ins-sg-hero__in';
    const eb = document.createElement('p');
    eb.className = 'ins-sg-eyebrow';
    const box = $('.ins-sum__box');
    const ref = [...root.querySelectorAll('.ins-facts > div')].find(d => /booking id/i.test(text(d.querySelector('span'))));
    if (ref) {
      eb.textContent = 'Booking ID ' + text(ref.querySelector('b'));
    } else if (box) {
      const ins = text(box.querySelector('span')), plan = text(box.querySelector('b'));
      eb.textContent = [ins, plan].filter(Boolean).join(' · ');
    } else {
      eb.textContent = ['Travel insurance', destNow()].filter(Boolean).join(' · ');
    }
    inner.appendChild(eb);
    if (h1) { h1.removeAttribute('style'); lastWordGold(h1); inner.appendChild(h1); }
    hero.appendChild(inner);

    const card = document.createElement('div');
    card.className = 'ins-sg-card';
    const bar = page.querySelector(':scope > .ins-bar');
    if (bar) card.appendChild(bar);
    card.appendChild(stepper);
    const wrap = document.createElement('div');
    wrap.className = 'ins-wrap ins-sg-cardwrap';
    wrap.appendChild(card);

    root.insertBefore(hero, page);
    root.insertBefore(wrap, page);
    if (hadFocus) h1.focus({ preventScroll: true });
  }

  let busy = false;
  function arrange() {
    if (busy) return;
    busy = true;
    try {
      paintPhoto();
      stepHead();
    } finally { busy = false; }
  }

  headerOver();
  arrange();
  /* insurance-flow.js replaces root.innerHTML on every render: re-arrange
     each new drawing at once (a microtask, before it is painted). */
  new MutationObserver(arrange).observe(root, { childList: true });
  window.addEventListener('load', headerOver, { once: true });
})();
