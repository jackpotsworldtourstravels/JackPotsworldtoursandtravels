'use strict';
/* ===========================================================================
   my-bookings.js — the list of everything booked.
   ===========================================================================
   Reads BookingStore, which is the same seam the booking flow writes through,
   so this page needs no knowledge of how a booking was made — a flight, a
   cruise and a visa application all render from one shape.
   =========================================================================== */

const MyBookings = (function () {

  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const money = n => '₹' + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
  const icon = n => (typeof JPIcon !== 'undefined' ? JPIcon.html(n, { size: 'sm' }) : '');

  function fmt(iso) {
    if (!iso) return '—';
    const d = new Date(iso.length > 10 ? iso : iso + 'T00:00:00');
    return isNaN(d) ? iso
      : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  let rows = [];
  let serverRows = [];   // the last list the server returned (bookings + insurance)
  let signedInNow = false;
  let filter = 'all';

  /* CAB BOOKINGS come from the cab API (/api/customer/cab-bookings), not
     BookingStore: cabs have their own tables, checkout and cancellation. They
     are listed here beside the other bookings so a traveller finds every trip
     in one place. Details, the driver, cancellation and the refund live on the
     cab page itself, which every card links to. Payment goes through
     BookingPay (kind 'cab') on that page, so the server decides what is paid. */
  const CAB_DONE = ['completed', 'no_show'];
  const CAB_STATUS = { pending: 'Pending', confirmed: 'Confirmed', driver_assigned: 'Driver assigned',
    on_trip: 'On trip', completed: 'Completed', cancelled: 'Cancelled', no_show: 'No show' };
  const CAB_TRIP = { oneway: 'One way', round: 'Round trip', rental: 'Local rental', airport: 'Airport transfer' };
  const CAB_PAY = { captured: 'Paid', refunded: 'Refunded', failed: 'Payment failed', expired: 'Payment expired',
    cancelled: 'Payment cancelled', processing: 'Payment processing', authorized: 'Payment processing' };
  let cabServerRows = [];
  async function cabBookings() {
    if (typeof BookingApi === 'undefined' || !BookingApi.listCabBookings) return [];
    const list = await BookingApi.listCabBookings();
    return (Array.isArray(list) ? list : []).map(b => {
      const from = (b.pickup && b.pickup.name) || '—';
      const to = b.trip_type === 'rental' ? 'Local rental' : ((b.drop && b.drop.name) || '—');
      const pay = b.payment ? (CAB_PAY[b.payment.status] || '') : '';
      /* b.supplier_status (TripJack-sourced bookings only — null for our own
         fleet) carries a friendly supplier-side status and `demo: true`
         ONLY when it ran against the mock TripJack supplier, never a real
         vendor call — see customer_cab_booking_service._tripjack_customer_
         status. NOT the same `demo` field below (that one is BookingStore's
         unrelated "exclude demo-mode bookings from the list" filter, which
         must never be set from this). */
      const supplierStatus = b.supplier_status && b.supplier_status.status;
      const supplierDemo = !!(b.supplier_status && b.supplier_status.demo);
      return {
        id: 'cab:' + b.booking_ref, kind: 'cab', kindLabel: 'Cab', icon: 'cabs', demo: false,
        ref: b.booking_ref, cabStatus: b.status, supplierStatus, supplierDemo,
        title: from + ' → ' + to,
        subtitle: [CAB_TRIP[b.trip_type] || b.trip_type, b.car && b.car.model_name, pay, supplierStatus].filter(Boolean).join(' · '),
        travelDate: String(b.pickup_at || '').slice(0, 10),
        passengers: Array.from({ length: +b.passengers || 1 }, () => ({})),
        bookedAt: b.created_at,
        status: CAB_STATUS[b.status] || b.status,
        total: (b.fare && b.fare.total) || 0,
        href: '/cabs#/bookings/' + encodeURIComponent(b.booking_ref),
        payHref: '/cabs#/pay/' + encodeURIComponent(b.booking_ref),
      };
    });
  }
  function mergeRows() {
    rows = (signedInNow ? serverRows.concat(cabServerRows) : [])
      .sort((x, y) => String(y.bookedAt || '').localeCompare(String(x.bookedAt || '')));
  }

  /* TRAVEL INSURANCE lives in its own API (backend/app/routers/insurance.py),
     not in BookingStore, so its policies are fetched here and shown as cards
     of kind 'insurance'. They have no ticket, payment or cancel flow on this
     page: the card offers the policy PDF, and changes go through support. */
  const INS_API_BASE = (['localhost', '127.0.0.1'].includes(location.hostname)
                     && ['5500', '5501', '8420', '8425'].includes(location.port)) ? 'http://127.0.0.1:8000' : '';
  const INS_STATUS = { ISSUED: 'Confirmed', PAID: 'Processing', QUOTED: 'Pending', NEW: 'Pending', CANCELLED: 'Cancelled' };
  function customerHeaders() {
    try {
      const a = typeof getCustomerAuth === 'function' ? getCustomerAuth() : null;
      return a && a.access ? { Authorization: `Bearer ${a.access}` } : {};
    } catch (e) { return {}; }
  }
  async function insurancePolicies() {
    const res = await axios.get(`${INS_API_BASE}/api/customer/insurance/policies`, { headers: customerHeaders() });
    return res.data.map(p => ({
      id: 'ins:' + p.enquiry_reference, kind: 'insurance', kindLabel: 'Travel Insurance', icon: 'insurance',
      insRef: p.enquiry_reference, ref: p.booking_reference || p.enquiry_reference,
      title: `${p.destination} travel insurance`,
      subtitle: [p.insurer && p.plan_name ? `${p.insurer} · ${p.plan_name}` : '', p.sum_insured ? `${p.sum_insured} medical cover` : '']
        .filter(Boolean).join(' · '),
      travelDate: p.start_date, endDate: p.end_date, passengers: Array.from({ length: p.number_of_travellers }, () => ({})),
      bookedAt: p.created_at, status: INS_STATUS[p.status] || p.status, total: p.total_premium,
      policyNo: p.policy_number, hasPdf: p.status === 'ISSUED', demo: false,
    }));
  }
  async function insurancePdf(b, btn) {
    btn.disabled = true;
    try {
      const res = await axios.get(`${INS_API_BASE}/api/customer/insurance/policies/${encodeURIComponent(b.insRef)}/pdf`,
        { headers: customerHeaders(), responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a'); a.href = url; a.download = `${String(b.policyNo || b.ref).replace(/\//g, '-')}.pdf`;
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (err) {
      showToast('We could not download this policy right now. Please try again.');
    }
    btn.disabled = false;
  }

  /* WHICH BOOKINGS CAN STILL BE PAID.
     A booking only reaches this page unpaid when no gateway was available at
     the time it was made -- which is exactly the pilot case, where the
     deployment offers no payment but one named booking can still be collected
     for. All three B2C products are wired to a payment provider now; the
     BookingPay decides, so a product without endpoints cannot be given a
     button that could only fail.

     Whether a provider will ACTUALLY take it is not decided here. That is asked
     of the server, per booking, when the button is pressed -- see startPayment.
     Drawing the button is cheap; guessing the answer is not. */
  /* BookingPay owns the list of products with a checkout and a reconcile
     endpoint. Asking it, rather than keeping a second table here, is what stops
     the button and the thing behind the button disagreeing. */
  function payable(b) {
    if (!BookingPay.supports(b.kind)) return false;
    if (b.status !== 'Pending') return false;
    // Money taken and returned: the booking is finished, whatever its status.
    if (BookingPay.isRefunded(b.payments)) return false;
    // Held, not paid for, and the hold has run out.
    if (BookingPay.windowClosed(b.bookedAt)) return false;
    return true;
  }

  /** Why a pending booking cannot be paid, for the traveller. Null when it can. */
  function unpayableReason(b) {
    if (!BookingPay.supports(b.kind)) return null;
    if (b.status !== 'Pending') return null;
    if (BookingPay.isRefunded(b.payments)) return 'Refunded';
    if (BookingPay.windowClosed(b.bookedAt)) return 'Payment window closed';
    return null;
  }

  /* Pay a booking that already exists.

     THE REFERENCE IS THE POINT. paymentConfig() asked without one answers for
     the deployment, and a pilot booking looks unpayable. Asked with this
     booking's reference it answers for this booking, which is the only question
     worth asking here.

     The idempotency key is derived from the reference and never varies, so a
     second click, a reload or a return visit all resolve to the one order
     rather than opening another against the same booking. */
  async function startPayment(b) {
    const ref = b.ref || b.id;

    /* The overlay is this page's own; BookingPay draws into it rather than
       making one, so the detail modal's close and lock behaviour still apply. */
    const ov = document.getElementById('mbOverlay');
    ov.innerHTML = '';
    ov.classList.add('is-open');
    document.body.classList.add('bk-locked');

    await BookingPay.open({
      ref: ref,
      kind: b.kind,
      title: b.title || b.id,
      host: ov,
      onUnavailable: (msg) => {
        ov.classList.remove('is-open');
        document.body.classList.remove('bk-locked');
        showToast(msg);
      },
      onDone: async () => { closeDetail(); await refresh(); },
    });
  }

  /* =====================================================================
     THE COMMAND CENTRE
     =====================================================================
     SERVER BOOKINGS ONLY. BookingStore.list() also returns local demo rows
     (localStorage) for products that were not live when they were made;
     this page lists what the server holds — a reference someone can quote
     to support — and nothing else. The Account Center's own list is
     unchanged.

     Every count, the next trip and each card's status tone come from the
     rows' own fields: `status` (the server's), `travelDate`, `payments`.
     ===================================================================== */
  const today = () => new Date().toISOString().slice(0, 10);
  const isCancelled = b => /^cancel/i.test(String(b.status || ''));
  /* A cab is past when the trip is finished, not when its date has gone: a
     ride booked for this morning that is still on its way is not "past". */
  const isPast = b => b.kind === 'cab' ? CAB_DONE.indexOf(b.cabStatus) !== -1
    : !!b.travelDate && String(b.travelDate).slice(0, 10) < today();
  /* A cab is paid on the cab page (BookingPay, kind 'cab'); an unpaid cab
     booking the server still holds counts as awaiting payment here. */
  const needsPay = b => b.kind === 'cab' ? b.cabStatus === 'pending' : payable(b);
  const isUpcoming = b => !isCancelled(b) && !isPast(b);

  /* status -> the tone a traveller should read it in. Pending is gold
     (waiting), confirmed and completed green, cancelled grey. It used to be
     green for everything that was not cancelled, Pending included. */
  function tone(b) {
    const s = String(b.status || '').toLowerCase();
    if (isCancelled(b)) return 'cancelled';
    if (b.kind === 'cab') return b.cabStatus === 'pending' || b.cabStatus === 'no_show' ? 'wait' : 'ok';
    if (s === 'confirmed' || s === 'completed' || s === 'ticketed') return 'ok';
    return 'wait';
  }

  const SEGMENTS = [
    ['all', 'All', () => true],
    ['upcoming', 'Upcoming', isUpcoming],
    ['pay', 'Awaiting payment', needsPay],
    ['past', 'Past', b => isPast(b) && !isCancelled(b)],
    ['cancelled', 'Cancelled', isCancelled],
  ];
  let segment = 'all';

  function daysUntil(iso) {
    if (!iso) return null;
    const d = new Date(String(iso).slice(0, 10) + 'T00:00:00'), t = new Date(today() + 'T00:00:00');
    return Math.round((d - t) / 86400000);
  }
  function whenWord(n) {
    if (n == null || n < 0) return '';
    return n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : 'In ' + n + ' days';
  }

  function card(b) {
    const t = tone(b);
    const cancelled = isCancelled(b);
    /* Not for a finished trip either: a cab completed early would still read "Tomorrow". */
    const when = cancelled || isPast(b) ? '' : whenWord(daysUntil(b.travelDate));
    return `<article class="mb-card mbc is-${t}">
      <div class="mbc-kind">${icon(b.icon || 'flights')}<span>${esc(b.kindLabel || b.kind)}</span></div>

      <div class="mbc-main">
        ${when ? `<p class="mbc-when">${esc(when)}</p>` : ''}
        <h3 class="mbc-title">${esc(b.title || '—')}</h3>
        ${b.subtitle ? `<p class="mbc-sub">${esc(b.subtitle)}</p>` : ''}
        <dl class="mbc-facts">
          <div><dt>Reference</dt><dd>${esc(b.ref || b.id)}</dd></div>
          ${b.pnr ? `<div><dt>PNR</dt><dd>${esc(b.pnr)}</dd></div>` : ''}
          ${b.policyNo ? `<div><dt>Policy no.</dt><dd>${esc(b.policyNo)}</dd></div>` : ''}
          ${b.refund ? `<div><dt>Refund</dt><dd>${esc(b.refund)}</dd></div>` : ''}
          <div><dt>${b.kind === 'insurance' ? 'Cover' : b.kind === 'cab' ? 'Pickup' : 'Travel date'}</dt><dd>${esc(fmt(b.travelDate))}${b.endDate ? ' – ' + esc(fmt(b.endDate)) : ''}</dd></div>
          <div><dt>Travellers</dt><dd>${esc((b.passengers || []).length || 1)}</dd></div>
          ${b.bookedAt ? `<div><dt>Booked</dt><dd>${esc(fmt(b.bookedAt))}</dd></div>` : ''}
        </dl>
      </div>

      <div class="mbc-folio">
        <span class="mbc-status is-${t}">${esc(b.status)}</span>${b.supplierDemo ? `<span class="mbc-demo" title="Mock TripJack data — not a real supplier confirmation">DEMO</span>` : ''}
        <b class="mbc-total">${esc(money(b.total))}</b>
        <div class="mbc-actions">
          ${b.kind === 'cab'
            ? (b.cabStatus === 'pending' && !cancelled
              ? `<a class="ds-btn ds-btn--primary ds-btn--sm" href="${esc(b.payHref)}">Complete payment</a>
                 <a class="mbc-link" href="${esc(b.href)}">Details</a>`
              : `<a class="ds-btn ds-btn--primary ds-btn--sm" href="${esc(b.href)}">${cancelled || isPast(b) ? 'View details' : 'Manage booking'}</a>`)
          : b.kind === 'insurance' ? (b.hasPdf
            ? `<button type="button" class="ds-btn ds-btn--primary ds-btn--sm" data-mb="inspdf" data-id="${esc(b.id)}">Policy PDF</button>`
            : `<span class="mb-unpayable">${cancelled ? 'Cancelled' : 'Policy being issued'}</span>`) : `
          ${payable(b)
            ? `<button type="button" class="ds-btn ds-btn--primary ds-btn--sm" data-mb="pay" data-id="${esc(b.id)}">Pay now</button>`
            : (unpayableReason(b) ? `<span class="mb-unpayable">${esc(unpayableReason(b))}</span>` : '')}
          <button type="button" class="mbc-link" data-mb="view" data-id="${esc(b.id)}">Details</button>
          <button type="button" class="mbc-link" data-mb="ticket" data-id="${esc(b.id)}">Ticket</button>
          ${cancelled ? '' : `<button type="button" class="mbc-link is-danger" data-mb="cancel" data-id="${esc(b.id)}">Cancel</button>`}`}
        </div>
      </div>
    </article>`;
  }

  function state(host, opts) {
    if (typeof DS !== 'undefined') { DS.state(host, opts); return; }
    host.innerHTML = `<div class="mb-empty"><h2>${esc(opts.title)}</h2><p>${esc(opts.body || '')}</p></div>`;
  }

  function emptyState(host) {
    state(host, { kind: 'empty', kicker: 'Nothing booked yet', title: 'No bookings yet',
      body: 'Once you book a flight, a hotel or a tour it appears here with its reference, its ticket and its cancellation options.',
      actions: [{ label: 'Search flights', href: '/flights' }, { label: 'Browse hotels', href: '/hotels' }] });
  }

  function paintHero() {
    const stats = document.getElementById('mbStats');
    const next = document.getElementById('mbNext');
    if (!stats || !next) return;
    const counts = [
      ['Upcoming', rows.filter(isUpcoming).length],
      ['Awaiting payment', rows.filter(needsPay).length],
      ['Past', rows.filter(b => isPast(b) && !isCancelled(b)).length],
      ['Cancelled', rows.filter(isCancelled).length],
    ];
    stats.innerHTML = counts.map(c => `<div><dt>${c[0]}</dt><dd>${c[1]}</dd></div>`).join('');
    stats.hidden = !rows.length;

    const up = rows.filter(isUpcoming).filter(b => b.travelDate)
      .sort((x, y) => String(x.travelDate).localeCompare(String(y.travelDate)))[0];
    if (up) {
      const w = whenWord(daysUntil(up.travelDate));
      next.innerHTML = `<span class="mb-next-k">Next trip</span>
        <b class="mb-next-t">${esc(up.title || up.id)}</b>
        <span class="mb-next-d">${esc(fmt(up.travelDate))}${w ? ' · ' + esc(w.toLowerCase()) : ''} · ${esc(up.status)}</span>`;
      next.hidden = false;
    } else next.hidden = true;
  }

  function render() {
    const host = document.getElementById('mbList');
    if (!host) return;
    host.removeAttribute('aria-busy');
    const segFn = (SEGMENTS.find(x => x[0] === segment) || SEGMENTS[0])[2];
    const shown = rows.filter(segFn).filter(b => filter === 'all' || b.kind === filter);

    document.getElementById('mbCount').textContent = rows.length
      ? `${shown.length} of ${rows.length} booking${rows.length === 1 ? '' : 's'}` : '';

    if (!rows.length) { emptyState(host); armIcons(host); return; }
    if (!shown.length) {
      state(host, { kind: 'empty', kicker: 'Nothing here', title: 'Nothing in this view',
        body: 'Try another filter to see your other bookings.' });
      return;
    }
    host.innerHTML = shown.map(card).join('');
    armIcons(host);
  }

  function armIcons(scope) {
    if (typeof JPIcon !== 'undefined') JPIcon.mount(scope || document);
  }

  function renderSegments() {
    const host = document.getElementById('mbSeg');
    if (!host) return;
    host.innerHTML = SEGMENTS.map(([k, label, fn]) => {
      const n = rows.filter(fn).length;
      if (k !== 'all' && !n) return '';
      return `<button type="button" class="ds-tab" data-seg="${esc(k)}" aria-selected="${segment === k}">${esc(label)} <span class="mb-seg-n">${n}</span></button>`;
    }).join('');
    host.hidden = !rows.length;
    delete host.dataset.dsTabs;
    if (typeof DS !== 'undefined') DS.tabs(host, t => { segment = t.dataset.seg; render(); });
    else host.querySelectorAll('[data-seg]').forEach(b => b.addEventListener('click', () => { segment = b.dataset.seg; renderSegments(); render(); }));
  }

  function renderTabs() {
    const host = document.getElementById('mbTabs');
    if (!host) return;
    const kinds = [['all', 'All products']].concat(
      Object.entries(BookingStore.KINDS).map(([k, v]) => [k, v.label + 's']), [['insurance', 'Travel insurance'], ['cab', 'Cabs']]);
    const chips = kinds.map(([k, label]) => {
      const n = k === 'all' ? rows.length : rows.filter(b => b.kind === k).length;
      /* A filter that can only ever show nothing is noise — hide empty ones. */
      if (k !== 'all' && !n) return '';
      return `<button type="button" class="ds-chip mb-tab" aria-pressed="${filter === k}" data-kind="${esc(k)}">
        ${esc(label)}<span class="ds-chip__count">${n}</span></button>`;
    }).filter(Boolean);
    /* One product only: a single chip beside "All" is not a choice. */
    host.innerHTML = chips.length > 2 ? chips.join('') : '';
    host.querySelectorAll('[data-kind]').forEach(b => b.addEventListener('click', () => {
      filter = b.dataset.kind;
      renderTabs(); render();
    }));
  }

  async function refresh() {
    const host = document.getElementById('mbList');
    const signedIn = typeof BookingApi !== 'undefined' && BookingApi.isSignedIn();
    signedInNow = signedIn;
    const note = document.getElementById('mbNote');
    if (!signedIn) {
      serverRows = []; cabServerRows = [];
      mergeRows();
      paintHero(); renderSegments(); renderTabs();
      if (host) state(host, { kind: 'expired', kicker: 'Signed out', title: 'Sign in to see your bookings',
        body: 'Your bookings are kept with your account, so they are the same on every device.',
        actions: [{ label: 'Sign in', href: '/login' }] });
      return;
    }
    if (host && typeof DS !== 'undefined' && !rows.length) DS.skeleton(host, 'row', 3);
    try {
      const [bookings, policies, cabs] = await Promise.all([
        BookingStore.list(),
        /* Insurance is a separate service: if it fails, show the bookings anyway. */
        insurancePolicies().catch(() => []),
        /* So are cabs. A failure is said, not hidden behind an empty list. */
        cabBookings().catch(() => null),
      ]);
      cabServerRows = cabs || [];
      serverRows = bookings.filter(b => b.demo === false).concat(policies);
      mergeRows();
      if (note) {
        note.textContent = cabs === null ? 'Your cab bookings could not be loaded just now. Refresh to try again.' : '';
        note.hidden = cabs !== null;
      }
    } catch (err) {
      if (host) state(host, { kind: navigator.onLine === false ? 'offline' : 'error', title: 'We could not load your bookings',
        actions: [{ label: 'Try again', onClick: () => refresh() }] });
      return;
    }
    await attachCancellations();
    await attachReschedules();
    paintHero();
    renderSegments();
    renderTabs();
    render();
  }

  /** A per-leg list for a round-trip / multi-city booking. A one-way booking
   *  has a single segment that the header already names, so it shows none. */
  function segmentsPanel(b) {
    const segs = Array.isArray(b.segments) ? b.segments : [];
    if (segs.length < 2) return '';
    const rows = segs.map(s => `
      <li class="bk-seg">
        <span class="bk-seg-n">Flight ${(s.index || 0) + 1}</span>
        <span class="bk-seg-route"><b>${esc(s.originCode || '')}</b> → <b>${esc(s.destinationCode || '')}</b></span>
        <span class="bk-seg-meta">${esc([s.airline, s.flightNumber].filter(Boolean).join(' '))}${s.travelDate ? ' · ' + esc(fmt(s.travelDate)) : ''}${s.departure ? ' · ' + esc(s.departure) : ''}</span>
        <span class="bk-seg-pnr">${s.pnr ? 'PNR ' + esc(s.pnr) : 'PNR pending'}</span>
      </li>`).join('');
    return `<section class="bk-panel"><h3>Flights (${segs.length} legs)</h3>`
      + `<ol class="bk-list bk-segs">${rows}</ol></section>`;
  }

  const cap = s => { s = String(s || ''); return s ? s.charAt(0).toUpperCase() + s.slice(1) : ''; };

  /** A date WITH time, for the booking history and payment rows. */
  function fmtDT(iso) {
    if (!iso) return '—';
    const d = new Date(iso.length > 10 ? iso : iso + 'T00:00:00');
    return isNaN(d) ? iso
      : d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  /** What the traveller should read about this booking's money, from the
   *  payment rows the server returned. Nothing is invented: a booking with no
   *  captured payment reads "Not paid", which is the honest state of a demo
   *  flight that never reached a live gateway. */
  function payInfo(b) {
    const list = b.payments || [];
    const last = list.length ? list[list.length - 1] : null;
    const captured = list.some(p => /captured|paid|success/i.test(String(p.status || '')));
    const refunded = list.some(p => /refund/i.test(String(p.status || '')));
    let label = 'Not paid', t = 'wait';
    if (refunded) { label = 'Refunded'; t = 'cancelled'; }
    else if (captured) { label = 'Paid'; t = 'ok'; }
    else if (last) { label = cap(last.status || 'pending'); t = 'wait'; }
    return { last, captured, refunded, label, tone: t };
  }

  /** A one-way flight's itinerary — times, duration, stops and cabin. A
   *  round-trip / multi-city booking lists its legs in segmentsPanel instead,
   *  so this draws nothing for them, and nothing for a non-flight booking. */
  function itineraryPanel(b) {
    if (b.kind !== 'flight') return '';
    if (Array.isArray(b.segments) && b.segments.length >= 2) return '';
    if (!b.originCode && !b.destinationCode) return '';
    const stops = b.stops ? b.stops + ' stop' + (b.stops > 1 ? 's' : '') : 'Non-stop';
    const meta = [b.durationLabel, stops, b.cabinClass ? cap(b.cabinClass) : ''].filter(Boolean).join(' · ');
    const carrier = [b.airline, b.flightNumber].filter(Boolean).join(' ');
    return `<section class="bk-panel"><h3>Flight itinerary</h3>
      <div class="mb-itin">
        <div class="mb-itin-end">
          <b class="mb-itin-time">${esc(b.departure || '—')}</b>
          <span class="mb-itin-code">${esc(b.originCode || '')}</span>
          <span class="mb-itin-city">${esc(b.originCity || '')}</span>
        </div>
        <div class="mb-itin-mid">
          ${carrier ? `<span class="mb-itin-air">${esc(carrier)}</span>` : ''}
          <span class="mb-itin-line" aria-hidden="true"></span>
          ${meta ? `<span class="mb-itin-meta">${esc(meta)}</span>` : ''}
        </div>
        <div class="mb-itin-end mb-itin-to">
          <b class="mb-itin-time">${esc(b.arrival || '—')}</b>
          <span class="mb-itin-code">${esc(b.destinationCode || '')}</span>
          <span class="mb-itin-city">${esc(b.destinationCity || '')}</span>
        </div>
      </div>
      <p class="mb-itin-date">${esc(fmt(b.travelDate))}${b.isInternational ? ' · International' : ''}</p>
    </section>`;
  }

  /** The GST business-invoice party, shown only when the booking carries one. */
  function gstPanel(b) {
    const g = b.gst;
    if (!g || !g.gst_number) return '';
    const row = (k, v) => v ? `<div class="bk-ref"><span>${esc(k)}</span><b>${esc(v)}</b></div>` : '';
    return `<section class="bk-panel"><h3>GST details</h3>
      <dl class="bk-refs">
        ${row('GSTIN', g.gst_number)}${row('Company', g.company_name)}
        ${row('Address', g.company_address)}${row('Email', g.company_email)}
        ${row('Contact', g.company_contact)}
      </dl></section>`;
  }

  /** Payment status and the transactions on the booking. */
  function paymentPanel(b) {
    const pi = payInfo(b);
    const rows = (b.payments || []).map(p =>
      `<li><span>${esc(cap(p.method) || 'Payment')}${p.at ? ' · ' + esc(fmtDT(p.at)) : ''}</span>
         <span class="mb-pay-amt">${esc(money(p.amount))} · ${esc(cap(p.status) || 'Pending')}</span></li>`).join('');
    const note = pi.captured ? ''
      : `<p class="bk-price-note">${isCancelled(b)
          ? 'No payment was captured for this booking.'
          : 'Payment for this booking has not been completed, so it is not yet confirmed for travel.'}</p>`;
    return `<section class="bk-panel"><div class="bk-panel-head"><h3>Payment</h3>
        <span class="mb-pay-pill is-${pi.tone}">${esc(pi.label)}</span></div>
      ${rows ? `<ul class="bk-list mb-pay-list">${rows}</ul>` : '<p class="bk-price-empty">No payment recorded yet.</p>'}
      ${note}</section>`;
  }

  /** Cancellation and refund — only for a cancelled booking. States the refund
   *  honestly: a booking whose payment was never captured has no refund due,
   *  which is the case for a demo flight that never reached a live gateway. */
  function cancelPanel(b) {
    if (!isCancelled(b)) return '';
    const pi = payInfo(b);
    const refundState = pi.refunded ? 'Refunded' : (pi.captured ? 'Under review' : 'None due');
    const line = pi.refunded
      ? 'Your payment has been refunded. It can take a few working days to appear on your statement.'
      : (pi.captured
        ? 'A refund is reviewed by our team against your captured payment and the fare rules. You can track its status here and in your notifications.'
        : 'No payment was captured for this booking, so no refund is due. Supplier confirmation is not involved for a demo flight.');
    return `<section class="bk-panel mb-cancel"><div class="bk-panel-head"><h3>Cancellation &amp; refund</h3>
        <span class="mb-pay-pill is-cancelled">Cancelled</span></div>
      <dl class="bk-refs">
        <div class="bk-ref"><span>Cancelled on</span><b>${esc(fmt(b.cancelledAt) || '—')}</b></div>
        <div class="bk-ref"><span>Refund</span><b>${esc(refundState)}</b></div>
      </dl>
      <p class="bk-price-note">${esc(line)}</p></section>`;
  }

  /** A plain chronological record of what happened to this booking. */
  /* The booking's activity timeline — created, payments, and any cancellation,
     refund or reschedule events, in chronological order. */
  function historyPanel(b) {
    const ev = [];
    const push = (label, iso) => { if (iso) ev.push({ label, iso }); };
    push('Booking created', b.bookedAt);
    (b.payments || []).forEach(p => push('Payment ' + (cap(p.status) || 'recorded').toLowerCase(), p.at));
    if (b.cancellation) {
      push('Cancellation requested (' + b.cancellation.cancellation_ref + ')', b.cancellation.created_at);
      if (b.cancellation.refund && b.cancellation.refund.status === 'succeeded')
        push('Refund completed', b.cancellation.refund.completed_at || b.cancellation.updated_at);
    }
    if (b.reschedule) {
      push('Reschedule requested (' + b.reschedule.reschedule_ref + ')', b.reschedule.created_at);
      if (/approv/.test(b.reschedule.status)) push('Reschedule approved', b.reschedule.updated_at);
      if (/reject/.test(b.reschedule.status)) push('Reschedule rejected', b.reschedule.updated_at);
    }
    if (isCancelled(b) && b.cancelledAt) push('Booking cancelled', b.cancelledAt);
    if (!ev.length) return '';
    ev.sort((a, c) => String(a.iso).localeCompare(String(c.iso)));
    const items = ev.map(e =>
      `<li class="mb-hist-item"><span class="mb-hist-dot" aria-hidden="true"></span>
         <div><b>${esc(e.label)}</b><span>${esc(fmtDT(e.iso))}</span></div></li>`).join('');
    return `<section class="bk-panel"><h3>Booking activity</h3><ol class="mb-hist">${items}</ol></section>`;
  }

  /* Contact support about this booking. Reuses the existing support-ticket
     system; the booking reference and category travel in the subject/body. */
  const SUPPORT_CATEGORIES = ['Cancellation', 'Refund', 'Reschedule', 'Payment', 'Booking change', 'Other'];
  function supportDialogHtml(b) {
    const opts = SUPPORT_CATEGORIES.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
    return `<div class="mb-detail mb-qdialog">
        <div class="mb-dhead"><div class="mb-dhead-main">
          <span class="mb-kind-tag">Support</span><h2>Contact support</h2>
          <p>About ${esc(b.title)}${b.subtitle ? ' · ' + esc(b.subtitle) : ''} · ${esc(b.id)}</p>
        </div><button type="button" class="bk-close" data-mb="close" aria-label="Close">&times;</button></div>
        <label class="mbq-reason"><span>What is this about?</span>
          <select id="mbSupCat" class="mbs-select">${opts}</select></label>
        <label class="mbq-reason"><span>How can we help?</span>
          <textarea id="mbSupMsg" rows="4" placeholder="Describe your issue"></textarea></label>
        <p class="bk-price-note">Your booking reference <b>${esc(b.id)}</b> is attached automatically.</p>
        <div class="mb-detail-actions">
          <button type="button" class="tx-btn tx-btn-primary" data-mb="support-send" data-id="${esc(b.id)}">Send to support</button>
          <button type="button" class="tx-btn tx-btn-ghost" data-mb="support-back" data-id="${esc(b.id)}">Back</button>
        </div>
      </div>`;
  }
  function openSupportDialog(b) {
    const ov = document.getElementById('mbOverlay');
    ov.innerHTML = supportDialogHtml(b);
    ov.classList.add('is-open');
    document.body.classList.add('bk-locked');
    armIcons(ov);
  }

  /* The customer's cancellation requests, fetched once per refresh and attached
     to their bookings so the detail view can show "requested → refunded" and the
     refund's own progress. Best-effort: a failure leaves bookings untracked
     rather than failing the whole list. */
  async function attachCancellations() {
    if (!(typeof BookingApi !== 'undefined' && BookingApi.listCancellationRequests)) return;
    let data;
    try { data = await BookingApi.listCancellationRequests(); }
    catch (e) { return; }
    const byRef = {};
    (data.items || []).forEach(x => { if (!byRef[x.booking_ref]) byRef[x.booking_ref] = x; });
    rows.forEach(r => { r.cancellation = byRef[r.ref] || byRef[r.id] || null; });
  }

  /** The open cancellation request on a booking, if any — its reference, status
   *  and the refund's progress. Shown in the detail overlay. */
  function requestPanel(b) {
    const c = b.cancellation;
    if (!c) return '';
    const t = /reject/.test(c.status) ? 'cancelled' : /refund/.test(c.status) ? 'ok' : 'wait';
    const refund = c.refund
      ? `<div class="bk-ref"><span>Refund</span><b>${esc(c.refund.status_label)}${c.refund.amount ? ' · ' + esc(money(c.refund.amount)) : ''}</b></div>`
      : (c.refund_amount != null ? `<div class="bk-ref"><span>Refund</span><b>${esc(money(c.refund_amount))} approved</b></div>` : '');
    return `<section class="bk-panel mb-cancel"><div class="bk-panel-head"><h3>Cancellation request</h3>
        <span class="mb-pay-pill is-${t}">${esc(c.status_label || c.status)}</span></div>
      <dl class="bk-refs">
        <div class="bk-ref"><span>Reference</span><b>${esc(c.cancellation_ref)}</b></div>
        <div class="bk-ref"><span>Raised on</span><b>${esc(fmt(c.created_at))}</b></div>
        ${refund}
      </dl>
      ${c.reason ? `<p class="bk-price-note">Reason: ${esc(c.reason)}</p>` : ''}</section>`;
  }

  /* THE REVIEWED CANCELLATION FLOW. The card/detail "Request cancellation" opens
     this: a DEMO refund estimate (from the server's policy), a reason, and a
     confirm that raises a desk-reviewed request — it does NOT cancel the booking
     outright. The booking is cancelled, and any refund moved, by the admin desk.
     The instant self-cancel endpoint still exists; this is the richer path. */
  function quoteDialogHtml(b, q) {
    const rows = (q.components || []).map(c => `
      <div class="mbq-row">
        <span class="mbq-label">${esc(c.label)}${c.note ? `<em>${esc(c.note)}</em>` : ''}</span>
        <span class="mbq-paid">${esc(money(c.paid))}</span>
        <span class="mbq-ref ${c.refundable > 0 ? 'is-ok' : 'is-zero'}">${esc(money(c.refundable))}</span>
      </div>`).join('');
    const body = q.eligible
      ? `<div class="mbq-table">
           <div class="mbq-row mbq-head"><span class="mbq-label">Component</span><span class="mbq-paid">Paid</span><span class="mbq-ref">Refundable</span></div>
           ${rows}
           ${q.service_fee ? `<div class="mbq-row"><span class="mbq-label">Platform service fee</span><span class="mbq-paid">—</span><span class="mbq-ref is-zero">−${esc(money(q.service_fee))}</span></div>` : ''}
         </div>
         <div class="mbq-totals">
           <div><span>Cancellation charge</span><b>${esc(money(q.cancellation_charge))}</b></div>
           <div class="is-ref"><span>Estimated refund</span><b>${esc(money(q.refundable_total))}</b></div>
         </div>
         <p class="bk-price-note">${esc(q.note)}</p>
         <label class="mbq-reason"><span>Reason for cancelling <em>(optional)</em></span>
           <textarea id="mbCancelReason" rows="2" placeholder="Let us know why, so we can help"></textarea></label>
         <div class="mb-detail-actions">
           <button type="button" class="tx-btn tx-btn-primary" data-mb="cancel-confirm" data-id="${esc(b.id)}">Request cancellation</button>
           <button type="button" class="tx-btn tx-btn-ghost" data-mb="cancel-back" data-id="${esc(b.id)}">Back</button>
         </div>`
      : `<div class="mbq-ineligible">${esc(q.reason || 'This booking cannot be cancelled online. Please contact support.')}</div>
         <div class="mb-detail-actions">
           <button type="button" class="tx-btn tx-btn-ghost" data-mb="cancel-back" data-id="${esc(b.id)}">Back</button>
         </div>`;
    return `<div class="mb-detail mb-qdialog">
        <div class="mb-dhead"><div class="mb-dhead-main">
          <span class="mb-kind-tag">Cancellation</span>
          <h2>Cancel ${esc(b.title)}</h2>
          ${b.subtitle ? `<p>${esc(b.subtitle)} · ${esc(b.id)}</p>` : `<p>${esc(b.id)}</p>`}
        </div><button type="button" class="bk-close" data-mb="close" aria-label="Close">&times;</button></div>
        ${body}
      </div>`;
  }

  async function openCancelDialog(b) {
    const ov = document.getElementById('mbOverlay');
    ov.innerHTML = '<div class="mb-detail"><p class="bk-price-empty" style="padding:30px 22px">Loading cancellation details…</p></div>';
    ov.classList.add('is-open');
    document.body.classList.add('bk-locked');
    let q;
    try { q = await BookingApi.cancellationQuote(b.id); }
    catch (e) { closeDetail(); showToast('We could not load the cancellation details. Please try again.'); return; }
    ov.innerHTML = quoteDialogHtml(b, q);
    armIcons(ov);
  }

  /* ---------------------------------------------------------------------
     RESCHEDULE (date change). Pick a new date, see priced demo alternatives,
     choose one, then raise a desk-reviewed request. A reschedule is PAYABLE,
     never a refund; the change is applied after the desk approves it. */
  let rschState = null;

  async function attachReschedules() {
    if (!(typeof BookingApi !== 'undefined' && BookingApi.listRescheduleRequests)) return;
    let data;
    try { data = await BookingApi.listRescheduleRequests(); } catch (e) { return; }
    const byRef = {};
    (data.items || []).forEach(x => { if (!byRef[x.booking_ref]) byRef[x.booking_ref] = x; });
    rows.forEach(r => { r.reschedule = byRef[r.ref] || byRef[r.id] || null; });
  }

  function reschedulePanel(b) {
    const r = b.reschedule;
    if (!r) return '';
    const t = /reject/.test(r.status) ? 'cancelled' : /approv/.test(r.status) ? 'ok' : 'wait';
    return `<section class="bk-panel mb-cancel"><div class="bk-panel-head"><h3>Reschedule request</h3>
        <span class="mb-pay-pill is-${t}">${esc(r.status_label || r.status)}</span></div>
      <dl class="bk-refs">
        <div class="bk-ref"><span>Reference</span><b>${esc(r.reschedule_ref)}</b></div>
        <div class="bk-ref"><span>New date</span><b>${esc(fmt(r.new_travel_date))}</b></div>
        <div class="bk-ref"><span>New flight</span><b>${esc(r.new_flight_number)}</b></div>
        ${r.amount_payable != null ? `<div class="bk-ref"><span>Amount payable</span><b>${esc(money(r.amount_payable))}</b></div>` : ''}
      </dl>
      ${r.original_flight_number ? `<p class="bk-price-note">Original: ${esc(r.original_flight_number)} · ${esc(fmt(r.original_travel_date))}</p>` : ''}
      ${r.reason ? `<p class="bk-price-note">Reason: ${esc(r.reason)}</p>` : ''}</section>`;
  }

  function _plusDays(n) {
    const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10);
  }
  function rschHeaderHtml(b) {
    return `<div class="mb-dhead"><div class="mb-dhead-main">
        <span class="mb-kind-tag">Reschedule</span>
        <h2>Change your flight date</h2>
        <p>${esc(b.title)}${b.subtitle ? ' · ' + esc(b.subtitle) : ''} · ${esc(b.id)}</p>
      </div><button type="button" class="bk-close" data-mb="close" aria-label="Close">&times;</button></div>`;
  }

  function openRescheduleDialog(b) {
    rschState = { booking: b, options: [], date: (rschState && rschState.date) || _plusDays(7), picked: null };
    const ov = document.getElementById('mbOverlay');
    ov.innerHTML = `<div class="mb-detail mb-qdialog">
      ${rschHeaderHtml(b)}
      <div class="mbr-datebar">
        <label for="mbRschDate"><span>New travel date</span>
          <input type="date" id="mbRschDate" value="${esc(rschState.date)}" min="${esc(_plusDays(1))}"></label>
        <button type="button" class="tx-btn tx-btn-primary" data-mb="rsch-find" data-id="${esc(b.id)}">Find flights</button>
      </div>
      <div id="mbRschOptions"></div>
      <div id="mbRschConfirm"></div>
      <div class="mb-detail-actions"><button type="button" class="tx-btn tx-btn-ghost" data-mb="rsch-back" data-id="${esc(b.id)}">Back</button></div>
    </div>`;
    ov.classList.add('is-open');
    document.body.classList.add('bk-locked');
    armIcons(ov);
  }

  async function findRescheduleOptions(b) {
    const dateEl = document.getElementById('mbRschDate');
    const date = (dateEl && dateEl.value) || rschState.date;
    const host = document.getElementById('mbRschOptions');
    const conf = document.getElementById('mbRschConfirm');
    if (conf) conf.innerHTML = '';
    host.innerHTML = '<p class="bk-price-empty">Finding flights…</p>';
    let data;
    try { data = await BookingApi.rescheduleOptions(b.id, date); }
    catch (e) { host.innerHTML = '<p class="bk-price-empty">We could not load flights. Please try again.</p>'; return; }
    rschState.date = date; rschState.options = data.options || []; rschState.picked = null;
    if (!data.eligible) { host.innerHTML = `<div class="mbq-ineligible">${esc(data.reason || 'This booking cannot be rescheduled online.')}</div>`; return; }
    if (!rschState.options.length) { host.innerHTML = '<p class="bk-price-empty">No alternative flights on this date. Try another date.</p>'; return; }
    const rows = rschState.options.map(o => `
      <button type="button" class="mbr-opt" data-mb="rsch-pick" data-id="${esc(b.id)}" data-flight="${esc(o.flight_key)}">
        <span class="mbr-opt-main"><b>${esc(o.airline)} ${esc(o.flight_number)}</b>
          <span>${esc(o.departure || '')}${o.arrival ? ' – ' + esc(o.arrival) : ''}${o.duration_label ? ' · ' + esc(o.duration_label) : ''}</span></span>
        <span class="mbr-opt-fare"><b>${esc(money(o.amount_payable))}</b><span>payable</span></span>
      </button>`).join('');
    host.innerHTML = `<p class="mbr-fee">Change fee ${esc(money(data.change_fee))} · fares for ${esc(fmt(date))}. A reschedule is payable, never refunded.</p>
      <div class="mbr-opts">${rows}</div>`;
    armIcons(host);
  }

  function pickRescheduleOption(b, flightKey) {
    const o = (rschState.options || []).find(x => x.flight_key === flightKey);
    if (!o) return;
    rschState.picked = o;
    document.querySelectorAll('#mbRschOptions .mbr-opt').forEach(el =>
      el.classList.toggle('is-sel', el.dataset.flight === flightKey));
    const conf = document.getElementById('mbRschConfirm');
    conf.innerHTML = `
      <div class="mbr-summary">
        <div class="mbr-summary-h">New: <b>${esc(o.airline)} ${esc(o.flight_number)}</b> · ${esc(fmt(rschState.date))}</div>
        <div class="mbq-totals">
          <div><span>Fare difference</span><b>${o.fare_difference > 0 ? esc(money(o.fare_difference)) : 'No extra fare'}</b></div>
          <div><span>Change fee</span><b>${esc(money(o.change_fee))}</b></div>
          <div class="is-ref"><span>Amount payable</span><b>${esc(money(o.amount_payable))}</b></div>
        </div>
        <p class="bk-price-note">Demo estimate — payable, never refunded. Applied after our team reviews the request.</p>
        <label class="mbq-reason"><span>Reason <em>(optional)</em></span><textarea id="mbRschReason" rows="2" placeholder="Let us know why"></textarea></label>
        <div class="mb-detail-actions">
          <button type="button" class="tx-btn tx-btn-primary" data-mb="rsch-confirm" data-id="${esc(b.id)}">Request reschedule</button>
        </div>
      </div>`;
    conf.scrollIntoView({ block: 'nearest' });
  }

  function priceDropPanel(b) {
    if (b.kind !== 'flight' || isCancelled(b)) return '';
    return '<section class="bk-panel" id="mbPriceDrop" data-booking-ref="' + esc(b.ref || b.id) + '">'
      + '<h3>Price Drop Protection</h3>'
      + '<p class="bk-price-empty">Loading\u2026</p>'
      + '</section>';
  }

  function detailHtml(b) {
    const cancelled = isCancelled(b);
    const isFlight = b.kind === 'flight';
    const t = tone(b);
    const pax = (b.passengers || []).map((p, i) => {
      const seat = (b.seats && b.seats[i]) || p.seat;
      return `<li>${esc([p.title, p.first, p.last].filter(Boolean).join(' '))}
         <span>${esc(cap(p.kind) || 'Adult')}${seat ? ' · Seat ' + esc(seat) : ''}</span></li>`;
    }).join('');
    const addons = (b.addons || []).length
      ? b.addons.map(a => `<li>${esc(a.name)}<span>${a.price ? esc(money(a.price)) : 'Free'}</span></li>`).join('')
      : '<li class="is-muted">None</li>';
    const fare = ((b.pricing || {}).lines || []).map(l =>
      `<div class="bk-price-line${l.amount < 0 ? ' is-discount' : ''}"><span>${esc(l.label)}</span><span>${l.free ? 'Included' : esc(money(l.amount))}</span></div>`).join('');
    /* An airline PNR is null until the airline issues one. Saying so, rather
       than hiding the row, reads as a ticket still to come instead of one
       forgotten — and never fabricates a number. */
    const pnrVal = b.pnr ? esc(b.pnr) : (isFlight && b.demo === false ? 'Pending — issued on ticketing' : '—');

    /* NOT a <header>: main.css carries a global `header { position: fixed }`
       for the site nav bar, which matched this overlay's header and pinned it
       to the viewport top, so the refs row slid up underneath it. A plain div
       cannot be caught by that rule. */
    return `<div class="mb-detail">
        <div class="mb-dhead">
          <div class="mb-dhead-main">
            <span class="mb-kind-tag">${esc(b.kindLabel)}</span>
            <h2>${esc(b.title)}</h2>
            ${b.subtitle ? `<p>${esc(b.subtitle)}</p>` : ''}
            <span class="mb-dstatus is-${t}">${esc(b.status)}</span>
          </div>
          <button type="button" class="bk-close" data-mb="close" aria-label="Close">&times;</button>
        </div>
        <dl class="bk-refs">
          <div class="bk-ref"><span>Booking ID</span><b>${esc(b.id)}</b></div>
          ${isFlight ? `<div class="bk-ref"><span>PNR</span><b>${pnrVal}</b></div>` : ''}
          ${b.ticketNumber ? `<div class="bk-ref"><span>Ticket</span><b>${esc(b.ticketNumber)}</b></div>` : ''}
          <div class="bk-ref"><span>Travel date</span><b>${esc(fmt(b.travelDate))}</b></div>
          <div class="bk-ref"><span>Booked on</span><b>${esc(fmt(b.bookedAt))}</b></div>
          ${cancelled ? `<div class="bk-ref"><span>Cancelled on</span><b>${esc(fmt(b.cancelledAt))}</b></div>` : ''}
        </dl>
        ${segmentsPanel(b)}
        ${itineraryPanel(b)}
        <section class="bk-panel"><h3>Travellers</h3><ul class="bk-list">${pax || '<li class="is-muted">—</li>'}</ul></section>
        <section class="bk-panel"><h3>Add-ons</h3><ul class="bk-list">${addons}</ul></section>
        <section class="bk-panel"><h3>Fare</h3>${fare}
          <div class="bk-price-total"><span>Total</span><span>${esc(money(b.total))}</span></div></section>
        ${gstPanel(b)}
        ${paymentPanel(b)}
        ${cancelPanel(b)}
        ${requestPanel(b)}
        ${reschedulePanel(b)}
        ${priceDropPanel(b)}
        ${historyPanel(b)}
        <div class="mb-detail-actions">
          ${cancelled
            ? `<button type="button" class="tx-btn tx-btn-ghost" data-mb="ticket" data-id="${esc(b.id)}">View cancelled ticket</button>`
            : (isFlight && !b.eticketEligible
                /* Issue #2 gate: no Download-ticket action until the booking is
                   paid and confirmed. An honest status line stands in its place;
                   the backend refuses a ticket for it regardless. */
                ? `<p class="mb-ticket-note">Your e-ticket will be available here once your payment is confirmed.</p>`
                : `<button type="button" class="tx-btn tx-btn-primary" data-mb="ticket" data-id="${esc(b.id)}">Download ticket</button>`)}
          ${(isFlight && !cancelled && b.invoiceAvailable)
            ? `<button type="button" class="tx-btn tx-btn-ghost" data-mb="invoice" data-id="${esc(b.id)}">Download invoice</button>`
            : ''}
          ${(isFlight && !cancelled && !b.cancellation && !b.reschedule)
            ? `<button type="button" class="tx-btn tx-btn-ghost" data-mb="reschedule" data-id="${esc(b.id)}">Request reschedule</button>`
            : ''}
          ${(!cancelled && !b.cancellation)
            ? `<button type="button" class="tx-btn tx-btn-ghost is-danger" data-mb="cancel" data-id="${esc(b.id)}">Request cancellation</button>`
            : ''}
          <button type="button" class="tx-btn tx-btn-ghost" data-mb="support" data-id="${esc(b.id)}">Contact support</button>
          <button type="button" class="tx-btn tx-btn-ghost" data-mb="close">Close</button>
        </div>
      </div>`;
  }

  function openDetail(b) {
    const ov = document.getElementById('mbOverlay');
    ov.innerHTML = detailHtml(b);
    ov.classList.add('is-open');
    document.body.classList.add('bk-locked');
    armIcons(ov);
    const pdHost = ov.querySelector('#mbPriceDrop');
    if (pdHost && typeof FlightPriceDrop !== 'undefined') {
      FlightPriceDrop.mountList(pdHost, { bookingRef: pdHost.dataset.bookingRef });
    }
  }
  function closeDetail() {
    const ov = document.getElementById('mbOverlay');
    ov.classList.remove('is-open');
    ov.innerHTML = '';
    document.body.classList.remove('bk-locked');
  }

  /* Download the tax invoice (Phase 3): fetch the authed PDF and save it. A
     409 means there is no captured payment yet, so there is no invoice — an
     honest message, not a failure. */
  async function downloadInvoice(b) {
    try {
      const { blob, filename } = await BookingApi.downloadInvoice(b.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
    } catch (err) {
      showToast(err && err.status === 409
        ? 'An invoice will be available once your payment is confirmed.'
        : 'We could not download the invoice. Please try again or contact support.');
    }
  }

  function bind() {
    document.addEventListener('click', async e => {
      const btn = e.target.closest('[data-mb]');
      if (!btn) return;
      const act = btn.dataset.mb;
      if (act === 'close') return closeDetail();

      const b = rows.find(x => x.id === btn.dataset.id);
      if (!b) return;

      if (act === 'inspdf') return insurancePdf(b, btn);
      if (act === 'pay') return startPayment(b);
      if (act === 'view') return openDetail(b);
      if (act === 'ticket') return BookingTicket.handle('download', b);
      if (act === 'invoice') return downloadInvoice(b);

      /* The reviewed cancellation flow (Phase 3): quote -> confirm -> a
         desk-reviewed REQUEST, not an instant cancel. */
      if (act === 'cancel') return openCancelDialog(b);
      if (act === 'cancel-back') return openDetail(b);

      /* Contact support (Phase 3C): reuse the support-ticket system. */
      if (act === 'support') return openSupportDialog(b);
      if (act === 'support-back') return openDetail(b);
      if (act === 'support-send') {
        const cat = (document.getElementById('mbSupCat') || {}).value || 'Other';
        const msg = ((document.getElementById('mbSupMsg') || {}).value || '').trim();
        if (!msg) { showToast('Please describe your issue so we can help.'); return; }
        btn.disabled = true;
        const subject = `${cat} — ${b.title} (${b.id})`;
        const description = `Booking: ${b.id}\nFlight: ${b.title}${b.subtitle ? ' (' + b.subtitle + ')' : ''}\nCategory: ${cat}\n\n${msg}`;
        let id = '';
        try {
          const res = await BookingApi.createSupportTicket(subject, description);
          id = (res && (res.id || res.ticket_id || res.reference)) || '';
        } catch (err) {
          btn.disabled = false;
          showToast((err && err.message) || 'We could not send your message. Please try again.');
          return;
        }
        showToast(`Support request ${id ? '#' + id + ' ' : ''}raised. Our team will get back to you.`);
        const nb = rows.find(x => x.id === b.id);
        if (nb) openDetail(nb); else closeDetail();
        return;
      }

      /* Reschedule (Phase 3B): date -> priced options -> confirm -> request. */
      if (act === 'reschedule') return openRescheduleDialog(b);
      if (act === 'rsch-find') return findRescheduleOptions(b);
      if (act === 'rsch-pick') return pickRescheduleOption(b, btn.dataset.flight);
      if (act === 'rsch-back') return openDetail(b);
      if (act === 'rsch-confirm') {
        const o = rschState && rschState.picked;
        if (!o) return;
        const reasonEl = document.getElementById('mbRschReason');
        const reason = reasonEl ? reasonEl.value.trim() : '';
        btn.disabled = true;
        let ref = '';
        try {
          const res = await BookingApi.requestReschedule(b.id, o.flight_key, rschState.date, reason);
          ref = (res && (res.reschedule_ref)) || '';
        } catch (err) {
          btn.disabled = false;
          showToast((err && err.message) || 'We could not raise your reschedule request. Please try again.');
          return;
        }
        showToast(`Reschedule request ${ref} raised. Our team will review it and update you here.`);
        await refresh();
        const nb = rows.find(x => x.id === b.id);
        if (nb) openDetail(nb); else closeDetail();
        return;
      }
      if (act === 'cancel-confirm') {
        const reasonEl = document.getElementById('mbCancelReason');
        const reason = reasonEl ? reasonEl.value.trim() : '';
        btn.disabled = true;
        let ref = '';
        try {
          const res = await BookingApi.requestCancellation(b.id, reason);
          ref = (res && (res.cancellation_id || res.cancellation_ref)) || '';
        } catch (err) {
          btn.disabled = false;
          showToast((err && err.message) || 'We could not raise your cancellation request. Please try again.');
          return;
        }
        showToast(`Cancellation request ${ref} raised. Our team will review it and update you here.`);
        await refresh();
        const nb = rows.find(x => x.id === b.id);
        if (nb) openDetail(nb); else closeDetail();
        return;
      }
    });

    document.getElementById('mbOverlay').addEventListener('click', e => {
      if (e.target.id === 'mbOverlay') closeDetail();
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') closeDetail();
    });
  }

  /* ?payment_return=hdfc&kind=...&ref=... -- back from a hosted payment page.

     Our server put these here after asking the provider about the order, so
     they say only WHICH booking to show; the screen then asks the server again,
     through reconcile, what happened to it. Removed from the address bar at
     once so a reload or a shared link does not replay the confirming screen. */
  let returnHandled = false;
  function handlePaymentReturn() {
    const q = new URLSearchParams(window.location.search);
    const from = q.get('payment_return');
    if (!from || returnHandled) return null;
    returnHandled = true;
    const back = { from, ref: q.get('ref') || '', kind: q.get('kind') || '' };
    try {
      q.delete('payment_return'); q.delete('kind'); q.delete('ref');
      const rest = q.toString();
      window.history.replaceState(null, '', window.location.pathname + (rest ? '?' + rest : ''));
    } catch { /* cosmetic only */ }
    return back;
  }

  async function init() {
    if (!document.getElementById('mbList')) return;
    const back = handlePaymentReturn();
    bind();
    await refresh();

    if (back) {
      const b = rows.find(r => String(r.ref || r.id) === back.ref);
      if (b && BookingPay.supports(back.kind || b.kind)) {
        const ov = document.getElementById('mbOverlay');
        ov.innerHTML = '';
        ov.classList.add('is-open');
        document.body.classList.add('bk-locked');
        BookingPay.resume({
          ref: back.ref, kind: back.kind || b.kind, title: b.title || b.id, host: ov,
          onDone: async () => { closeDetail(); await refresh(); },
        });
      } else {
        showToast('We are confirming your payment with the bank. Your booking will '
          + 'update here as soon as it is confirmed.');
      }
      return;
    }

    /* ?pay=REF -- open payment for one booking on arrival.

       The account panel lists bookings but deliberately has no payment screen
       of its own, so its Pay button sends the traveller here. Dropping them on
       the list and leaving them to find the same booking again is a worse
       answer than carrying the reference across.

       Ignored in silence when the booking is missing or not payable: the list
       is already on screen and is the honest fallback, and a reference in a URL
       is not evidence of anything -- payable() and the server's own
       paymentConfig(ref) still decide. */
    /* ?open=REF -- a notification sent the traveller here for one booking.
       Shows that booking's own detail view; a reference that is not in the
       traveller's list is ignored, same as ?pay. */
    const openRef = new URLSearchParams(window.location.search).get('open');
    if (openRef) {
      const ob = rows.find(r => String(r.ref || r.id) === openRef);
      if (ob) openDetail(ob);
    }

    const want = new URLSearchParams(window.location.search).get('pay');
    if (!want) return;
    const b = rows.find(r => String(r.ref || r.id) === want);
    if (b && payable(b)) startPayment(b);
  }

  /* detailHtml exposed so a browser test can render the per-segment panel. */
  return { init, refresh, detailHtml };
})();

document.addEventListener('DOMContentLoaded', MyBookings.init);
if (document.readyState !== 'loading') MyBookings.init();
