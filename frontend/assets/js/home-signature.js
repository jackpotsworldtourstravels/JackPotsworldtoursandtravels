'use strict';
/* ===========================================================================
   home-signature.js — the Signature landing page ("31 · Signature",
   docs/web-redesign/HANDOFF.md). Loaded by index.html only, after app.js.
   ===========================================================================
   Four small jobs, none of which runs a search or invents content:

   1. THE LIGHT / DARK SWITCH in the header — now in signature-base.js,
      shared with the flight flow, which index.html loads before this file.
   2. POPULAR FLIGHTS FROM HYDERABAD. A route button fills the card's Flights
      tab (BookingCard.seedFlights) and brings the card into view. The fare is
      whatever the search returns; this page quotes none.
   3. OFFERS FOR YOU. The live coupons, one per product, from
      /api/customer/coupons. The section stays hidden when there are none.
   4. SIGNATURE JOURNEYS. Three live packages from /api/customer/packages with
      their own nights, country and "from" price. Hidden when there are none.
   =========================================================================== */
(function () {
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /* The theme switch (job 1) lives in signature-base.js, which the flight
     flow shares; index.html loads it before this file. */

  /* --------------------------------------------------------------- routes */
  const card = () => document.querySelector('#heroSearchDock .search-card');
  const calm = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  document.querySelectorAll('#sgRoutes [data-route-to]').forEach(btn => {
    btn.addEventListener('click', () => {
      if (typeof BookingCard === 'undefined') { location.href = '/flights'; return; }
      BookingCard.activateTab('flights');
      BookingCard.seedFlights({ from: 'HYD', to: btn.dataset.routeTo });
      const c = card();
      if (c) c.scrollIntoView({ behavior: calm() ? 'auto' : 'smooth', block: 'center' });
      /* The next step is the departure date: put the visitor there. */
      const dep = document.getElementById('fDep');
      if (dep) setTimeout(() => dep.focus({ preventScroll: true }), calm() ? 0 : 450);
    });
  });

  /* ---------------------------------------------------------------- data */
  const api = path => fetch(path, { headers: { Accept: 'application/json' } })
    .then(r => (r.ok ? r.json() : null)).catch(() => null);
  const rows = j => (Array.isArray(j) ? j : (j && (j.items || j.data || j.results || j.coupons || j.packages)) || []);

  const imgDir = typeof DESTINATION_IMAGE_DIR !== 'undefined' ? DESTINATION_IMAGE_DIR : 'assets/destinations/';
  const hasImg = k => typeof DESTINATION_IMAGE_FILES !== 'undefined' && k && DESTINATION_IMAGE_FILES[k];
  const imgSet = (k, size) => {
    if (!hasImg(k)) return '';
    return size === 'small'
      ? 'src="' + imgDir + k + '-480.webp"'
      : 'src="' + imgDir + k + '.webp" srcset="' + imgDir + k + '-480.webp 480w, ' + imgDir + k + '.webp 960w, '
        + imgDir + k + '-1600.webp 1600w" sizes="(max-width: 760px) 100vw, 33vw"';
  };
  const inr = n => '₹' + Math.round(Number(n)).toLocaleString('en-IN');

  /* ---------------------------------------------------------------- offers */
  const OFFER_KINDS = [
    { type: 'flight',  label: 'Flights',          img: 'dubai',   href: '/flights' },
    { type: 'hotel',   label: 'Hotels',           img: 'goa',     href: '/hotels' },
    { type: 'package', label: 'Holiday packages', img: 'kashmir', href: '/packages' },
  ];

  function offerCard(kind, c) {
    const img = imgSet(kind.img, 'small');
    return '<a class="sg-offer" href="' + kind.href + '">'
      + (img ? '<img ' + img + ' alt="" loading="lazy" decoding="async">' : '<span class="sg-offer__ph" aria-hidden="true"></span>')
      + '<span class="sg-offer__body">'
      + '<span class="sg-offer__kind">' + esc(kind.label) + '</span>'
      + '<span class="sg-offer__title">' + esc(c.title || c.description || '') + '</span>'
      + (c.code ? '<span class="sg-offer__code">Code <strong>' + esc(c.code) + '</strong></span>' : '')
      + '</span></a>';
  }

  Promise.all(OFFER_KINDS.map(k => api('/api/customer/coupons?product_type=' + k.type)
    .then(j => { const c = rows(j).find(x => x && (x.title || x.description)); return c ? offerCard(k, c) : ''; })))
    .then(cards => {
      const html = cards.filter(Boolean).join('');
      const grid = document.getElementById('sgOffersGrid');
      if (!html || !grid) return;
      grid.innerHTML = html;
      document.getElementById('sgOffers').hidden = false;
    });

  /* -------------------------------------------------------------- journeys */
  /* The order the design shows them in, when the catalogue has them; any
     package with a photograph fills a gap. */
  const PREFER = ['kashmir', 'bali', 'maldives', 'dubai', 'thailand', 'singapore', 'goa'];

  function journeyCard(p) {
    const key = String(p.image || p.image_key || '').toLowerCase();
    const nights = Number(p.nights) || 0;
    const meta = [nights ? nights + (nights === 1 ? ' night' : ' nights') : '', p.country || ''].filter(Boolean).join(' · ');
    const price = Number(p.priceFrom || p.price_from || 0);
    return '<a class="sg-journey" href="/package-details/' + encodeURIComponent(p.id) + '">'
      + '<span class="sg-journey__media"><img ' + imgSet(key) + ' alt="' + esc(p.name) + '" loading="lazy" decoding="async"></span>'
      + '<span class="sg-journey__body">'
      + (meta ? '<span class="sg-journey__meta">' + esc(meta) + '</span>' : '')
      + '<span class="sg-journey__name">' + esc(p.name) + '</span>'
      + (p.blurb ? '<span class="sg-journey__blurb">' + esc(p.blurb) + '</span>' : '')
      /* The same price span the Tour Packages page uses, so jpw-pricing.js
         applies the admin's markup and festival discount here too and the
         two pages never quote different numbers for one trip. */
      + (price > 0 ? '<span class="sg-journey__price">From <strong><span class="jpw-price" data-svc="package" data-base="'
        + price + '">' + inr(price) + '</span></strong> per person</span>' : '')
      + '</span></a>';
  }

  api('/api/customer/packages').then(j => {
    const list = rows(j).filter(p => p && p.id && p.name && hasImg(String(p.image || p.image_key || '').toLowerCase()));
    if (!list.length) return;
    const picked = [];
    const used = new Set();
    PREFER.forEach(k => {
      if (picked.length >= 3) return;
      const p = list.find(x => String(x.image || x.image_key).toLowerCase() === k && !used.has(x.id));
      if (p) { picked.push(p); used.add(p.id); }
    });
    list.forEach(p => { if (picked.length < 3 && !used.has(p.id)) { picked.push(p); used.add(p.id); } });
    const grid = document.getElementById('sgJourneyGrid');
    if (!grid) return;
    grid.innerHTML = picked.map(journeyCard).join('');
    document.getElementById('sgJourneys').hidden = false;
  });
})();
