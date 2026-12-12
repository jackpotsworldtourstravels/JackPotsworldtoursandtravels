/* Cab Booking — customer page (/cabs). SERVER-BACKED (Stage 4).
   ============================================================================
   Renders into #mktRoot on cabs.html. Every figure, place, car, coupon and
   booking on these screens comes from /api/customer/cabs/* and
   /api/customer/cab-bookings/* through BookingApi. The browser never prices a
   trip, never applies a discount and never decides that a booking is paid: it
   shows the last answer the server gave.

   Screens (hash routes, so a refresh keeps you where you were):
     #/                     search (One Way · Round Trip · Local Rental · Airport Transfer)
     #/results?…            cab options from POST /cabs/search, filters and sorting
     #/review?…&m=<model>   passenger details, coupon, the server quote
     #/pay/<ref>            the site's own payment screen (BookingPay / JPay)
     #/done/<ref>           confirmation, read from the booking's server status
     #/bookings             My Cab Bookings (sign-in required)
     #/bookings/<ref>       booking detail, driver, timeline, cancellation

   Payment runs through BookingPay.open, the opener every other product uses:
   the server opens the order, the provider takes the money, and only the
   server's verified webhook/reconcile path can confirm the booking. No card,
   UPI or bank detail is ever asked for on this page. */
(function () {
  'use strict';

  const root = document.getElementById('mktRoot');
  /* booking-api.js declares `const BookingApi` at the top level of a classic
     script: a global binding, but NOT a property of window. */
  const A = typeof BookingApi !== 'undefined' ? BookingApi : null;
  if (!root) return;
  if (!A) { root.innerHTML = '<div class="mkt-wrap"><p class="cb-err">Cab booking could not load. Please refresh the page.</p></div>'; return; }

  /* ------------------------------------------------------------- helpers */
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const inr = n => '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN');
  const pad = n => String(n).padStart(2, '0');
  const IST = 'Asia/Kolkata';
  /* A trip time typed into the form ("2026-12-20T09:00") is IST, as the server
     reads it; a server timestamp carries its own offset. */
  const parseT = s => {
    if (!s) return null;
    let v = String(s);
    if (/^\d{4}-\d{2}-\d{2}$/.test(v)) v += 'T00:00:00+05:30';
    else if (/T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(v)) v += (v.length === 16 ? ':00' : '') + '+05:30';
    const d = new Date(v);
    return isNaN(d) ? null : d;
  };
  const istParts = d => { const f = new Intl.DateTimeFormat('en-CA', { timeZone: IST, year: 'numeric', month: '2-digit', day: '2-digit' }); return f.format(d); };
  const todayStr = () => istParts(new Date());
  const fmtDate = s => { const d = parseT(s); return d ? d.toLocaleDateString('en-IN', { timeZone: IST, weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) : '—'; };
  const fmtTime = s => { const d = parseT(s); return d ? d.toLocaleTimeString('en-IN', { timeZone: IST, hour: 'numeric', minute: '2-digit' }) : ''; };
  const fmtDT = s => { const d = parseT(s); return d ? d.toLocaleString('en-IN', { timeZone: IST, day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' }) : '—'; };
  const fmtDuration = mins => { const m = Math.round(Number(mins) || 0); const h = Math.floor(m / 60), r = m % 60; return h ? h + ' hr' + (r ? ' ' + r + ' min' : '') : r + ' min'; };
  const $ = (sel, el) => (el || root).querySelector(sel);
  const $$ = (sel, el) => Array.from((el || root).querySelectorAll(sel));
  const SUPPORT = '+91 91778 47799';
  const ic = {
    pin: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>',
    flag: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V4M5 4h11l-2 4 2 4H5"/></svg>',
    plane: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10.5 13.5 3 11l1.5-1.5 7 1 4-4.5c1-1 2.5-1.2 3-.7s.3 2-.7 3l-4.5 4 1 7L13.5 21l-2.5-7.5"/></svg>',
    swap: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4v14M7 18l-3-3M7 18l3-3M17 20V6M17 6l-3 3M17 6l3 3"/></svg>',
    seat: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="7" r="3.2"/><path d="M5.5 20a6.5 6.5 0 0 1 13 0"/></svg>',
    bag: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="7" width="14" height="13" rx="2"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M9 11v5M15 11v5"/></svg>',
    snow: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9 4.5l3 2 3-2M9 19.5l3-2 3 2"/></svg>',
    fuel: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 21V5a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v16M3 21h13M7 8h5M15 10h2a2 2 0 0 1 2 2v5a1.5 1.5 0 0 0 3 0V9l-3-3"/></svg>',
    road: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3 4 21M16 3l4 18M12 4v3M12 11v3M12 18v2"/></svg>',
    clock: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    star: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/></svg>',
    check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4.5 4.5L19 7"/></svg>',
    x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    info: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/></svg>',
    phone: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/></svg>',
    shield: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>',
    tag: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/></svg>',
    list: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/></svg>',
  };

  /* A side-profile illustration per category. Illustrative only: the car you
     get is the model (or similar) named beside it. */
  const LOOK = { hatchback: ['hatch', '#B4232A'], sedan: ['sedan', '#F2F4F7'], suv: ['suv', '#3B4A5C'], premium: ['lux', '#0A1120'] };
  function carSvg(category, label) {
    const look = LOOK[category] || LOOK.sedan;
    const body = look[0], c = look[1];
    const light = /^#(e|f|d)/i.test(c);
    const stroke = light ? ' stroke="#9aa3ad" stroke-width="1.2"' : '';
    const shapes = {
      hatch: { b: 'M18 62Q18 50 30 48L56 44L78 26Q82 22 92 22L140 22Q150 22 156 30L170 48Q178 50 178 60L178 66Q178 70 174 70L22 70Q18 70 18 66Z',
        w: ['M84 28L78 44L113 44L113 28Z', 'M119 28L119 44L162 44L150 30Q148 28 144 28Z'], wh: [54, 148] },
      sedan: { b: 'M10 62Q10 50 22 48L52 44L72 28Q78 24 88 24L128 24Q138 24 146 30L162 44L184 48Q192 50 192 60L192 66Q192 70 188 70L14 70Q10 70 10 66Z',
        w: ['M80 30L74 44L108 44L108 30Z', 'M114 30L114 44L152 44L140 32Q136 30 130 30Z'], wh: [50, 154] },
      lux: { b: 'M6 62Q6 51 18 49L50 45L74 29Q80 25 92 25L134 25Q144 25 152 31L168 45L190 48Q198 50 198 60L198 66Q198 70 194 70L10 70Q6 70 6 66Z',
        w: ['M82 31L76 45L112 45L112 31Z', 'M118 31L118 45L158 45L146 33Q142 31 136 31Z'], wh: [46, 160] },
      suv: { b: 'M10 60Q10 46 22 44L44 42L62 20Q66 16 76 16L170 16Q180 16 184 24L190 44Q194 46 194 56L194 66Q194 70 190 70L14 70Q10 70 10 66Z',
        w: ['M70 22L56 42L104 42L104 22Z', 'M110 22L110 42L146 42L146 22Z', 'M152 22L152 42L186 42L180 24Q178 22 174 22Z'], wh: [48, 156] },
    };
    const s = shapes[body] || shapes.sedan;
    return '<svg class="cb-car" viewBox="0 0 204 92" role="img" aria-label="' + esc(label || 'Car') + '">'
      + '<ellipse cx="102" cy="84" rx="92" ry="5" fill="rgba(10,17,32,.12)"/>'
      + '<path d="' + s.b + '" fill="' + c + '"' + stroke + '/>'
      + s.w.map(p => '<path d="' + p + '" fill="#C9D6E8" opacity=".92"/>').join('')
      + '<rect x="' + (s.b.indexOf('M6') === 0 ? 190 : 182) + '" y="52" width="8" height="4" rx="2" fill="#E2C48F"/>'
      + s.wh.map(x => '<circle cx="' + x + '" cy="70" r="13" fill="#1d2433"/><circle cx="' + x + '" cy="70" r="5.5" fill="#d7dbe3"/>').join('')
      + '</svg>';
  }

  /* Presentation only — labels for codes the server sends. No prices. */
  const CATEGORIES = [
    { id: 'hatchback', label: 'Hatchback', blurb: 'Budget rides for up to 4' },
    { id: 'sedan', label: 'Sedan', blurb: 'Comfort with boot space' },
    { id: 'suv', label: 'SUV', blurb: 'Families and groups, 6–7 seats' },
    { id: 'premium', label: 'Premium', blurb: 'Luxury cars, top-rated chauffeurs' },
  ];
  const catLabel = id => (CATEGORIES.find(c => c.id === id) || { label: id || '' }).label;
  const POPULAR_ROUTES = [
    ['hyd-city', 'tg-warangal'], ['hyd-city', 'ap-vijayawada'], ['hyd-city', 'ap-srisailam'],
    ['ap-vizag', 'ap-araku'], ['ap-tir', 'ap-tirumala'], ['hyd-city', 'tg-yadadri'],
    ['ap-vijayawada', 'ap-vizag'], ['hyd-rgia', 'hyd-hitec'],
  ];
  const STATUS = {
    pending: ['Awaiting payment', 'amber'], confirmed: ['Confirmed', 'blue'], driver_assigned: ['Driver assigned', 'indigo'],
    on_trip: ['On trip', 'teal'], completed: ['Completed', 'green'], cancelled: ['Cancelled', 'red'], no_show: ['No show', 'red'],
  };
  const CONFIRMED = ['confirmed', 'driver_assigned', 'on_trip', 'completed'];
  const TIMELINE = ['pending', 'confirmed', 'driver_assigned', 'on_trip', 'completed'];
  const statusBadge = code => { const s = STATUS[code] || [code, 'amber']; return '<span class="cb-badge cb-badge--' + s[1] + '">' + esc(s[0]) + '</span>'; };
  const PAY = { created: 'Payment pending', pending: 'Payment pending', processing: 'Payment processing', authorized: 'Payment processing',
    captured: 'Paid', failed: 'Payment failed', cancelled: 'Payment cancelled', expired: 'Payment expired', refunded: 'Refunded' };
  const payLabel = p => p ? (PAY[p.status] || p.status) : 'Not paid';
  const REFUND = { not_applicable: '', requested: 'Refund requested', initiated: 'Refund approved — being processed', processing: 'Refund in progress',
    refunded: 'Refunded', rejected: 'Refund declined', no_refund: 'No refund due under the policy' };

  /* Readable text for a failed call, by what the status means to a traveller. */
  function errText(err, fallback) {
    const s = err && err.status;
    if (!s) return 'We could not reach the server. Check your connection and try again.';
    if (s === 401) return 'Please sign in to continue.';
    if (s === 403) return 'Your account cannot do this.';
    if (s === 404) return 'We could not find that booking on your account.';
    if (s === 429) return 'Too many requests in a short time. Please wait a minute and try again.';
    if (s === 503 && err.message && !/^Request failed/.test(err.message)) return err.message;
    if (s >= 500) return 'Something went wrong on our side. Please try again shortly.';
    return (err.message && !/^Request failed/.test(err.message)) ? err.message : (fallback || 'Please check the details and try again.');
  }
  const signedIn = () => A.isSignedIn();
  function openSignIn() {
    if (typeof openAuth === 'function') { openAuth('login'); return; }
    location.href = location.pathname + '?signin=1' + location.hash;
  }
  /* The site's sign-in dialog does not reload the page: re-draw once a session
     appears, so "Sign in to continue" turns into the screen itself. */
  let wasSignedIn = signedIn();
  setInterval(() => { const now = signedIn(); if (now !== wasSignedIn) { wasSignedIn = now; render(); } }, 1500);

  function toast(msg) {
    const t = document.createElement('div');
    t.className = 'cb-alert cb-alert--info';
    t.setAttribute('role', 'status');
    t.style.cssText = 'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:1000;max-width:min(92vw,520px);box-shadow:0 8px 24px rgba(10,17,32,.18)';
    t.innerHTML = ic.info + '<div><p>' + esc(msg) + '</p></div>';
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 4200);
  }
  const loadingCard = msg => '<section class="cb-card"><div class="cb-card-b cb-center" role="status"><span class="cb-spin" aria-hidden="true"></span> <b>' + esc(msg || 'Loading…') + '</b></div></section>';
  const errorCard = (msg, actions) => '<section class="cb-card"><div class="cb-card-b"><div class="cb-alert cb-alert--err" role="alert">' + ic.x + '<div><b>' + esc(msg) + '</b></div></div>'
    + '<p>' + (actions || '<button type="button" class="cb-btn" data-retry>Try again</button> <a class="cb-btn cb-btn--line" href="#/">Back to cab search</a>') + '</p></div></section>';
  const signInCard = what => '<section class="cb-card"><div class="cb-card-b"><div class="cb-alert cb-alert--info">' + ic.shield + '<div><b>Sign in to ' + esc(what) + '.</b><p>Cab bookings are linked to your JackPots account so only you can see and manage them.</p></div></div>'
    + '<p><button type="button" class="mkt-search-btn" data-signin>Sign in</button></p></div></section>';
  function bindCommon() {
    $$('[data-retry]').forEach(b => b.addEventListener('click', () => render()));
    $$('[data-signin]').forEach(b => b.addEventListener('click', openSignIn));
  }

  /* ----------------------------------------------- server reference data */
  let OPTS = null, LOCS = [], LOC = {};
  let basics = null;
  function loadBasics() {
    if (!basics) {
      basics = Promise.all([A.cabOptions(), A.cabLocations('', undefined, 100)]).then(([o, l]) => {
        OPTS = o; LOCS = l || []; LOC = Object.fromEntries(LOCS.map(x => [x.code, x]));
      });
      basics.catch(() => { basics = null; });
    }
    return basics;
  }
  const loc = code => LOC[code] || null;
  const tripLabel = code => ((OPTS && OPTS.trip_types.find(t => t.code === code)) || { label: code }).label;
  const pkgBy = code => (OPTS && OPTS.rental_packages.find(p => p.code === code)) || null;
  const policy = () => (OPTS && OPTS.cancellation_policy) || {};
  function searchLocations(q, kind) {
    const s = String(q || '').trim().toLowerCase();
    let rows = LOCS.filter(l => !kind || l.kind === kind);
    if (s) {
      rows = rows.map(l => {
        const n = l.name.toLowerCase(), sub = (l.sub || '').toLowerCase();
        return [n.startsWith(s) ? 0 : n.includes(s) ? 1 : sub.includes(s) ? 2 : 9, l];
      }).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0]).map(x => x[1]);
    }
    return rows;
  }

  /* ------------------------------------------------------------ routing */
  function parseHash() {
    const h = location.hash.replace(/^#\/?/, '');
    const [path, qs] = h.split('?');
    const parts = (path || '').split('/').filter(Boolean);
    return { parts, q: new URLSearchParams(qs || '') };
  }
  const go = (path, params) => {
    const qs = params ? '?' + new URLSearchParams(params).toString() : '';
    const next = '#/' + path + qs;
    if (location.hash === next) render(); else location.hash = next;
  };
  /* A new screen starts at the top AT ONCE ('instant' beats main.css's smooth
     scrolling, which Chrome otherwise animates from the previous screen). */
  function jumpTop() {
    try { window.scrollTo({ top: 0, left: 0, behavior: 'instant' }); }
    catch (e) { window.scrollTo(0, 0); }
  }
  window.addEventListener('hashchange', () => { render(); jumpTop(); });

  /* Search criteria <-> URL params <-> the API's trip body. */
  function critFromQuery(q) {
    return {
      tripType: q.get('t') || 'oneway', pickup: q.get('from') || '', drop: q.get('to') || '',
      pickupAt: q.get('at') || '', returnDate: q.get('ret') || '', rentalPkg: q.get('pkg') || '8h80',
      passengers: Math.max(1, Math.min(7, +q.get('pax') || 2)), dir: q.get('dir') || 'from',
    };
  }
  function critToQuery(c) {
    const o = { t: c.tripType, from: c.pickup, at: c.pickupAt, pax: c.passengers };
    if (c.tripType !== 'rental') o.to = c.drop;
    if (c.tripType === 'round') o.ret = c.returnDate;
    if (c.tripType === 'rental') o.pkg = c.rentalPkg;
    if (c.tripType === 'airport') o.dir = c.dir;
    return o;
  }
  const critToApi = c => ({
    trip_type: c.tripType, pickup_code: c.pickup, drop_code: c.tripType === 'rental' ? null : c.drop,
    pickup_at: c.pickupAt, return_date: c.tripType === 'round' ? c.returnDate : null,
    rental_package_code: c.tripType === 'rental' ? c.rentalPkg : null, passengers: c.passengers,
  });
  const LAST_KEY = 'jpw.cabs.lastSearch';
  const lastSearch = () => { try { return JSON.parse(sessionStorage.getItem(LAST_KEY)) || null; } catch (e) { return null; } };
  const saveLast = c => { try { sessionStorage.setItem(LAST_KEY, JSON.stringify(c)); } catch (e) { /* off */ } };

  /* A quick check so an obviously incomplete search is caught before a round
     trip. The SERVER validates again and its answer is the one that counts. */
  function validate(c) {
    const errs = [];
    const lead = OPTS ? OPTS.min_lead_minutes : 60;
    const maxPax = OPTS ? OPTS.max_passengers : 7;
    if (!loc(c.pickup)) errs.push(c.tripType === 'airport' && c.dir === 'from' ? 'Choose the airport.' : 'Choose a pickup location from the list.');
    if (c.tripType !== 'rental' && !loc(c.drop)) errs.push(c.tripType === 'airport' && c.dir === 'to' ? 'Choose the airport.' : 'Choose a drop location from the list.');
    if (c.pickup && c.drop && c.pickup === c.drop && c.tripType !== 'rental') errs.push('Pickup and drop cannot be the same place.');
    if (c.tripType === 'airport') {
      const a = loc(c.pickup), b = loc(c.drop);
      if (a && b && a.kind !== 'airport' && b.kind !== 'airport') errs.push('An airport transfer must start or end at an airport.');
    }
    if (c.tripType === 'rental' && !pkgBy(c.rentalPkg)) errs.push('Choose a rental package.');
    const at = parseT(c.pickupAt);
    if (!at) errs.push('Choose a pickup date and time.');
    else if (at.getTime() < Date.now() + lead * 60000) errs.push('Pickup must be at least ' + fmtDuration(lead) + ' from now.');
    if (c.tripType === 'round') {
      const ret = parseT(c.returnDate), day0 = at ? parseT(c.pickupAt.slice(0, 10)) : null;
      const maxDays = OPTS ? OPTS.max_round_trip_days : 15;
      if (!ret) errs.push('Choose a return date.');
      else if (day0 && ret < day0) errs.push('Return date cannot be before the pickup date.');
      else if (day0 && (ret - day0) / 86400000 + 1 > maxDays) errs.push('Round trips can be booked for up to ' + maxDays + ' days.');
    }
    if (!(c.passengers >= 1 && c.passengers <= maxPax)) errs.push('Passengers must be between 1 and ' + maxPax + '.');
    return errs;
  }

  /* ------------------------------------------------------- shared chrome */
  function hero(kicker, title, sub, compact) {
    return '<section class="mkt-hero cb-hero' + (compact ? ' cb-hero--slim' : '') + '"><div class="mkt-hero__inner">'
      + '<nav class="cb-crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span aria-hidden="true">/</span><a href="#/">Cabs</a>'
      + (compact ? '<span aria-hidden="true">/</span><span aria-current="page">' + esc(kicker) + '</span>' : '') + '</nav>'
      + '<p class="mkt-kicker">' + esc(kicker) + '</p><h1>' + title + '</h1>' + (sub ? '<p>' + sub + '</p>' : '')
      + '</div></section>';
  }
  function steps(active) {
    const names = ['Search', 'Choose cab', 'Review', 'Payment', 'Confirmed'];
    return '<ol class="cb-steps" aria-label="Booking progress">' + names.map((n, i) =>
      '<li class="' + (i < active ? 'is-done' : i === active ? 'is-on' : '') + '"' + (i === active ? ' aria-current="step"' : '') + '><i>' + (i < active ? ic.check : i + 1) + '</i><span>' + n + '</span></li>').join('') + '</ol>';
  }
  const page = (heroHtml, body) => { root.innerHTML = heroHtml + '<div class="mkt-wrap">' + body + '</div>'; bindCommon(); };

  /* ---------------------------------------------------- the search form */
  function locField(name, label, icon, code, placeholder, kind) {
    const l = loc(code);
    return '<div class="mkt-field cb-ac" data-ac="' + name + '"' + (kind ? ' data-kind="' + kind + '"' : '') + '>'
      + '<span id="cb-' + name + '-l">' + esc(label) + '</span>'
      + '<div class="cb-inp">' + ic[icon] + '<input type="text" id="cb-' + name + '" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="cb-' + name + '-list" aria-labelledby="cb-' + name + '-l"'
      + ' placeholder="' + esc(placeholder) + '" value="' + esc(l ? l.name : '') + '" data-id="' + esc(l ? l.code : '') + '" autocomplete="off"></div>'
      + '<ul class="cb-ac-list" id="cb-' + name + '-list" role="listbox" hidden></ul></div>';
  }
  function airportSelect(name, code) {
    const airports = LOCS.filter(l => l.kind === 'airport');
    return '<label class="mkt-field"><span>Airport</span><div class="cb-inp">' + ic.plane + '<select id="cb-' + name + '">'
      + '<option value="">Choose airport</option>' + airports.map(a => '<option value="' + esc(a.code) + '"' + (a.code === code ? ' selected' : '') + '>' + esc(a.name) + '</option>').join('')
      + '</select></div></label>';
  }

  function searchForm(c, opts) {
    const o = opts || {};
    const t = c.tripType;
    const date = c.pickupAt ? c.pickupAt.slice(0, 10) : '';
    const time = c.pickupAt ? c.pickupAt.slice(11, 16) : '09:00';
    let fields = '';
    if (t === 'oneway' || t === 'round') {
      fields += locField('from', 'Pickup location', 'pin', c.pickup, 'City, area, station or airport')
        + '<button type="button" class="cb-swap" id="cbSwap" aria-label="Swap pickup and drop">' + ic.swap + '</button>'
        + locField('to', 'Drop location', 'flag', c.drop, 'Where are you going?');
    } else if (t === 'rental') {
      fields += locField('from', 'Pickup location', 'pin', c.pickup, 'Area, landmark or hotel in the city')
        + '<label class="mkt-field"><span>Rental package</span><div class="cb-inp">' + ic.clock + '<select id="cb-pkg">'
        + OPTS.rental_packages.map(p => '<option value="' + esc(p.code) + '"' + (p.code === c.rentalPkg ? ' selected' : '') + '>' + esc(p.label) + '</option>').join('') + '</select></div></label>';
    } else {
      const fromAirport = c.dir !== 'to';
      const airportId = fromAirport ? c.pickup : c.drop;
      const otherId = fromAirport ? c.drop : c.pickup;
      fields += '<div class="mkt-field cb-dir"><span>Transfer</span><div class="cb-seg" role="radiogroup" aria-label="Transfer direction">'
        + '<button type="button" role="radio" aria-checked="' + fromAirport + '" data-dir="from" class="' + (fromAirport ? 'is-on' : '') + '">From airport</button>'
        + '<button type="button" role="radio" aria-checked="' + !fromAirport + '" data-dir="to" class="' + (!fromAirport ? 'is-on' : '') + '">To airport</button></div></div>'
        + airportSelect('airport', loc(airportId) && loc(airportId).kind === 'airport' ? airportId : '')
        + locField('place', fromAirport ? 'Drop location' : 'Pickup location', fromAirport ? 'flag' : 'pin', otherId && loc(otherId) && loc(otherId).kind !== 'airport' ? otherId : '', 'Area, hotel or landmark');
    }
    fields += '<label class="mkt-field"><span>Pickup date</span><input type="date" id="cb-date" min="' + todayStr() + '" value="' + esc(date) + '"></label>'
      + '<label class="mkt-field"><span>Pickup time</span><input type="time" id="cb-time" step="900" value="' + esc(time) + '"></label>';
    if (t === 'round') fields += '<label class="mkt-field"><span>Return date</span><input type="date" id="cb-ret" min="' + esc(date || todayStr()) + '" value="' + esc(c.returnDate) + '"></label>';
    const maxPax = OPTS.max_passengers || 7;
    fields += '<label class="mkt-field"><span>Passengers</span><div class="cb-inp">' + ic.seat + '<select id="cb-pax">'
      + Array.from({ length: maxPax }, (_, i) => i + 1).map(n => '<option value="' + n + '"' + (n === +c.passengers ? ' selected' : '') + '>' + n + (n === 1 ? ' passenger' : ' passengers') + '</option>').join('') + '</select></div></label>';

    return '<form class="mkt-search-card cb-search' + (o.compact ? ' cb-search--compact' : '') + '" id="cbSearch" novalidate autocomplete="off">'
      + '<div class="cb-trips" role="tablist" aria-label="Trip type">'
      + OPTS.trip_types.map(tt => '<button type="button" role="tab" aria-selected="' + (tt.code === t) + '" class="cb-trip' + (tt.code === t ? ' is-on' : '') + '" data-trip="' + esc(tt.code) + '">' + esc(tt.label) + '</button>').join('')
      + '</div>'
      + '<div class="cb-grid cb-grid--' + esc(t) + '">' + fields
      + '<button class="mkt-search-btn cb-go" type="submit">' + (o.compact ? 'Update search' : 'Search cabs') + '</button></div>'
      + '<p class="cb-err" id="cbErr" role="alert" hidden></p>'
      + '</form>';
  }

  function readForm(form, prev) {
    const c = Object.assign({}, prev);
    const t = c.tripType;
    const idOf = name => { const el = form.querySelector('#cb-' + name); return el ? (el.dataset.id || '') : ''; };
    if (t === 'airport') {
      const airport = form.querySelector('#cb-airport').value, place = idOf('place');
      if (c.dir === 'to') { c.pickup = place; c.drop = airport; } else { c.pickup = airport; c.drop = place; }
    } else {
      c.pickup = idOf('from');
      c.drop = t === 'rental' ? '' : idOf('to');
    }
    const d = form.querySelector('#cb-date').value, tm = form.querySelector('#cb-time').value || '09:00';
    c.pickupAt = d ? d + 'T' + tm : '';
    c.returnDate = t === 'round' ? form.querySelector('#cb-ret').value : '';
    if (t === 'rental') c.rentalPkg = form.querySelector('#cb-pkg').value;
    c.passengers = +form.querySelector('#cb-pax').value;
    return c;
  }

  /* Location autocomplete over the server's place list (GET /cabs/locations). */
  function bindAutocomplete(wrap) {
    const input = wrap.querySelector('input'), list = wrap.querySelector('.cb-ac-list');
    let items = [], at = -1;
    const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); at = -1; };
    const kindTag = k => ({ airport: 'Airport', station: 'Station', landmark: 'Landmark', city: 'City', area: 'Area' }[k] || '');
    const paint = () => {
      const q = input.value;
      items = searchLocations(q, wrap.dataset.kind || null).filter(l => wrap.dataset.ac !== 'place' || l.kind !== 'airport').slice(0, 8);
      if (!items.length) { list.innerHTML = '<li class="cb-ac-empty">No matching location. Try a city such as Hyderabad, Vijayawada or Tirupati.</li>'; }
      else list.innerHTML = items.map((l, i) => {
        const hl = q ? esc(l.name).replace(new RegExp('(' + esc(q).replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'i'), '<mark>$1</mark>') : esc(l.name);
        return '<li role="option" id="' + input.id + '-o' + i + '" class="cb-ac-opt' + (i === at ? ' is-on' : '') + '" data-i="' + i + '" aria-selected="' + (i === at) + '">'
          + '<span class="cb-ac-ic">' + (l.kind === 'airport' ? ic.plane : ic.pin) + '</span><span><b>' + hl + '</b><small>' + esc(l.sub) + '</small></span>'
          + '<em>' + kindTag(l.kind) + '</em></li>';
      }).join('');
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
    };
    const pick = i => { const l = items[i]; if (!l) return; input.value = l.name; input.dataset.id = l.code; close(); input.dispatchEvent(new Event('change')); };
    input.addEventListener('focus', () => { input.select(); paint(); });
    input.addEventListener('input', () => { input.dataset.id = ''; at = -1; paint(); });
    input.addEventListener('keydown', e => {
      if (list.hidden && (e.key === 'ArrowDown')) { paint(); return; }
      if (e.key === 'ArrowDown') { at = Math.min(items.length - 1, at + 1); paint(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { at = Math.max(0, at - 1); paint(); e.preventDefault(); }
      else if (e.key === 'Enter' && !list.hidden && items.length) { pick(at < 0 ? 0 : at); e.preventDefault(); }
      else if (e.key === 'Escape') close();
      if (at >= 0) input.setAttribute('aria-activedescendant', input.id + '-o' + at);
    });
    list.addEventListener('mousedown', e => { const li = e.target.closest('.cb-ac-opt'); if (li) { e.preventDefault(); pick(+li.dataset.i); } });
    input.addEventListener('blur', () => setTimeout(() => {
      if (!input.dataset.id && input.value) { const m = searchLocations(input.value)[0]; if (m && m.name.toLowerCase() === input.value.trim().toLowerCase()) { input.dataset.id = m.code; input.value = m.name; } }
      close();
    }, 120));
  }

  function bindSearch(c, onSubmit) {
    const form = $('#cbSearch');
    let crit = Object.assign({}, c);
    const rerender = () => { form.outerHTML = searchForm(crit, { compact: form.classList.contains('cb-search--compact') }); bindSearch(crit, onSubmit); };
    $$('.cb-trip', form).forEach(b => b.addEventListener('click', () => {
      const keep = readForm(form, crit);
      crit = Object.assign(keep, { tripType: b.dataset.trip });
      if (crit.tripType === 'airport') {
        const a = loc(crit.pickup), d = loc(crit.drop);
        if (!(a && a.kind === 'airport') && !(d && d.kind === 'airport')) {
          const firstAirport = LOCS.find(l => l.kind === 'airport');
          crit.dir = 'from'; crit.pickup = firstAirport ? firstAirport.code : '';
          crit.drop = d && d.kind !== 'airport' ? d.code : (a && a.kind !== 'airport' ? a.code : '');
        }
      }
      if (crit.tripType === 'round' && !crit.returnDate && crit.pickupAt) crit.returnDate = crit.pickupAt.slice(0, 10);
      rerender();
      const first = document.querySelector('.cb-trip.is-on'); if (first) first.focus();
    }));
    $$('.cb-seg button', form).forEach(b => b.addEventListener('click', () => {
      const keep = readForm(form, crit);
      if (keep.dir !== b.dataset.dir) { crit = Object.assign(keep, { dir: b.dataset.dir, pickup: keep.drop, drop: keep.pickup }); rerender(); }
    }));
    $$('.cb-ac', form).forEach(bindAutocomplete);
    const swap = $('#cbSwap', form);
    if (swap) swap.addEventListener('click', () => {
      const a = $('#cb-from', form), b = $('#cb-to', form);
      [a.value, b.value] = [b.value, a.value]; [a.dataset.id, b.dataset.id] = [b.dataset.id, a.dataset.id];
    });
    const dateEl = $('#cb-date', form), retEl = $('#cb-ret', form);
    if (dateEl && retEl) dateEl.addEventListener('change', () => { retEl.min = dateEl.value; if (retEl.value && retEl.value < dateEl.value) retEl.value = dateEl.value; });
    form.addEventListener('submit', e => {
      e.preventDefault();
      const next = readForm(form, crit);
      const errs = validate(next);
      const box = $('#cbErr', form);
      if (errs.length) { box.innerHTML = errs.map(esc).join('<br>'); box.hidden = false; return; }
      box.hidden = true;
      saveLast(next);
      onSubmit(next);
    });
  }

  function defaultCrit() {
    const last = lastSearch();
    const lead = (OPTS ? OPTS.min_lead_minutes : 60) * 60000;
    if (last && parseT(last.pickupAt) && parseT(last.pickupAt).getTime() > Date.now() + lead) return last;
    const d = new Date(Date.now() + 86400000);
    const date = istParts(d);
    return Object.assign({ tripType: 'oneway', pickup: 'hyd-city', drop: '', pickupAt: date + 'T07:00', returnDate: '', rentalPkg: '8h80', passengers: 2, dir: 'from' },
      last ? { tripType: last.tripType, pickup: last.pickup, drop: last.drop, passengers: last.passengers, rentalPkg: last.rentalPkg, dir: last.dir } : {});
  }

  /* ARRIVING FROM THE LANDING PAGE'S CARD. Its Cabs panel opens /cabs with
     what was typed, as plain text: ?trip=<pill label>&pickup=&drop=&date=&time=
     (booking-card.js SERVICE_FORMS.cabs). Read it back into the search form
     ONCE -- the keys are then removed from the address, so Back or a reload
     does not overwrite later edits. Text is matched against the server's
     place list; anything that does not match is left blank for the customer
     to choose, never guessed. Nothing is searched or priced here. */
  const HANDOFF_TRIP = { 'airport transfer': 'airport', 'one way': 'oneway', 'outstation': 'oneway',
    'round trip': 'round', 'hourly rental': 'rental' };
  const HANDOFF_KEYS = ['trip', 'pickup', 'drop', 'date', 'time'];
  function applyHandoff(c, q) {
    if (!HANDOFF_KEYS.some(k => q.get(k))) return c;
    /* "Hyderabad Airport" names no place outright (the airport is "Rajiv Gandhi
       International Airport (HYD)", in Shamshabad, Hyderabad): for text that
       says airport, the other words are matched among AIRPORTS only, and kept
       only when exactly one airport fits. */
    const pick = text => {
      if (!text) return undefined;
      const hit = searchLocations(text)[0];
      if (hit) return hit;
      if (!/airport/i.test(text)) return null;
      const words = text.replace(/\b(international|airport)\b/ig, ' ').replace(/\s+/g, ' ').trim();
      const airports = words ? searchLocations(words, 'airport') : [];
      return airports.length === 1 ? airports[0] : null;
    };
    const trip = HANDOFF_TRIP[String(q.get('trip') || '').trim().toLowerCase()];
    if (trip) c.tripType = trip;
    const a = pick(q.get('pickup')), b = pick(q.get('drop'));
    if (a !== undefined) c.pickup = a ? a.code : '';
    if (b !== undefined) c.drop = b ? b.code : '';
    if (c.tripType === 'airport') c.dir = b && b.kind === 'airport' && !(a && a.kind === 'airport') ? 'to' : 'from';
    const date = q.get('date'), time = q.get('time');
    if (/^\d{4}-\d{2}-\d{2}$/.test(date || '')) {
      c.pickupAt = date + 'T' + (/^\d{2}:\d{2}$/.test(time || '') ? time : (c.pickupAt || '').slice(11, 16) || '07:00');
    }
    try {
      const keep = new URLSearchParams(location.search);
      HANDOFF_KEYS.forEach(k => keep.delete(k));
      const qs = keep.toString();
      history.replaceState(history.state, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
    } catch (e) { /* the values are already in the form */ }
    return c;
  }

  /* ========================================================== 1. LANDING */
  function viewLanding(q) {
    const c = defaultCrit();
    if (q.get('t') && OPTS.trip_types.some(t => t.code === q.get('t'))) c.tripType = q.get('t');
    applyHandoff(c, q);
    const P = policy();
    page(hero('Cabs · Telangana & Andhra Pradesh', 'Outstation cabs, airport rides <em>and hourly rentals.</em>',
      'One-way and round trips, local rentals by the hour and airport transfers — with verified drivers and an all-inclusive fare shown before you book.'),
      searchForm(c)
      + '<div class="cb-quick"><a class="cb-mine" href="#/bookings">' + ic.list + '<span><b>My cab bookings</b><small id="cbMineNote">' + (signedIn() ? 'Loading your rides…' : 'Sign in to track, pay for or cancel a ride') + '</small></span></a>'
      + (P.free_cancel_hours ? '<span class="cb-quick-note">' + ic.shield + ' Free cancellation up to ' + esc(P.free_cancel_hours) + ' hours before pickup</span>' : '') + '</div>'
      + '<section class="cb-section" aria-labelledby="cbRoutesH"><p class="mkt-eyebrow">Popular routes</p><h2 class="cb-h2" id="cbRoutesH">Where travellers are going</h2><div class="cb-routes">'
      + POPULAR_ROUTES.filter(([a, b]) => loc(a) && loc(b)).map(([a, b]) => {
        const La = loc(a), Lb = loc(b);
        const t = La.kind === 'airport' || Lb.kind === 'airport' ? 'airport' : 'oneway';
        return '<button type="button" class="cb-route" data-from="' + esc(a) + '" data-to="' + esc(b) + '" data-t="' + t + '"><span class="cb-route-top"><b>' + esc(La.name.replace(/ \(.*\)/, '')) + '</b><i>→</i><b>' + esc(Lb.name.replace(/ \(.*\)/, '')) + '</b></span>'
          + '<small>' + esc(tripLabel(t)) + '</small><span class="cb-route-fare">See live fares →</span></button>';
      }).join('') + '</div></section>'
      + '<section class="cb-section" aria-labelledby="cbFleetH"><p class="mkt-eyebrow">Our fleet</p><h2 class="cb-h2" id="cbFleetH">Pick the car that fits the trip</h2><div class="cb-fleet">'
      + CATEGORIES.map(cat => '<div class="cb-fleet-card">' + carSvg(cat.id, cat.label) + '<b>' + esc(cat.label) + '</b><small>' + esc(cat.blurb) + '</small><em>Fares shown after you search</em></div>').join('') + '</div></section>'
      + '<section class="cb-section cb-why" aria-label="Why book with us">'
      + [[ic.shield, 'Verified drivers', 'Licensed chauffeurs, assigned by our operations team before your pickup.'],
        [ic.tag, 'All-inclusive fares', 'Tolls, state tax and driver allowance shown up front — no surprises at drop.'],
        [ic.clock, 'On-time pickups', 'Driver and car details are shared before your trip, with live support.'],
        [ic.phone, '24/7 support', 'Call ' + SUPPORT + ' any time, day or night.']]
        .map(w => '<div><span class="cb-why-ic">' + w[0] + '</span><b>' + w[1] + '</b><small>' + w[2] + '</small></div>').join('')
      + '</section>');
    bindSearch(c, next => go('results', critToQuery(next)));
    $$('.cb-route').forEach(b => b.addEventListener('click', () => {
      const d = istParts(new Date(Date.now() + 86400000));
      const lead = OPTS.min_lead_minutes * 60000;
      const at = (c.pickupAt && parseT(c.pickupAt) && parseT(c.pickupAt).getTime() > Date.now() + lead) ? c.pickupAt : d + 'T07:00';
      const next = { tripType: b.dataset.t, pickup: b.dataset.from, drop: b.dataset.to, pickupAt: at, passengers: c.passengers || 2, rentalPkg: '8h80', returnDate: '', dir: loc(b.dataset.from).kind === 'airport' ? 'from' : 'to' };
      saveLast(next);
      go('results', critToQuery(next));
    }));
    if (signedIn()) {
      A.listCabBookings().then(list => {
        const el = document.getElementById('cbMineNote'); if (!el) return;
        const up = list.filter(b => ['pending', 'confirmed', 'driver_assigned', 'on_trip'].indexOf(b.status) !== -1).length;
        el.textContent = list.length ? list.length + ' booking' + (list.length === 1 ? '' : 's') + (up ? ' · ' + up + ' upcoming' : '') : 'Track, pay for or cancel a ride';
      }).catch(() => { const el = document.getElementById('cbMineNote'); if (el) el.textContent = 'Track, pay for or cancel a ride'; });
    }
  }

  /* ========================================================== 2. RESULTS */
  const resultState = { cats: [], seats: 0, ac: 'any', maxPrice: 0, sort: 'price_asc', open: null, _key: '' };
  /* TripJack has no has_ac/rating data (see mapper.py's quote_card), so this
     carries no `ac` field and `paintTjResults` offers no AC filter or rating
     sort — nothing here is guessed to fill the gap. */
  const tjResultState = { cats: [], seats: 0, maxPrice: 0, sort: 'price_asc', open: null, _key: '' };
  function tripLine(c) {
    const La = loc(c.pickup), Lb = loc(c.drop);
    const pkg = pkgBy(c.rentalPkg);
    return c.tripType === 'rental' ? esc(La ? La.name : '') + ' <i class="cb-dash"></i> <span class="cb-pill">' + esc(pkg ? pkg.label : '') + '</span>'
      : esc(La ? La.name : '') + ' <i class="cb-dash"></i> ' + esc(Lb ? Lb.name : '');
  }
  let searchSeq = 0;
  function viewResults(q) {
    const c = critFromQuery(q);
    const errs = validate(c);
    if (errs.length) {
      page(hero('Search', 'Let’s fix your search', '', true), searchForm(c) + '<p class="cb-err">' + errs.map(esc).join('<br>') + '</p>');
      bindSearch(c, next => go('results', critToQuery(next)));
      return;
    }
    saveLast(c);
    const tt = tripLabel(c.tripType);
    const headline = tripLine(c).replace(/<i class="cb-dash"><\/i>/, '→').replace(/<[^>]+>/g, '');
    page(hero(tt, headline, '', true), steps(1) + loadingCard('Finding cabs and live fares…'));
    const seq = ++searchSeq;
    A.searchCabs(critToApi(c)).then(res => {
      if (seq !== searchSeq) return;
      paintResults(q, c, res);
    }).catch(err => {
      if (seq !== searchSeq) return;
      page(hero(tt, headline, '', true), steps(1) + '<div id="cbModifyBox">' + searchForm(c, { compact: true }) + '</div>' + errorCard(errText(err, 'We could not search cabs for this trip.')));
      bindSearch(c, next => go('results', critToQuery(next)));
    });
  }

  function paintResults(q, c, res) {
    const all = res.results || [];
    const trip = res.trip || {};
    const tt = tripLabel(c.tripType);
    const headline = tripLine(c).replace(/<i class="cb-dash"><\/i>/, '→').replace(/<[^>]+>/g, '');
    if (!all.length) {
      page(hero(tt, headline, '', true), steps(1) + searchForm(c, { compact: true })
        + '<div class="cb-empty"><b>No cabs are available for this trip.</b><p>No car in our fleet seats ' + esc(c.passengers) + ' passengers for this route. Try fewer passengers or another trip.</p></div>');
      bindSearch(c, next => go('results', critToQuery(next)));
      return;
    }
    const prices = all.map(x => x.fare.total);
    const lo = Math.min.apply(null, prices), hi = Math.max.apply(null, prices);
    if (!resultState.maxPrice || resultState.maxPrice < lo || resultState._key !== location.hash) { resultState.maxPrice = hi; resultState._key = location.hash; }
    const meta = [tt, fmtDate(c.pickupAt) + ', ' + fmtTime(c.pickupAt)];
    if (c.tripType === 'round') meta.push('Return ' + fmtDate(c.returnDate));
    meta.push(c.passengers + (c.passengers === 1 ? ' passenger' : ' passengers'));
    page(hero(tt, headline, '', true),
      steps(1)
      + '<div class="cb-modbar"><div class="cb-modbar-trip"><b>' + tripLine(c) + '</b><small>' + meta.map(esc).join(' · ') + '</small></div>'
      + '<button type="button" class="cb-btn cb-btn--line" id="cbModify" aria-expanded="false">Modify search</button></div>'
      + '<div id="cbModifyBox" hidden>' + searchForm(c, { compact: true }) + '</div>'
      + '<div class="cb-res">'
      + '<aside class="cb-filters" aria-label="Filters"><div class="cb-fh"><h2>Filters</h2><button type="button" class="cb-link" id="cbClear">Clear all</button></div>'
      + '<fieldset class="cb-fg"><legend>Cab category</legend>' + CATEGORIES.map(cat => {
        const n = all.filter(x => x.category === cat.id).length;
        return '<label class="cb-fo"><input type="checkbox" value="' + cat.id + '" data-f="cat"' + (resultState.cats.indexOf(cat.id) !== -1 ? ' checked' : '') + (n ? '' : ' disabled') + '><span>' + esc(cat.label) + '</span><em>' + n + '</em></label>';
      }).join('') + '</fieldset>'
      + '<fieldset class="cb-fg"><legend>Seating capacity</legend>' + [[0, 'Any'], [4, '4 seats or more'], [6, '6 seats or more'], [7, '7 seats']].map(s =>
        '<label class="cb-fo"><input type="radio" name="cbSeats" value="' + s[0] + '" data-f="seats"' + (resultState.seats === s[0] ? ' checked' : '') + '><span>' + s[1] + '</span></label>').join('') + '</fieldset>'
      + '<fieldset class="cb-fg"><legend>Air conditioning</legend>' + [['any', 'Any'], ['ac', 'AC only'], ['nonac', 'Non-AC only']].map(s =>
        '<label class="cb-fo"><input type="radio" name="cbAc" value="' + s[0] + '" data-f="ac"' + (resultState.ac === s[0] ? ' checked' : '') + '><span>' + s[1] + '</span></label>').join('') + '</fieldset>'
      + '<fieldset class="cb-fg"><legend>Maximum fare</legend><input type="range" id="cbPrice" min="' + lo + '" max="' + hi + '" step="10" value="' + resultState.maxPrice + '" aria-label="Maximum fare">'
      + '<div class="cb-range"><span>' + inr(lo) + '</span><b id="cbPriceVal">' + inr(resultState.maxPrice) + '</b></div></fieldset>'
      + '</aside>'
      + '<section class="cb-list" aria-label="Available cabs">'
      + '<div class="cb-tripstrip"><span>' + ic.road + ' <b>' + esc(trip.distance_km) + ' km</b> ' + (c.tripType === 'rental' ? 'included' : 'estimated' + (c.tripType === 'round' ? ' each way' : '')) + '</span>'
      + '<span>' + ic.clock + ' <b>' + fmtDuration(trip.duration_min) + '</b> ' + (c.tripType === 'rental' ? 'package' : 'approx. drive') + '</span>'
      + (c.tripType === 'round' ? '<span>' + ic.info + ' <b>' + esc(trip.days) + ' day' + (trip.days > 1 ? 's' : '') + '</b> · billed ' + esc(all[0].fare.billable_km) + ' km</span>' : '')
      + '<span class="cb-tripstrip-note">Fares are live from our rate card and include GST.</span></div>'
      + '<div class="cb-sortbar"><span id="cbCount" aria-live="polite"></span><label>Sort by <select id="cbSort">'
      + [['price_asc', 'Price: low to high'], ['price_desc', 'Price: high to low'], ['seats_desc', 'Seats: most first'], ['rating_desc', 'Rating: highest first']].map(o => '<option value="' + o[0] + '"' + (resultState.sort === o[0] ? ' selected' : '') + '>' + o[1] + '</option>').join('')
      + '</select></label><button type="button" class="cb-btn cb-btn--line cb-filter-toggle" id="cbFilterToggle">Filters</button></div>'
      + '<div id="cbCards"></div></section></div>');

    const paintCards = () => {
      let list = all.filter(x => (!resultState.cats.length || resultState.cats.indexOf(x.category) !== -1)
        && x.seats >= resultState.seats
        && (resultState.ac === 'any' || (resultState.ac === 'ac') === !!x.has_ac)
        && x.fare.total <= resultState.maxPrice);
      const sorters = { price_asc: (a, b) => a.fare.total - b.fare.total, price_desc: (a, b) => b.fare.total - a.fare.total,
        seats_desc: (a, b) => b.seats - a.seats || a.fare.total - b.fare.total, rating_desc: (a, b) => (b.rating || 0) - (a.rating || 0) };
      list = list.slice().sort(sorters[resultState.sort]);
      $('#cbCount').textContent = list.length + ' of ' + all.length + ' cabs';
      $('#cbCards').innerHTML = list.length ? list.map(x => cabCard(x, trip)).join('')
        : '<div class="cb-empty"><b>No cabs match these filters.</b><p>Try another category, fewer seats or a higher maximum fare.</p><button type="button" class="cb-btn" id="cbClear2">Clear filters</button></div>';
      const cl2 = $('#cbClear2'); if (cl2) cl2.addEventListener('click', clearAll);
      $$('[data-details]').forEach(b => b.addEventListener('click', () => {
        resultState.open = resultState.open === b.dataset.details ? null : b.dataset.details;
        paintCards();
        const card = $('[data-card="' + b.dataset.details + '"]'); if (card && resultState.open) card.querySelector('.cb-details').focus();
      }));
      /* The fare the traveller saw travels with them, so the review screen can
         say so plainly if the server's quote has moved since. */
      $$('[data-select]').forEach(b => b.addEventListener('click', () => go('review', Object.assign(critToQuery(c), { m: b.dataset.select, seen: b.dataset.seen }))));
    };
    const clearAll = () => { resultState.cats = []; resultState.seats = 0; resultState.ac = 'any'; resultState.maxPrice = hi; paintResults(q, c, res); };
    $$('[data-f]').forEach(inp => inp.addEventListener('change', () => {
      if (inp.dataset.f === 'cat') resultState.cats = $$('[data-f="cat"]').filter(x => x.checked).map(x => x.value);
      if (inp.dataset.f === 'seats') resultState.seats = +inp.value;
      if (inp.dataset.f === 'ac') resultState.ac = inp.value;
      paintCards();
    }));
    $('#cbPrice').addEventListener('input', e => { resultState.maxPrice = +e.target.value; $('#cbPriceVal').textContent = inr(resultState.maxPrice); paintCards(); });
    $('#cbSort').addEventListener('change', e => { resultState.sort = e.target.value; paintCards(); });
    $('#cbClear').addEventListener('click', clearAll);
    $('#cbFilterToggle').addEventListener('click', () => $('.cb-filters').classList.toggle('is-open'));
    $('#cbModify').addEventListener('click', e => { const box = $('#cbModifyBox'); box.hidden = !box.hidden; e.currentTarget.setAttribute('aria-expanded', String(!box.hidden)); });
    bindSearch(c, next => go('results', critToQuery(next)));
    paintCards();
  }

  function policyLine(P) {
    if (!P || P.free_cancel_hours == null) return '';
    return 'Free up to ' + P.free_cancel_hours + ' hours before pickup, ' + P.partial_charge_pct + '% charge up to ' + P.no_refund_hours + ' hours before, no refund after that.';
  }

  function cabCard(x, trip) {
    const f = x.fare, open = resultState.open === x.code;
    return '<article class="cb-cab' + (open ? ' is-open' : '') + '" data-card="' + esc(x.code) + '">'
      + '<div class="cb-cab-main"><div class="cb-cab-img">' + carSvg(x.category, x.name) + '<span class="cb-cat cb-cat--' + esc(x.category) + '">' + esc(catLabel(x.category)) + '</span></div>'
      + '<div class="cb-cab-info"><h3>' + esc(x.name) + ' <small>' + (x.is_exact_model ? 'Exact model' : 'or similar') + '</small></h3>'
      + '<div class="cb-specs"><span>' + ic.seat + esc(x.seats) + ' seats</span><span>' + ic.bag + esc(x.luggage) + ' bag' + (x.luggage > 1 ? 's' : '') + '</span>'
      + '<span class="' + (x.has_ac ? '' : 'cb-nonac') + '">' + ic.snow + (x.has_ac ? 'AC' : 'Non-AC') + '</span><span>' + ic.fuel + esc(x.fuel) + '</span>'
      + (x.rating != null ? '<span class="cb-rate">' + ic.star + Number(x.rating).toFixed(1) + '</span>' : '') + '</div>'
      + '<ul class="cb-incl">' + (x.inclusions || []).slice(0, 3).map(t => '<li>' + ic.check + esc(t) + '</li>').join('') + '</ul></div>'
      + '<div class="cb-cab-price"><small>' + esc(trip.distance_km) + ' km · ' + fmtDuration(trip.duration_min) + '</small><b>' + inr(f.total) + '</b><small>incl. tolls, allowance &amp; GST</small>'
      + '<button type="button" class="mkt-search-btn cb-select" data-select="' + esc(x.code) + '" data-seen="' + esc(f.total) + '">Select cab</button>'
      + '<button type="button" class="cb-link" data-details="' + esc(x.code) + '" aria-expanded="' + open + '" aria-controls="cbd-' + esc(x.code) + '">' + (open ? 'Hide details' : 'View details') + '</button></div></div>'
      + (open ? '<div class="cb-details" id="cbd-' + esc(x.code) + '" tabindex="-1"><div><h4>Fare breakup</h4>' + fareRows(f, true) + '</div>'
        + '<div><h4>Included</h4><ul class="cb-li">' + (x.inclusions || []).map(t => '<li class="ok">' + ic.check + esc(t) + '</li>').join('') + '</ul></div>'
        + '<div><h4>Not included</h4><ul class="cb-li">' + (x.exclusions || []).map(t => '<li class="no">' + ic.x + esc(t) + '</li>').join('') + '</ul>'
        + '<h4>Cancellation</h4><p class="cb-mini">' + esc(policyLine(policy())) + '</p></div></div>' : '')
      + '</article>';
  }

  /* The server's fare, row by row. A booking's stored fare has no per-km or
     day count, so those parts of the labels are shown only when present. */
  function fareRows(f, compact) {
    const row = (k, v, cls) => '<div class="cb-kv' + (cls ? ' ' + cls : '') + '"><span>' + k + '</span><b>' + v + '</b></div>';
    const n = v => Number(v) || 0;
    const kmLabel = (f.rental_package_code ? 'Package km' : 'Distance') + (f.billable_km != null ? ' (' + esc(f.billable_km) + ' km' + (f.per_km != null ? ' × ₹' + esc(f.per_km) : '') + ')' : '');
    /* A TripJack-sourced booking has no per-km split at all -- the vendor
       gives one flat price, folded whole into base_fare (see mapper.py's
       booking_snapshot), so km_charge is always exactly 0 for it. Showing
       "Distance ... ₹0" there reads as a priced line that is wrong, not an
       honestly-absent one, so it is left out rather than shown as free. */
    let h = row('Base fare', inr(f.base_fare));
    if (n(f.km_charge)) h += row(kmLabel, inr(f.km_charge));
    if (n(f.driver_allowance)) h += row('Driver allowance' + (f.days > 1 ? ' (' + esc(f.days) + ' days)' : ''), inr(f.driver_allowance));
    if (n(f.night_charge)) h += row('Night charges', inr(f.night_charge));
    if (n(f.toll_charge)) h += row('Tolls &amp; state tax (est.)', inr(f.toll_charge));
    if (n(f.airport_fee)) h += row('Airport entry &amp; parking', inr(f.airport_fee));
    h += row('GST (' + esc(f.gst_pct) + '%)', inr(f.gst));
    if (n(f.discount)) h += row('Coupon ' + esc(f.coupon_code || ''), '− ' + inr(f.discount), 'cb-kv--save');
    h += row(compact ? 'Total' : 'Total payable', inr(f.total), 'cb-kv--total');
    return h;
  }

  /* =========================================================== 3. REVIEW */
  const DRAFT_KEY = 'jpw.cabs.draft';
  const readDraft = () => { try { return JSON.parse(sessionStorage.getItem(DRAFT_KEY)) || {}; } catch (e) { return {}; } };
  const saveDraft = d => { try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify(d)); } catch (e) { /* off */ } };
  const newKey = () => (window.crypto && crypto.randomUUID ? crypto.randomUUID() : 'cab-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12));

  function viewReview(q) {
    const c = critFromQuery(q);
    const modelCode = q.get('m');
    const errs = validate(c);
    if (!modelCode || errs.length) { go('results', critToQuery(c)); return; }
    const draft = readDraft();
    let coupon = draft.key === location.hash ? (draft.coupon || '') : '';
    page(hero('Review booking', 'Review and <em>confirm your cab</em>', '', true), steps(2) + loadingCard('Getting your fare…'));
    Promise.all([A.quoteCab(Object.assign(critToApi(c), { model_code: modelCode, coupon_code: coupon || null })),
      A.cabCoupons(c.tripType).catch(() => [])]).then(([quote, coupons]) => {
      if (quote.coupon_error) coupon = '';
      paintReview(q, c, modelCode, quote, coupons, coupon);
    }).catch(err => {
      page(hero('Review booking', 'Review and <em>confirm your cab</em>', '', true), steps(2)
        + errorCard(errText(err, 'This cab could not be priced for your trip.'), '<a class="cb-btn" href="#/results?' + new URLSearchParams(critToQuery(c)) + '">Back to cab options</a>'));
    });
  }

  function paintReview(q, c, modelCode, quote, coupons, coupon) {
    const car = quote.car, trip = quote.trip;
    const draft = readDraft();
    const mine = draft.key === location.hash;
    const prof = (typeof getCustomerAuth === 'function' && getCustomerAuth()) || {};
    const cust = (mine && draft.customer) || { name: prof.name || '', phone: '', email: prof.email || '' };
    const La = trip.pickup, Lb = trip.drop;
    const pkg = pkgBy(c.rentalPkg);
    const P = quote.cancellation_policy || policy();
    const freeUntil = new Date(parseT(c.pickupAt).getTime() - (P.free_cancel_hours || 0) * 3600000);
    const seen = Number(q.get('seen'));
    const baseTotal = quote.fare.discount ? quote.fare.total + quote.fare.discount : quote.fare.total;
    const moved = seen && Math.round(seen) !== Math.round(baseTotal);

    page(hero('Review booking', 'Review and <em>confirm your cab</em>', '', true),
      steps(2)
      + (moved ? '<div class="cb-alert cb-alert--warn" role="alert">' + ic.info + '<div><b>The fare has changed since your search.</b><p>It was ' + inr(seen) + '; it is now ' + inr(baseTotal) + ' before any coupon. The fare below is the one you will pay.</p></div></div>' : '')
      + '<div class="cb-review"><div class="cb-review-main">'
      + '<section class="cb-card"><div class="cb-card-h"><h2>Trip summary</h2><a class="cb-link" href="#/results?' + new URLSearchParams(critToQuery(c)) + '">Change cab</a></div>'
      + '<div class="cb-card-b"><div class="cb-trip-sum"><div><small>Pickup</small><b>' + esc(La.name) + '</b><span>' + esc(La.sub) + '</span><span class="cb-when">' + esc(fmtDate(c.pickupAt)) + ' · ' + esc(fmtTime(c.pickupAt)) + '</span></div>'
      + '<div class="cb-trip-mid"><span>' + esc(tripLabel(c.tripType)) + '</span><i></i><span>' + (pkg && c.tripType === 'rental' ? esc(pkg.label) : esc(trip.distance_km) + ' km · ' + fmtDuration(trip.duration_min)) + '</span></div>'
      + '<div>' + (c.tripType === 'rental' ? '<small>Package</small><b>' + esc(pkg ? pkg.label : '') + '</b><span>Within ' + esc((La.sub || '').split(',')[0]) + '</span>'
        : '<small>Drop</small><b>' + esc(Lb.name) + '</b><span>' + esc(Lb.sub) + '</span>' + (c.tripType === 'round' ? '<span class="cb-when">Return ' + esc(fmtDate(c.returnDate)) + '</span>' : ''))
      + '</div></div>'
      + '<div class="cb-sel-cab">' + carSvg(car.category, car.name) + '<div><b>' + esc(car.name) + '</b> <small>' + (car.is_exact_model ? 'Exact model' : 'or similar') + ' · ' + esc(catLabel(car.category)) + '</small>'
      + '<div class="cb-specs"><span>' + ic.seat + esc(car.seats) + ' seats</span><span>' + ic.bag + esc(car.luggage) + ' bags</span><span>' + ic.snow + (car.has_ac ? 'AC' : 'Non-AC') + '</span><span>' + ic.fuel + esc(car.fuel) + '</span><span>' + ic.seat + esc(c.passengers) + ' travelling</span></div></div></div>'
      + (P.free_cancel_hours ? '<p class="cb-note cb-note--ok">' + ic.shield + ' Free cancellation until ' + esc(fmtDT(freeUntil.toISOString())) + '</p>' : '')
      + '<p class="cb-note cb-note--info">' + ic.info + ' Driver and vehicle details are shared once our operations team assigns them, before your pickup.</p></div></section>'
      + '<section class="cb-card"><div class="cb-card-h"><h2>Inclusions &amp; exclusions</h2></div><div class="cb-card-b cb-two">'
      + '<ul class="cb-li">' + (quote.inclusions || []).map(t => '<li class="ok">' + ic.check + esc(t) + '</li>').join('') + '</ul>'
      + '<ul class="cb-li">' + (quote.exclusions || []).map(t => '<li class="no">' + ic.x + esc(t) + '</li>').join('') + '</ul></div></section>'
      + '<form class="cb-card" id="cbPax" novalidate><div class="cb-card-h"><h2>Passenger &amp; contact details</h2></div><div class="cb-card-b">'
      + '<div class="cb-form-grid">'
      + '<label class="mkt-field"><span>Lead passenger name *</span><input id="pxName" autocomplete="name" maxlength="120" value="' + esc(cust.name) + '" required></label>'
      + '<label class="mkt-field"><span>Mobile number *</span><input id="pxPhone" type="tel" inputmode="tel" autocomplete="tel" placeholder="10-digit mobile" value="' + esc(cust.phone) + '" required></label>'
      + '<label class="mkt-field"><span>Email *</span><input id="pxEmail" type="email" autocomplete="email" maxlength="255" value="' + esc(cust.email) + '" required></label>'
      + '<label class="mkt-field"><span>Passengers</span><input value="' + esc(c.passengers) + (c.passengers === 1 ? ' passenger' : ' passengers') + '" disabled></label>'
      + '<label class="mkt-field cb-wide"><span>Exact pickup address *</span><input id="pxAddr" maxlength="400" placeholder="House / building, street, landmark" value="' + esc(mine ? draft.pickupAddress || '' : '') + '" required></label>'
      + '<label class="mkt-field cb-wide"><span>Special requests (optional)</span><textarea id="pxNotes" rows="2" maxlength="1000" placeholder="Child seat, extra luggage, flight number…">' + esc(mine ? draft.notes || '' : '') + '</textarea></label>'
      + '</div><p class="cb-err" id="pxErr" role="alert" hidden></p><p class="cb-mini">Your booking confirmation and driver details are sent to this mobile and email.</p></div></form>'
      + '</div>'
      + '<aside class="cb-review-side"><section class="cb-card cb-sticky"><div class="cb-card-h"><h2>Fare summary</h2></div><div class="cb-card-b">'
      + '<div class="cb-coupon"><label class="mkt-field"><span>Coupon code</span><div class="cb-coupon-row"><input id="cpCode" placeholder="Enter code" maxlength="40" value="' + esc(coupon) + '" autocapitalize="characters"><button type="button" class="cb-btn cb-btn--line" id="cpApply">' + (coupon ? 'Remove' : 'Apply') + '</button></div></label>'
      + '<p class="cb-cp-msg' + (coupon ? ' is-ok' : '') + '" id="cpMsg" role="status">' + (coupon ? esc(coupon) + ' applied — you save ' + inr(quote.fare.discount) + '.' : '') + '</p>'
      + (coupons.length ? '<div class="cb-cp-list">' + coupons.map(cp => '<button type="button" class="cb-cp' + (cp.code === coupon ? ' is-on' : '') + '" data-code="' + esc(cp.code) + '"><b>' + esc(cp.code) + '</b><small>' + esc(cp.title || cp.description || '') + '</small></button>').join('') + '</div>' : '')
      + '</div>'
      + '<div id="cbFare">' + fareRows(quote.fare) + '</div>'
      + '<p class="cb-err" id="cbBookErr" role="alert" hidden></p>'
      + '<button type="button" class="mkt-search-btn cb-pay-go" id="cbProceed">' + (signedIn() ? 'Book and continue to payment' : 'Sign in to book') + '</button>'
      + '<p class="cb-mini cb-center">' + ic.shield + ' You pay on the next step through our secure checkout.</p>'
      + '</div></section></aside></div>');

    let fare = quote.fare;
    let busy = false;
    const persist = () => saveDraft(Object.assign(readDraft(), { key: location.hash, coupon,
      customer: { name: $('#pxName').value.trim(), phone: $('#pxPhone').value.trim(), email: $('#pxEmail').value.trim() },
      pickupAddress: $('#pxAddr').value.trim(), notes: $('#pxNotes').value.trim() }));
    const msg = (text, ok) => { const m = $('#cpMsg'); m.textContent = text || ''; m.className = 'cb-cp-msg' + (text ? (ok ? ' is-ok' : ' is-err') : ''); };
    const trip0 = Object.assign(critToApi(c), { model_code: modelCode });
    async function applyCoupon(code) {
      const btn = $('#cpApply'); btn.disabled = true;
      try {
        if (!code) {
          const r = await A.quoteCab(Object.assign({}, trip0, { coupon_code: null }));
          coupon = ''; fare = r.fare; msg('');
        } else {
          const r = await A.validateCabCoupon(Object.assign({}, trip0, { coupon_code: code }));
          if (r.valid) { coupon = r.code; fare = r.fare; msg(r.message, true); }
          else { msg(r.message, false); }
        }
        $('#cbFare').innerHTML = fareRows(fare);
        $('#cpCode').value = coupon;
        btn.textContent = coupon ? 'Remove' : 'Apply';
        $$('.cb-cp').forEach(b => b.classList.toggle('is-on', b.dataset.code === coupon));
        persist();
      } catch (err) { msg(errText(err, 'That coupon could not be checked.'), false); }
      finally { btn.disabled = false; }
    }
    $('#cpApply').addEventListener('click', () => applyCoupon(coupon ? '' : $('#cpCode').value.trim().toUpperCase()));
    $('#cpCode').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('#cpApply').click(); } });
    $$('.cb-cp').forEach(b => b.addEventListener('click', () => { $('#cpCode').value = b.dataset.code; applyCoupon(b.dataset.code); }));
    $$('#cbPax input, #cbPax textarea').forEach(i => { i.addEventListener('change', persist); i.addEventListener('input', () => { $('#pxErr').hidden = true; }); });

    $('#cbProceed').addEventListener('click', async () => {
      if (busy) return;
      if (!signedIn()) { persist(); openSignIn(); return; }
      const name = $('#pxName').value.trim(), phone = $('#pxPhone').value.replace(/[\s-]/g, ''), email = $('#pxEmail').value.trim(), addr = $('#pxAddr').value.trim();
      const errs2 = [];
      if (name.length < 2) errs2.push('Enter the lead passenger’s name.');
      if (!/^(\+?91)?[6-9]\d{9}$/.test(phone)) errs2.push('Enter a valid 10-digit Indian mobile number.');
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) errs2.push('Enter a valid email address.');
      if (addr.length < 5) errs2.push('Enter the exact pickup address.');
      const box = $('#pxErr');
      if (errs2.length) { box.innerHTML = errs2.map(esc).join('<br>'); box.hidden = false; box.scrollIntoView({ block: 'center', behavior: 'smooth' }); return; }
      box.hidden = true;
      persist();
      const payload = Object.assign({}, trip0, {
        coupon_code: coupon || null, contact_name: name,
        /* The last ten digits ARE the number (the check above allows only an
           optional +91 / 91 in front of a 10-digit mobile). */
        contact_phone: '+91' + phone.slice(-10), contact_email: email,
        pickup_address: addr, notes: $('#pxNotes').value.trim() || null,
      });
      /* ONE key per submission of THIS payload: a double click, a timeout and a
         retry all return the same booking. A changed payload gets a new key. */
      const sig = JSON.stringify(payload);
      const d = readDraft();
      const key = d.idemSig === sig && d.idem ? d.idem : newKey();
      saveDraft(Object.assign(d, { idem: key, idemSig: sig }));
      busy = true;
      const btn = $('#cbProceed'), err = $('#cbBookErr');
      btn.disabled = true; btn.textContent = 'Booking your cab…'; err.hidden = true;
      try {
        const b = await A.createCabBooking(Object.assign({ idempotency_key: key }, payload));
        if (Math.round(b.fare.total) !== Math.round(fare.total)) {
          toast('The fare was updated to ' + inr(b.fare.total) + ' when your booking was written. That is the amount to pay.');
        }
        try { sessionStorage.removeItem(DRAFT_KEY); } catch (e) { /* off */ }
        go('pay/' + encodeURIComponent(b.booking_ref));
      } catch (e) {
        if (e && e.status === 401) { openSignIn(); }
        err.textContent = errText(e, 'We could not create your booking. Please check the details and try again.');
        err.hidden = false;
        btn.disabled = false; btn.textContent = 'Book and continue to payment';
        busy = false;
      }
    });
  }

  /* ==================================================== 2b/3b. TRIPJACK
     The second cab supplier (see cab_supplier_service.py). A customer only
     ever reaches this with p=tripjack in the query -- the homepage's own
     autocomplete panel (booking-card.js, cabsPanel) builds that query AFTER
     it validated the trip and confirmed the customer is signed in, so this
     never shows its own sign-in gate on the happy path. The fare, the
     vehicle groups and every id below are whatever TripJack's own /quotes
     call returned moments ago -- nothing here is computed locally, and
     these cards are never merged with the fleet's own cb-cab cards. */
  function tjCritFromQuery(q) {
    return {
      journeyType: q.get('jt') || 'outstation', tripType: q.get('tt') || 'oneway',
      fromId: q.get('fid') || '', fromLabel: q.get('flab') || '',
      toId: q.get('tid') || '', toLabel: q.get('tlab') || '',
      pickupAt: q.get('at') || '', returnAt: q.get('ret') || '',
      passengers: Math.max(1, Math.min(10, +q.get('pax') || 1)),
    };
  }
  function tjCritToQuery(c) {
    const o = { p: 'tripjack', jt: c.journeyType, tt: c.tripType, fid: c.fromId, flab: c.fromLabel,
      tid: c.toId, tlab: c.toLabel, at: c.pickupAt, pax: c.passengers };
    if (c.tripType === 'roundtrip') o.ret = c.returnAt;
    return o;
  }
  function tjValidate(c) {
    const errs = [];
    if (!c.fromId) errs.push('Choose a pickup location from the list.');
    if (!c.toId) errs.push('Choose a drop location from the list.');
    const at = parseT(c.pickupAt);
    if (!at) errs.push('Choose a pickup date and time.');
    else if (at.getTime() < Date.now() + 120 * 60000) errs.push('Pickup must be at least 2 hours from now.');
    if (c.tripType === 'roundtrip') {
      const ret = parseT(c.returnAt);
      if (!ret) errs.push('Choose a return date and time.');
      else if (at && ret.getTime() < at.getTime() + 30 * 60000) errs.push('Return must be at least 30 minutes after pickup.');
    }
    if (!(c.passengers >= 1 && c.passengers <= 10)) errs.push('Passengers must be between 1 and 10.');
    return errs;
  }
  function tjQuoteBody(c) {
    return {
      origin: { place_id: c.fromId, display_address: c.fromLabel },
      destination: { place_id: c.toId, display_address: c.toLabel },
      trip_type: c.tripType, journey_type: c.journeyType,
      pickup_at: c.pickupAt, return_at: c.tripType === 'roundtrip' ? c.returnAt : null,
      passengers: c.passengers,
    };
  }
  const TJ_TRIP_TYPES = [{ code: 'oneway', label: 'One way' }, { code: 'roundtrip', label: 'Round trip' }];
  /* Same "Modify search" collapsible-form pattern as the fleet's own
     searchForm()/bindSearch(), but scoped to what TripJack booking creation
     actually supports: outstation only, one way or round trip (see
     create_tripjack_booking's refusal of airport_transfer/local) -- so there
     is no trip-type tab for Airport transfer or Hourly rental here, not an
     oversight. Locations use TripJack's own async place search (the same
     /cabs/tripjack/locations call the homepage panel uses), never the
     fleet's static location catalogue. */
  function tjSearchForm(c, opts) {
    const o = opts || {};
    const date = c.pickupAt ? c.pickupAt.slice(0, 10) : '';
    const time = c.pickupAt ? c.pickupAt.slice(11, 16) : '09:00';
    const retDate = c.returnAt ? c.returnAt.slice(0, 10) : '';
    const retTime = c.returnAt ? c.returnAt.slice(11, 16) : '09:00';
    const locField = (name, label, icon, id, value, placeholder) =>
      '<div class="mkt-field cb-ac" data-tj-ac="' + name + '">'
      + '<span id="cbTj-' + name + '-l">' + esc(label) + '</span>'
      + '<div class="cb-inp">' + ic[icon] + '<input type="text" id="cbTj-' + name + '" role="combobox" aria-autocomplete="list" aria-expanded="false"'
      + ' aria-controls="cbTj-' + name + '-list" aria-labelledby="cbTj-' + name + '-l" placeholder="' + esc(placeholder) + '"'
      + ' value="' + esc(value) + '" data-id="' + esc(id) + '" data-label="' + esc(value) + '" autocomplete="off"></div>'
      + '<ul class="cb-ac-list" id="cbTj-' + name + '-list" role="listbox" hidden></ul></div>';
    const maxPax = 10;
    let fields = locField('from', 'Pickup location', 'pin', c.fromId, c.fromLabel, 'City, area or airport')
      + locField('to', 'Drop location', 'flag', c.toId, c.toLabel, 'City, area or airport')
      + '<label class="mkt-field"><span>Pickup date</span><input type="date" id="cbTj-date" min="' + todayStr() + '" value="' + esc(date) + '"></label>'
      + '<label class="mkt-field"><span>Pickup time</span><input type="time" id="cbTj-time" step="900" value="' + esc(time) + '"></label>';
    if (c.tripType === 'roundtrip') {
      fields += '<label class="mkt-field"><span>Return date</span><input type="date" id="cbTj-retdate" min="' + esc(date || todayStr()) + '" value="' + esc(retDate) + '"></label>'
        + '<label class="mkt-field"><span>Return time</span><input type="time" id="cbTj-rettime" step="900" value="' + esc(retTime) + '"></label>';
    }
    fields += '<label class="mkt-field"><span>Passengers</span><div class="cb-inp">' + ic.seat + '<select id="cbTj-pax">'
      + Array.from({ length: maxPax }, (_, i) => i + 1).map(n => '<option value="' + n + '"' + (n === +c.passengers ? ' selected' : '') + '>' + n + (n === 1 ? ' passenger' : ' passengers') + '</option>').join('') + '</select></div></label>';
    return '<form class="mkt-search-card cb-search' + (o.compact ? ' cb-search--compact' : '') + '" id="cbTjSearch" novalidate autocomplete="off">'
      + '<div class="cb-trips" role="tablist" aria-label="Trip type">'
      + TJ_TRIP_TYPES.map(tt => '<button type="button" role="tab" aria-selected="' + (tt.code === c.tripType) + '" class="cb-trip' + (tt.code === c.tripType ? ' is-on' : '') + '" data-tj-trip="' + esc(tt.code) + '">' + esc(tt.label) + '</button>').join('')
      + '</div>'
      + '<div class="cb-grid cb-grid--' + esc(c.tripType) + '">' + fields
      + '<button class="mkt-search-btn cb-go" type="submit">' + (o.compact ? 'Update search' : 'Search cabs') + '</button></div>'
      + '<p class="cb-err" id="cbTjErr" role="alert" hidden></p>'
      + '</form>';
  }
  /* The fleet's bindAutocomplete() matches a static, already-loaded location
     list; TripJack has no such list, so every keystroke asks the server --
     same debounced call the homepage panel makes, not a new design. */
  function tjBindAutocomplete(wrap) {
    const input = wrap.querySelector('input'), list = wrap.querySelector('.cb-ac-list');
    let items = [], at = -1, timer = null;
    const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); at = -1; };
    const paint = () => {
      if (!items.length) { list.innerHTML = '<li class="cb-ac-empty">No matching place. Try a city, landmark or airport.</li>'; }
      else list.innerHTML = items.map((p, i) => '<li role="option" id="' + input.id + '-o' + i + '" class="cb-ac-opt' + (i === at ? ' is-on' : '') + '" data-i="' + i + '" aria-selected="' + (i === at) + '"><span><b>' + esc(p.label) + '</b></span></li>').join('');
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
    };
    const search = q => {
      if (timer) clearTimeout(timer);
      if (!q || q.trim().length < 2) { items = []; close(); return; }
      timer = setTimeout(() => {
        A.tripjackLocations(q.trim()).then(res => { items = Array.isArray(res) ? res : []; at = -1; paint(); })
          .catch(() => { items = []; close(); });
      }, 250);
    };
    const pick = i => {
      const p = items[i]; if (!p) return;
      input.value = p.label; input.dataset.id = p.place_id || ''; input.dataset.label = p.label;
      close(); input.dispatchEvent(new Event('change'));
    };
    input.addEventListener('focus', () => { if (input.value) search(input.value); });
    input.addEventListener('input', () => { input.dataset.id = ''; input.dataset.label = ''; at = -1; search(input.value); });
    input.addEventListener('keydown', e => {
      if (list.hidden && e.key === 'ArrowDown') { search(input.value); return; }
      if (e.key === 'ArrowDown') { at = Math.min(items.length - 1, at + 1); paint(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { at = Math.max(0, at - 1); paint(); e.preventDefault(); }
      else if (e.key === 'Enter' && !list.hidden && items.length) { pick(at < 0 ? 0 : at); e.preventDefault(); }
      else if (e.key === 'Escape') close();
    });
    list.addEventListener('mousedown', e => { const li = e.target.closest('.cb-ac-opt'); if (li) { e.preventDefault(); pick(+li.dataset.i); } });
    input.addEventListener('blur', () => setTimeout(close, 120));
  }
  function tjReadForm(form, prev) {
    const c = Object.assign({}, prev);
    const idOf = name => { const el = form.querySelector('#cbTj-' + name); return el ? (el.dataset.id || '') : ''; };
    const labelOf = name => { const el = form.querySelector('#cbTj-' + name); return el ? el.value : ''; };
    c.fromId = idOf('from'); c.fromLabel = labelOf('from');
    c.toId = idOf('to'); c.toLabel = labelOf('to');
    const d = form.querySelector('#cbTj-date').value, tm = form.querySelector('#cbTj-time').value || '09:00';
    c.pickupAt = d ? d + 'T' + tm : '';
    if (c.tripType === 'roundtrip') {
      const rd = form.querySelector('#cbTj-retdate').value, rt = form.querySelector('#cbTj-rettime').value || '09:00';
      c.returnAt = rd ? rd + 'T' + rt : '';
    } else { c.returnAt = ''; }
    c.passengers = +form.querySelector('#cbTj-pax').value;
    return c;
  }
  function tjBindSearch(c, onSubmit) {
    const form = $('#cbTjSearch');
    let crit = Object.assign({}, c);
    const rerender = () => { form.outerHTML = tjSearchForm(crit, { compact: form.classList.contains('cb-search--compact') }); tjBindSearch(crit, onSubmit); };
    form.querySelectorAll('[data-tj-trip]').forEach(b => b.addEventListener('click', () => {
      crit = tjReadForm(form, crit);
      crit.tripType = b.dataset.tjTrip;
      rerender();
    }));
    form.querySelectorAll('[data-tj-ac]').forEach(tjBindAutocomplete);
    form.addEventListener('submit', e => {
      e.preventDefault();
      const next = tjReadForm(form, crit);
      const errs = tjValidate(next);
      const err = form.querySelector('#cbTjErr');
      if (errs.length) { err.textContent = errs[0]; err.hidden = false; return; }
      err.hidden = true;
      onSubmit(next);
    });
  }
  function tjFindQuote(res, vid, qid, cid) {
    return (res.results || []).find(x => String(x.quote_key.vendor_id) === String(vid)
      && x.quote_key.quotation_id === qid && x.quote_key.quote_child_id === cid);
  }
  function tjHeadline(c) { return esc(c.fromLabel) + ' <i class="cb-dash"></i> ' + esc(c.toLabel); }
  /* TripJack's own fare shape (subtotal/gst/discount/total -- see mapper.py
     quote_card) has no per-km or allowance breakdown to show; fareRows()
     above is the fleet's shape and does not apply here. */
  function tjFareRows(f) {
    const row = (k, v, cls) => '<div class="cb-kv' + (cls ? ' ' + cls : '') + '"><span>' + k + '</span><b>' + v + '</b></div>';
    let h = row('Fare', inr(f.subtotal)) + row('GST (' + esc(f.gst_pct) + '%)', inr(f.gst));
    if (Number(f.discount)) h += row('Discount', '− ' + inr(f.discount), 'cb-kv--save');
    h += row('Total payable', inr(f.total), 'cb-kv--total');
    return h;
  }

  function viewTjResults(q) {
    const c = tjCritFromQuery(q);
    const errs = tjValidate(c);
    const backHref = '/';
    if (errs.length) {
      page(hero('Search', 'Let’s fix your search', '', true),
        '<p class="cb-err">' + errs.map(esc).join('<br>') + '</p><p><a class="cb-btn" href="' + backHref + '">Back to search</a></p>');
      return;
    }
    const headline = tjHeadline(c).replace(/<i class="cb-dash"><\/i>/, '→').replace(/<[^>]+>/g, '');
    page(hero('TripJack cabs', headline, '', true), steps(1) + loadingCard('Finding cab plans…'));
    const seq = ++searchSeq;
    A.tripjackQuotes(tjQuoteBody(c)).then(res => {
      if (seq !== searchSeq) return;
      paintTjResults(q, c, res);
    }).catch(err => {
      if (seq !== searchSeq) return;
      page(hero('TripJack cabs', headline, '', true), steps(1)
        + errorCard(errText(err, 'We could not get cab plans for this trip.'), '<a class="cb-btn" href="' + backHref + '">Back to search</a>'));
    });
  }

  /* TripJack's own cancellation_policy is a list of {minHours,
     refundPercentage, description} (see mapper.py) — a different shape from
     the fleet's single policy() object, so it gets its own, plain rendering. */
  function tjPolicyLines(rules) {
    return (rules || []).map(r => r.description || (
      'Free up to ' + (r.minHours != null ? r.minHours : '?') + ' hours before pickup, '
      + (r.refundPercentage != null ? r.refundPercentage : '?') + '% refund.'
    )).join(' ');
  }

  /* Same card chrome as the fleet's cabCard() (image, category badge, specs,
     inclusions, fare, Select/View details) — a "TripJack" tag replaces the
     AC/fuel/rating badges the vendor's data does not carry (see mapper.py's
     quote_card: no has_ac, fuel or rating field exists to show honestly). */
  function tjCard(x, trip) {
    const f = x.fare, open = tjResultState.open === x.code;
    const catLbl = x.category ? x.category.charAt(0).toUpperCase() + x.category.slice(1) : '';
    return '<article class="cb-cab' + (open ? ' is-open' : '') + '" data-card="' + esc(x.code) + '">'
      + '<div class="cb-cab-main"><div class="cb-cab-img">' + carSvg(x.category, x.name)
      + '<span class="cb-cat cb-cat--' + esc(x.category) + '">' + esc(catLbl) + '</span></div>'
      + '<div class="cb-cab-info"><h3>' + esc(x.name) + ' <small class="cb-tj-tag">TripJack</small></h3>'
      + '<div class="cb-specs"><span>' + ic.seat + esc(x.seats) + ' seats</span><span>' + ic.bag + esc(x.luggage) + ' bag' + (x.luggage > 1 ? 's' : '') + '</span></div>'
      + '<ul class="cb-incl">' + (x.inclusions || []).slice(0, 3).map(t => '<li>' + ic.check + esc(t) + '</li>').join('') + '</ul></div>'
      + '<div class="cb-cab-price">' + (trip && trip.distance_km ? '<small>' + esc(trip.distance_km) + ' km · ' + fmtDuration(trip.duration_min) + '</small>' : '')
      + '<b>' + inr(f.total) + '</b><small>incl. GST, vendor-priced</small>'
      + '<button type="button" class="mkt-search-btn cb-select" data-tj-select data-vid="' + esc(x.quote_key.vendor_id) + '" data-qid="' + esc(x.quote_key.quotation_id) + '" data-cid="' + esc(x.quote_key.quote_child_id) + '">Select cab</button>'
      + '<button type="button" class="cb-link" data-details="' + esc(x.code) + '" aria-expanded="' + open + '" aria-controls="cbd-' + esc(x.code) + '">' + (open ? 'Hide details' : 'View details') + '</button></div></div>'
      + (open ? '<div class="cb-details" id="cbd-' + esc(x.code) + '" tabindex="-1"><div><h4>Fare breakup</h4>' + tjFareRows(f) + '</div>'
        + '<div><h4>Included</h4><ul class="cb-li">' + (x.inclusions || []).map(t => '<li class="ok">' + ic.check + esc(t) + '</li>').join('') + '</ul></div>'
        + '<div><h4>Not included</h4><ul class="cb-li">' + (x.exclusions || []).map(t => '<li class="no">' + ic.x + esc(t) + '</li>').join('') + '</ul>'
        + '<h4>Cancellation</h4><p class="cb-mini">' + esc(tjPolicyLines(x.cancellation_policy)) + '</p></div></div>' : '')
      + '</article>';
  }

  function paintTjResults(q, c, res) {
    const all = res.results || [];
    const trip = res.trip || {};
    const headline = tjHeadline(c).replace(/<i class="cb-dash"><\/i>/, '→').replace(/<[^>]+>/g, '');
    if (!all.length) {
      page(hero('TripJack cabs', headline, '', true), steps(1) + '<div id="cbTjModifyBox">' + tjSearchForm(c, { compact: true }) + '</div>'
        + '<div class="cb-empty"><b>No TripJack cab plans are available for this trip.</b><p>Try another time or route.</p><p><a class="cb-btn" href="/">Back to search</a></p></div>');
      tjBindSearch(c, next => go('results', tjCritToQuery(next)));
      return;
    }
    const prices = all.map(x => x.fare.total);
    const lo = Math.min.apply(null, prices), hi = Math.max.apply(null, prices);
    if (!tjResultState.maxPrice || tjResultState.maxPrice < lo || tjResultState._key !== location.hash) { tjResultState.maxPrice = hi; tjResultState._key = location.hash; }
    /* The category vocabulary comes from what TripJack actually returned,
       never a fixed list — a vendor's own categories do not have to match
       the fleet's CATEGORIES (see mapper.py: whatever vehicleCategoryId
       TripJack sends, lower-cased, unchanged). */
    const cats = Array.from(new Set(all.map(x => x.category).filter(Boolean))).sort();
    const meta = [esc(fmtDate(c.pickupAt)) + ', ' + esc(fmtTime(c.pickupAt)), esc(c.passengers) + (c.passengers === 1 ? ' passenger' : ' passengers')];
    page(hero('TripJack cabs', headline, '', true),
      steps(1)
      + '<div class="cb-modbar"><div class="cb-modbar-trip"><b>' + tjHeadline(c) + '</b><small>' + meta.join(' · ') + '</small></div>'
      + '<button type="button" class="cb-btn cb-btn--line" id="cbTjModify" aria-expanded="false">Modify search</button></div>'
      + '<div id="cbTjModifyBox" hidden>' + tjSearchForm(c, { compact: true }) + '</div>'
      + '<div class="cb-res">'
      + '<aside class="cb-filters" aria-label="Filters"><div class="cb-fh"><h2>Filters</h2><button type="button" class="cb-link" id="cbTjClear">Clear all</button></div>'
      + (cats.length > 1 ? '<fieldset class="cb-fg"><legend>Cab category</legend>' + cats.map(cat => {
          const n = all.filter(x => x.category === cat).length;
          const lbl = cat.charAt(0).toUpperCase() + cat.slice(1);
          return '<label class="cb-fo"><input type="checkbox" value="' + esc(cat) + '" data-tf="cat"' + (tjResultState.cats.indexOf(cat) !== -1 ? ' checked' : '') + '><span>' + esc(lbl) + '</span><em>' + n + '</em></label>';
        }).join('') + '</fieldset>' : '')
      + '<fieldset class="cb-fg"><legend>Seating capacity</legend>' + [[0, 'Any'], [4, '4 seats or more'], [6, '6 seats or more'], [7, '7 seats']].map(s =>
        '<label class="cb-fo"><input type="radio" name="cbTjSeats" value="' + s[0] + '" data-tf="seats"' + (tjResultState.seats === s[0] ? ' checked' : '') + '><span>' + s[1] + '</span></label>').join('') + '</fieldset>'
      + '<fieldset class="cb-fg"><legend>Maximum fare</legend><input type="range" id="cbTjPrice" min="' + lo + '" max="' + hi + '" step="10" value="' + tjResultState.maxPrice + '" aria-label="Maximum fare">'
      + '<div class="cb-range"><span>' + inr(lo) + '</span><b id="cbTjPriceVal">' + inr(tjResultState.maxPrice) + '</b></div></fieldset>'
      + '</aside>'
      + '<section class="cb-list" aria-label="Available TripJack cab plans">'
      + (trip.distance_km ? '<div class="cb-tripstrip"><span>' + ic.road + ' <b>' + esc(trip.distance_km) + ' km</b> estimated</span>'
        + '<span>' + ic.clock + ' <b>' + fmtDuration(trip.duration_min) + '</b> approx. drive</span>'
        + '<span class="cb-tripstrip-note">Fares are vendor-priced through TripJack and include GST.</span></div>' : '')
      + '<div class="cb-sortbar"><span id="cbTjCount" aria-live="polite"></span><label>Sort by <select id="cbTjSort">'
      + [['price_asc', 'Price: low to high'], ['price_desc', 'Price: high to low'], ['seats_desc', 'Seats: most first']].map(o => '<option value="' + o[0] + '"' + (tjResultState.sort === o[0] ? ' selected' : '') + '>' + o[1] + '</option>').join('')
      + '</select></label><button type="button" class="cb-btn cb-btn--line cb-filter-toggle" id="cbTjFilterToggle">Filters</button></div>'
      + '<div id="cbTjCards"></div></section></div>');

    const paintCards = () => {
      let list = all.filter(x => (!tjResultState.cats.length || tjResultState.cats.indexOf(x.category) !== -1)
        && x.seats >= tjResultState.seats && x.fare.total <= tjResultState.maxPrice);
      const sorters = { price_asc: (a, b) => a.fare.total - b.fare.total, price_desc: (a, b) => b.fare.total - a.fare.total,
        seats_desc: (a, b) => b.seats - a.seats || a.fare.total - b.fare.total };
      list = list.slice().sort(sorters[tjResultState.sort]);
      $('#cbTjCount').textContent = list.length + ' of ' + all.length + ' cabs';
      $('#cbTjCards').innerHTML = list.length ? list.map(x => tjCard(x, trip)).join('')
        : '<div class="cb-empty"><b>No cabs match these filters.</b><p>Try another category, fewer seats or a higher maximum fare.</p><button type="button" class="cb-btn" id="cbTjClear2">Clear filters</button></div>';
      const cl2 = $('#cbTjClear2'); if (cl2) cl2.addEventListener('click', clearAll);
      $$('[data-details]').forEach(b => b.addEventListener('click', () => {
        tjResultState.open = tjResultState.open === b.dataset.details ? null : b.dataset.details;
        paintCards();
        const card = $('[data-card="' + b.dataset.details + '"]'); if (card && tjResultState.open) card.querySelector('.cb-details').focus();
      }));
      $$('[data-tj-select]').forEach(b => b.addEventListener('click', () => go('review', Object.assign(tjCritToQuery(c),
        { vid: b.dataset.vid, qid: b.dataset.qid, cid: b.dataset.cid }))));
    };
    const clearAll = () => { tjResultState.cats = []; tjResultState.seats = 0; tjResultState.maxPrice = hi; paintTjResults(q, c, res); };
    $$('[data-tf]').forEach(inp => inp.addEventListener('change', () => {
      if (inp.dataset.tf === 'cat') tjResultState.cats = $$('[data-tf="cat"]').filter(x => x.checked).map(x => x.value);
      if (inp.dataset.tf === 'seats') tjResultState.seats = +inp.value;
      paintCards();
    }));
    $('#cbTjPrice').addEventListener('input', e => { tjResultState.maxPrice = +e.target.value; $('#cbTjPriceVal').textContent = inr(tjResultState.maxPrice); paintCards(); });
    $('#cbTjSort').addEventListener('change', e => { tjResultState.sort = e.target.value; paintCards(); });
    $('#cbTjClear').addEventListener('click', clearAll);
    $('#cbTjFilterToggle').addEventListener('click', () => $('.cb-filters').classList.toggle('is-open'));
    $('#cbTjModify').addEventListener('click', e => { const box = $('#cbTjModifyBox'); box.hidden = !box.hidden; e.currentTarget.setAttribute('aria-expanded', String(!box.hidden)); });
    tjBindSearch(c, next => go('results', tjCritToQuery(next)));
    paintCards();
  }

  function viewTjReview(q) {
    const c = tjCritFromQuery(q);
    const vid = q.get('vid'), qid = q.get('qid'), cid = q.get('cid');
    const errs = tjValidate(c);
    if (!vid || !qid || !cid || errs.length) { go('results', tjCritToQuery(c)); return; }
    page(hero('Review booking', 'Review and <em>confirm your cab</em>', '', true), steps(2) + loadingCard('Getting your fare…'));
    A.tripjackQuotes(tjQuoteBody(c)).then(res => {
      const quote = tjFindQuote(res, vid, qid, cid);
      if (!quote) {
        page(hero('Review booking', 'Review and <em>confirm your cab</em>', '', true), steps(2)
          + errorCard('That cab plan is no longer available at the quoted price. Please search again.',
            '<a class="cb-btn" href="#/results?' + new URLSearchParams(tjCritToQuery(c)) + '">Back to cab plans</a>'));
        return;
      }
      paintTjReview(q, c, vid, qid, cid, quote);
    }).catch(err => {
      page(hero('Review booking', 'Review and <em>confirm your cab</em>', '', true), steps(2)
        + errorCard(errText(err, 'This cab could not be priced for your trip.'), '<a class="cb-btn" href="#/results?' + new URLSearchParams(tjCritToQuery(c)) + '">Back to cab plans</a>'));
    });
  }

  function paintTjReview(q, c, vid, qid, cid, quote) {
    const draft = readDraft();
    const mine = draft.key === location.hash;
    const prof = (typeof getCustomerAuth === 'function' && getCustomerAuth()) || {};
    const cust = (mine && draft.customer) || { name: prof.name || '', phone: '', email: prof.email || '' };
    const f = quote.fare;
    page(hero('Review booking', 'Review and <em>confirm your cab</em>', '', true),
      steps(2)
      + '<div class="cb-review"><div class="cb-review-main">'
      + '<section class="cb-card"><div class="cb-card-h"><h2>Trip summary</h2><a class="cb-link" href="#/results?' + new URLSearchParams(tjCritToQuery(c)) + '">Change cab</a></div>'
      + '<div class="cb-card-b"><div class="cb-trip-sum"><div><small>Pickup</small><b>' + esc(c.fromLabel) + '</b></div>'
      + '<div class="cb-trip-mid"><span>TripJack</span><i></i><span>' + esc(fmtDate(c.pickupAt)) + ' · ' + esc(fmtTime(c.pickupAt)) + '</span></div>'
      + '<div><small>Drop</small><b>' + esc(c.toLabel) + '</b>' + (c.tripType === 'roundtrip' ? '<span class="cb-when">Return ' + esc(fmtDate(c.returnAt)) + '</span>' : '') + '</div></div>'
      + '<div class="cb-sel-cab">' + carSvg(quote.category, quote.name) + '<div><b>' + esc(quote.name) + '</b>'
      + '<div class="cb-specs"><span>' + ic.seat + esc(quote.seats) + ' seats</span><span>' + ic.bag + esc(quote.luggage) + ' bags</span><span>' + ic.seat + esc(c.passengers) + ' travelling</span></div></div></div>'
      + '<p class="cb-note cb-note--info">' + ic.info + ' Vendor-priced through TripJack. Driver and vehicle details are shared before your pickup.</p></div></section>'
      + '<section class="cb-card"><div class="cb-card-h"><h2>Inclusions &amp; exclusions</h2></div><div class="cb-card-b cb-two">'
      + '<ul class="cb-li">' + (quote.inclusions || []).map(t => '<li class="ok">' + ic.check + esc(t) + '</li>').join('') + '</ul>'
      + '<ul class="cb-li">' + (quote.exclusions || []).map(t => '<li class="no">' + ic.x + esc(t) + '</li>').join('') + '</ul></div></section>'
      + '<form class="cb-card" id="cbPax" novalidate><div class="cb-card-h"><h2>Passenger &amp; contact details</h2></div><div class="cb-card-b">'
      + '<div class="cb-form-grid">'
      + '<label class="mkt-field"><span>Lead passenger name *</span><input id="pxName" autocomplete="name" maxlength="120" value="' + esc(cust.name) + '" required></label>'
      + '<label class="mkt-field"><span>Mobile number *</span><input id="pxPhone" type="tel" inputmode="tel" autocomplete="tel" placeholder="10-digit mobile" value="' + esc(cust.phone) + '" required></label>'
      + '<label class="mkt-field"><span>Email *</span><input id="pxEmail" type="email" autocomplete="email" maxlength="255" value="' + esc(cust.email) + '" required></label>'
      + '<label class="mkt-field cb-wide"><span>Exact pickup address *</span><input id="pxAddr" maxlength="400" placeholder="House / building, street, landmark" value="' + esc(mine ? draft.pickupAddress || '' : '') + '" required></label>'
      + '<label class="mkt-field cb-wide"><span>Special requests (optional)</span><textarea id="pxNotes" rows="2" maxlength="1000">' + esc(mine ? draft.notes || '' : '') + '</textarea></label>'
      + '</div><p class="cb-err" id="pxErr" role="alert" hidden></p></div></form>'
      + '</div>'
      + '<aside class="cb-review-side"><section class="cb-card cb-sticky"><div class="cb-card-h"><h2>Fare summary</h2></div><div class="cb-card-b">'
      + '<div id="cbFare">' + tjFareRows(f) + '</div>'
      + '<p class="cb-err" id="cbBookErr" role="alert" hidden></p>'
      + '<button type="button" class="mkt-search-btn cb-pay-go" id="cbProceed">' + (signedIn() ? 'Book and continue to payment' : 'Sign in to book') + '</button>'
      + '<p class="cb-mini cb-center">' + ic.shield + ' You pay on the next step through our secure checkout.</p>'
      + '</div></section></aside></div>');

    let busy = false;
    const persist = () => saveDraft(Object.assign(readDraft(), { key: location.hash,
      customer: { name: $('#pxName').value.trim(), phone: $('#pxPhone').value.trim(), email: $('#pxEmail').value.trim() },
      pickupAddress: $('#pxAddr').value.trim(), notes: $('#pxNotes').value.trim() }));
    $$('#cbPax input, #cbPax textarea').forEach(i => { i.addEventListener('change', persist); i.addEventListener('input', () => { $('#pxErr').hidden = true; }); });

    $('#cbProceed').addEventListener('click', async () => {
      if (busy) return;
      if (!signedIn()) { persist(); openSignIn(); return; }
      const name = $('#pxName').value.trim(), phone = $('#pxPhone').value.replace(/[\s-]/g, ''), email = $('#pxEmail').value.trim(), addr = $('#pxAddr').value.trim();
      const errs2 = [];
      if (name.length < 2) errs2.push('Enter the lead passenger’s name.');
      if (!/^(\+?91)?[6-9]\d{9}$/.test(phone)) errs2.push('Enter a valid 10-digit Indian mobile number.');
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) errs2.push('Enter a valid email address.');
      if (addr.length < 5) errs2.push('Enter the exact pickup address.');
      const box = $('#pxErr');
      if (errs2.length) { box.innerHTML = errs2.map(esc).join('<br>'); box.hidden = false; box.scrollIntoView({ block: 'center', behavior: 'smooth' }); return; }
      box.hidden = true;
      persist();
      const payload = Object.assign(tjQuoteBody(c), {
        vendor_id: +vid, quotation_id: qid, quote_child_id: cid,
        contact_name: name, contact_phone: '+91' + phone.slice(-10), contact_email: email,
        pickup_address: addr, drop_address: null, notes: $('#pxNotes').value.trim() || null,
      });
      const sig = JSON.stringify(payload);
      const d = readDraft();
      const key = d.idemSig === sig && d.idem ? d.idem : newKey();
      saveDraft(Object.assign(d, { idem: key, idemSig: sig }));
      busy = true;
      const btn = $('#cbProceed'), err = $('#cbBookErr');
      btn.disabled = true; btn.textContent = 'Booking your cab…'; err.hidden = true;
      try {
        const b = await A.createTripjackCabBooking(Object.assign({ idempotency_key: key }, payload));
        try { sessionStorage.removeItem(DRAFT_KEY); } catch (e) { /* off */ }
        go('pay/' + encodeURIComponent(b.booking_ref));
      } catch (e) {
        if (e && e.status === 401) { openSignIn(); }
        err.textContent = errText(e, 'We could not create your booking. Please check the details and try again.');
        err.hidden = false;
        btn.disabled = false; btn.textContent = 'Book and continue to payment';
        busy = false;
      }
    });
  }

  /* ========================================================== 4. PAYMENT */
  function miniSummary(b) {
    return '<div class="cb-mini-sum"><b>' + esc(b.pickup.name) + (b.drop ? ' → ' + esc(b.drop.name) : '') + '</b>'
      + '<small>' + esc(tripLabel(b.trip_type)) + ' · ' + esc(fmtDate(b.pickup_at)) + ', ' + esc(fmtTime(b.pickup_at)) + '</small>'
      + '<small>' + esc(b.car.model_name) + ' · ' + esc(b.passengers) + ' pax</small></div>';
  }
  function needSignIn(what) {
    if (signedIn()) return false;
    page(hero('Sign in', 'Sign in to <em>continue</em>', '', true), signInCard(what));
    return true;
  }
  function viewPay(ref, q) {
    if (needSignIn('pay for this booking')) return;
    page(hero('Payment', 'Secure <em>payment</em>', '', true), steps(3) + loadingCard('Loading your booking…'));
    A.getCabBooking(ref).then(b => {
      if (b.status === 'cancelled') { go('bookings/' + encodeURIComponent(b.booking_ref)); return; }
      if (b.status !== 'pending') { go('done/' + encodeURIComponent(b.booking_ref)); return; }
      const captured = b.payment && b.payment.status === 'captured';
      const note = q.get('n');
      page(hero('Payment', 'Secure <em>payment</em>', '', true),
        steps(3)
        + (note === 'unconfirmed' ? '<div class="cb-alert cb-alert--warn" role="alert">' + ic.info + '<div><b>We have not received confirmation of your payment yet.</b><p>If money left your account, your booking confirms on its own as soon as the bank tells us — usually within minutes. You can check again below, or pay if you did not complete the payment.</p></div></div>' : '')
        + (captured ? '<div class="cb-alert cb-alert--info">' + ic.info + '<div><b>Your payment has been received and is being confirmed.</b><p>Booking ' + esc(b.booking_ref) + ' will show as confirmed shortly.</p></div></div>' : '')
        + '<div class="cb-review"><div class="cb-review-main"><section class="cb-card"><div class="cb-card-h"><h2>Pay for booking ' + esc(b.booking_ref) + '</h2></div><div class="cb-card-b">'
        + '<div class="cb-alert cb-alert--info">' + ic.shield + '<div><b>You will pay through our secure checkout.</b><p>Card, UPI or bank details are entered only on the secure checkout, never on this page. Your booking is confirmed only after the payment is verified with the bank.</p></div></div>'
        + '<p class="cb-err" id="cbPayErr" role="alert" hidden></p>'
        + '<div class="cb-paybtns">' + (captured ? '' : '<button type="button" class="mkt-search-btn" id="cbPayNow">Pay ' + inr(b.fare.total) + '</button>')
        + '<button type="button" class="cb-btn cb-btn--line" id="cbCheck">I have paid — check status</button>'
        + '<a class="cb-btn cb-btn--ghost" href="#/bookings/' + encodeURIComponent(b.booking_ref) + '">Pay later</a></div>'
        + '<p class="cb-mini">An unpaid booking is held for a short time only. If it lapses, search again to book.</p>'
        + '</div></section></div>'
        + '<aside class="cb-review-side"><section class="cb-card cb-sticky"><div class="cb-card-h"><h2>Booking ' + esc(b.booking_ref) + '</h2></div><div class="cb-card-b">'
        + miniSummary(b) + fareRows(b.fare) + '</div></section></aside></div>');
      const err = $('#cbPayErr');
      const show = m => { err.textContent = m; err.hidden = false; };
      const pay = $('#cbPayNow');
      if (pay) pay.addEventListener('click', () => {
        if (typeof BookingPay === 'undefined') { show('The payment screen could not be loaded. Please refresh and try again.'); return; }
        pay.disabled = true; err.hidden = true;
        BookingPay.open({
          ref: b.booking_ref, kind: 'cab', title: 'Cab ' + b.booking_ref,
          onUnavailable: m => { pay.disabled = false; show(m || 'Online payment is not available right now. Your booking is saved; please try again later.'); },
          onError: m => { pay.disabled = false; show(m || 'We could not open the secure checkout. Please try again.'); },
          onDone: async () => { await afterPayment(b.booking_ref); },
        }).finally(() => { if (pay && document.body.contains(pay)) pay.disabled = false; });
      });
      $('#cbCheck').addEventListener('click', async e => {
        const btn = e.currentTarget; btn.disabled = true; btn.textContent = 'Checking with the bank…';
        try { await A.reconcileCabBooking(b.booking_ref); } catch (x) { /* the read below still answers */ }
        await afterPayment(b.booking_ref);
      });
    }).catch(err => {
      page(hero('Payment', 'Secure <em>payment</em>', '', true), steps(3) + errorCard(errText(err, 'We could not load this booking.')));
    });
  }
  /* After the checkout closes: the SERVER's status decides where to go. */
  async function afterPayment(ref) {
    try {
      const b = await A.getCabBooking(ref);
      if (CONFIRMED.indexOf(b.status) !== -1) { go('done/' + encodeURIComponent(ref)); return; }
      if (b.status === 'cancelled') { go('bookings/' + encodeURIComponent(ref)); return; }
      go('pay/' + encodeURIComponent(ref), { n: 'unconfirmed' });
    } catch (e) { go('pay/' + encodeURIComponent(ref), { n: 'unconfirmed' }); }
  }

  /* ===================================================== 5. CONFIRMATION */
  function viewDone(ref) {
    if (needSignIn('see this booking')) return;
    page(hero('Booking', 'Your <em>booking</em>', '', true), steps(4) + loadingCard('Loading your booking…'));
    A.getCabBooking(ref).then(b => {
      if (b.status === 'pending') { go('pay/' + encodeURIComponent(b.booking_ref)); return; }
      if (CONFIRMED.indexOf(b.status) === -1) { go('bookings/' + encodeURIComponent(b.booking_ref)); return; }
      const first = String((b.contact && b.contact.name) || '').split(' ')[0];
      page(hero('Booking confirmed', 'You’re all set' + (first ? ', <em>' + esc(first) + '.</em>' : '.'), '', true),
        steps(4)
        + '<section class="cb-card cb-done"><div class="cb-done-head"><span class="cb-done-ic">' + ic.check + '</span><div>'
        + '<p class="mkt-eyebrow">Booking reference</p><h2 class="cb-ref">' + esc(b.booking_ref) + '</h2>'
        + '<p>Your ' + esc(tripLabel(b.trip_type).toLowerCase()) + ' cab is booked. Status: ' + statusBadge(b.status) + ' · Payment: <span class="cb-badge cb-badge--paid">' + esc(payLabel(b.payment)) + '</span></p></div>'
        + '<div class="cb-done-actions"><a class="mkt-search-btn cb-btn-a" href="#/bookings/' + encodeURIComponent(b.booking_ref) + '">View booking</a><button type="button" class="cb-btn cb-btn--line" onclick="window.print()">Print</button></div></div>'
        + '<div class="cb-done-grid">' + bookingSummaryBlocks(b) + '</div>'
        + (b.cancellation_policy ? '<p class="cb-note cb-note--ok">' + ic.shield + ' Cancellation: ' + esc(policyLine(b.cancellation_policy)) + '</p>' : '')
        + '<p class="cb-note cb-note--info">' + ic.info + ' Driver and vehicle details appear on your booking as soon as our team assigns them.</p>'
        + '<p class="cb-center"><a class="cb-link" href="#/">Book another cab</a></p></section>');
    }).catch(err => {
      page(hero('Booking', 'Your <em>booking</em>', '', true), errorCard(errText(err, 'We could not load this booking.')));
    });
  }

  function bookingSummaryBlocks(b) {
    const kv = (k, v) => '<div class="cb-kv"><span>' + k + '</span><b>' + v + '</b></div>';
    const pkg = pkgBy(b.rental_package_code);
    const f = b.fare || {};
    const ct = b.contact || {};
    return '<div class="cb-block"><h3>Journey</h3>'
      + kv('Trip type', esc(tripLabel(b.trip_type)))
      + kv('Pickup', esc(b.pickup.name))
      + kv('Pickup address', esc(b.pickup.address || '—'))
      + (b.drop ? kv('Drop', esc(b.drop.name)) : kv('Package', esc(pkg ? pkg.label : (b.rental_package_code || '—'))))
      + kv('Pickup time', esc(fmtDate(b.pickup_at)) + ', ' + esc(fmtTime(b.pickup_at)))
      + (b.return_date ? kv('Return', esc(fmtDate(b.return_date))) : '')
      + kv('Distance', esc(f.distance_km) + ' km' + (f.duration_min ? ' · ' + fmtDuration(f.duration_min) : ''))
      + '</div>'
      + '<div class="cb-block"><h3>Cab &amp; passenger</h3>'
      + kv('Cab', esc(b.car.model_name) + ' (' + esc(catLabel(b.car.category)) + ')')
      + kv('Seats', esc(b.car.seats))
      + kv('Passengers', esc(b.passengers))
      + (ct.name ? kv('Lead passenger', esc(ct.name)) : '')
      + (ct.phone ? kv('Mobile', esc(ct.phone)) : '')
      + (ct.email ? kv('Email', esc(ct.email)) : '')
      + (b.notes ? kv('Requests', esc(b.notes)) : '')
      + '</div>'
      + '<div class="cb-block"><h3>Payment</h3>' + fareRows(f)
      + kv('Payment status', '<span class="cb-badge cb-badge--' + (b.payment && b.payment.status === 'captured' ? 'paid' : 'wait') + '">' + esc(payLabel(b.payment)) + '</span>')
      + (b.payment && b.payment.paid_at ? kv('Paid on', esc(fmtDT(b.payment.paid_at))) : '')
      + '</div>';
  }

  /* ======================================================= 6. MY BOOKINGS */
  const BUCKETS = {
    upcoming: ['pending', 'confirmed', 'driver_assigned', 'on_trip'],
    completed: ['completed', 'no_show'],
    cancelled: ['cancelled'],
  };
  function viewBookings(q) {
    const heroHtml = hero('My cab bookings', 'My <em>cab bookings</em>', 'Track your rides, see your driver once assigned, and cancel if plans change.', true);
    if (!signedIn()) { page(heroHtml, signInCard('see your cab bookings')); return; }
    page(heroHtml, loadingCard('Loading your cab bookings…'));
    A.listCabBookings().then(mine => {
      const tab = BUCKETS[q.get('tab')] ? q.get('tab') : 'upcoming';
      const inTab = mine.filter(b => BUCKETS[tab].indexOf(b.status) !== -1)
        .sort((a, b) => tab === 'upcoming' ? (a.pickup_at < b.pickup_at ? -1 : 1) : (a.pickup_at < b.pickup_at ? 1 : -1));
      page(heroHtml,
        '<div class="cb-btabs" role="tablist" aria-label="Booking status">' + Object.keys(BUCKETS).map(k => {
          const n = mine.filter(b => BUCKETS[k].indexOf(b.status) !== -1).length;
          return '<a role="tab" aria-selected="' + (k === tab) + '" class="cb-btab' + (k === tab ? ' is-on' : '') + '" href="#/bookings?tab=' + k + '">' + k[0].toUpperCase() + k.slice(1) + ' <span>' + n + '</span></a>';
        }).join('') + '<a class="cb-btn cb-btn--line cb-btabs-new" href="#/">+ Book a cab</a></div>'
        + '<div class="cb-blist">' + (inTab.length ? inTab.map(bookingRow).join('')
          : '<div class="cb-empty"><b>No ' + tab + ' bookings.</b><p>' + (tab === 'upcoming' ? 'Plan your next ride — airport, outstation or by the hour.' : 'Bookings will show here.') + '</p><a class="cb-btn" href="#/">Search cabs</a></div>')
        + '</div>');
    }).catch(err => { page(heroHtml, err && err.status === 401 ? signInCard('see your cab bookings') : errorCard(errText(err, 'We could not load your cab bookings.'))); });
  }
  function bookingRow(b) {
    const pkg = pkgBy(b.rental_package_code);
    return '<a class="cb-brow" href="#/bookings/' + encodeURIComponent(b.booking_ref) + '">'
      + '<span class="cb-brow-img">' + carSvg(b.car.category, b.car.model_name) + '</span>'
      + '<span class="cb-brow-main"><b>' + esc(b.pickup.name) + (b.drop ? ' → ' + esc(b.drop.name) : ' · ' + esc(pkg ? pkg.label : '')) + '</b>'
      + '<small>' + esc(tripLabel(b.trip_type)) + ' · ' + esc(fmtDate(b.pickup_at)) + ', ' + esc(fmtTime(b.pickup_at)) + ' · ' + esc(b.car.model_name) + '</small>'
      + '<small class="cb-brow-ref">' + esc(b.booking_ref) + '</small></span>'
      + '<span class="cb-brow-side">' + statusBadge(b.status) + '<b>' + inr(b.fare.total) + '</b>'
      + (b.status === 'pending' ? '<small>' + esc(payLabel(b.payment)) + '</small>' : '')
      + '</span></a>';
  }

  function timeline(b) {
    const ev = b.timeline || [];
    const at = code => { const h = ev.filter(x => x.to_status === code).pop(); return h ? fmtDT(h.at) : (code === 'pending' ? fmtDT(b.created_at) : ''); };
    if (b.status === 'cancelled' || b.status === 'no_show') {
      const reached = TIMELINE.filter(code => code === 'pending' || ev.some(h => h.to_status === code));
      const steps2 = reached.concat([b.status]);
      return '<ol class="cb-track cb-track--' + steps2.length + '">' + steps2.map((code, i) => '<li class="' + (i === steps2.length - 1 ? 'is-end' : 'is-done') + '"><i>' + (i === steps2.length - 1 ? ic.x : ic.check) + '</i><b>' + esc(code === 'pending' ? 'Booked' : (STATUS[code] || [code])[0]) + '</b><small>' + esc(code === b.status ? fmtDT(b.cancelled_at) : at(code)) + '</small></li>').join('') + '</ol>';
    }
    const cur = TIMELINE.indexOf(b.status);
    const label = code => code === 'pending' ? (cur > 0 ? 'Booked' : 'Awaiting payment') : (STATUS[code] || [code])[0];
    return '<ol class="cb-track cb-track--5">' + TIMELINE.map((code, i) => '<li class="' + (i < cur ? 'is-done' : i === cur ? 'is-cur' : '') + '"><i>' + (i < cur || (i === cur && code === 'completed') ? ic.check : i + 1) + '</i><b>' + esc(label(code)) + '</b><small>' + esc(i <= cur ? at(code) : '') + '</small></li>').join('') + '</ol>';
  }
  const EVENT = { created: 'Booking created', payment_captured: 'Payment received', confirmed: 'Booking confirmed', driver_assigned: 'Driver assigned',
    driver_changed: 'Driver changed', driver_unassigned: 'Driver unassigned', status_changed: 'Status updated', cancelled: 'Booking cancelled' };
  const eventLabel = e => EVENT[e.event_type] || (e.to_status ? (STATUS[e.to_status] || [e.to_status])[0] : String(e.event_type || '').replace(/_/g, ' '));

  function viewBookingDetail(ref) {
    if (needSignIn('see this booking')) return;
    page(hero('Booking ' + ref, 'Your <em>cab booking</em>', '', true), loadingCard('Loading your booking…'));
    A.getCabBooking(ref).then(b => {
      const drv = b.driver, veh = b.vehicle;
      page(hero('Booking ' + b.booking_ref, esc(b.pickup.name) + (b.drop ? ' <em>→ ' + esc(b.drop.name) + '</em>' : ' <em>· ' + esc(tripLabel(b.trip_type)) + '</em>'), '', true),
        '<p class="cb-back"><a class="cb-link" href="#/bookings">← All my cab bookings</a></p>'
        + '<section class="cb-card"><div class="cb-card-h"><div><h2 class="cb-ref">' + esc(b.booking_ref) + '</h2><small class="cb-mini">Booked ' + esc(fmtDT(b.created_at)) + '</small></div>'
        + '<div class="cb-head-side">' + statusBadge(b.status) + '</div></div>'
        + '<div class="cb-card-b">' + timeline(b)
        + (b.status === 'pending' ? '<div class="cb-alert cb-alert--warn">' + ic.info + '<div><b>' + esc(payLabel(b.payment)) + '.</b><p>Complete the payment to confirm this booking.</p></div><a class="mkt-search-btn cb-btn-a" href="#/pay/' + encodeURIComponent(b.booking_ref) + '">Complete payment</a></div>' : '')
        + (b.status === 'cancelled' ? cancelBox(b) : '')
        + '<h3 class="cb-h3">Driver &amp; vehicle</h3>'
        + (drv ? '<div class="cb-drv"><span class="cb-drv-av">' + esc(String(drv.name || '').split(' ').map(w => w[0]).slice(0, 2).join('')) + '</span>'
          + '<div><b>' + esc(drv.name) + '</b>' + (drv.rating != null ? '<small>' + ic.star + ' ' + Number(drv.rating).toFixed(1) + '</small>' : '')
          + '<small>' + esc(b.car.model_name) + ' · ' + esc(catLabel(b.car.category)) + (veh && veh.colour ? ' · ' + esc(veh.colour) : '') + '</small>' + (veh ? '<span class="cb-plate">' + esc(veh.registration_no) + '</span>' : '') + '</div>'
          + (drv.phone ? '<a class="cb-btn cb-btn--line" href="tel:' + esc(String(drv.phone).replace(/\s/g, '')) + '">' + ic.phone + ' ' + esc(drv.phone) + '</a>' : '') + '</div>'
          : '<p class="cb-note cb-note--info">' + ic.info + (b.status === 'cancelled' || b.status === 'completed' || b.status === 'no_show' ? ' Driver details are shown only while a trip is upcoming or under way.' : ' Your driver and vehicle will be assigned by our operations team before pickup. Their name, phone and car number will appear here.') + '</p>')
        + '<div class="cb-done-grid">' + bookingSummaryBlocks(b) + '</div>'
        + (b.cancellation_policy ? '<p class="cb-note cb-note--ok">' + ic.shield + ' Cancellation policy for this booking: ' + esc(policyLine(b.cancellation_policy)) + '</p>' : '')
        + '<h3 class="cb-h3">Booking history</h3><ul class="cb-hist">' + (b.timeline || []).slice().reverse().map(h => '<li><b>' + esc(eventLabel(h)) + '</b> <span>' + esc(h.note || '') + '</span><small>' + esc(fmtDT(h.at)) + '</small></li>').join('') + '</ul>'
        + '<div class="cb-detail-actions">' + (b.can_cancel ? '<button type="button" class="cb-btn cb-btn--danger" id="cbCancel">Cancel booking</button>' : '')
        + '<button type="button" class="cb-btn cb-btn--line" onclick="window.print()">Print</button><a class="cb-btn cb-btn--ghost" href="tel:' + SUPPORT.replace(/\s/g, '') + '">' + ic.phone + ' Support</a></div>'
        + '</div></section>');
      const cb = $('#cbCancel');
      if (cb) cb.addEventListener('click', () => openCancel(b, cb));
    }).catch(err => {
      if (err && err.status === 404) return viewMissing(ref);
      page(hero('Booking ' + ref, 'Your <em>cab booking</em>', '', true), errorCard(errText(err, 'We could not load this booking.')));
    });
  }
  function cancelBox(b) {
    const c = b.cancellation || {};
    const r = b.refund || {};
    const who = { customer: 'you', admin: 'JackPots support', system: 'the system' }[c.by] || c.by || '—';
    const refundText = REFUND[r.code];
    return '<div class="cb-alert cb-alert--err">' + ic.x + '<div><b>Cancelled by ' + esc(who) + ' on ' + esc(fmtDT(c.at)) + '.</b>'
      + (c.reason ? '<p>Reason: ' + esc(c.reason) + '</p>' : '')
      + (refundText ? '<p>Refund: ' + (r.refund_amount != null ? '<b>' + inr(r.refund_amount) + '</b> · ' : '') + '<span class="cb-badge cb-badge--' + (r.code === 'refunded' ? 'green' : r.code === 'rejected' ? 'red' : 'amber') + '">' + esc(refundText) + '</span></p>'
        : '<p>No payment was taken, so there is nothing to refund.</p>')
      + '</div></div>';
  }

  function openCancel(b, trigger) {
    trigger.disabled = true;
    A.cabCancellationQuote(b.booking_ref).then(pol => {
      trigger.disabled = false;
      if (!pol.can_cancel) { toast('This booking can no longer be cancelled online. Please call support.'); render(); return; }
      const ov = document.createElement('div');
      ov.className = 'cb-modal-ov';
      ov.innerHTML = '<div class="cb-modal" role="dialog" aria-modal="true" aria-labelledby="cbCancelH"><div class="cb-modal-h"><h2 id="cbCancelH">Cancel booking ' + esc(b.booking_ref) + '?</h2><button type="button" class="cb-x" data-close aria-label="Close">×</button></div>'
        + '<div class="cb-modal-b"><p>' + esc(b.pickup.name) + (b.drop ? ' → ' + esc(b.drop.name) : '') + ' · ' + esc(fmtDate(b.pickup_at)) + ', ' + esc(fmtTime(b.pickup_at)) + '</p>'
        + (pol.paid ? '<div class="cb-kv"><span>Amount paid</span><b>' + inr(pol.paid) + '</b></div><div class="cb-kv"><span>Cancellation charge</span><b>' + inr(pol.charge) + '</b></div><div class="cb-kv cb-kv--total"><span>Refund</span><b>' + inr(pol.refund) + '</b></div><p class="cb-mini">' + esc(pol.rule) + '. The refund goes back to the original payment method once our team has processed it.</p>'
          : '<p class="cb-mini">No payment has been taken for this booking, so no refund is due.</p>')
        + '<label class="mkt-field"><span>Reason for cancelling</span><select id="cbReason"><option>Change of travel plans</option><option>Booked by mistake</option><option>Found another option</option><option>Pickup time changed</option><option>Other</option></select></label>'
        + '<p class="cb-err" id="cbCancelErr" role="alert" hidden></p>'
        + '</div><div class="cb-modal-f"><button type="button" class="cb-btn cb-btn--ghost" data-close>Keep booking</button><button type="button" class="cb-btn cb-btn--danger" id="cbDoCancel">Cancel booking</button></div></div>';
      document.body.appendChild(ov);
      const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
      const onKey = e => { if (e.key === 'Escape') close(); };
      document.addEventListener('keydown', onKey);
      ov.addEventListener('click', e => { if (e.target === ov || e.target.hasAttribute('data-close')) close(); });
      ov.querySelector('#cbReason').focus();
      ov.querySelector('#cbDoCancel').addEventListener('click', async e => {
        const btn = e.currentTarget; btn.disabled = true; btn.textContent = 'Cancelling…';
        try {
          await A.cancelCabBooking(b.booking_ref, ov.querySelector('#cbReason').value);
          close(); toast('Booking ' + b.booking_ref + ' has been cancelled.'); render();
        } catch (x) {
          const m = ov.querySelector('#cbCancelErr'); m.textContent = errText(x, 'This booking could not be cancelled.'); m.hidden = false;
          btn.disabled = false; btn.textContent = 'Cancel booking';
        }
      });
    }).catch(err => { trigger.disabled = false; toast(errText(err, 'We could not check the cancellation charge.')); });
  }

  function viewMissing(ref) {
    page(hero('Not found', 'We couldn’t find that booking', '', true),
      '<section class="cb-card"><div class="cb-card-b"><p>There is no cab booking <b>' + esc(ref) + '</b> on your account. If you booked while signed in to another account, sign in with that one.</p>'
      + '<p><a class="cb-btn" href="#/bookings">My cab bookings</a> <a class="cb-btn cb-btn--line" href="#/">Search cabs</a></p></div></section>');
  }

  /* ------------------------------------------------------------ render */
  let renderSeq = 0;
  function render() {
    const { parts, q } = parseHash();
    const v = parts[0] || '';
    const seq = ++renderSeq;
    const run = () => {
      if (seq !== renderSeq) return;
      try {
        /* A TripJack-sourced search carries p=tripjack (see tjCritToQuery) --
           set only by the homepage's own autocomplete panel, which already
           gated this on sign-in before ever linking here. Everything else
           (payment, done, bookings) is supplier-agnostic: a TripJack booking
           is a row in the same table the fleet path writes. */
        if (v === 'results' && q.get('p') === 'tripjack') viewTjResults(q);
        else if (v === 'results') viewResults(q);
        else if (v === 'review' && q.get('p') === 'tripjack') viewTjReview(q);
        else if (v === 'review') viewReview(q);
        else if (v === 'pay' && parts[1]) viewPay(decodeURIComponent(parts[1]), q);
        else if (v === 'done' && parts[1]) viewDone(decodeURIComponent(parts[1]));
        else if (v === 'bookings' && parts[1]) viewBookingDetail(decodeURIComponent(parts[1]));
        else if (v === 'bookings') viewBookings(q);
        else viewLanding(new URLSearchParams(location.search));
      } catch (err) {
        page('', '<div style="margin-top:40px">' + errorCard('Something went wrong showing this page.') + '</div>');
        if (window.console) console.error(err);
      }
    };
    if (OPTS) { run(); return; }
    root.innerHTML = '<div class="mkt-wrap" style="margin-top:40px">' + loadingCard('Loading cab booking…') + '</div>';
    loadBasics().then(run).catch(err => {
      if (seq !== renderSeq) return;
      page('', '<div style="margin-top:40px">' + errorCard(errText(err, 'Cab booking is not available right now.')) + '</div>');
    });
  }
  render();
})();
