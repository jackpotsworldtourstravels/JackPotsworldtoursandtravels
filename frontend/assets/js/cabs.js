/* Cab Booking — customer page (/cabs). FRONTEND-ONLY DEMO PHASE.
   ============================================================================
   Renders into #mktRoot on cabs.html, replacing the generic marketplace
   renderer on this page only. Every screen reads and writes window.CabStore
   (cab-data.js), which keeps the data in this browser's localStorage so the
   Admin Portal's Cab Management sees the same bookings.

   Screens (hash routes, so a refresh keeps you where you were):
     #/                     search (One Way · Round Trip · Local Rental · Airport Transfer)
     #/results?…            cab options, filters and sorting
     #/review?…&m=<model>   passenger details, coupon, fare breakdown
     #/pay/<ref>            DEMO payment (UPI / Card / Net Banking — simulated)
     #/done/<ref>           booking confirmation
     #/bookings             My Cab Bookings (upcoming / completed / cancelled)
     #/bookings/<ref>       booking detail, driver, timeline, cancellation

   No real payment credentials are ever asked for or collected. */
(function () {
  'use strict';

  const S = window.CabStore;
  const root = document.getElementById('mktRoot');
  if (!S || !root) return;

  /* ------------------------------------------------------------- helpers */
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const inr = n => '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN');
  const pad = n => String(n).padStart(2, '0');
  const todayStr = () => { const d = new Date(); return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); };
  const fmtDate = s => { const d = S.parseLocal(s); return d ? d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) : '—'; };
  const fmtTime = s => { const d = S.parseLocal(s); return d ? d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : ''; };
  const fmtDT = iso => { const d = new Date(iso); return isNaN(d) ? '—' : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' }); };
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

  /* A side-profile illustration per body style, in the model's own colour.
     These stand in for supplier vehicle photos until the backend phase. */
  function carSvg(body, color, label) {
    const c = color || '#0A1120';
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
      muv: { b: 'M10 61Q10 48 22 46L46 43L64 24Q68 20 78 20L166 20Q176 20 181 27L189 45Q194 47 194 57L194 66Q194 70 190 70L14 70Q10 70 10 66Z',
        w: ['M72 26L58 43L104 43L104 26Z', 'M110 26L110 43L146 43L146 26Z', 'M152 26L152 43L184 43L178 28Q176 26 172 26Z'], wh: [48, 156] },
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
  /* A new screen starts at the top AT ONCE. main.css sets
     `scroll-behavior: smooth` on <html>, which would otherwise animate the
     long trip back up from the bottom of the previous screen. Overriding the
     style inline is not enough (Chrome still animated); 'instant' is.
     Browsers too old to know 'instant' reject it, hence the plain fallback. */
  function jumpTop() {
    try { window.scrollTo({ top: 0, left: 0, behavior: 'instant' }); }
    catch (e) { window.scrollTo(0, 0); }
  }
  window.addEventListener('hashchange', () => { render(); jumpTop(); });
  /* Admin changes (in another tab) refresh the screens that show them. */
  S.onChange(() => {
    const v = parseHash().parts[0];
    if (v === 'bookings' || v === 'done') render();
  });

  /* Search criteria <-> URL params. */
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
  const LAST_KEY = 'jpw.cabs.lastSearch';
  const lastSearch = () => { try { return JSON.parse(sessionStorage.getItem(LAST_KEY)) || null; } catch (e) { return null; } };
  const saveLast = c => { try { sessionStorage.setItem(LAST_KEY, JSON.stringify(c)); } catch (e) { /* off */ } };

  function validate(c) {
    const errs = [];
    if (!S.location(c.pickup)) errs.push(c.tripType === 'airport' && c.dir === 'from' ? 'Choose the airport.' : 'Choose a pickup location from the list.');
    if (c.tripType !== 'rental' && !S.location(c.drop)) errs.push(c.tripType === 'airport' && c.dir === 'to' ? 'Choose the airport.' : 'Choose a drop location from the list.');
    if (c.pickup && c.drop && c.pickup === c.drop && c.tripType !== 'rental') errs.push('Pickup and drop cannot be the same place.');
    if (c.tripType === 'airport') {
      const a = S.location(c.pickup), b = S.location(c.drop);
      if (a && b && a.kind !== 'airport' && b.kind !== 'airport') errs.push('An airport transfer must start or end at an airport.');
    }
    const at = S.parseLocal(c.pickupAt);
    if (!at || isNaN(at)) errs.push('Choose a pickup date and time.');
    else if (at.getTime() < Date.now() + 60 * 60000) errs.push('Pickup must be at least 1 hour from now.');
    if (c.tripType === 'round') {
      if (!c.returnDate) errs.push('Choose a return date.');
      else if (at && S.parseLocal(c.returnDate) < S.parseLocal(c.pickupAt.slice(0, 10))) errs.push('Return date cannot be before the pickup date.');
      else if (at && (S.parseLocal(c.returnDate) - S.parseLocal(c.pickupAt.slice(0, 10))) / 86400000 > 14) errs.push('Round trips can be booked for up to 15 days.');
    }
    if (!(c.passengers >= 1 && c.passengers <= 7)) errs.push('Passengers must be between 1 and 7.');
    return errs;
  }

  /* ------------------------------------------------------- shared chrome */
  const demoBanner = (extra) => '<div class="mkt-preview-alert cb-demo" role="note">' + ic.info
    + '<div><strong>Demo booking mode</strong><p>Cab booking is in its frontend preview. Fares, cars and drivers are sample data, payment is simulated '
    + 'and no money is charged. Your demo bookings are saved in this browser only (same browser and website address), so they will not appear on another device or browser.'
    + (extra || '') + '</p></div></div>';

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

  /* ---------------------------------------------------- the search form */
  function locField(name, label, icon, locId, placeholder, kind) {
    const l = S.location(locId);
    return '<div class="mkt-field cb-ac" data-ac="' + name + '"' + (kind ? ' data-kind="' + kind + '"' : '') + '>'
      + '<span id="cb-' + name + '-l">' + esc(label) + '</span>'
      + '<div class="cb-inp">' + ic[icon] + '<input type="text" id="cb-' + name + '" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="cb-' + name + '-list" aria-labelledby="cb-' + name + '-l"'
      + ' placeholder="' + esc(placeholder) + '" value="' + esc(l ? l.name : '') + '" data-id="' + esc(l ? l.id : '') + '" autocomplete="off"></div>'
      + '<ul class="cb-ac-list" id="cb-' + name + '-list" role="listbox" hidden></ul></div>';
  }
  function airportSelect(name, locId) {
    const airports = S.LOCATIONS.filter(l => l.kind === 'airport');
    return '<label class="mkt-field"><span>Airport</span><div class="cb-inp">' + ic.plane + '<select id="cb-' + name + '">'
      + '<option value="">Choose airport</option>' + airports.map(a => '<option value="' + a.id + '"' + (a.id === locId ? ' selected' : '') + '>' + esc(a.name) + '</option>').join('')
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
        + S.RENTAL_PACKAGES.map(p => '<option value="' + p.id + '"' + (p.id === c.rentalPkg ? ' selected' : '') + '>' + esc(p.label) + '</option>').join('') + '</select></div></label>';
    } else {
      const fromAirport = c.dir !== 'to';
      const airportId = fromAirport ? c.pickup : c.drop;
      const otherId = fromAirport ? c.drop : c.pickup;
      fields += '<div class="mkt-field cb-dir"><span>Transfer</span><div class="cb-seg" role="radiogroup" aria-label="Transfer direction">'
        + '<button type="button" role="radio" aria-checked="' + fromAirport + '" data-dir="from" class="' + (fromAirport ? 'is-on' : '') + '">From airport</button>'
        + '<button type="button" role="radio" aria-checked="' + !fromAirport + '" data-dir="to" class="' + (!fromAirport ? 'is-on' : '') + '">To airport</button></div></div>'
        + airportSelect('airport', S.location(airportId) && S.location(airportId).kind === 'airport' ? airportId : '')
        + locField('place', fromAirport ? 'Drop location' : 'Pickup location', fromAirport ? 'flag' : 'pin', otherId && S.location(otherId) && S.location(otherId).kind !== 'airport' ? otherId : '', 'Area, hotel or landmark');
    }
    fields += '<label class="mkt-field"><span>Pickup date</span><input type="date" id="cb-date" min="' + todayStr() + '" value="' + esc(date) + '"></label>'
      + '<label class="mkt-field"><span>Pickup time</span><input type="time" id="cb-time" step="900" value="' + esc(time) + '"></label>';
    if (t === 'round') fields += '<label class="mkt-field"><span>Return date</span><input type="date" id="cb-ret" min="' + esc(date || todayStr()) + '" value="' + esc(c.returnDate) + '"></label>';
    fields += '<label class="mkt-field"><span>Passengers</span><div class="cb-inp">' + ic.seat + '<select id="cb-pax">'
      + [1, 2, 3, 4, 5, 6, 7].map(n => '<option value="' + n + '"' + (n === +c.passengers ? ' selected' : '') + '>' + n + (n === 1 ? ' passenger' : ' passengers') + '</option>').join('') + '</select></div></label>';

    return '<form class="mkt-search-card cb-search' + (o.compact ? ' cb-search--compact' : '') + '" id="cbSearch" novalidate autocomplete="off">'
      + '<div class="cb-trips" role="tablist" aria-label="Trip type">'
      + S.TRIP_TYPES.map(tt => '<button type="button" role="tab" aria-selected="' + (tt.id === t) + '" class="cb-trip' + (tt.id === t ? ' is-on' : '') + '" data-trip="' + tt.id + '">' + esc(tt.label) + '</button>').join('')
      + '</div>'
      + '<div class="cb-grid cb-grid--' + t + '">' + fields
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

  /* Location autocomplete over the predefined sample locations. */
  function bindAutocomplete(wrap) {
    const input = wrap.querySelector('input'), list = wrap.querySelector('.cb-ac-list');
    let items = [], at = -1;
    const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); at = -1; };
    const kindTag = k => ({ airport: 'Airport', station: 'Station', landmark: 'Landmark', city: 'City', area: 'Area' }[k] || '');
    const paint = () => {
      const q = input.value;
      items = S.searchLocations(q, { limit: 8, kind: wrap.dataset.kind || null }).filter(l => wrap.dataset.ac !== 'place' || l.kind !== 'airport');
      if (!items.length) { list.innerHTML = '<li class="cb-ac-empty">No matching location. Try a city such as Hyderabad, Vijayawada or Tirupati.</li>'; }
      else list.innerHTML = items.map((l, i) => {
        const hl = q ? esc(l.name).replace(new RegExp('(' + q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'i'), '<mark>$1</mark>') : esc(l.name);
        return '<li role="option" id="' + input.id + '-o' + i + '" class="cb-ac-opt' + (i === at ? ' is-on' : '') + '" data-i="' + i + '" aria-selected="' + (i === at) + '">'
          + '<span class="cb-ac-ic">' + (l.kind === 'airport' ? ic.plane : ic.pin) + '</span><span><b>' + hl + '</b><small>' + esc(l.sub) + '</small></span>'
          + '<em>' + kindTag(l.kind) + '</em></li>';
      }).join('');
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
    };
    const pick = i => { const l = items[i]; if (!l) return; input.value = l.name; input.dataset.id = l.id; close(); input.dispatchEvent(new Event('change')); };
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
      /* Typed an exact name without picking? Accept it. */
      if (!input.dataset.id && input.value) { const m = S.searchLocations(input.value, { limit: 1 })[0]; if (m && m.name.toLowerCase() === input.value.trim().toLowerCase()) { input.dataset.id = m.id; input.value = m.name; } }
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
        const a = S.location(crit.pickup), d = S.location(crit.drop);
        if (!(a && a.kind === 'airport') && !(d && d.kind === 'airport')) { crit.dir = 'from'; crit.pickup = 'hyd-rgia'; crit.drop = d && d.kind !== 'airport' ? d.id : (a && a.kind !== 'airport' ? a.id : ''); }
      }
      if (crit.tripType === 'round' && !crit.returnDate && crit.pickupAt) crit.returnDate = crit.pickupAt.slice(0, 10);
      rerender();
      const first = form.parentNode.querySelector('.cb-trip.is-on'); if (first) first.focus();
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
    if (last && S.parseLocal(last.pickupAt) > new Date(Date.now() + 3600000)) return last;
    const d = new Date(); d.setDate(d.getDate() + 1);
    const date = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
    return Object.assign({ tripType: 'oneway', pickup: 'hyd-city', drop: '', pickupAt: date + 'T07:00', returnDate: '', rentalPkg: '8h80', passengers: 2, dir: 'from' }, last ? { tripType: last.tripType, pickup: last.pickup, drop: last.drop, passengers: last.passengers, rentalPkg: last.rentalPkg, dir: last.dir } : {});
  }

  /* ========================================================== 1. LANDING */
  function viewLanding(q) {
    const c = defaultCrit();
    if (q.get('t') && S.tripType(q.get('t'))) c.tripType = q.get('t');
    const mine = S.listBookings().filter(b => b.mine);
    const upcoming = mine.filter(b => ['pending', 'confirmed', 'driver_assigned', 'on_trip'].indexOf(b.status) !== -1).length;
    const P = S.getPricing();
    root.innerHTML = hero('Cabs · Telangana & Andhra Pradesh', 'Outstation cabs, airport rides <em>and hourly rentals.</em>',
      'One-way and round trips, local rentals by the hour and airport transfers — with verified drivers and an all-inclusive fare shown before you book.')
      + '<div class="mkt-wrap">' + searchForm(c)
      + '<div class="cb-quick"><a class="cb-mine" href="#/bookings">' + ic.list + '<span><b>My cab bookings</b><small>' + (mine.length ? mine.length + ' booking' + (mine.length === 1 ? '' : 's') + (upcoming ? ' · ' + upcoming + ' upcoming' : '') : 'Track, change or cancel a ride') + '</small></span></a>'
      + '<span class="cb-quick-note">' + ic.shield + ' Free cancellation up to ' + P.cancellation.freeHours + ' hours before pickup</span></div>'
      + demoBanner()
      + '<section class="cb-section" aria-labelledby="cbRoutesH"><p class="mkt-eyebrow">Popular routes</p><h2 class="cb-h2" id="cbRoutesH">Where travellers are going</h2><div class="cb-routes">'
      + S.POPULAR_ROUTES.map(([a, b]) => {
        const A = S.location(a), B = S.location(b);
        const d = S.distance(a, b);
        const fare = S.priceFor(S.model('dzire'), { tripType: A.kind === 'airport' || B.kind === 'airport' ? 'airport' : 'oneway', pickup: a, drop: b, pickupAt: c.pickupAt || todayStr() + 'T09:00', passengers: 2 }).total;
        const t = A.kind === 'airport' || B.kind === 'airport' ? 'airport' : 'oneway';
        return '<button type="button" class="cb-route" data-from="' + a + '" data-to="' + b + '" data-t="' + t + '"><span class="cb-route-top"><b>' + esc(A.name.replace(/ \(.*\)/, '')) + '</b><i>→</i><b>' + esc(B.name.replace(/ \(.*\)/, '')) + '</b></span>'
          + '<small>' + d.km + ' km · ' + S.fmtDuration(d.mins) + '</small><span class="cb-route-fare">Sedan from <b>' + inr(fare) + '</b></span></button>';
      }).join('') + '</div></section>'
      + '<section class="cb-section" aria-labelledby="cbFleetH"><p class="mkt-eyebrow">Our fleet</p><h2 class="cb-h2" id="cbFleetH">Pick the car that fits the trip</h2><div class="cb-fleet">'
      + S.CATEGORIES.map(cat => {
        const m = S.MODELS.find(x => x.category === cat.id && x.ac);
        const pc = P.categories[cat.id];
        return '<div class="cb-fleet-card">' + carSvg(m.body, m.color, m.name) + '<b>' + esc(cat.label) + '</b><small>' + esc(cat.blurb) + '</small><span>' + esc(m.name) + ' or similar</span><em>From ₹' + pc.perKm + '/km</em></div>';
      }).join('') + '</div></section>'
      + '<section class="cb-section cb-why" aria-label="Why book with us">'
      + [[ic.shield, 'Verified drivers', 'Licensed, background-checked chauffeurs with years on Telangana and AP roads.'],
        [ic.tag, 'All-inclusive fares', 'Tolls, state tax and driver allowance shown up front — no surprises at drop.'],
        [ic.clock, 'On-time pickups', 'Driver and car details are shared before your trip, with live support.'],
        [ic.phone, '24/7 support', 'Call ' + SUPPORT + ' any time, day or night.']]
        .map(w => '<div><span class="cb-why-ic">' + w[0] + '</span><b>' + w[1] + '</b><small>' + w[2] + '</small></div>').join('')
      + '</section></div>';
    bindSearch(c, next => go('results', critToQuery(next)));
    $$('.cb-route').forEach(b => b.addEventListener('click', () => {
      const d = new Date(); d.setDate(d.getDate() + 1);
      const at = (c.pickupAt && S.parseLocal(c.pickupAt) > new Date(Date.now() + 3600000)) ? c.pickupAt : d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T07:00';
      const next = { tripType: b.dataset.t, pickup: b.dataset.from, drop: b.dataset.to, pickupAt: at, passengers: c.passengers || 2, rentalPkg: '8h80', returnDate: '', dir: S.location(b.dataset.from).kind === 'airport' ? 'from' : 'to' };
      saveLast(next);
      go('results', critToQuery(next));
    }));
  }

  /* ========================================================== 2. RESULTS */
  const resultState = { cats: [], seats: 0, ac: 'any', maxPrice: 0, sort: 'price_asc', open: null };
  function tripLine(c) {
    const A = S.location(c.pickup), B = S.location(c.drop);
    const pkg = S.RENTAL_PACKAGES.find(p => p.id === c.rentalPkg);
    const route = c.tripType === 'rental' ? esc(A ? A.name : '') + ' <i class="cb-dash"></i> <span class="cb-pill">' + esc(pkg ? pkg.label : '') + '</span>'
      : esc(A ? A.name : '') + ' <i class="cb-dash"></i> ' + esc(B ? B.name : '');
    return route;
  }
  function viewResults(q) {
    const c = critFromQuery(q);
    const errs = validate(c);
    if (errs.length) {
      root.innerHTML = hero('Search', 'Let’s fix your search', '', true) + '<div class="mkt-wrap">' + searchForm(c) + '<p class="cb-err">' + errs.map(esc).join('<br>') + '</p></div>';
      bindSearch(c, next => go('results', critToQuery(next)));
      return;
    }
    saveLast(c);
    const all = S.quote(c);
    const prices = all.map(x => x.fare.total);
    const lo = Math.min.apply(null, prices), hi = Math.max.apply(null, prices);
    if (!resultState.maxPrice || resultState.maxPrice < lo || resultState._key !== location.hash) { resultState.maxPrice = hi; resultState._key = location.hash; }
    const first = all[0];
    const tt = S.tripType(c.tripType);
    const meta = [tt.label, fmtDate(c.pickupAt) + ', ' + fmtTime(c.pickupAt)];
    if (c.tripType === 'round') meta.push('Return ' + fmtDate(c.returnDate));
    meta.push(c.passengers + (c.passengers === 1 ? ' passenger' : ' passengers'));
    root.innerHTML = hero(tt.label, tripLine(c).replace(/<i class="cb-dash"><\/i>/, '→').replace(/<[^>]+>/g, ''), '', true)
      + '<div class="mkt-wrap">' + steps(1)
      + '<div class="cb-modbar"><div class="cb-modbar-trip"><b>' + tripLine(c) + '</b><small>' + meta.map(esc).join(' · ') + '</small></div>'
      + '<button type="button" class="cb-btn cb-btn--line" id="cbModify" aria-expanded="false">Modify search</button></div>'
      + '<div id="cbModifyBox" hidden>' + searchForm(c, { compact: true }) + '</div>'
      + '<div class="cb-res">'
      + '<aside class="cb-filters" aria-label="Filters"><div class="cb-fh"><h2>Filters</h2><button type="button" class="cb-link" id="cbClear">Clear all</button></div>'
      + '<fieldset class="cb-fg"><legend>Cab category</legend>' + S.CATEGORIES.map(cat => {
        const n = all.filter(x => x.model.category === cat.id).length;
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
      + '<div class="cb-tripstrip"><span>' + ic.road + ' <b>' + first.fare.distanceKm + ' km</b> ' + (c.tripType === 'rental' ? 'included' : 'estimated' + (c.tripType === 'round' ? ' each way' : '')) + '</span>'
      + '<span>' + ic.clock + ' <b>' + S.fmtDuration(first.fare.durationMin) + '</b> ' + (c.tripType === 'rental' ? 'package' : 'approx. drive') + '</span>'
      + (c.tripType === 'round' ? '<span>' + ic.info + ' <b>' + first.fare.days + ' day' + (first.fare.days > 1 ? 's' : '') + '</b> · billed ' + first.fare.billableKm + ' km</span>' : '')
      + '<span class="cb-tripstrip-note">Distances are estimates from sample data.</span></div>'
      + '<div class="cb-sortbar"><span id="cbCount" aria-live="polite"></span><label>Sort by <select id="cbSort">'
      + [['price_asc', 'Price: low to high'], ['price_desc', 'Price: high to low'], ['seats_desc', 'Seats: most first'], ['rating_desc', 'Rating: highest first']].map(o => '<option value="' + o[0] + '"' + (resultState.sort === o[0] ? ' selected' : '') + '>' + o[1] + '</option>').join('')
      + '</select></label><button type="button" class="cb-btn cb-btn--line cb-filter-toggle" id="cbFilterToggle">Filters</button></div>'
      + '<div id="cbCards"></div></section></div></div>';

    const paintCards = () => {
      let list = all.filter(x => (!resultState.cats.length || resultState.cats.indexOf(x.model.category) !== -1)
        && x.model.seats >= resultState.seats
        && (resultState.ac === 'any' || (resultState.ac === 'ac') === x.model.ac)
        && x.fare.total <= resultState.maxPrice);
      const sorters = { price_asc: (a, b) => a.fare.total - b.fare.total, price_desc: (a, b) => b.fare.total - a.fare.total,
        seats_desc: (a, b) => b.model.seats - a.model.seats || a.fare.total - b.fare.total, rating_desc: (a, b) => b.model.rating - a.model.rating };
      list = list.slice().sort(sorters[resultState.sort]);
      $('#cbCount').textContent = list.length + ' of ' + all.length + ' cabs';
      $('#cbCards').innerHTML = list.length ? list.map(x => cabCard(x, c)).join('')
        : '<div class="cb-empty"><b>No cabs match these filters.</b><p>Try another category, fewer seats or a higher maximum fare.</p><button type="button" class="cb-btn" id="cbClear2">Clear filters</button></div>';
      const cl2 = $('#cbClear2'); if (cl2) cl2.addEventListener('click', clearAll);
      $$('[data-details]').forEach(b => b.addEventListener('click', () => {
        resultState.open = resultState.open === b.dataset.details ? null : b.dataset.details;
        paintCards();
        const card = $('[data-card="' + b.dataset.details + '"]'); if (card && resultState.open) card.querySelector('.cb-details').focus();
      }));
      $$('[data-select]').forEach(b => b.addEventListener('click', () => go('review', Object.assign(critToQuery(c), { m: b.dataset.select }))));
    };
    const clearAll = () => { resultState.cats = []; resultState.seats = 0; resultState.ac = 'any'; resultState.maxPrice = hi; viewResults(q); };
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

  function cabCard(x, c) {
    const m = x.model, f = x.fare, open = resultState.open === m.id;
    const cat = S.category(m.category);
    const P = S.getPricing().cancellation;
    return '<article class="cb-cab' + (open ? ' is-open' : '') + '" data-card="' + m.id + '">'
      + '<div class="cb-cab-main"><div class="cb-cab-img">' + carSvg(m.body, m.color, m.name) + '<span class="cb-cat cb-cat--' + m.category + '">' + esc(cat.label) + '</span></div>'
      + '<div class="cb-cab-info"><h3>' + esc(m.name) + ' <small>' + (m.exact ? 'Exact model' : 'or similar') + '</small></h3>'
      + '<div class="cb-specs"><span>' + ic.seat + m.seats + ' seats</span><span>' + ic.bag + m.luggage + ' bag' + (m.luggage > 1 ? 's' : '') + '</span>'
      + '<span class="' + (m.ac ? '' : 'cb-nonac') + '">' + ic.snow + (m.ac ? 'AC' : 'Non-AC') + '</span><span>' + ic.fuel + esc(m.fuel) + '</span>'
      + '<span class="cb-rate">' + ic.star + m.rating.toFixed(1) + '</span></div>'
      + '<ul class="cb-incl">' + x.inc.slice(0, 3).map(t => '<li>' + ic.check + esc(t) + '</li>').join('') + '</ul></div>'
      + '<div class="cb-cab-price"><small>' + f.distanceKm + ' km · ' + S.fmtDuration(f.durationMin) + '</small><b>' + inr(f.total) + '</b><small>incl. tolls, allowance &amp; GST</small>'
      + '<button type="button" class="mkt-search-btn cb-select" data-select="' + m.id + '">Select cab</button>'
      + '<button type="button" class="cb-link" data-details="' + m.id + '" aria-expanded="' + open + '" aria-controls="cbd-' + m.id + '">' + (open ? 'Hide details' : 'View details') + '</button></div></div>'
      + (open ? '<div class="cb-details" id="cbd-' + m.id + '" tabindex="-1"><div><h4>Fare breakup</h4>' + fareRows(f, true) + '</div>'
        + '<div><h4>Included</h4><ul class="cb-li">' + x.inc.map(t => '<li class="ok">' + ic.check + esc(t) + '</li>').join('') + '</ul></div>'
        + '<div><h4>Not included</h4><ul class="cb-li">' + x.exc.map(t => '<li class="no">' + ic.x + esc(t) + '</li>').join('') + '</ul>'
        + '<h4>Cancellation</h4><p class="cb-mini">Free up to ' + P.freeHours + ' hours before pickup, ' + P.partialPct + '% charge up to ' + P.noRefundHours + ' hours before, no refund after that.</p></div></div>' : '')
      + '</article>';
  }

  function fareRows(f, compact) {
    const row = (k, v, cls) => '<div class="cb-kv' + (cls ? ' ' + cls : '') + '"><span>' + k + '</span><b>' + v + '</b></div>';
    let h = row('Base fare', inr(f.baseFare))
      + row((f.rentalPkg ? 'Package km' : 'Distance') + ' (' + f.billableKm + ' km × ₹' + f.perKm + ')', inr(f.kmCharge));
    if (f.driverAllowance) h += row('Driver allowance' + (f.days > 1 ? ' (' + f.days + ' days)' : ''), inr(f.driverAllowance));
    if (f.nightCharge) h += row('Night charges', inr(f.nightCharge));
    if (f.tollCharge) h += row('Tolls &amp; state tax (est.)', inr(f.tollCharge));
    if (f.airportFee) h += row('Airport entry &amp; parking', inr(f.airportFee));
    h += row('GST (' + f.gstPct + '%)', inr(f.gst));
    if (f.discount) h += row('Coupon ' + esc(f.couponCode), '− ' + inr(f.discount), 'cb-kv--save');
    h += row(compact ? 'Total' : 'Total payable', inr(f.total), 'cb-kv--total');
    return h;
  }

  /* =========================================================== 3. REVIEW */
  const DRAFT_KEY = 'jpw.cabs.draft';
  const readDraft = () => { try { return JSON.parse(sessionStorage.getItem(DRAFT_KEY)) || {}; } catch (e) { return {}; } };
  const saveDraft = d => { try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify(d)); } catch (e) { /* off */ } };

  function viewReview(q) {
    const c = critFromQuery(q);
    const model = S.model(q.get('m'));
    const errs = validate(c);
    if (!model || errs.length || model.seats < c.passengers) { go('results', critToQuery(c)); return; }
    const base = S.priceFor(model, c);
    const { inc, exc } = S.inclusions(model, c, base);
    const draft = readDraft();
    const auth = (typeof getStoredAuth === 'function') ? getStoredAuth() : {};
    const cust = draft.customer || { name: auth && auth.name && auth.access ? auth.name : '', phone: '', email: '' };
    let coupon = draft.coupon || '';
    const A = S.location(c.pickup), B = S.location(c.drop);
    const pkg = S.RENTAL_PACKAGES.find(p => p.id === c.rentalPkg);
    const P = S.getPricing().cancellation;
    const freeUntil = new Date(S.parseLocal(c.pickupAt).getTime() - P.freeHours * 3600000);

    root.innerHTML = hero('Review booking', 'Review and <em>confirm your cab</em>', '', true)
      + '<div class="mkt-wrap">' + steps(2)
      + '<div class="cb-review"><div class="cb-review-main">'
      + '<section class="cb-card"><div class="cb-card-h"><h2>Trip summary</h2><a class="cb-link" href="#/results?' + new URLSearchParams(critToQuery(c)) + '">Change cab</a></div>'
      + '<div class="cb-card-b"><div class="cb-trip-sum"><div><small>Pickup</small><b>' + esc(A.name) + '</b><span>' + esc(A.sub) + '</span><span class="cb-when">' + esc(fmtDate(c.pickupAt)) + ' · ' + esc(fmtTime(c.pickupAt)) + '</span></div>'
      + '<div class="cb-trip-mid"><span>' + esc(S.tripType(c.tripType).label) + '</span><i></i><span>' + (pkg && c.tripType === 'rental' ? esc(pkg.label) : base.distanceKm + ' km · ' + S.fmtDuration(base.durationMin)) + '</span></div>'
      + '<div>' + (c.tripType === 'rental' ? '<small>Package</small><b>' + esc(pkg.label) + '</b><span>Within ' + esc(A.sub.split(',')[0]) + '</span>'
        : '<small>Drop</small><b>' + esc(B.name) + '</b><span>' + esc(B.sub) + '</span>' + (c.tripType === 'round' ? '<span class="cb-when">Return ' + esc(fmtDate(c.returnDate)) + '</span>' : ''))
      + '</div></div>'
      + '<div class="cb-sel-cab">' + carSvg(model.body, model.color, model.name) + '<div><b>' + esc(model.name) + '</b> <small>' + (model.exact ? 'Exact model' : 'or similar') + ' · ' + esc(S.category(model.category).label) + '</small>'
      + '<div class="cb-specs"><span>' + ic.seat + model.seats + ' seats</span><span>' + ic.bag + model.luggage + ' bags</span><span>' + ic.snow + (model.ac ? 'AC' : 'Non-AC') + '</span><span>' + ic.fuel + esc(model.fuel) + '</span><span>' + ic.seat + c.passengers + ' travelling</span></div></div></div>'
      + '<p class="cb-note cb-note--ok">' + ic.shield + ' Free cancellation until ' + esc(fmtDT(freeUntil.toISOString())) + '</p>'
      + '<p class="cb-note cb-note--info">' + ic.info + ' Driver and vehicle details are shared once our operations team assigns them, before your pickup.</p></div></section>'
      + '<section class="cb-card"><div class="cb-card-h"><h2>Inclusions &amp; exclusions</h2></div><div class="cb-card-b cb-two">'
      + '<ul class="cb-li">' + inc.map(t => '<li class="ok">' + ic.check + esc(t) + '</li>').join('') + '</ul>'
      + '<ul class="cb-li">' + exc.map(t => '<li class="no">' + ic.x + esc(t) + '</li>').join('') + '</ul></div></section>'
      + '<form class="cb-card" id="cbPax" novalidate><div class="cb-card-h"><h2>Passenger &amp; contact details</h2></div><div class="cb-card-b">'
      + '<div class="cb-form-grid">'
      + '<label class="mkt-field"><span>Lead passenger name *</span><input id="pxName" autocomplete="name" value="' + esc(cust.name) + '" required></label>'
      + '<label class="mkt-field"><span>Mobile number *</span><input id="pxPhone" type="tel" inputmode="tel" autocomplete="tel" placeholder="10-digit mobile" value="' + esc(cust.phone) + '" required></label>'
      + '<label class="mkt-field"><span>Email *</span><input id="pxEmail" type="email" autocomplete="email" value="' + esc(cust.email) + '" required></label>'
      + '<label class="mkt-field"><span>Passengers</span><input value="' + c.passengers + (c.passengers === 1 ? ' passenger' : ' passengers') + '" disabled></label>'
      + '<label class="mkt-field cb-wide"><span>Exact pickup address *</span><input id="pxAddr" placeholder="House / building, street, landmark" value="' + esc(draft.pickupAddress && draft.key === location.hash ? draft.pickupAddress : '') + '" required></label>'
      + '<label class="mkt-field cb-wide"><span>Special requests (optional)</span><textarea id="pxNotes" rows="2" placeholder="Child seat, extra luggage, flight number…">' + esc(draft.key === location.hash ? draft.notes || '' : '') + '</textarea></label>'
      + '</div><p class="cb-err" id="pxErr" role="alert" hidden></p><p class="cb-mini">Your booking confirmation and driver details will be sent to this mobile and email (in this demo, nothing is actually sent).</p></div></form>'
      + '</div>'
      + '<aside class="cb-review-side"><section class="cb-card cb-sticky"><div class="cb-card-h"><h2>Fare summary</h2></div><div class="cb-card-b">'
      + '<div class="cb-coupon"><label class="mkt-field"><span>Coupon code</span><div class="cb-coupon-row"><input id="cpCode" placeholder="Enter code" value="' + esc(coupon) + '" autocapitalize="characters"><button type="button" class="cb-btn cb-btn--line" id="cpApply">Apply</button></div></label>'
      + '<p class="cb-cp-msg" id="cpMsg" role="status"></p>'
      + '<div class="cb-cp-list">' + S.COUPONS.map(cp => '<button type="button" class="cb-cp" data-code="' + cp.code + '"><b>' + cp.code + '</b><small>' + esc(cp.desc) + '</small></button>').join('') + '</div></div>'
      + '<div id="cbFare"></div>'
      + '<button type="button" class="mkt-search-btn cb-pay-go" id="cbProceed">Proceed to payment</button>'
      + '<p class="cb-mini cb-center">' + ic.info + ' Demo payment — no money is charged.</p>'
      + '</div></section></aside></div></div>';

    let applied = null;
    const paint = () => {
      const r = S.withCoupon(base, coupon, c.tripType);
      applied = r.result && r.result.ok ? r.fare : null;
      $('#cbFare').innerHTML = fareRows(r.fare);
      const msg = $('#cpMsg');
      msg.textContent = r.result ? r.result.msg : '';
      msg.className = 'cb-cp-msg' + (r.result ? (r.result.ok ? ' is-ok' : ' is-err') : '');
      $$('.cb-cp').forEach(b => b.classList.toggle('is-on', !!applied && b.dataset.code === applied.couponCode));
      $('#cpApply').textContent = applied ? 'Remove' : 'Apply';
      return r.fare;
    };
    const persist = () => saveDraft({ key: location.hash, coupon, customer: { name: $('#pxName').value.trim(), phone: $('#pxPhone').value.trim(), email: $('#pxEmail').value.trim() },
      pickupAddress: $('#pxAddr').value.trim(), notes: $('#pxNotes').value.trim() });
    $('#cpApply').addEventListener('click', () => {
      if (applied) { coupon = ''; $('#cpCode').value = ''; } else coupon = $('#cpCode').value.trim().toUpperCase();
      paint(); persist();
    });
    $('#cpCode').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('#cpApply').click(); } });
    $$('.cb-cp').forEach(b => b.addEventListener('click', () => { coupon = b.dataset.code; $('#cpCode').value = coupon; paint(); persist(); }));
    $$('#cbPax input, #cbPax textarea').forEach(i => { i.addEventListener('change', persist); i.addEventListener('input', () => { $('#pxErr').hidden = true; }); });
    paint();
    if (coupon && !applied) { coupon = ''; }

    $('#cbProceed').addEventListener('click', () => {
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
      /* Re-check against current pricing at the moment of booking. */
      const fresh = S.withCoupon(S.priceFor(model, c), coupon, c.tripType).fare;
      const b = S.createBooking({ modelId: model.id, tripType: c.tripType, pickup: c.pickup, drop: c.tripType === 'rental' ? null : c.drop,
        pickupAt: c.pickupAt, returnDate: c.returnDate, rentalPkg: c.tripType === 'rental' ? c.rentalPkg : null, passengers: c.passengers,
        /* The last ten digits ARE the number (the check above allows only an
           optional +91 / 91 in front). Stripping a leading "91" instead broke
           every mobile that itself starts with 91 (9123456780 -> +91 23456780). */
        customer: { name, phone: '+91 ' + phone.slice(-10), email }, pickupAddress: addr, notes: $('#pxNotes').value.trim(), fare: fresh });
      go('pay/' + encodeURIComponent(b.ref));
    });
  }

  /* ========================================================== 4. PAYMENT */
  function viewPay(ref, q) {
    const b = S.getBooking(ref);
    if (!b) return viewMissing(ref);
    if (b.paymentStatus === 'demo_paid' || b.paymentStatus === 'refunded') { go('done/' + encodeURIComponent(b.ref)); return; }
    if (b.status === 'cancelled') { go('bookings/' + encodeURIComponent(b.ref)); return; }
    const result = q.get('r');
    let method = q.get('m') || 'upi';
    const methods = { upi: 'UPI', card: 'Card', netbanking: 'Net Banking' };
    root.innerHTML = hero('Payment', 'Demo <em>payment</em>', '', true)
      + '<div class="mkt-wrap">' + steps(3)
      + (result === 'failed' ? '<div class="cb-alert cb-alert--err" role="alert">' + ic.x + '<div><b>Payment failed (simulated).</b><p>No money was taken. Your booking ' + esc(b.ref) + ' is saved as <b>Pending</b> — try again, choose another method, or pay later from My Bookings.</p></div></div>' : '')
      + (result === 'cancelled' ? '<div class="cb-alert cb-alert--warn" role="alert">' + ic.info + '<div><b>Payment cancelled.</b><p>You cancelled the demo payment. Booking ' + esc(b.ref) + ' is saved as <b>Pending</b> until it is paid.</p></div></div>' : '')
      + '<div class="cb-review"><div class="cb-review-main"><section class="cb-card"><div class="cb-card-h"><h2>Choose a payment method</h2><span class="cb-demo-tag">Demo — simulated</span></div><div class="cb-card-b">'
      + '<div class="cb-alert cb-alert--info">' + ic.shield + '<div><b>This is a simulated payment.</b><p>No real payment gateway is connected and nothing is charged. Do not enter real card, UPI or bank details anywhere on this screen — none are asked for.</p></div></div>'
      + '<div class="cb-paytabs" role="tablist" aria-label="Payment method">' + Object.keys(methods).map(k => '<button type="button" role="tab" aria-selected="' + (k === method) + '" class="cb-paytab' + (k === method ? ' is-on' : '') + '" data-m="' + k + '">' + methods[k] + '</button>').join('') + '</div>'
      + '<div class="cb-paybody" id="cbPayBody"></div>'
      + '<div class="cb-paybtns"><button type="button" class="mkt-search-btn" id="cbPaySuccess">Pay ' + inr(b.fare.total) + ' (demo)</button>'
      + '<button type="button" class="cb-btn cb-btn--line" id="cbPayFail">Simulate payment failure</button>'
      + '<button type="button" class="cb-btn cb-btn--ghost" id="cbPayCancel">Cancel payment</button></div>'
      + '<div class="cb-processing" id="cbProcessing" hidden><span class="cb-spin" aria-hidden="true"></span><b>Processing demo payment…</b></div>'
      + '</div></section></div>'
      + '<aside class="cb-review-side"><section class="cb-card cb-sticky"><div class="cb-card-h"><h2>Booking ' + esc(b.ref) + '</h2></div><div class="cb-card-b">'
      + miniSummary(b) + fareRows(b.fare) + '</div></section></aside></div></div>';

    const paintBody = () => {
      $$('.cb-paytab').forEach(t => { const on = t.dataset.m === method; t.classList.toggle('is-on', on); t.setAttribute('aria-selected', on); });
      const radio = (name, items) => '<div class="cb-payopts">' + items.map((it, i) => '<label class="cb-payopt"><input type="radio" name="' + name + '" value="' + esc(it[0]) + '"' + (i === 0 ? ' checked' : '') + '><span><b>' + esc(it[0]) + '</b><small>' + esc(it[1]) + '</small></span></label>').join('') + '</div>';
      $('#cbPayBody').innerHTML = method === 'upi' ? radio('upi', [['Google Pay', 'Demo UPI app'], ['PhonePe', 'Demo UPI app'], ['Paytm', 'Demo UPI app'], ['BHIM UPI', 'Demo UPI app']])
        : method === 'card' ? radio('card', [['Demo Visa •••• 0000', 'Sample card — not a real card'], ['Demo Mastercard •••• 0000', 'Sample card — not a real card'], ['Demo RuPay •••• 0000', 'Sample card — not a real card']])
          : '<label class="mkt-field"><span>Select your bank (demo)</span><select id="cbBank">' + ['State Bank of India', 'HDFC Bank', 'ICICI Bank', 'Axis Bank', 'Union Bank of India', 'Kotak Mahindra Bank'].map(n => '<option>' + n + '</option>').join('') + '</select></label>';
    };
    $$('.cb-paytab').forEach(t => t.addEventListener('click', () => { method = t.dataset.m; paintBody(); }));
    paintBody();
    const run = outcome => {
      $$('.cb-paybtns button').forEach(x => { x.disabled = true; });
      $('#cbProcessing').hidden = outcome === 'cancelled';
      setTimeout(() => {
        S.recordPayment(b.ref, outcome, methods[method]);
        if (outcome === 'success') { try { sessionStorage.removeItem(DRAFT_KEY); } catch (e) { /* off */ } go('done/' + encodeURIComponent(b.ref)); }
        else go('pay/' + encodeURIComponent(b.ref), { r: outcome, m: method });
      }, outcome === 'cancelled' ? 0 : 1100);
    };
    $('#cbPaySuccess').addEventListener('click', () => run('success'));
    $('#cbPayFail').addEventListener('click', () => run('failed'));
    $('#cbPayCancel').addEventListener('click', () => run('cancelled'));
  }

  function miniSummary(b) {
    return '<div class="cb-mini-sum"><b>' + esc(b.pickup.name) + (b.drop ? ' → ' + esc(b.drop.name) : '') + '</b>'
      + '<small>' + esc(S.tripType(b.tripType).label) + ' · ' + esc(fmtDate(b.pickupAt)) + ', ' + esc(fmtTime(b.pickupAt)) + '</small>'
      + '<small>' + esc(b.vehicle.name) + ' · ' + b.passengers + ' pax</small></div>';
  }

  /* ===================================================== 5. CONFIRMATION */
  function viewDone(ref) {
    const b = S.getBooking(ref);
    if (!b) return viewMissing(ref);
    if (b.paymentStatus === 'pending' || b.paymentStatus === 'failed' || b.paymentStatus === 'cancelled') { if (b.status !== 'cancelled') { go('pay/' + encodeURIComponent(b.ref)); return; } }
    root.innerHTML = hero('Booking confirmed', 'You’re all set, <em>' + esc(b.customer.name.split(' ')[0]) + '.</em>', '', true)
      + '<div class="mkt-wrap">' + steps(4)
      + '<section class="cb-card cb-done"><div class="cb-done-head"><span class="cb-done-ic">' + ic.check + '</span><div>'
      + '<p class="mkt-eyebrow">Booking reference</p><h2 class="cb-ref">' + esc(b.ref) + '</h2>'
      + '<p>Your ' + esc(S.tripType(b.tripType).label.toLowerCase()) + ' cab is booked. Status: ' + statusBadge(b.status) + ' · Payment: <span class="cb-badge cb-badge--paid">' + esc(S.paymentLabel(b.paymentStatus)) + '</span></p></div>'
      + '<div class="cb-done-actions"><a class="mkt-search-btn cb-btn-a" href="#/bookings/' + encodeURIComponent(b.ref) + '">View in My Bookings</a><button type="button" class="cb-btn cb-btn--line" onclick="window.print()">Print</button></div></div>'
      + '<div class="cb-done-grid">' + bookingSummaryBlocks(b) + '</div>'
      + '<p class="cb-note cb-note--info">' + ic.info + ' Driver and vehicle details will appear in My Bookings as soon as our team assigns them. Demo data is stored in this browser only.</p>'
      + '<p class="cb-center"><a class="cb-link" href="#/">Book another cab</a></p></section></div>';
  }

  function bookingSummaryBlocks(b) {
    const kv = (k, v) => '<div class="cb-kv"><span>' + k + '</span><b>' + v + '</b></div>';
    const pkg = S.RENTAL_PACKAGES.find(p => p.id === b.rentalPkg);
    return '<div class="cb-block"><h3>Journey</h3>'
      + kv('Trip type', esc(S.tripType(b.tripType).label))
      + kv('Pickup', esc(b.pickup.name))
      + kv('Pickup address', esc(b.pickupAddress || '—'))
      + (b.drop ? kv('Drop', esc(b.drop.name)) : kv('Package', esc(pkg ? pkg.label : '—')))
      + kv('Pickup time', esc(fmtDate(b.pickupAt)) + ', ' + esc(fmtTime(b.pickupAt)))
      + (b.returnDate ? kv('Return', esc(fmtDate(b.returnDate))) : '')
      + kv('Distance', b.fare.distanceKm + ' km · ' + S.fmtDuration(b.fare.durationMin))
      + '</div>'
      + '<div class="cb-block"><h3>Cab &amp; passenger</h3>'
      + kv('Cab', esc(b.vehicle.name) + ' (' + esc(S.category(b.vehicle.category).label) + ')')
      + kv('Features', b.vehicle.seats + ' seats · ' + b.vehicle.luggage + ' bags · ' + (b.vehicle.ac ? 'AC' : 'Non-AC'))
      + kv('Passengers', b.passengers)
      + kv('Lead passenger', esc(b.customer.name))
      + kv('Mobile', esc(b.customer.phone))
      + kv('Email', esc(b.customer.email))
      + (b.notes ? kv('Requests', esc(b.notes)) : '')
      + '</div>'
      + '<div class="cb-block"><h3>Payment</h3>' + fareRows(b.fare)
      + kv('Payment status', '<span class="cb-badge cb-badge--' + (b.paymentStatus === 'demo_paid' ? 'paid' : 'wait') + '">' + esc(S.paymentLabel(b.paymentStatus)) + '</span>')
      + (b.paymentMethod ? kv('Method', esc(b.paymentMethod) + ' (demo)') : '')
      + (b.txnId ? kv('Transaction', esc(b.txnId)) : '')
      + '</div>';
  }

  const statusBadge = code => { const s = S.status(code); return '<span class="cb-badge cb-badge--' + s.tone + '">' + esc(s.cust) + '</span>'; };

  /* ======================================================= 6. MY BOOKINGS */
  const BUCKETS = {
    upcoming: ['pending', 'confirmed', 'driver_assigned', 'on_trip'],
    completed: ['completed', 'no_show'],
    cancelled: ['cancelled'],
  };
  function viewBookings(q) {
    const tab = BUCKETS[q.get('tab')] ? q.get('tab') : 'upcoming';
    const mine = S.listBookings().filter(b => b.mine);
    const inTab = mine.filter(b => BUCKETS[tab].indexOf(b.status) !== -1)
      .sort((a, b) => tab === 'upcoming' ? (a.pickupAt < b.pickupAt ? -1 : 1) : (a.pickupAt < b.pickupAt ? 1 : -1));
    root.innerHTML = hero('My cab bookings', 'My <em>cab bookings</em>', 'Track your rides, see your driver once assigned, and cancel if plans change.', true)
      + '<div class="mkt-wrap">'
      + demoBanner(' The three sample bookings marked “Sample” show how assigned, completed and cancelled trips look.')
      + '<div class="cb-btabs" role="tablist" aria-label="Booking status">' + Object.keys(BUCKETS).map(k => {
        const n = mine.filter(b => BUCKETS[k].indexOf(b.status) !== -1).length;
        return '<a role="tab" aria-selected="' + (k === tab) + '" class="cb-btab' + (k === tab ? ' is-on' : '') + '" href="#/bookings?tab=' + k + '">' + k[0].toUpperCase() + k.slice(1) + ' <span>' + n + '</span></a>';
      }).join('') + '<a class="cb-btn cb-btn--line cb-btabs-new" href="#/">+ Book a cab</a></div>'
      + '<div class="cb-blist">' + (inTab.length ? inTab.map(bookingRow).join('')
        : '<div class="cb-empty"><b>No ' + tab + ' bookings.</b><p>' + (tab === 'upcoming' ? 'Plan your next ride — airport, outstation or by the hour.' : 'Bookings will show here.') + '</p><a class="cb-btn" href="#/">Search cabs</a></div>')
      + '</div></div>';
  }
  function bookingRow(b) {
    const drv = b.driverId ? S.getDriver(b.driverId) : null;
    return '<a class="cb-brow" href="#/bookings/' + encodeURIComponent(b.ref) + '">'
      + '<span class="cb-brow-img">' + carSvg(b.vehicle.body, b.vehicle.color, b.vehicle.name) + '</span>'
      + '<span class="cb-brow-main"><b>' + esc(b.pickup.name) + (b.drop ? ' → ' + esc(b.drop.name) : ' · ' + esc((S.RENTAL_PACKAGES.find(p => p.id === b.rentalPkg) || {}).label || '')) + '</b>'
      + '<small>' + esc(S.tripType(b.tripType).label) + ' · ' + esc(fmtDate(b.pickupAt)) + ', ' + esc(fmtTime(b.pickupAt)) + ' · ' + esc(b.vehicle.name) + '</small>'
      + '<small class="cb-brow-ref">' + esc(b.ref) + (b.source === 'sample' ? ' <em class="cb-sample">Sample</em>' : '') + (drv ? ' · Driver: ' + esc(drv.name) : '') + '</small></span>'
      + '<span class="cb-brow-side">' + statusBadge(b.status) + '<b>' + inr(b.fare.total) + '</b>'
      + (b.status === 'cancelled' && b.refundStatus !== 'not_applicable' ? '<small>' + esc(S.refundLabel(b.refundStatus)) + '</small>' : (b.status === 'pending' ? '<small>' + esc(S.paymentLabel(b.paymentStatus)) + '</small>' : ''))
      + '</span></a>';
  }

  function timeline(b) {
    const order = S.TIMELINE;
    const at = code => { const h = (b.history || []).filter(x => x.status === code).pop(); return h ? fmtDT(h.at) : ''; };
    if (b.status === 'cancelled' || b.status === 'no_show') {
      const reached = order.filter(code => (b.history || []).some(h => h.status === code));
      const steps2 = reached.concat([b.status]);
      return '<ol class="cb-track cb-track--' + steps2.length + '">' + steps2.map((code, i) => '<li class="' + (i === steps2.length - 1 ? 'is-end' : 'is-done') + '"><i>' + (i === steps2.length - 1 ? ic.x : ic.check) + '</i><b>' + esc(code === 'pending' ? 'Booked' : S.status(code).cust) + '</b><small>' + esc(at(code)) + '</small></li>').join('') + '</ol>';
    }
    const cur = order.indexOf(b.status);
    /* Once paid, the first step is simply "Booked". */
    const label = code => code === 'pending' && cur > 0 ? 'Booked' : S.status(code).cust;
    return '<ol class="cb-track cb-track--5">' + order.map((code, i) => '<li class="' + (i < cur ? 'is-done' : i === cur ? 'is-cur' : '') + '"><i>' + (i < cur || (i === cur && code === 'completed') ? ic.check : i + 1) + '</i><b>' + esc(label(code)) + '</b><small>' + esc(i <= cur ? at(code) : '') + '</small></li>').join('') + '</ol>';
  }

  function viewBookingDetail(ref) {
    const b = S.getBooking(ref);
    if (!b || !b.mine) return viewMissing(ref);
    const drv = b.driverId ? S.getDriver(b.driverId) : null;
    const veh = b.vehicleId ? S.getVehicle(b.vehicleId) : null;
    const canCancel = S.canCustomerCancel(b);
    root.innerHTML = hero('Booking ' + b.ref, esc(b.pickup.name) + (b.drop ? ' <em>→ ' + esc(b.drop.name) + '</em>' : ' <em>· ' + esc(S.tripType(b.tripType).label) + '</em>'), '', true)
      + '<div class="mkt-wrap"><p class="cb-back"><a class="cb-link" href="#/bookings">← All my cab bookings</a></p>'
      + '<section class="cb-card"><div class="cb-card-h"><div><h2 class="cb-ref">' + esc(b.ref) + '</h2><small class="cb-mini">Booked ' + esc(fmtDT(b.createdAt)) + (b.source === 'sample' ? ' · <em class="cb-sample">Sample</em>' : '') + '</small></div>'
      + '<div class="cb-head-side">' + statusBadge(b.status) + '</div></div>'
      + '<div class="cb-card-b">' + timeline(b)
      + (b.status === 'pending' ? '<div class="cb-alert cb-alert--warn">' + ic.info + '<div><b>' + esc(S.paymentLabel(b.paymentStatus)) + '.</b><p>Complete the demo payment to confirm this booking.</p></div><a class="mkt-search-btn cb-btn-a" href="#/pay/' + encodeURIComponent(b.ref) + '">Complete payment</a></div>' : '')
      + (b.status === 'cancelled' ? cancelBox(b) : '')
      + '<h3 class="cb-h3">Driver &amp; vehicle</h3>'
      + (drv && veh ? '<div class="cb-drv"><span class="cb-drv-av">' + esc(drv.name.split(' ').map(w => w[0]).slice(0, 2).join('')) + '</span>'
        + '<div><b>' + esc(drv.name) + '</b><small>' + ic.star + ' ' + drv.rating.toFixed(1) + ' · ' + drv.experienceYears + ' yrs experience · ' + esc(drv.languages) + '</small>'
        + '<small>' + esc(veh.model) + ' · ' + esc(S.category(veh.category).label) + ' · ' + (veh.ac ? 'AC' : 'Non-AC') + '</small><span class="cb-plate">' + esc(veh.regNo) + '</span></div>'
        + (b.status !== 'cancelled' && b.status !== 'completed' ? '<a class="cb-btn cb-btn--line" href="tel:' + esc(drv.phone.replace(/\s/g, '')) + '">' + ic.phone + ' ' + esc(drv.phone) + '</a>' : '') + '</div>'
        : '<p class="cb-note cb-note--info">' + ic.info + (b.status === 'cancelled' ? ' No driver was assigned to this booking.' : ' Your driver and vehicle will be assigned by our operations team before pickup. Their name, phone and car number will appear here.') + '</p>')
      + '<div class="cb-done-grid">' + bookingSummaryBlocks(b) + '</div>'
      + '<h3 class="cb-h3">Booking history</h3><ul class="cb-hist">' + (b.history || []).slice().reverse().map(h => '<li><b>' + esc(S.status(h.status).cust) + '</b> <span>' + esc(h.note || '') + '</span><small>' + esc(fmtDT(h.at)) + ' · ' + esc(h.by) + '</small></li>').join('') + '</ul>'
      + '<div class="cb-detail-actions">' + (canCancel ? '<button type="button" class="cb-btn cb-btn--danger" id="cbCancel">Cancel booking</button>' : '')
      + '<button type="button" class="cb-btn cb-btn--line" onclick="window.print()">Print</button><a class="cb-btn cb-btn--ghost" href="tel:' + SUPPORT.replace(/\s/g, '') + '">' + ic.phone + ' Support</a></div>'
      + '</div></section></div>';
    const cb = $('#cbCancel');
    if (cb) cb.addEventListener('click', () => openCancel(b));
  }
  function cancelBox(b) {
    const c = b.cancellation || {};
    return '<div class="cb-alert cb-alert--err">' + ic.x + '<div><b>Cancelled by ' + esc(c.by || '—') + ' on ' + esc(fmtDT(c.at)) + '.</b>'
      + '<p>Reason: ' + esc(c.reason || '—') + (c.rule ? ' · ' + esc(c.rule) : '') + '</p>'
      + (b.refundStatus !== 'not_applicable' ? '<p>Refund: <b>' + inr(c.refundAmount || 0) + '</b>' + (c.charge ? ' (cancellation charge ' + inr(c.charge) + ')' : '') + ' · Status: <span class="cb-badge cb-badge--' + (b.refundStatus === 'refunded' ? 'green' : b.refundStatus === 'rejected' ? 'red' : 'amber') + '">' + esc(S.refundLabel(b.refundStatus)) + '</span></p>'
        : '<p>No payment was taken, so there is nothing to refund.</p>')
      + '</div></div>';
  }

  function openCancel(b) {
    const pol = S.refundPolicy(b);
    const ov = document.createElement('div');
    ov.className = 'cb-modal-ov';
    ov.innerHTML = '<div class="cb-modal" role="dialog" aria-modal="true" aria-labelledby="cbCancelH"><div class="cb-modal-h"><h2 id="cbCancelH">Cancel booking ' + esc(b.ref) + '?</h2><button type="button" class="cb-x" data-close aria-label="Close">×</button></div>'
      + '<div class="cb-modal-b"><p>' + esc(b.pickup.name) + (b.drop ? ' → ' + esc(b.drop.name) : '') + ' · ' + esc(fmtDate(b.pickupAt)) + ', ' + esc(fmtTime(b.pickupAt)) + '</p>'
      + (pol.paid ? '<div class="cb-kv"><span>Amount paid (demo)</span><b>' + inr(pol.paid) + '</b></div><div class="cb-kv"><span>Cancellation charge</span><b>' + inr(pol.charge) + '</b></div><div class="cb-kv cb-kv--total"><span>Refund</span><b>' + inr(pol.refund) + '</b></div><p class="cb-mini">' + esc(pol.rule) + '. A refund in this demo is simulated — no money moves.</p>'
        : '<p class="cb-mini">No payment has been taken for this booking, so no refund is due.</p>')
      + '<label class="mkt-field"><span>Reason for cancelling</span><select id="cbReason"><option>Change of travel plans</option><option>Booked by mistake</option><option>Found another option</option><option>Pickup time changed</option><option>Other</option></select></label>'
      + '</div><div class="cb-modal-f"><button type="button" class="cb-btn cb-btn--ghost" data-close>Keep booking</button><button type="button" class="cb-btn cb-btn--danger" id="cbDoCancel">Cancel booking</button></div></div>';
    document.body.appendChild(ov);
    const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
    const onKey = e => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    ov.addEventListener('click', e => { if (e.target === ov || e.target.hasAttribute('data-close')) close(); });
    ov.querySelector('#cbReason').focus();
    ov.querySelector('#cbDoCancel').addEventListener('click', () => {
      S.cancelBooking(b.ref, { by: 'Customer', reason: ov.querySelector('#cbReason').value });
      close();
      render();
    });
  }

  function viewMissing(ref) {
    root.innerHTML = hero('Not found', 'We couldn’t find that booking', '', true)
      + '<div class="mkt-wrap"><section class="cb-card"><div class="cb-card-b"><p>No demo booking <b>' + esc(ref) + '</b> is saved in this browser. Demo bookings live in the browser where they were made (same browser and website address).</p>'
      + '<p><a class="cb-btn" href="#/bookings">My cab bookings</a> <a class="cb-btn cb-btn--line" href="#/">Search cabs</a></p></div></section></div>';
  }

  /* ------------------------------------------------------------ render */
  function render() {
    const { parts, q } = parseHash();
    const v = parts[0] || '';
    try {
      if (v === 'results') viewResults(q);
      else if (v === 'review') viewReview(q);
      else if (v === 'pay' && parts[1]) viewPay(decodeURIComponent(parts[1]), q);
      else if (v === 'done' && parts[1]) viewDone(decodeURIComponent(parts[1]));
      else if (v === 'bookings' && parts[1]) viewBookingDetail(decodeURIComponent(parts[1]));
      else if (v === 'bookings') viewBookings(q);
      else viewLanding(new URLSearchParams(location.search));
    } catch (err) {
      root.innerHTML = '<div class="mkt-wrap" style="margin-top:40px"><section class="cb-card"><div class="cb-card-b"><b>Something went wrong showing this page.</b><p>' + esc(err.message) + '</p><a class="cb-btn" href="#/">Back to cab search</a></div></section></div>';
      if (window.console) console.error(err);
    }
  }
  render();
})();
