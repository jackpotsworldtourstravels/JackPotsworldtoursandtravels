/* Admin Portal — Cab Management
   ============================================================================
   Six sidebar items under B2C › Cab Management:
     cab-dashboard · cab-bookings (list + detail) · cab-drivers · cab-vehicles ·
     cab-suppliers · cab-pricing
   Registered in admin.js (sectionTitles, B2C_RELOAD_ON_VISIT, loadSection).

   DATA: the cab admin API, /api/admin/cabs (backend/app/routers/admin_cab.py).
   Every number, status, fare and permission decision is the SERVER's; this
   file only displays it and sends the admin's requests. Nothing is kept in
   browser storage.

   PERMISSIONS (enforced by the server; the UI only hides what would be refused):
     b2c.cabs.view                         read every screen
     b2c.cabs.manage                       bookings, drivers, vehicles, suppliers
     b2c.cabs.manage + b2c.pricing.manage  pricing writes
   Refunds are NOT made here: a cancelled paid booking opens a request on the
   shared Cancellations & Refunds desk, which has its own permissions and
   maker-checker approval. This screen shows that request's status and links to it.

   UI: reuses the portal's own pieces — .panel, .b2cd KPI/card blocks,
   .filter-bar, .table-wrap, .pagination (renderPagination), .modal-overlay,
   .form-grid/.form-field and the Visa desk's .vza-* modal/tab/switch styles.
   Cab-only rules live in admin-cab.css (.cba-*). */
(function () {
  'use strict';

  const BASE = (typeof API_BASE !== 'undefined' ? API_BASE : '') + '/api/admin/cabs';
  const PAGE_SIZE = 20;
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s == null ? '' : s))
    : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
  const inr = n => (n == null || n === '' ? '—' : '₹' + Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 }));
  const TZ = { timeZone: 'Asia/Kolkata' };
  const asDate = s => { if (!s) return null; const d = new Date(String(s).length === 10 ? s + 'T00:00:00+05:30' : s); return isNaN(d) ? null : d; };
  const fmtDate = s => { const d = asDate(s); return d ? d.toLocaleDateString('en-IN', Object.assign({ day: '2-digit', month: 'short', year: 'numeric' }, TZ)) : '—'; };
  const fmtTime = s => { const d = asDate(s); return d ? d.toLocaleTimeString('en-IN', Object.assign({ hour: '2-digit', minute: '2-digit' }, TZ)) : ''; };
  const fmtDT = s => { const d = asDate(s); return d ? d.toLocaleString('en-IN', Object.assign({ day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }, TZ)) : '—'; };
  const istToday = () => new Date().toLocaleDateString('en-CA', TZ);
  const opts = (list, cur) => list.map(o => {
    const v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o;
    return `<option value="${esc(v)}"${String(v) === String(cur == null ? '' : cur) ? ' selected' : ''}>${esc(t)}</option>`;
  }).join('');
  const field = (label, control, wide) => `<div class="form-field${wide ? ' vza-wide' : ''}"><label>${esc(label)}</label>${control}</div>`;

  /* Labels for codes the server sends — presentation only. */
  const STATUS = { pending: 'Pending payment', confirmed: 'Confirmed', driver_assigned: 'Driver assigned', on_trip: 'On trip',
    completed: 'Completed', cancelled: 'Cancelled', no_show: 'No show' };
  const STATUS_ORDER = ['pending', 'confirmed', 'driver_assigned', 'on_trip', 'completed', 'cancelled', 'no_show'];
  const TRIP = { oneway: 'One way', round: 'Round trip', rental: 'Local rental', airport: 'Airport transfer' };
  const CATS = [['hatchback', 'Hatchback'], ['sedan', 'Sedan'], ['suv', 'SUV'], ['premium', 'Premium']];
  const catLabel = c => (CATS.find(x => x[0] === c) || [c, c || '—'])[1];
  const PAY = { unpaid: 'Unpaid', created: 'Payment started', pending: 'Payment pending', processing: 'Payment processing',
    authorized: 'Authorised', captured: 'Paid', failed: 'Payment failed', cancelled: 'Payment cancelled', expired: 'Payment expired', refunded: 'Refunded' };
  const REFUND = { not_applicable: 'No refund due', requested: 'Refund requested', initiated: 'Refund approved — to be paid',
    processing: 'Refund processing', refunded: 'Refunded', rejected: 'Refund rejected', no_refund: 'No refund under the policy' };
  const DAVAIL = { available: 'Available', off_duty: 'Off duty', on_trip: 'On trip', inactive: 'Inactive' };
  const VAVAIL = { available: 'Available', on_trip: 'On trip', maintenance: 'In maintenance', inactive: 'Inactive' };
  const LICENCE = { valid: 'Valid', expiring: 'Expiring soon', expired: 'Expired', missing: 'Missing' };
  const statusBadge = code => `<span class="cba-st" data-st="${esc(code)}">${esc(STATUS[code] || code)}</span>`;
  const payBadge = code => `<span class="cba-pay" data-pay="${esc(code)}">${esc(PAY[code] || code || '—')}</span>`;
  const refundBadge = code => `<span class="cba-ref" data-ref="${esc(code)}">${esc(REFUND[code] || code)}</span>`;
  const availBadge = (code, map) => `<span class="cba-av" data-av="${esc(code)}">${esc((map || DAVAIL)[code] || code)}</span>`;

  /* TripJack — the second cab supplier (cab_supplier_service.py). A booking's
     own `source_supplier` is "fleet" (our own cars — the vast majority, no
     badge shown) or "tripjack". `tripjack_demo` is true ONLY when the vendor
     side ran against the mock supplier (CAB_SUPPLIER=mock), never a real
     TripJack call — see customer_cab_admin_service._is_demo_run. That demo
     badge must never be dropped for a TripJack-sourced row: a mock supplier
     confirmation must never be mistaken for a real one. */
  const TJ_STATUS = {
    not_started: 'Awaiting vendor booking', creation_failed: 'Vendor booking failed — retry',
    booking_creation_unknown: 'Vendor booking status unknown', creating: 'Creating vendor booking…',
    booking_created: 'Vendor booking created', price_increase_pending_consent: 'Awaiting price-increase consent',
    payment_pending: 'Awaiting supplier payment', paying: 'Paying supplier…', payment_failed: 'Supplier payment failed — retry',
    payment_unknown: 'Supplier payment unknown',
    //: Neither phrase below claims TripJack confirmed the ride itself —
    //: nothing in this lifecycle (mock or real) ever establishes that. Both
    //: describe the SUPPLIER PAYMENT only. See the Phase 3 audit.
    payment_awaiting_manual_verification: 'Supplier payment received — verification pending',
    paid: 'Supplier payment verified', failed_permanent: 'Supplier booking failed',
  };
  const supplierBadge = b => {
    if (b.source_supplier !== 'tripjack') return '';
    const demo = b.tripjack_demo ? ' <span class="cba-demo" title="Mock TripJack data — not a real supplier confirmation">DEMO</span>' : '';
    const st = b.tripjack_booking_status;
    return ` <span class="cba-tj" data-tj="${esc(st || 'not_started')}">TripJack · ${esc(TJ_STATUS[st] || st || 'awaiting')}</span>${demo}`;
  };

  /* ---------------------------------------------------------------- API */
  function api(method, path, body, params) {
    const headers = typeof authHeaders === 'function' ? authHeaders() : {};
    return axios({ method, url: BASE + path, data: body, params, headers }).then(r => r.data);
  }
  /* What a refused call means to an admin. The server's own message is shown
     whenever it sent one (409 conflicts and 422 business rules explain themselves). */
  function errText(err, fallback) {
    const r = err && err.response;
    if (!r) return 'Could not reach the server. Check the connection and try again.';
    const d = r.data && r.data.detail;
    let msg = '';
    if (typeof d === 'string') msg = d;
    else if (Array.isArray(d)) msg = d.map(x => (x && x.msg ? String(x.msg).replace(/^Value error, /, '') : '')).filter(Boolean).join(' ');
    else if (d && typeof d === 'object') msg = d.message || '';
    if (r.status === 401) return 'Your session has expired. Please sign in again.';
    if (r.status === 403) return msg && !/^Not authenticated$/.test(msg) ? msg : 'Your admin account does not have permission for this.';
    if (r.status === 404) return msg || 'Not found — it may have been removed.';
    if (r.status === 429) return 'Too many requests. Wait a moment and try again.';
    if (r.status >= 500) return 'The server could not complete this. Try again shortly; if it keeps failing, check the server log.';
    return msg || fallback || 'The request was refused.';
  }

  /* Permissions — from /api/auth/me (adminCan). super_admin passes everything. */
  let perms = null;
  /* Whether the shared Cancellations & Refunds desk would admit this admin --
     the same two checks the server makes (admin_cancellations.py): the B2C
     domain gate (super admin, or an explicit b2c.* scope other than the cab
     ones) AND `customer.view` for its list. A super admin holds refund.view but
     deliberately not customer.view, so the desk refuses it; such users get the
     refund position read-only on the cab booking instead of a link to a 403.
     Display only -- the server decides. */
  const CAB_ONLY_SCOPES = ['b2c.cabs.view', 'b2c.cabs.manage'];
  function canUseRefundDesk(me) {
    const held = (me && me.permissions) || [];
    const inDomain = me && (me.role === 'super_admin' || held.some(c => /^b2c\./.test(c) && CAB_ONLY_SCOPES.indexOf(c) === -1));
    return !!inDomain && held.indexOf('customer.view') !== -1;
  }
  function loadPerms() {
    if (perms) return Promise.resolve(perms);
    const can = c => (typeof adminCan === 'function' ? adminCan(c).catch(() => false) : Promise.resolve(false));
    const me = typeof adminMe === 'function' ? adminMe().catch(() => ({})) : Promise.resolve({});
    return Promise.all([can('b2c.cabs.manage'), can('b2c.pricing.manage'), me]).then(([m, p, who]) => {
      perms = { manage: !!m, price: !!m && !!p, desk: canUseRefundDesk(who) };
      setTimeout(() => { perms = null; }, 60000); // re-read after a minute: grants change
      return perms;
    });
  }

  function toast(msg) {
    let t = document.getElementById('vzaToast');
    if (!t) { t = document.createElement('div'); t.id = 'vzaToast'; t.className = 'vza-toast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
    t.textContent = msg; t.classList.add('is-on');
    clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('is-on'), 3200);
  }
  const loading = (host, what) => { host.innerHTML = `<p class="vza-empty cba-loading" role="status">Loading ${esc(what)}…</p>`; };
  const failed = (host, err, retry) => {
    host.innerHTML = `<div class="vza-banner cba-banner cba-error" role="alert"><b>Could not load this screen.</b> ${esc(errText(err))}
      <button type="button" class="btn btn-ghost btn-sm" data-retry>Try again</button></div>`;
    host.querySelector('[data-retry]').addEventListener('click', retry);
  };
  const denied = err => !!(err && err.response && err.response.status === 403);
  const readOnlyNote = what => `<div class="vza-banner cba-banner" role="note">Read-only: your account can view ${esc(what)} but not change them (needs <code>b2c.cabs.manage</code>).</div>`;

  /* -------------------------------------------------------------- modal */
  let modalOpen = false;
  function modal(html, onMount) {
    const ov = document.getElementById('cbaModalOverlay');
    const body = document.getElementById('cbaModalBody');
    body.innerHTML = html;
    ov.classList.add('open');
    modalOpen = true;
    const close = () => { ov.classList.remove('open'); body.innerHTML = ''; modalOpen = false; document.removeEventListener('keydown', onKey); };
    const onKey = e => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    ov.onclick = e => { if (e.target === ov) close(); };
    body.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', close));
    const first = body.querySelector('input:not([type=hidden]):not([disabled]),select,textarea');
    if (first) setTimeout(() => first.focus(), 30);
    if (onMount) onMount(body, close);
    return close;
  }
  const modalHead = (title, sub) => `<div class="vza-mh"><div><h2>${esc(title)}</h2>${sub ? `<p>${sub}</p>` : ''}</div>
    <button type="button" class="vza-x" data-close aria-label="Close">×</button></div>`;
  const formErr = (body, msg) => { const e = body.querySelector('.vza-ferr'); if (e) { e.textContent = msg; e.hidden = !msg; } };
  /* Submit with the button disabled until the server answers — no double posts. */
  async function submitting(body, fn) {
    const btn = body.querySelector('button[type=submit]');
    if (btn && btn.disabled) return;
    if (btn) btn.disabled = true;
    formErr(body, '');
    try { await fn(); } catch (err) { formErr(body, errText(err)); } finally { if (btn && document.body.contains(btn)) btn.disabled = false; }
  }

  function goSection(name) { if (typeof navigateToSection === 'function') navigateToSection(name); }
  const sectionShowing = id => !!document.querySelector('#section-' + id + '.active');

  /* ========================================================= DASHBOARD */
  const dashState = { from: '', to: '' };
  async function initCabDashboard() {
    const host = document.getElementById('cbaDashBody');
    loading(host, 'the cab dashboard');
    let d, recent;
    try {
      [d, recent] = await Promise.all([
        api('get', '/dashboard', null, { from: dashState.from || undefined, to: dashState.to || undefined }),
        api('get', '/bookings', null, { page: 1, page_size: 8 }),
      ]);
    } catch (err) { return failed(host, err, initCabDashboard); }
    const s = (d.in_range && d.in_range.by_status) || {};
    const n = codes => codes.reduce((t, c) => t + (s[c] || 0), 0);
    const kpi = (label, val, sub, tone, go, money) => `<button type="button" class="b2cd-kpi vza-kpi tone-${tone}" data-go="${go}">
      <span class="b2cd-kpi-label">${esc(label)}</span><span class="b2cd-kpi-val${money ? ' is-money' : ''}">${val}</span><span class="b2cd-kpi-sub">${esc(sub)}</span></button>`;
    const total = d.in_range ? d.in_range.bookings : 0;
    const rv = d.revenue || {};
    const rf = d.refunds || {};
    const openRefunds = ['requested', 'approved', 'refund_processing'].reduce((t, k) => t + ((rf.requests_by_status || {})[k] || 0), 0);
    const trend = (d.trend || []).slice(-14);
    const maxT = Math.max(1, ...trend.map(t => t.bookings));
    const REVIEW = { multiple_captures: 'Multiple payments', captured_not_confirmed: 'Paid, not confirmed', captured_after_cancellation: 'Paid after cancellation',
      refund_owed_without_request: 'Refund owed', stale_trip: 'Trip not closed', licence_expiring: 'Licence expiring' };
    host.innerHTML = `
      <div class="filter-bar vza-filters cba-range">
        <label class="vza-date">From <input type="date" id="cbaDFrom" value="${esc(dashState.from || (d.range && d.range.from) || '')}"></label>
        <label class="vza-date">to <input type="date" id="cbaDTo" value="${esc(dashState.to || (d.range && d.range.to) || '')}"></label>
        <button type="button" class="btn btn-ghost btn-sm" id="cbaDApply">Apply</button>
        <span class="vza-mini">Booking counts and revenue for this range (IST dates, at most 90 days). Totals across all time: ${esc(d.totals ? d.totals.bookings : 0)} bookings.</span>
      </div>
      <div class="b2cd-kpis cba-kpis">
        ${kpi('Bookings', total, 'Created in this range', 'slate', 'all')}
        ${kpi('Active', n(['confirmed', 'driver_assigned', 'on_trip']), 'Confirmed, driver assigned or on trip', 'blue', 'confirmed')}
        ${kpi('Pending payment', n(['pending']), 'Held, not yet paid', 'amber', 'pending')}
        ${kpi('Completed', n(['completed']), 'Trips finished', 'green', 'completed')}
        ${kpi('Cancelled', n(['cancelled']), 'By customer or admin', 'red', 'cancelled')}
        ${kpi('Captured', inr(rv.captured), 'Refunded ' + inr(rv.refunded) + ' · net ' + inr(rv.net), 'teal', 'paid', true)}
        ${kpi('Pickups today', (d.today && d.today.pickups) || 0, 'Not cancelled', 'indigo', 'today')}
      </div>
      <div class="vza-dash-grid">
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Needs attention</h3></div>
          <ul class="vza-todo">
            <li><span>Confirmed, pickup within 24 h, no driver</span><b>${(d.unassigned_within_24h || []).length}</b><button type="button" class="btn btn-ghost btn-sm" data-go="unassigned">Open</button></li>
            <li><span>Open refund requests (cab)</span><b>${openRefunds}</b><button type="button" class="btn btn-ghost btn-sm" data-go="refunds">Refund desk</button></li>
            <li><span>Refunds awaiting second approval</span><b>${rf.awaiting_second_approval || 0}</b><button type="button" class="btn btn-ghost btn-sm" data-go="refunds">Refund desk</button></li>
          </ul>
          ${(d.needs_review || []).length ? `<ul class="vza-todo cba-review">${d.needs_review.slice(0, 12).map(r => `<li><span><b>${esc(REVIEW[r.kind] || r.kind)}</b> — ${esc(r.detail)}</span>${r.booking_ref ? `<button type="button" class="btn btn-ghost btn-sm" data-open="${esc(r.booking_ref)}">${esc(r.booking_ref)}</button>` : '<button type="button" class="btn btn-ghost btn-sm" data-go="drivers">Drivers</button>'}</li>`).join('')}</ul>` : '<p class="vza-mini">Nothing flagged for review.</p>'}
        </section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Bookings by status (range)</h3></div>
          <ul class="vza-bars">${STATUS_ORDER.map(c => `<li><span>${esc(STATUS[c])}</span><span class="vza-bar"><i class="cba-bar" data-st="${c}" style="width:${Math.round((s[c] || 0) / Math.max(1, total) * 100)}%"></i></span><b>${s[c] || 0}</b></li>`).join('')}</ul></section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Last 14 days</h3></div>
          <ul class="vza-bars">${trend.map(t => `<li><span>${esc(fmtDate(t.date).slice(0, 6))}</span><span class="vza-bar"><i style="width:${Math.round(t.bookings / maxT * 100)}%"></i></span><b>${t.bookings}</b></li>`).join('') || '<li><span>No data</span></li>'}</ul></section>
      </div>
      <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Latest pickups</h3><button type="button" class="btn btn-ghost btn-sm" data-go="all">View all</button></div>
        <div class="table-wrap"><table><thead><tr><th>Booking</th><th>Customer</th><th>Route</th><th>Pickup</th><th>Cab</th><th class="num">Fare</th><th>Status</th></tr></thead><tbody>
        ${(recent.items || []).map(b => `<tr><td class="vza-ref"><button type="button" class="vza-linkbtn" data-open="${esc(b.booking_ref)}">${esc(b.booking_ref)}</button></td>
          <td>${esc(b.customer ? b.customer.name : b.contact_name)}<small class="vza-sub">${esc(b.contact_phone || '')}</small></td><td>${routeOf(b)}</td>
          <td>${fmtDate(b.pickup_at)}<small class="vza-sub">${fmtTime(b.pickup_at)}</small></td><td>${esc(catLabel(b.category))}</td>
          <td class="num">${inr(b.total_amount)}</td><td>${statusBadge(b.status)}</td></tr>`).join('') || '<tr><td colspan="7" class="vza-empty">No cab bookings yet.</td></tr>'}
        </tbody></table></div></section>`;
    document.getElementById('cbaDApply').addEventListener('click', () => {
      dashState.from = document.getElementById('cbaDFrom').value; dashState.to = document.getElementById('cbaDTo').value; initCabDashboard();
    });
    host.querySelectorAll('[data-go]').forEach(b => b.addEventListener('click', () => {
      const g = b.dataset.go;
      if (g === 'refunds') return goSection('b2c-refunds');
      if (g === 'drivers') { drvState.expiring = true; return goSection('cab-drivers'); }
      Object.assign(listState, LIST_DEFAULT());
      if (STATUS[g]) listState.status = g;
      else if (g === 'unassigned') listState.unassigned = true;
      else if (g === 'paid') listState.pay = 'captured';
      else if (g === 'today') { listState.from = istToday(); listState.to = istToday(); }
      detailRef = null;
      goSection('cab-bookings');
    }));
    host.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => { detailRef = b.dataset.open; goSection('cab-bookings'); }));
    paintBadge(d);
  }
  const routeOf = b => esc(b.pickup_name || (b.pickup && b.pickup.name) || '—')
    + ((b.drop_name || (b.drop && b.drop.name)) ? ' → ' + esc(b.drop_name || b.drop.name) : ' · ' + esc(TRIP[b.trip_type] || 'Rental'));

  /* ========================================================== BOOKINGS */
  const LIST_DEFAULT = () => ({ status: '', q: '', trip: '', cat: '', pay: '', supplier: '', from: '', to: '', unassigned: false, page: 1 });
  const listState = LIST_DEFAULT();
  let detailRef = null;
  let listSeq = 0;

  async function initCabBookings() {
    if (detailRef) return renderDetail(detailRef);
    const host = document.getElementById('cbaBkBody');
    const P = await loadPerms();
    const TABS = [['', 'All']].concat(STATUS_ORDER.map(c => [c, STATUS[c]]));
    host.innerHTML = `
      <div class="vza-tabs" role="tablist" aria-label="Filter by status">${TABS.map(t => `<button type="button" role="tab" class="vza-tab${listState.status === t[0] && !listState.unassigned ? ' is-on' : ''}" aria-selected="${listState.status === t[0]}" data-tab="${t[0]}">${esc(t[1])}</button>`).join('')}</div>
      ${listState.unassigned ? `<div class="cba-chip">Showing: <b>Confirmed with no driver</b> <button type="button" class="vza-linkbtn" id="cbaClrSpecial">Clear</button></div>` : ''}
      <div class="filter-bar vza-filters">
        <input type="text" id="cbaQ" maxlength="100" placeholder="Search booking ID, customer, phone, email, location" value="${esc(listState.q)}" aria-label="Search bookings">
        <select id="cbaFTrip" aria-label="Trip type"><option value="">All trip types</option>${opts(Object.keys(TRIP).map(k => [k, TRIP[k]]), listState.trip)}</select>
        <select id="cbaFCat" aria-label="Cab category"><option value="">All categories</option>${opts(CATS, listState.cat)}</select>
        <select id="cbaFPay" aria-label="Payment status"><option value="">Any payment</option>${opts([['captured', 'Paid'], ['unpaid', 'Unpaid'], ['refunded', 'Refunded']], listState.pay)}</select>
        <select id="cbaFSupplier" aria-label="Supplier"><option value="">All suppliers</option>${opts([['fleet', 'Our fleet'], ['tripjack', 'TripJack']], listState.supplier)}</select>
        <label class="vza-date">Pickup from <input type="date" id="cbaFFrom" value="${esc(listState.from)}"></label>
        <label class="vza-date">to <input type="date" id="cbaFTo" value="${esc(listState.to)}"></label>
        <button type="button" class="btn btn-ghost btn-sm" id="cbaResetF">Reset</button>
      </div>
      ${P.manage ? '' : readOnlyNote('cab bookings')}
      <div class="table-wrap"><table class="vza-table cba-table"><thead><tr><th>Booking</th><th>Customer</th><th>Pickup → Drop</th><th>Pickup</th><th>Cab</th><th>Driver</th><th class="num">Fare</th><th>Status</th><th></th></tr></thead>
      <tbody id="cbaRows"></tbody></table></div>
      <div class="pagination" id="cbaPager"></div>`;
    const paint = async () => {
      const seq = ++listSeq;
      const rowsEl = document.getElementById('cbaRows');
      if (!rowsEl) return;
      rowsEl.innerHTML = '<tr><td colspan="9" class="vza-empty">Loading…</td></tr>';
      let res;
      try {
        res = await api('get', '/bookings', null, {
          search: listState.q.trim() || undefined, status: listState.status || undefined, trip_type: listState.trip || undefined,
          category: listState.cat || undefined, payment_status: listState.pay || undefined, source_supplier: listState.supplier || undefined,
          unassigned: listState.unassigned || undefined,
          pickup_from: listState.from || undefined, pickup_to: listState.to || undefined, page: listState.page, page_size: PAGE_SIZE,
        });
      } catch (err) {
        if (seq !== listSeq) return;
        if (denied(err)) return failed(host, err, initCabBookings);
        rowsEl.innerHTML = `<tr><td colspan="9" class="vza-empty" role="alert">${esc(errText(err))}</td></tr>`;
        document.getElementById('cbaPager').innerHTML = '';
        return;
      }
      if (seq !== listSeq || !document.body.contains(rowsEl)) return;
      rowsEl.innerHTML = res.items.length ? res.items.map(b => `<tr>
          <td class="vza-ref"><button type="button" class="vza-linkbtn" data-open="${esc(b.booking_ref)}">${esc(b.booking_ref)}</button><small class="vza-sub">${esc(fmtDT(b.created_at))}</small></td>
          <td><b>${esc(b.customer ? b.customer.name : b.contact_name)}</b><small class="vza-sub">${esc(b.contact_phone || '')}</small><small class="vza-sub">${esc(b.customer ? b.customer.email : '')}</small></td>
          <td>${routeOf(b)}<small class="vza-sub">${esc(TRIP[b.trip_type] || b.trip_type)} · ${esc(b.passengers)} pax</small></td>
          <td>${fmtDate(b.pickup_at)}<small class="vza-sub">${fmtTime(b.pickup_at)}</small></td>
          <td>${esc(catLabel(b.category))}<small class="vza-sub">${esc(b.model_name)}</small></td>
          <td>${b.driver ? esc(b.driver.name) + (b.vehicle ? `<small class="vza-sub">${esc(b.vehicle.registration_no)}</small>` : '') : '<span class="vza-muted">Not assigned</span>'}</td>
          <td class="num">${inr(b.total_amount)}<small class="vza-sub">${esc(PAY[b.payment_status] || b.payment_status)}</small></td>
          <td>${statusBadge(b.status)}${supplierBadge(b)}</td>
          <td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-open="${esc(b.booking_ref)}">View</button></td></tr>`).join('')
        : '<tr><td colspan="9" class="vza-empty">No bookings match these filters.</td></tr>';
      if (typeof renderPagination === 'function') renderPagination('cbaPager', res.page, res.total_pages, res.total, p => { listState.page = p; paint(); });
      else document.getElementById('cbaPager').textContent = res.total + ' bookings';
    };
    paint();
    host.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', () => { listState.status = b.dataset.tab; listState.unassigned = false; listState.page = 1; initCabBookings(); }));
    let t;
    document.getElementById('cbaQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { listState.q = e.target.value; listState.page = 1; paint(); }, 300); });
    const bindF = (id, key) => document.getElementById(id).addEventListener('change', e => { listState[key] = e.target.value; listState.page = 1; paint(); });
    bindF('cbaFTrip', 'trip'); bindF('cbaFCat', 'cat'); bindF('cbaFPay', 'pay'); bindF('cbaFSupplier', 'supplier'); bindF('cbaFFrom', 'from'); bindF('cbaFTo', 'to');
    document.getElementById('cbaResetF').addEventListener('click', () => { Object.assign(listState, LIST_DEFAULT()); initCabBookings(); });
    const clr = document.getElementById('cbaClrSpecial');
    if (clr) clr.addEventListener('click', () => { listState.unassigned = false; listState.page = 1; initCabBookings(); });
    host.querySelector('#cbaRows').addEventListener('click', e => {
      const o = e.target.closest('[data-open]'); if (o) { detailRef = o.dataset.open; renderDetail(detailRef); window.scrollTo(0, 0); }
    });
  }

  /* ------------------------------------------------------------ detail */
  function actionsFor(b, P) {
    if (!P.manage) return [];
    const a = [];
    if (['confirmed', 'driver_assigned'].indexOf(b.status) !== -1) a.push({ id: 'assign', label: b.assignment.driver ? 'Reassign driver & vehicle' : 'Assign driver & vehicle', cls: 'btn-navy' });
    if (b.status === 'driver_assigned') a.push({ id: 'unassign', label: 'Unassign' });
    if (b.status === 'driver_assigned') a.push({ id: 'st:on_trip', label: 'Start trip' });
    if (b.status === 'on_trip') a.push({ id: 'st:completed', label: 'Complete trip', cls: 'btn-coral' });
    /* The server allows a no-show only once the pickup time has passed. */
    const picked = asDate(b.pickup_at);
    if (['confirmed', 'driver_assigned'].indexOf(b.status) !== -1 && picked && picked <= new Date()) a.push({ id: 'st:no_show', label: 'Mark no-show' });
    if (['pending', 'confirmed', 'driver_assigned'].indexOf(b.status) !== -1) a.push({ id: 'cancel', label: 'Cancel booking', cls: 'btn-danger' });
    a.push({ id: 'note', label: 'Add staff note' });
    return a;
  }

  async function renderDetail(ref) {
    const host = document.getElementById('cbaBkBody');
    loading(host, 'booking ' + ref);
    let b, P;
    try { [b, P] = await Promise.all([api('get', '/bookings/' + encodeURIComponent(ref)), loadPerms()]); } catch (err) {
      if (err && err.response && err.response.status === 404) { detailRef = null; toast('Booking ' + ref + ' was not found.'); return initCabBookings(); }
      return failed(host, err, () => renderDetail(ref));
    }
    if (detailRef !== ref) return; // the admin moved on while this loaded
    const f = b.fare || {};
    const dl = pairs => `<dl class="vza-dl">${pairs.filter(Boolean).map(p => `<div><dt>${esc(p[0])}</dt><dd>${p[1]}</dd></div>`).join('')}</dl>`;
    const card = (title, inner, extra) => `<section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>${esc(title)}</h3>${extra || ''}</div>${inner}</section>`;
    const fr = (k, v, cls) => `<div class="cba-fr${cls ? ' ' + cls : ''}"><span>${k}</span><b>${v}</b></div>`;
    const acts = actionsFor(b, P);
    const as = b.assignment || {};
    const paid = (b.payments || []).find(p => p.status === 'captured') || (b.payments || [])[0] || null;
    const rs = b.refund_status || { code: 'not_applicable' };
    const pol = b.cancellation_policy || {};
    host.innerHTML = `
      <div class="vza-dhead">
        <button type="button" class="btn btn-ghost btn-sm" id="vzaBack">← All bookings</button>
        <div class="vza-dtitle"><h2>${esc(b.booking_ref)}</h2><p>${routeOf(b)} · ${esc(b.trip_label || TRIP[b.trip_type] || b.trip_type)} · booked ${fmtDT(b.times && b.times.created_at)}</p></div>
        <div class="vza-dstatus">${statusBadge(b.status)} ${payBadge(paid ? paid.status : 'unpaid')}${supplierBadge(b)}</div>
        <div class="vza-dactions">${acts.map(a => `<button type="button" class="btn ${a.cls || 'btn-ghost'} btn-sm" data-act="${a.id}">${esc(a.label)}</button>`).join('')}</div>
      </div>
      ${P.manage ? '' : readOnlyNote('this booking')}
      <div class="vza-dgrid"><div>
        ${card('Customer', dl([['Account', esc(b.customer ? b.customer.name : '—') + (b.customer ? `<small class="vza-sub">${esc(b.customer.email || '')} ${esc(b.customer.mobile || '')}</small>` : '')],
          ['Lead passenger', esc(b.contact.name || '—')], ['Mobile', esc(b.contact.phone || '—')], ['Email', esc(b.contact.email || '—')],
          ['Passengers', esc(b.passengers)], ['Pickup address', esc(b.pickup.address || '—')], b.drop && b.drop.address ? ['Drop address', esc(b.drop.address)] : null,
          b.notes ? ['Customer notes', esc(b.notes)] : null]))}
        ${card('Journey', dl([['Trip type', esc(b.trip_label || TRIP[b.trip_type])], ['Pickup', esc(b.pickup.name)],
          b.drop && b.drop.name ? ['Drop', esc(b.drop.name)] : ['Package', esc(b.rental_package_code || '—')],
          ['Pickup date & time', fmtDate(b.pickup_at) + ' · ' + fmtTime(b.pickup_at)], b.return_date ? ['Return date', fmtDate(b.return_date)] : null,
          ['Distance', esc(f.distance_km != null ? f.distance_km + ' km' : '—')], ['Trip window', fmtDT(b.window && b.window.start) + ' – ' + fmtTime(b.window && b.window.end)]]))}
        ${card('Vehicle & driver', `<div class="cba-vd"><div><p class="cba-lbl">Booked cab</p><b>${esc(b.model.name)}</b><small class="vza-sub">${esc(catLabel(b.model.category))} · ${esc(b.model.seats)} seats</small></div>
          <div><p class="cba-lbl">Assigned vehicle</p>${as.vehicle ? `<span class="cba-plate">${esc(as.vehicle.registration_no)}</span><small class="vza-sub">${esc(catLabel(as.vehicle.category))}</small>` : '<span class="vza-muted">Not assigned</span>'}</div>
          <div><p class="cba-lbl">Driver</p>${as.driver ? `<b>${esc(as.driver.name)}</b><small class="vza-sub">${esc(as.driver.phone)} · licence to ${fmtDate(as.driver.licence_expiry)}</small>` : '<span class="vza-muted">Not assigned</span>'}</div>
          <div><p class="cba-lbl">Supplier</p>${as.supplier ? `<b>${esc(as.supplier.name)}</b><small class="vza-sub">Commission ${esc(as.supplier.commission_pct)}%</small>` : '<span class="vza-muted">—</span>'}${as.assigned_at ? `<small class="vza-sub">Assigned ${fmtDT(as.assigned_at)}</small>` : ''}</div></div>`,
          acts.some(a => a.id === 'assign') ? `<button type="button" class="btn btn-ghost btn-sm" data-act="assign">${as.driver ? 'Reassign' : 'Assign'}</button>` : '')}
        ${b.status === 'cancelled' || (b.cancellations || []).length ? card('Cancellation & refund', dl([
          ['Cancelled by', esc(b.cancelled_by || '—')], ['When', fmtDT(b.times && b.times.cancelled_at)], ['Reason', esc(b.cancel_reason || '—')],
          ['Refund status', refundBadge(rs.code)], rs.refund_amount != null ? ['Refund amount', inr(rs.refund_amount)] : null,
          rs.cancellation_ref ? ['Refund request', esc(rs.cancellation_ref) + (rs.attempt_status ? ` · attempt ${esc(rs.attempt_status)}` : '')] : null])
          + ((b.cancellations || []).length ? `<div class="table-wrap"><table><thead><tr><th>Request</th><th>Status</th><th class="num">Refund</th><th>Opened</th></tr></thead><tbody>${b.cancellations.map(c => `<tr><td>${esc(c.cancellation_ref)}</td><td>${esc(c.status)}</td><td class="num">${inr(c.refund_amount)}</td><td>${fmtDT(c.created_at)}</td></tr>`).join('')}</tbody></table></div>` : '')
          + refundPosition(b.cancellations || [])
          + (P.desk ? '<p class="vza-mini">Refunds are started and approved on the Cancellations &amp; Refunds desk — two different people (maker-checker). No money moves on this screen.</p>'
            : '<p class="vza-mini">Refunds are started and approved on the Cancellations &amp; Refunds desk by staff with refund-desk access, two different people (maker-checker). Your account sees the refund position here, read-only.</p>'),
          rs.cancellation_ref && P.desk ? '<button type="button" class="btn btn-ghost btn-sm" id="cbaToRefunds">Open refund desk</button>' : '') : ''}
      </div><div>
        ${card('Fare (frozen at booking)', fr('Base fare', inr(f.base_fare)) + fr(`Distance (${esc(f.billable_km)} km billable)`, inr(f.km_charge))
          + (f.driver_allowance ? fr('Driver allowance', inr(f.driver_allowance)) : '') + (f.night_charge ? fr('Night charge', inr(f.night_charge)) : '')
          + (f.toll_charge ? fr('Tolls & state tax (est.)', inr(f.toll_charge)) : '') + (f.airport_fee ? fr('Airport entry & parking', inr(f.airport_fee)) : '')
          + fr('Subtotal', inr(f.subtotal)) + fr(`GST (${esc(f.gst_pct)}%)`, inr(f.gst)) + (f.discount ? fr('Coupon ' + esc(b.coupon_code || ''), '− ' + inr(f.discount), 'is-save') : '')
          + fr('Total', inr(f.total_amount), 'is-total')
          + `<p class="vza-mini">Cancellation policy: free up to ${esc(pol.free_cancel_hours)} h before pickup, ${esc(pol.partial_charge_pct)}% charge after that, no refund within ${esc(pol.no_refund_hours)} h.</p>`)}
        ${card('Payments', (b.payments || []).length ? `<div class="table-wrap"><table><thead><tr><th>Status</th><th class="num">Amount</th><th>Provider</th><th>Paid</th></tr></thead><tbody>${b.payments.map(p => `<tr><td>${payBadge(p.status)}</td><td class="num">${inr(p.amount)}</td><td>${esc(p.provider || '—')}<small class="vza-sub">${esc(p.provider_order_id || '')}</small></td><td>${p.paid_at ? fmtDT(p.paid_at) : '—'}</td></tr>`).join('')}</tbody></table></div>` : '<p class="vza-mini">No payment has been started for this booking.</p>')}
        ${card('Timeline', `<ol class="vza-hist">${(b.timeline || []).slice().reverse().map(h => `<li><b>${esc(h.to_status ? (STATUS[h.to_status] || h.to_status) : String(h.type || '').replace(/_/g, ' '))}${h.visible_to_customer ? '' : ' <span class="vza-muted">· staff only</span>'}</b><p>${esc(h.note || '')}</p><small>${fmtDT(h.at)} · ${esc(h.actor_name || h.actor_type || '')}</small></li>`).join('')}</ol>`,
          acts.some(a => a.id === 'note') ? '<button type="button" class="btn btn-ghost btn-sm" data-act="note">Add note</button>' : '')}
      </div></div>`;
    document.getElementById('vzaBack').addEventListener('click', () => { detailRef = null; initCabBookings(); });
    const toR = document.getElementById('cbaToRefunds'); if (toR) toR.addEventListener('click', () => goSection('b2c-refunds'));
    host.querySelectorAll('[data-act]').forEach(btn => btn.addEventListener('click', () => runAction(btn.dataset.act, b)));
  }
  /* The refund position the cab API already returns for each request
     (refund_overview): captured, refunded, in progress, and every attempt with
     who started it and who approved it. Read-only. */
  function refundPosition(list) {
    const rows = [];
    list.forEach(c => {
      const r = c.refund || {};
      (r.attempts || []).forEach(a => rows.push(`<tr><td>${esc(c.cancellation_ref)} #${esc(a.attempt_number)}</td><td class="num">${inr(a.amount)}</td>
        <td>${esc(a.status_label || a.status)}</td>
        <td>${esc(a.initiated_by ? a.initiated_by.name : '—')}</td><td>${esc(a.approved_by ? a.approved_by.name : (a.approval_required ? '—' : 'Not required'))}</td></tr>`));
    });
    const r0 = (list[0] && list[0].refund) || null;
    const summary = r0 && r0.captured_amount != null
      ? `<p class="vza-mini">Captured ${inr(r0.captured_amount)} · refunded ${inr(r0.previously_refunded)} · in progress ${inr(r0.in_progress)} · still refundable ${inr(r0.remaining_refundable)}</p>` : '';
    return summary + (rows.length ? `<div class="table-wrap"><table><thead><tr><th>Refund attempt</th><th class="num">Amount</th><th>Status</th><th>Started by</th><th>Approved by</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`
      : (list.length ? '<p class="vza-mini">No refund attempt has been started yet.</p>' : ''));
  }
  const reopen = ref => { if (detailRef === ref && sectionShowing('cab-bookings')) renderDetail(ref); paintBadge(); };

  function runAction(act, b) {
    if (act === 'assign') return assignModal(b);
    if (act === 'unassign') return unassignModal(b);
    if (act.indexOf('st:') === 0) return statusModal(b, act.slice(3));
    if (act === 'cancel') return cancelModal(b);
    if (act === 'note') return noteModal(b);
  }

  /* ----------------------------------------------------------- actions */
  async function assignModal(b) {
    let A;
    try { A = await api('get', '/bookings/' + encodeURIComponent(b.booking_ref) + '/assignable'); } catch (err) { return toast(errText(err)); }
    const dOpt = d => `<option value="${d.id}"${d.eligible ? '' : ' disabled'}${b.assignment.driver && b.assignment.driver.id === d.id ? ' selected' : ''}>${esc(d.full_name)} · ${esc(DAVAIL[d.availability] || d.availability)}${d.eligible ? '' : ' — ' + esc(d.reasons.join('; '))}</option>`;
    const vOpt = v => `<option value="${v.id}" data-sup="${v.supplier_id}"${v.eligible ? '' : ' disabled'}${b.assignment.vehicle && b.assignment.vehicle.id === v.id ? ' selected' : ''}>${esc(v.registration_no)} · ${esc(catLabel(v.category))} · ${esc(v.seats)} seats${v.eligible ? '' : ' — ' + esc(v.reasons.join('; '))}</option>`;
    const okD = A.drivers.filter(d => d.eligible).length, okV = A.vehicles.filter(v => v.eligible).length;
    modal(modalHead((b.assignment.driver ? 'Reassign' : 'Assign') + ' driver & vehicle', esc(b.booking_ref) + ' · ' + routeOf(b) + ' · ' + fmtDate(b.pickup_at) + ' ' + fmtTime(b.pickup_at) + ' · booked ' + esc(catLabel(b.model.category)))
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field(`Driver (${okD} eligible)`, `<select name="driver" required><option value="">Choose driver</option>${A.drivers.map(dOpt).join('')}</select>`, true)}
        ${field(`Vehicle (${okV} eligible)`, `<select name="vehicle" required><option value="">Choose vehicle</option>${A.vehicles.map(vOpt).join('')}</select>`, true)}
        ${field('Note (optional, staff only)', '<input name="note" maxlength="1000">', true)}
        </div>
        <p class="vza-hint">${esc(A.note)} Ineligible drivers and vehicles are listed with the server's reason (category, seats, licence, maintenance or an overlapping trip between ${fmtDT(A.window.start)} and ${fmtTime(A.window.end)}).</p>
        <p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Save assignment</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => {
      const form = body.querySelector('form');
      form.driver.addEventListener('change', () => {
        const d = A.drivers.find(x => String(x.id) === form.driver.value);
        if (d && d.default_vehicle_id && A.vehicles.some(v => v.id === d.default_vehicle_id && v.eligible)) form.vehicle.value = String(d.default_vehicle_id);
      });
      form.addEventListener('submit', e => {
        e.preventDefault();
        if (!form.driver.value || !form.vehicle.value) return formErr(body, 'Choose both a driver and a vehicle.');
        submitting(body, async () => {
          await api('post', '/bookings/' + encodeURIComponent(b.booking_ref) + '/assign', { driver_id: +form.driver.value, vehicle_id: +form.vehicle.value, note: form.note.value.trim() || null });
          close(); toast('Driver and vehicle assigned — the customer can now see them'); reopen(b.booking_ref);
        });
      });
    });
  }
  function unassignModal(b) {
    modal(modalHead('Unassign driver & vehicle', esc(b.booking_ref) + ' goes back to Confirmed, ready for a new assignment.')
      + `<form class="vza-mbody" novalidate>${field('Note (optional, staff only)', '<input name="note" maxlength="1000">', true)}<p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-danger">Unassign</button><button type="button" class="btn btn-ghost" data-close>Keep</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      submitting(body, async () => {
        await api('post', '/bookings/' + encodeURIComponent(b.booking_ref) + '/unassign', { note: e.target.note.value.trim() || null });
        close(); toast('Driver and vehicle unassigned'); reopen(b.booking_ref);
      });
    }));
  }
  function statusModal(b, to) {
    const words = { on_trip: ['Start trip', 'The trip is under way. Allowed from two hours before pickup.'],
      completed: ['Complete trip', 'The trip has finished. Frees the driver and vehicle.'],
      no_show: ['Mark no-show', 'The rider was not at the pickup point. Allowed only after the pickup time; no refund is opened automatically.'] }[to];
    modal(modalHead(words[0], esc(b.booking_ref) + ' · currently ' + statusBadge(b.status))
      + `<form class="vza-mbody" novalidate><p class="vza-hint">${esc(words[1])}</p>${field('Note (optional, staff only)', '<textarea name="note" rows="2" maxlength="1000"></textarea>', true)}
        <p class="vza-ferr" hidden></p><div class="modal-actions"><button type="submit" class="btn btn-coral">${esc(words[0])}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      submitting(body, async () => {
        await api('patch', '/bookings/' + encodeURIComponent(b.booking_ref) + '/status', { status: to, note: e.target.note.value.trim() || null });
        close(); toast('Status updated to ' + STATUS[to]); reopen(b.booking_ref);
      });
    }));
  }
  function cancelModal(b) {
    const paid = (b.payments || []).find(p => p.status === 'captured');
    modal(modalHead('Cancel booking ' + b.booking_ref, esc(b.contact.name || '') + ' · ' + routeOf(b) + ' · ' + fmtDate(b.pickup_at) + ' ' + fmtTime(b.pickup_at))
      + `<form class="vza-mbody" novalidate>
        <div class="cba-pol"><div><span>Captured</span><b>${paid ? inr(paid.amount) : '₹0'}</b></div><div><span>Fare</span><b>${inr(b.fare.total_amount)}</b></div><div><span>Default refund</span><b>${paid ? inr(paid.amount) : '—'}</b></div></div>
        <p class="vza-hint">${paid ? 'An admin cancellation refunds the full captured amount unless you enter a lower figure. The refund is opened as a request on the Cancellations &amp; Refunds desk, where it is approved and paid; no money moves here.' : 'No payment has been captured, so no refund is due.'}</p>
        <div class="form-grid">
        ${field('Reason *', '<textarea name="reason" rows="2" minlength="3" maxlength="500" required placeholder="e.g. No vehicle available in the area"></textarea>', true)}
        ${paid ? field('Refund amount (₹, optional)', `<input type="number" name="refund" min="0" max="${esc(paid.amount)}" step="0.01" placeholder="${esc(paid.amount)}">`) : ''}
        </div><p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-danger">Cancel booking</button><button type="button" class="btn btn-ghost" data-close>Keep booking</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const f = e.target, reason = f.reason.value.trim();
      if (reason.length < 3) return formErr(body, 'Give a reason (at least 3 characters).');
      let refund = null;
      if (f.refund && f.refund.value !== '') {
        refund = Number(f.refund.value);
        if (!(refund >= 0 && refund <= Number(paid.amount))) return formErr(body, 'Refund must be between ₹0 and ' + inr(paid.amount) + '.');
      }
      submitting(body, async () => {
        const out = await api('post', '/bookings/' + encodeURIComponent(b.booking_ref) + '/cancel', { reason, refund_amount: refund });
        close();
        const r = out.refund_status || {};
        toast('Booking cancelled' + (r.cancellation_ref ? ' — refund request ' + r.cancellation_ref + ' opened for ' + inr(r.refund_amount) : ''));
        reopen(b.booking_ref);
      });
    }));
  }
  function noteModal(b) {
    modal(modalHead('Add staff note', esc(b.booking_ref) + ' · never shown to the customer')
      + `<form class="vza-mbody" novalidate>${field('Note', '<textarea name="note" rows="4" maxlength="2000" required></textarea>', true)}<p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Add note</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const v = e.target.note.value.trim(); if (!v) return formErr(body, 'Write a note first.');
      submitting(body, async () => {
        await api('post', '/bookings/' + encodeURIComponent(b.booking_ref) + '/notes', { note: v });
        close(); toast('Note added'); reopen(b.booking_ref);
      });
    }));
  }

  /* ========================================================= SUPPLIERS (shared list) */
  let supCache = null;
  async function suppliers(force) {
    if (!supCache || force) supCache = await api('get', '/suppliers');
    return supCache;
  }
  const supOpts = (list, cur, onlyActive) => list.filter(s => !onlyActive || s.status === 'active' || String(s.id) === String(cur))
    .map(s => [s.id, s.name + (s.status === 'inactive' ? ' (inactive)' : '')]);

  /* ============================================================ DRIVERS */
  const drvState = { q: '', avail: '', sup: '', expiring: false };
  async function initCabDrivers() {
    const host = document.getElementById('cbaDrvBody');
    loading(host, 'drivers');
    let sups, P;
    try { [sups, P] = await Promise.all([suppliers(true), loadPerms()]); } catch (err) { return failed(host, err, initCabDrivers); }
    host.innerHTML = `<div class="vza-toolbar"><div class="filter-bar vza-filters">
        <input type="text" id="cbaDQ" maxlength="100" placeholder="Search name, phone, licence" value="${esc(drvState.q)}" aria-label="Search drivers">
        <select id="cbaDA" aria-label="Availability"><option value="">Any availability</option>${opts(Object.keys(DAVAIL).map(k => [k, DAVAIL[k]]), drvState.avail)}</select>
        <select id="cbaDS" aria-label="Supplier"><option value="">All suppliers</option>${opts(supOpts(sups), drvState.sup)}</select>
        <label class="vza-date"><input type="checkbox" id="cbaDE"${drvState.expiring ? ' checked' : ''}> Licence expiring within 30 days</label>
      </div>${P.manage ? `<button type="button" class="btn btn-coral btn-sm" id="cbaDAdd"${sups.some(s => s.status === 'active') ? '' : ' disabled title="Add an active supplier first"'}>+ Add driver</button>` : ''}</div>
      ${P.manage ? '' : readOnlyNote('drivers')}
      <div class="table-wrap"><table class="vza-table"><thead><tr><th>Driver</th><th>Contact</th><th>Licence</th><th>Default vehicle</th><th>Supplier</th><th>Availability</th><th class="num">Rating</th><th></th></tr></thead><tbody id="cbaDRows"></tbody></table></div>`;
    let seq = 0;
    const paint = async () => {
      const my = ++seq;
      const rowsEl = document.getElementById('cbaDRows');
      rowsEl.innerHTML = '<tr><td colspan="8" class="vza-empty">Loading…</td></tr>';
      let rows;
      try {
        rows = await api('get', '/drivers', null, { search: drvState.q.trim() || undefined, availability: drvState.avail || undefined,
          supplier_id: drvState.sup || undefined, licence_expiring_within: drvState.expiring ? 30 : undefined });
      } catch (err) { if (my === seq) { if (denied(err)) return failed(host, err, initCabDrivers); rowsEl.innerHTML = `<tr><td colspan="8" class="vza-empty" role="alert">${esc(errText(err))}</td></tr>`; } return; }
      if (my !== seq) return;
      rowsEl.innerHTML = rows.map(d => `<tr><td><b>${esc(d.full_name)}</b><small class="vza-sub">${esc(d.experience_years != null ? d.experience_years + ' yrs' : '')}${d.languages ? ' · ' + esc(d.languages) : ''}</small></td>
          <td>${esc(d.phone)}${d.email ? `<small class="vza-sub">${esc(d.email)}</small>` : ''}</td>
          <td>${esc(d.licence_no)}<small class="vza-sub">${esc(LICENCE[d.licence_state] || d.licence_state)} · ${fmtDate(d.licence_expiry)}</small></td>
          <td>${d.default_vehicle ? `<span class="cba-plate">${esc(d.default_vehicle.registration_no)}</span>` : '<span class="vza-muted">None</span>'}</td>
          <td>${esc(d.supplier ? d.supplier.name : '—')}</td><td>${availBadge(d.availability)}</td>
          <td class="num">${d.rating != null ? '★ ' + Number(d.rating).toFixed(1) : '—'}</td>
          <td class="vza-actions">${P.manage ? driverActions(d) : ''}</td></tr>`).join('')
        || `<tr><td colspan="8" class="vza-empty">${sups.length ? 'No drivers match.' : 'No suppliers yet — add a supplier, then its drivers.'}</td></tr>`;
    };
    paint();
    let t;
    document.getElementById('cbaDQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { drvState.q = e.target.value; paint(); }, 300); });
    document.getElementById('cbaDA').addEventListener('change', e => { drvState.avail = e.target.value; paint(); });
    document.getElementById('cbaDS').addEventListener('change', e => { drvState.sup = e.target.value; paint(); });
    document.getElementById('cbaDE').addEventListener('change', e => { drvState.expiring = e.target.checked; paint(); });
    const add = document.getElementById('cbaDAdd'); if (add) add.addEventListener('click', () => driverModal(null, sups, paint));
    host.querySelector('#cbaDRows').addEventListener('click', async e => {
      const btn = e.target.closest('[data-d]'); if (!btn) return;
      const id = btn.dataset.id, act = btn.dataset.d;
      if (act === 'edit') {
        try { driverModal(await api('get', '/drivers/' + id), sups, paint); } catch (err) { toast(errText(err)); }
        return;
      }
      const path = act === 'on' ? ['/availability', { availability: 'available' }] : act === 'off' ? ['/availability', { availability: 'off_duty' }]
        : act === 'deact' ? ['/deactivate', null] : ['/reactivate', null];
      if (act === 'deact' && !window.confirm('Deactivate this driver? They will no longer be offered for assignments.')) return;
      btn.disabled = true;
      try { await api('post', '/drivers/' + id + path[0], path[1]); toast('Driver updated'); paint(); } catch (err) { btn.disabled = false; toast(errText(err)); }
    });
  }
  const driverActions = d => `<button type="button" class="btn btn-ghost btn-sm" data-d="edit" data-id="${d.id}">Edit</button>`
    + (d.availability === 'available' ? `<button type="button" class="btn btn-ghost btn-sm" data-d="off" data-id="${d.id}">Off duty</button>` : '')
    + (d.availability === 'off_duty' ? `<button type="button" class="btn btn-ghost btn-sm" data-d="on" data-id="${d.id}">Available</button>` : '')
    + (d.availability === 'inactive' ? `<button type="button" class="btn btn-ghost btn-sm" data-d="react" data-id="${d.id}">Reactivate</button>`
      : d.availability !== 'on_trip' ? `<button type="button" class="btn btn-ghost btn-sm" data-d="deact" data-id="${d.id}">Deactivate</button>` : '');

  async function driverModal(d, sups, done) {
    const isNew = !d;
    d = d || { full_name: '', phone: '', email: '', licence_no: '', licence_expiry: '', experience_years: '', languages: '', rating: '', supplier: { id: (sups.find(s => s.status === 'active') || {}).id }, default_vehicle: null, notes: '' };
    modal(modalHead(isNew ? 'Add driver' : 'Edit driver', isNew ? 'New driver for cab assignments' : esc(d.full_name))
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Full name *', `<input name="full_name" maxlength="120" value="${esc(d.full_name)}" required>`)}
        ${field('Mobile *', `<input name="phone" maxlength="30" value="${esc(d.phone)}" placeholder="98xxxxxxxx" required>`)}
        ${field('Email', `<input name="email" type="email" maxlength="255" value="${esc(d.email || '')}">`)}
        ${field('Driving licence no. * (15 characters)', `<input name="licence_no" maxlength="30" value="${esc(d.licence_no)}" placeholder="TS09 20150012345" required>`)}
        ${field('Licence valid until *', `<input name="licence_expiry" type="date" value="${esc(d.licence_expiry || '')}" required>`)}
        ${field('Experience (years)', `<input name="experience_years" type="number" min="0" max="60" value="${esc(d.experience_years == null ? '' : d.experience_years)}">`)}
        ${field('Languages', `<input name="languages" maxlength="200" value="${esc(d.languages || '')}">`)}
        ${field('Rating (0–5)', `<input name="rating" type="number" min="0" max="5" step="0.1" value="${esc(d.rating == null ? '' : d.rating)}">`)}
        ${field('Supplier *', `<select name="supplier_id">${opts(supOpts(sups, d.supplier && d.supplier.id, true), d.supplier && d.supplier.id)}</select>`)}
        ${field('Default vehicle', '<select name="vehicle_id"><option value="">Loading…</option></select>')}
        ${field('Notes (staff only)', `<textarea name="notes" rows="2" maxlength="2000">${esc(d.notes || '')}</textarea>`, true)}
        </div>${!isNew && (d.active_trips || []).length ? `<p class="vza-hint">Committed to: ${esc(d.active_trips.join(', '))}. Supplier and licence changes are refused while trips are committed.</p>` : ''}<p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${isNew ? 'Add driver' : 'Save changes'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => {
      const f = body.querySelector('form');
      const fillVeh = async () => {
        f.vehicle_id.innerHTML = '<option value="">Loading…</option>';
        try {
          const list = f.supplier_id.value ? await api('get', '/vehicles', null, { supplier_id: f.supplier_id.value }) : [];
          const cur = d.default_vehicle ? d.default_vehicle.id : '';
          f.vehicle_id.innerHTML = '<option value="">No default vehicle</option>' + list.filter(v => v.availability !== 'inactive' || v.id === cur)
            .map(v => `<option value="${v.id}"${v.id === cur ? ' selected' : ''}>${esc(v.registration_no)} · ${esc(catLabel(v.category))}</option>`).join('');
        } catch (err) { f.vehicle_id.innerHTML = '<option value="">Could not load vehicles</option>'; }
      };
      fillVeh();
      f.supplier_id.addEventListener('change', () => { d.default_vehicle = null; fillVeh(); });
      f.addEventListener('submit', e => {
        e.preventDefault();
        const v = k => f[k].value.trim();
        if (!v('full_name')) return formErr(body, 'Enter the driver’s name.');
        if (v('phone').replace(/\D/g, '').length < 10) return formErr(body, 'Enter a 10-digit mobile number.');
        if (v('licence_no').replace(/[\s-]/g, '').length !== 15) return formErr(body, 'The licence number has 15 characters, e.g. TS09 20150012345.');
        if (!v('licence_expiry')) return formErr(body, 'Enter the licence expiry date.');
        const payload = { full_name: v('full_name'), phone: v('phone'), email: v('email') || null, licence_no: v('licence_no'), licence_expiry: v('licence_expiry'),
          experience_years: v('experience_years') === '' ? null : +v('experience_years'), languages: v('languages') || null,
          rating: v('rating') === '' ? null : +v('rating'), supplier_id: +v('supplier_id'), vehicle_id: v('vehicle_id') ? +v('vehicle_id') : null, notes: v('notes') || null };
        submitting(body, async () => {
          if (isNew) await api('post', '/drivers', payload); else await api('patch', '/drivers/' + d.id, payload);
          close(); toast(isNew ? 'Driver added' : 'Driver updated'); done();
        });
      });
    });
  }

  /* =========================================================== VEHICLES */
  const vehState = { q: '', cat: '', sup: '', avail: '' };
  let modelCache = null;
  async function initCabVehicles() {
    const host = document.getElementById('cbaVehBody');
    loading(host, 'vehicles');
    let sups, P;
    try { [sups, P] = await Promise.all([suppliers(true), loadPerms()]); } catch (err) { return failed(host, err, initCabVehicles); }
    host.innerHTML = `<div class="vza-toolbar"><div class="filter-bar vza-filters">
        <input type="text" id="cbaVQ" maxlength="40" placeholder="Search registration" value="${esc(vehState.q)}" aria-label="Search vehicles">
        <select id="cbaVC" aria-label="Category"><option value="">All categories</option>${opts(CATS, vehState.cat)}</select>
        <select id="cbaVS" aria-label="Supplier"><option value="">All suppliers</option>${opts(supOpts(sups), vehState.sup)}</select>
        <select id="cbaVA" aria-label="Availability"><option value="">Any availability</option>${opts(Object.keys(VAVAIL).map(k => [k, VAVAIL[k]]), vehState.avail)}</select>
      </div>${P.manage ? `<button type="button" class="btn btn-coral btn-sm" id="cbaVAdd"${sups.some(s => s.status === 'active') ? '' : ' disabled title="Add an active supplier first"'}>+ Add vehicle</button>` : ''}</div>
      ${P.manage ? '' : readOnlyNote('vehicles')}
      <div class="table-wrap"><table class="vza-table"><thead><tr><th>Registration</th><th>Model</th><th>Category</th><th class="num">Seats</th><th class="num">Luggage</th><th>AC</th><th>Supplier</th><th>Availability</th><th></th></tr></thead><tbody id="cbaVRows"></tbody></table></div>`;
    let seq = 0;
    const paint = async () => {
      const my = ++seq;
      const rowsEl = document.getElementById('cbaVRows');
      rowsEl.innerHTML = '<tr><td colspan="9" class="vza-empty">Loading…</td></tr>';
      let rows;
      try {
        rows = await api('get', '/vehicles', null, { search: vehState.q.trim() || undefined, category: vehState.cat || undefined,
          supplier_id: vehState.sup || undefined, availability: vehState.avail || undefined });
      } catch (err) { if (my === seq) { if (denied(err)) return failed(host, err, initCabVehicles); rowsEl.innerHTML = `<tr><td colspan="9" class="vza-empty" role="alert">${esc(errText(err))}</td></tr>`; } return; }
      if (my !== seq) return;
      rowsEl.innerHTML = rows.map(v => `<tr><td><span class="cba-plate">${esc(v.registration_no)}</span>${v.colour ? `<small class="vza-sub">${esc(v.colour)}</small>` : ''}</td>
          <td>${esc(v.model ? v.model.name : '—')}<small class="vza-sub">${esc(v.fuel || '')}${v.year ? ' · ' + esc(v.year) : ''}</small></td>
          <td>${esc(catLabel(v.category))}</td><td class="num">${esc(v.seats)}</td><td class="num">${esc(v.luggage)}</td><td>${v.has_ac ? 'AC' : '<span class="cba-nonac">Non-AC</span>'}</td>
          <td>${esc(v.supplier ? v.supplier.name : '—')}</td><td>${availBadge(v.availability, VAVAIL)}</td>
          <td class="vza-actions">${P.manage ? vehicleActions(v) : ''}</td></tr>`).join('')
        || `<tr><td colspan="9" class="vza-empty">${sups.length ? 'No vehicles match.' : 'No suppliers yet — add a supplier, then its vehicles.'}</td></tr>`;
    };
    paint();
    let t;
    document.getElementById('cbaVQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { vehState.q = e.target.value; paint(); }, 300); });
    [['cbaVC', 'cat'], ['cbaVS', 'sup'], ['cbaVA', 'avail']].forEach(([elId, k]) => document.getElementById(elId).addEventListener('change', e => { vehState[k] = e.target.value; paint(); }));
    const add = document.getElementById('cbaVAdd'); if (add) add.addEventListener('click', () => vehicleModal(null, sups, paint));
    host.querySelector('#cbaVRows').addEventListener('click', async e => {
      const btn = e.target.closest('[data-v]'); if (!btn) return;
      const id = btn.dataset.id, act = btn.dataset.v;
      if (act === 'edit') {
        try { vehicleModal(await api('get', '/vehicles/' + id), sups, paint); } catch (err) { toast(errText(err)); }
        return;
      }
      const path = act === 'mon' ? ['/maintenance', { on: true }] : act === 'moff' ? ['/maintenance', { on: false }]
        : act === 'deact' ? ['/deactivate', null] : ['/reactivate', null];
      if (act === 'deact' && !window.confirm('Deactivate this vehicle? It will no longer be offered for assignments.')) return;
      btn.disabled = true;
      try { await api('post', '/vehicles/' + id + path[0], path[1]); toast('Vehicle updated'); paint(); } catch (err) { btn.disabled = false; toast(errText(err)); }
    });
  }
  const vehicleActions = v => `<button type="button" class="btn btn-ghost btn-sm" data-v="edit" data-id="${v.id}">Edit</button>`
    + (v.availability === 'available' ? `<button type="button" class="btn btn-ghost btn-sm" data-v="mon" data-id="${v.id}">Maintenance</button>` : '')
    + (v.availability === 'maintenance' ? `<button type="button" class="btn btn-ghost btn-sm" data-v="moff" data-id="${v.id}">Back in service</button>` : '')
    + (v.availability === 'inactive' ? `<button type="button" class="btn btn-ghost btn-sm" data-v="react" data-id="${v.id}">Reactivate</button>`
      : v.availability !== 'on_trip' ? `<button type="button" class="btn btn-ghost btn-sm" data-v="deact" data-id="${v.id}">Deactivate</button>` : '');

  async function vehicleModal(v, sups, done) {
    const isNew = !v;
    if (!modelCache) { try { modelCache = (await api('get', '/pricing')).models; } catch (err) { return toast(errText(err)); } }
    v = v || { registration_no: '', model: null, category: '', seats: '', luggage: '', has_ac: true, fuel: '', colour: '', year: '', supplier: { id: (sups.find(s => s.status === 'active') || {}).id }, notes: '' };
    modal(modalHead(isNew ? 'Add vehicle' : 'Edit vehicle', isNew ? 'Add a car to the fleet' : esc(v.registration_no))
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Registration number *', `<input name="registration_no" maxlength="20" value="${esc(v.registration_no)}" placeholder="TS09EA4521" required>`)}
        ${field('Car model', `<select name="model_code"><option value="">— Not listed —</option>${opts(modelCache.map(m => [m.code, m.name + ' (' + catLabel(m.category) + ')']), v.model && v.model.code)}</select>`)}
        ${field('Category', `<select name="category"><option value="">From the model</option>${opts(CATS, v.category)}</select>`)}
        ${field('Seats', `<input name="seats" type="number" min="1" max="12" value="${esc(v.seats)}" placeholder="From the model">`)}
        ${field('Luggage (bags)', `<input name="luggage" type="number" min="0" max="20" value="${esc(v.luggage)}" placeholder="From the model">`)}
        ${field('AC', `<select name="has_ac">${opts([['1', 'AC'], ['0', 'Non-AC']], v.has_ac ? '1' : '0')}</select>`)}
        ${field('Fuel', `<select name="fuel"><option value="">—</option>${opts(['Petrol', 'Diesel', 'CNG', 'Hybrid', 'Electric'], v.fuel)}</select>`)}
        ${field('Colour', `<input name="colour" maxlength="40" value="${esc(v.colour || '')}">`)}
        ${field('Year', `<input name="year" type="number" min="1990" max="${new Date().getFullYear() + 1}" value="${esc(v.year || '')}">`)}
        ${field('Supplier *', `<select name="supplier_id">${opts(supOpts(sups, v.supplier && v.supplier.id, true), v.supplier && v.supplier.id)}</select>`)}
        ${field('Notes (staff only)', `<textarea name="notes" rows="2" maxlength="2000">${esc(v.notes || '')}</textarea>`, true)}
        </div><p class="vza-hint">Blank category, seats and luggage are filled from the chosen model by the server.</p>${!isNew && (v.active_trips || []).length ? `<p class="vza-hint">Committed to: ${esc(v.active_trips.join(', '))}.</p>` : ''}<p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${isNew ? 'Add vehicle' : 'Save changes'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const f = e.target, val = k => f[k].value.trim();
      if (val('registration_no').replace(/[\s-]/g, '').length < 4) return formErr(body, 'Enter the registration number, e.g. TS09EA4521.');
      const payload = { registration_no: val('registration_no'), supplier_id: +val('supplier_id'), has_ac: val('has_ac') === '1',
        model_code: val('model_code') || null, category: val('category') || null, seats: val('seats') === '' ? null : +val('seats'),
        luggage: val('luggage') === '' ? null : +val('luggage'), fuel: val('fuel') || null, colour: val('colour') || null,
        year: val('year') === '' ? null : +val('year'), notes: val('notes') || null };
      submitting(body, async () => {
        if (isNew) await api('post', '/vehicles', payload); else await api('patch', '/vehicles/' + v.id, payload);
        close(); toast(isNew ? 'Vehicle added' : 'Vehicle updated'); done();
      });
    }));
  }

  /* ========================================================== SUPPLIERS */
  const supState = { q: '', status: '' };
  async function initCabSuppliers() {
    const host = document.getElementById('cbaSupBody');
    const P = await loadPerms();
    host.innerHTML = `<div class="vza-toolbar"><div class="filter-bar vza-filters">
        <input type="text" id="cbaSQ" maxlength="100" placeholder="Search name, code, city" value="${esc(supState.q)}" aria-label="Search suppliers">
        <select id="cbaSS" aria-label="Status"><option value="">Active and inactive</option>${opts([['active', 'Active'], ['inactive', 'Inactive']], supState.status)}</select>
      </div>${P.manage ? '<button type="button" class="btn btn-coral btn-sm" id="cbaSAdd">+ Add supplier</button>' : ''}</div>
      ${P.manage ? '' : readOnlyNote('suppliers')}
      <div class="table-wrap"><table class="vza-table"><thead><tr><th>Supplier</th><th>Contact</th><th>City</th><th class="num">Vehicles</th><th class="num">Drivers</th><th class="num">Live trips</th><th class="num">Commission</th><th>Active</th><th></th></tr></thead><tbody id="cbaSRows"></tbody></table></div>`;
    let seq = 0;
    const paint = async () => {
      const my = ++seq;
      const rowsEl = document.getElementById('cbaSRows');
      rowsEl.innerHTML = '<tr><td colspan="9" class="vza-empty">Loading…</td></tr>';
      let rows;
      try { rows = await api('get', '/suppliers', null, { search: supState.q.trim() || undefined, status: supState.status || undefined }); } catch (err) {
        if (my === seq) { if (denied(err)) return failed(host, err, initCabSuppliers); rowsEl.innerHTML = `<tr><td colspan="9" class="vza-empty" role="alert">${esc(errText(err))}</td></tr>`; } return;
      }
      if (my !== seq) return;
      supCache = null;
      rowsEl.innerHTML = rows.map(s => `<tr>
        <td><b>${esc(s.name)}</b><small class="vza-sub">${esc(s.code)}${s.is_own_fleet ? ' · own fleet' : ''}${s.gstin ? ' · GSTIN ' + esc(s.gstin) : ''}</small></td>
        <td>${esc(s.contact_name || '—')}<small class="vza-sub">${esc(s.phone || '')}</small><small class="vza-sub">${esc(s.email || '')}</small></td><td>${esc(s.city || '—')}</td>
        <td class="num">${esc(s.vehicles)}</td><td class="num">${esc(s.drivers)}</td><td class="num">${esc(s.active_trips)}</td><td class="num">${esc(s.commission_pct)}%</td>
        <td>${P.manage ? `<label class="vza-switch" title="${s.status === 'active' ? 'Active' : 'Inactive'}"><input type="checkbox" data-toggle="${s.id}"${s.status === 'active' ? ' checked' : ''} aria-label="${esc(s.name)} active"><span></span></label>` : esc(s.status === 'active' ? 'Active' : 'Inactive')}</td>
        <td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-view="${s.id}">View</button>${P.manage ? `<button type="button" class="btn btn-ghost btn-sm" data-edit="${s.id}">Edit</button>` : ''}</td></tr>`).join('')
        || '<tr><td colspan="9" class="vza-empty">No suppliers yet.</td></tr>';
      rowsEl._rows = rows;
    };
    paint();
    let t;
    document.getElementById('cbaSQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { supState.q = e.target.value; paint(); }, 300); });
    document.getElementById('cbaSS').addEventListener('change', e => { supState.status = e.target.value; paint(); });
    const add = document.getElementById('cbaSAdd'); if (add) add.addEventListener('click', () => supplierModal(null, paint));
    const rowsEl = host.querySelector('#cbaSRows');
    const byId = id => (rowsEl._rows || []).find(s => String(s.id) === String(id));
    rowsEl.addEventListener('click', e => {
      const ed = e.target.closest('[data-edit]'); if (ed) return supplierModal(byId(ed.dataset.edit), paint);
      const vw = e.target.closest('[data-view]'); if (vw) return supplierView(vw.dataset.view, P, paint);
    });
    rowsEl.addEventListener('change', async e => {
      const tg = e.target.closest('[data-toggle]'); if (!tg) return;
      const s = byId(tg.dataset.toggle);
      tg.disabled = true;
      try {
        await api('post', '/suppliers/' + s.id + '/status', { status: tg.checked ? 'active' : 'inactive' });
        toast(s.name + (tg.checked ? ' activated' : ' deactivated — its cars and drivers are no longer offered for assignment'));
        paint();
      } catch (err) { tg.checked = !tg.checked; tg.disabled = false; toast(errText(err)); }
    });
  }
  function supplierModal(s, done) {
    const isNew = !s;
    s = s || { code: '', name: '', contact_name: '', phone: '', email: '', city: '', gstin: '', commission_pct: 0, is_own_fleet: false };
    modal(modalHead(isNew ? 'Add supplier' : 'Edit supplier', isNew ? 'Partner cab operator or our own fleet' : esc(s.name))
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Supplier / company name *', `<input name="name" maxlength="150" value="${esc(s.name)}" required>`)}
        ${field('Code * (letters, digits, - or _)', `<input name="code" maxlength="40" value="${esc(s.code)}" placeholder="RAMANA-TRAVELS" required>`)}
        ${field('Contact person', `<input name="contact_name" maxlength="120" value="${esc(s.contact_name || '')}">`)}
        ${field('Phone', `<input name="phone" maxlength="30" value="${esc(s.phone || '')}">`)}
        ${field('Email', `<input name="email" type="email" maxlength="255" value="${esc(s.email || '')}">`)}
        ${field('City', `<input name="city" maxlength="100" value="${esc(s.city || '')}">`)}
        ${field('GSTIN', `<input name="gstin" maxlength="20" value="${esc(s.gstin || '')}" placeholder="36ABCDE1234F1Z5">`)}
        ${field('Commission (%)', `<input name="commission_pct" type="number" min="0" max="100" step="0.01" value="${esc(s.commission_pct)}">`)}
        ${field('Own fleet', `<select name="is_own_fleet">${opts([['0', 'No — partner operator'], ['1', 'Yes — our own cars']], s.is_own_fleet ? '1' : '0')}</select>`)}
        </div><p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${isNew ? 'Add supplier' : 'Save changes'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const f = e.target, v = k => f[k].value.trim();
      if (!v('name')) return formErr(body, 'Enter the supplier name.');
      if (v('code').length < 2) return formErr(body, 'Enter a supplier code (2–40 characters).');
      const pct = v('commission_pct') === '' ? 0 : Number(v('commission_pct'));
      if (!(pct >= 0 && pct <= 100)) return formErr(body, 'Commission must be between 0 and 100%.');
      const payload = { name: v('name'), code: v('code'), contact_name: v('contact_name') || null, phone: v('phone') || null, email: v('email') || null,
        city: v('city') || null, gstin: v('gstin') || null, commission_pct: pct, is_own_fleet: v('is_own_fleet') === '1' };
      submitting(body, async () => {
        if (isNew) await api('post', '/suppliers', payload); else await api('patch', '/suppliers/' + s.id, payload);
        close(); toast(isNew ? 'Supplier added' : 'Supplier updated'); done();
      });
    }));
  }
  async function supplierView(id, P, done) {
    let s, veh, drv, bks;
    try {
      [s, veh, drv, bks] = await Promise.all([api('get', '/suppliers/' + id), api('get', '/vehicles', null, { supplier_id: id }),
        api('get', '/drivers', null, { supplier_id: id }), api('get', '/bookings', null, { supplier_id: id, page_size: 10 })]);
    } catch (err) { return toast(errText(err)); }
    modal(modalHead(s.name, esc(s.city || '') + ' · ' + (s.status === 'active' ? 'Active' : 'Inactive') + ' · ' + esc(s.code))
      + `<div class="vza-mbody">
        <dl class="vza-dl"><div><dt>Contact</dt><dd>${esc(s.contact_name || '—')}</dd></div><div><dt>Phone</dt><dd>${esc(s.phone || '—')}</dd></div><div><dt>Email</dt><dd>${esc(s.email || '—')}</dd></div>
          <div><dt>GSTIN</dt><dd>${esc(s.gstin || '—')}</dd></div><div><dt>Commission</dt><dd>${esc(s.commission_pct)}%</dd></div><div><dt>Live trips</dt><dd>${esc(s.active_trips != null ? s.active_trips : '—')}</dd></div></dl>
        <h3 class="cba-h3">Vehicles (${veh.length})</h3>
        <div class="table-wrap"><table><thead><tr><th>Registration</th><th>Model</th><th>Category</th><th>Availability</th></tr></thead><tbody>
          ${veh.map(v => `<tr><td><span class="cba-plate">${esc(v.registration_no)}</span></td><td>${esc(v.model ? v.model.name : '—')}</td><td>${esc(catLabel(v.category))}</td><td>${availBadge(v.availability, VAVAIL)}</td></tr>`).join('') || '<tr><td colspan="4" class="vza-empty">No vehicles.</td></tr>'}
        </tbody></table></div>
        <h3 class="cba-h3">Drivers (${drv.length})</h3><p class="vza-mini">${drv.map(d => esc(d.full_name) + ' (' + esc(DAVAIL[d.availability] || d.availability) + ')').join(', ') || 'No drivers.'}</p>
        <h3 class="cba-h3">Bookings handled (${bks.total})</h3>
        <div class="table-wrap"><table><thead><tr><th>Booking</th><th>Route</th><th>Pickup</th><th class="num">Fare</th><th>Status</th></tr></thead><tbody>
          ${bks.items.map(b => `<tr><td class="vza-ref"><button type="button" class="vza-linkbtn" data-open="${esc(b.booking_ref)}">${esc(b.booking_ref)}</button></td><td>${routeOf(b)}</td><td>${fmtDate(b.pickup_at)}</td><td class="num">${inr(b.total_amount)}</td><td>${statusBadge(b.status)}</td></tr>`).join('') || '<tr><td colspan="5" class="vza-empty">No bookings assigned to this supplier yet.</td></tr>'}
        </tbody></table></div>
        <div class="modal-actions">${P.manage ? '<button type="button" class="btn btn-coral" data-edit>Edit supplier</button>' : ''}<button type="button" class="btn btn-ghost" data-close>Close</button></div></div>`,
    (body, close) => {
      const ed = body.querySelector('[data-edit]'); if (ed) ed.addEventListener('click', () => { close(); supplierModal(s, done); });
      body.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => { close(); detailRef = b.dataset.open; goSection('cab-bookings'); }));
    });
  }

  /* ============================================================ PRICING */
  /* Every write carries the pricing_version this screen loaded. If someone
     else saved in between, the server answers 409 and the screen reloads. */
  async function initCabPricing() {
    const host = document.getElementById('cbaPrcBody');
    loading(host, 'cab pricing');
    let P, R, locs;
    try {
      [R, P, locs] = await Promise.all([api('get', '/pricing'), loadPerms(),
        axios.get((typeof API_BASE !== 'undefined' ? API_BASE : '') + '/api/customer/cabs/locations', { params: { limit: 100 } }).then(r => r.data).catch(() => [])]);
    } catch (err) { return failed(host, err, initCabPricing); }
    modelCache = R.models;
    const S = R.settings, ver = S.pricing_version;
    const ro = P.price ? '' : ' disabled';
    const F = [['base_fare', 'Base fare (₹)'], ['per_km', 'Per km (₹)'], ['driver_allowance', 'Driver allowance / day (₹)'], ['night_charge', 'Night charge (₹)'], ['toll_per_100km', 'Toll & state tax / 100 km (₹)']];
    const num = (name, val, step, min, max) => `<input type="number" name="${name}" value="${esc(val)}" step="${step || 1}" min="${min == null ? 0 : min}"${max != null ? ` max="${max}"` : ''}${ro}>`;
    const rules = Object.fromEntries(R.fare_rules.map(r => [r.category, r]));
    const tomorrow = new Date(Date.now() + 86400000).toLocaleDateString('en-CA', TZ);
    host.innerHTML = `
      ${P.price ? '' : `<div class="vza-banner cba-banner" role="note">Read-only: changing cab prices needs both <code>b2c.cabs.manage</code> and <code>b2c.pricing.manage</code>.</div>`}
      <p class="vza-mini">Rate card version <b>${esc(ver)}</b>${S.updated_at ? ' · last changed ' + fmtDT(S.updated_at) : ''}. New customer searches and quotes use the saved values at once; existing bookings keep the fare they were booked at.</p>
      <p class="vza-ferr" id="cbaPrcErr" role="alert" hidden></p>
      <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Fares by cab category</h3></div>
        <div class="table-wrap"><table class="cba-prc"><thead><tr><th>Category</th>${F.map(x => `<th>${esc(x[1])}</th>`).join('')}<th></th></tr></thead><tbody>
        ${CATS.map(([c, label]) => rules[c] ? `<tr data-cat="${c}"><th scope="row">${esc(label)}</th>${F.map(x => `<td>${num(x[0], rules[c][x[0]], x[0] === 'per_km' ? 0.5 : 1)}</td>`).join('')}<td>${P.price ? `<button type="button" class="btn btn-ghost btn-sm" data-save-rule="${c}">Save</button>` : ''}</td></tr>` : '').join('')}
        </tbody></table></div>
        <p class="vza-mini">Each car model scales its category's base fare and per-km rate by its multiplier (below). Night charge applies to pickups between ${esc(S.night_start_hour)}:00 and ${esc(S.night_end_hour)}:00.</p></section>
      <form id="cbaPrcSettings" novalidate class="vza-dash-grid cba-prc-grid">
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Trip rules</h3></div><div class="form-grid">
          ${field('Airport entry & parking (₹)', num('airport_fee', S.airport_fee))}
          ${field('Round trip minimum km / day', num('min_km_per_day', S.min_km_per_day, 10, 1))}
          ${field('GST (%)', num('gst_pct', S.gst_pct, 0.5, 0, 100))}
          ${field('Night starts (hour, 0–23)', num('night_start_hour', S.night_start_hour, 1, 0, 23))}
          ${field('Night ends (hour, 0–23)', num('night_end_hour', S.night_end_hour, 1, 0, 23))}</div></section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Cancellation & booking window</h3></div><div class="form-grid">
          ${field('Free cancellation up to (hours before pickup)', num('free_cancel_hours', S.free_cancel_hours, 1, 0))}
          ${field('Charge after that (% of fare)', num('partial_charge_pct', S.partial_charge_pct, 1, 0, 100))}
          ${field('No refund within (hours before pickup)', num('no_refund_hours', S.no_refund_hours, 1, 0))}
          ${field('Minimum notice (minutes)', num('min_lead_minutes', S.min_lead_minutes, 5, 0))}
          ${field('Book up to (days ahead)', num('max_advance_days', S.max_advance_days, 1, 1))}</div></section>
        ${P.price ? '<div class="cba-prc-actions"><button type="submit" class="btn btn-coral">Save trip rules & policy</button></div>' : ''}
      </form>
      <div class="vza-dash-grid cba-prc-grid">
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Rental packages</h3>${P.price ? '<button type="button" class="btn btn-ghost btn-sm" id="cbaPkgAdd">+ Add</button>' : ''}</div>
          <div class="table-wrap"><table><thead><tr><th>Code</th><th class="num">Hours</th><th class="num">Included km</th><th class="num">Order</th><th>Offered</th><th></th></tr></thead><tbody>
          ${R.rental_packages.map(p => `<tr data-pkg="${esc(p.code)}"><td>${esc(p.code)}</td><td class="num">${num('hours', p.hours, 1, 1)}</td><td class="num">${num('included_km', p.included_km, 10, 1)}</td><td class="num">${num('sort_order', p.sort_order)}</td>
            <td><input type="checkbox" name="is_active"${p.is_active ? ' checked' : ''}${ro} aria-label="${esc(p.code)} offered"></td><td>${P.price ? `<button type="button" class="btn btn-ghost btn-sm" data-save-pkg="${esc(p.code)}">Save</button>` : ''}</td></tr>`).join('')}
          </tbody></table></div></section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Car models</h3></div>
          <div class="table-wrap"><table><thead><tr><th>Model</th><th>Category</th><th class="num">Multiplier</th><th>Offered</th><th></th></tr></thead><tbody>
          ${R.models.map(m => `<tr data-model="${esc(m.code)}"><td>${esc(m.name)}</td><td>${esc(catLabel(m.category))}</td><td class="num">${num('fare_multiplier', m.fare_multiplier, 0.01, 0.1, 5)}</td>
            <td><input type="checkbox" name="is_active"${m.is_active ? ' checked' : ''}${ro} aria-label="${esc(m.name)} offered"></td><td>${P.price ? `<button type="button" class="btn btn-ghost btn-sm" data-save-model="${esc(m.code)}">Save</button>` : ''}</td></tr>`).join('')}
          </tbody></table></div></section>
      </div>
      <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Live fare preview</h3></div>
        <p class="vza-mini">What a customer is quoted right now with the SAVED rate card — the same server calculation as the website. Save changes first to preview them.</p>
        <form id="cbaPrev" class="filter-bar vza-filters" novalidate>
          <select name="trip_type" aria-label="Trip type">${opts(Object.keys(TRIP).map(k => [k, TRIP[k]]), 'oneway')}</select>
          <select name="pickup_code" aria-label="Pickup">${opts(locs.map(l => [l.code, l.name]), 'hyd-city')}</select>
          <select name="drop_code" aria-label="Drop">${opts(locs.map(l => [l.code, l.name]), 'tg-warangal')}</select>
          <label class="vza-date">Pickup <input type="datetime-local" name="pickup_at" value="${tomorrow}T07:00"></label>
          <label class="vza-date">Return <input type="date" name="return_date"></label>
          <select name="rental_package_code" aria-label="Rental package">${opts(R.rental_packages.map(p => [p.code, p.code]), '8h80')}</select>
          <input type="number" name="passengers" min="1" max="7" value="2" aria-label="Passengers">
          <button type="submit" class="btn btn-coral btn-sm">Preview</button>
        </form>
        <div id="cbaPrevOut"></div></section>`;
    const err = document.getElementById('cbaPrcErr');
    const showErr = m => { err.textContent = m; err.hidden = !m; if (m) err.scrollIntoView({ block: 'nearest' }); };
    /* One write at a time, with the version this screen loaded. */
    const write = async (btn, method, path, body, what) => {
      if (btn) btn.disabled = true;
      showErr('');
      try {
        await api(method, path, Object.assign({ expected_version: ver }, body));
        toast(what + ' saved — new searches use it now');
        initCabPricing();
      } catch (e) {
        if (btn) btn.disabled = false;
        if (e && e.response && e.response.status === 409) {
          showErr('Someone else changed the rate card since this screen loaded (' + errText(e) + '). The latest values have been reloaded — check them and save again.');
          setTimeout(initCabPricing, 2500);
        } else showErr(errText(e));
      }
    };
    const numOrNull = el => (el.value === '' ? null : Number(el.value));
    host.querySelectorAll('[data-save-rule]').forEach(btn => btn.addEventListener('click', () => {
      const row = btn.closest('tr'), body = {};
      F.forEach(x => { const v = numOrNull(row.querySelector(`[name="${x[0]}"]`)); if (v != null && v !== Number(rules[btn.dataset.saveRule][x[0]])) body[x[0]] = v; });
      if (!Object.keys(body).length) return toast('Nothing changed in this row');
      write(btn, 'put', '/pricing/fare-rules/' + btn.dataset.saveRule, body, catLabel(btn.dataset.saveRule) + ' fares');
    }));
    const sf = document.getElementById('cbaPrcSettings');
    sf.addEventListener('submit', e => {
      e.preventDefault();
      if (!P.price) return;
      const body = {};
      ['airport_fee', 'min_km_per_day', 'gst_pct', 'night_start_hour', 'night_end_hour', 'free_cancel_hours', 'partial_charge_pct', 'no_refund_hours', 'min_lead_minutes', 'max_advance_days']
        .forEach(k => { const v = numOrNull(sf.elements[k]); if (v != null && v !== Number(S[k])) body[k] = v; });
      if (!Object.keys(body).length) return toast('Nothing changed');
      write(sf.querySelector('button[type=submit]'), 'patch', '/pricing/settings', body, 'Trip rules');
    });
    host.querySelectorAll('[data-save-pkg]').forEach(btn => btn.addEventListener('click', () => {
      const row = btn.closest('tr');
      write(btn, 'patch', '/pricing/rental-packages/' + encodeURIComponent(btn.dataset.savePkg), { hours: numOrNull(row.querySelector('[name=hours]')),
        included_km: numOrNull(row.querySelector('[name=included_km]')), sort_order: numOrNull(row.querySelector('[name=sort_order]')),
        is_active: row.querySelector('[name=is_active]').checked }, 'Rental package');
    }));
    host.querySelectorAll('[data-save-model]').forEach(btn => btn.addEventListener('click', () => {
      const row = btn.closest('tr');
      write(btn, 'patch', '/pricing/models/' + encodeURIComponent(btn.dataset.saveModel), { fare_multiplier: numOrNull(row.querySelector('[name=fare_multiplier]')),
        is_active: row.querySelector('[name=is_active]').checked }, 'Car model');
    }));
    const addPkg = document.getElementById('cbaPkgAdd');
    if (addPkg) addPkg.addEventListener('click', () => modal(modalHead('Add rental package', 'Offered to customers as soon as it is saved')
      + `<form class="vza-mbody" novalidate><div class="form-grid">${field('Code *', '<input name="code" maxlength="20" placeholder="6h60" required>')}
        ${field('Hours *', '<input name="hours" type="number" min="1" max="24" required>')}${field('Included km *', '<input name="included_km" type="number" min="1" required>')}
        ${field('Display order', '<input name="sort_order" type="number" value="40">')}</div><p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Add package</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
      (body, close) => body.querySelector('form').addEventListener('submit', e => {
        e.preventDefault();
        const f = e.target;
        if (!f.code.value.trim() || !f.hours.value || !f.included_km.value) return formErr(body, 'Code, hours and included km are required.');
        submitting(body, async () => {
          await api('post', '/pricing/rental-packages', { expected_version: ver, code: f.code.value.trim(), hours: +f.hours.value,
            included_km: +f.included_km.value, sort_order: +f.sort_order.value || 0, is_active: true });
          close(); toast('Rental package added'); initCabPricing();
        });
      })));
    const pv = document.getElementById('cbaPrev');
    pv.addEventListener('submit', async e => {
      e.preventDefault();
      const out = document.getElementById('cbaPrevOut');
      const t = pv.trip_type.value;
      const body = { trip_type: t, pickup_code: pv.pickup_code.value, drop_code: t === 'rental' ? null : pv.drop_code.value,
        pickup_at: pv.pickup_at.value, return_date: t === 'round' ? (pv.return_date.value || null) : null,
        rental_package_code: t === 'rental' ? pv.rental_package_code.value : null, passengers: +pv.passengers.value || 1 };
      out.innerHTML = '<p class="vza-mini">Pricing…</p>';
      try {
        const res = await api('post', '/pricing/preview', body);
        out.innerHTML = `<p class="vza-mini">${esc(res.trip ? (res.trip.distance_km + ' km · ') : '')}rate card version ${esc(res.pricing_version)}</p>
          <div class="table-wrap"><table><thead><tr><th>Car</th><th>Category</th><th class="num">Base</th><th class="num">Distance</th><th class="num">Allowance / night / tolls</th><th class="num">GST</th><th class="num">Total</th></tr></thead><tbody>
          ${(res.results || []).map(r => `<tr><td>${esc(r.name)}</td><td>${esc(catLabel(r.category))}</td><td class="num">${inr(r.fare.base_fare)}</td><td class="num">${inr(r.fare.km_charge)}</td>
            <td class="num">${inr((r.fare.driver_allowance || 0) + (r.fare.night_charge || 0) + (r.fare.toll_charge || 0) + (r.fare.airport_fee || 0))}</td><td class="num">${inr(r.fare.gst)}</td><td class="num"><b>${inr(r.fare.total)}</b></td></tr>`).join('') || '<tr><td colspan="7" class="vza-empty">No cars offered for this trip.</td></tr>'}
          </tbody></table></div>`;
      } catch (e2) { out.innerHTML = `<p class="vza-ferr" role="alert">${esc(errText(e2))}</p>`; }
    });
  }

  /* Sidebar badge: confirmed trips within 24 h that still have no driver.
     Read from the dashboard; silent when this admin cannot see cabs. */
  async function paintBadge(d) {
    const el = document.getElementById('cbaNavBadge'); if (!el) return;
    /* Not signed in (the portal's sign-in card is showing): ask nothing, or the
       401 handler would treat a background call as an expired session. */
    try { if (!localStorage.getItem('jwt_access')) { el.hidden = true; return; } } catch (e) { return; }
    try {
      if (!d) d = await api('get', '/dashboard');
      const n = (d.unassigned_within_24h || []).length;
      el.textContent = n; el.hidden = !n;
      el.title = n ? n + ' confirmed cab trip(s) within 24 h have no driver' : '';
    } catch (e) { el.hidden = true; }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => paintBadge()); else paintBadge();

  /* A sidebar click on Cab Bookings always opens the list, even if a booking
     detail was the last thing shown. Capture phase on document runs before
     admin.js's own handler on the link. */
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('.nav-item[data-section="cab-bookings"]')) detailRef = null; }, true);

  Object.assign(window, { initCabDashboard, initCabBookings, initCabDrivers, initCabVehicles, initCabSuppliers, initCabPricing });
})();
