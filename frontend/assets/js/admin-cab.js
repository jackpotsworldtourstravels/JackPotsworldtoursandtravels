/* Admin Portal — Cab Management (FRONTEND-ONLY DEMO PHASE)
   ============================================================================
   Six sidebar items under B2C › Cab Management:
     cab-dashboard · cab-bookings (list + detail) · cab-drivers · cab-vehicles ·
     cab-suppliers · cab-pricing
   Registered in admin.js (sectionTitles, B2C_RELOAD_ON_VISIT, loadSection).

   DATA: window.CabStore (cab-data.js) — browser localStorage, shared with the
   customer page /cabs on the same origin. A booking made on /cabs shows here;
   a driver assigned, a status changed or a refund updated here shows in the
   customer's My Cab Bookings. There is no backend call in this file. When the
   cab API exists, CabStore's functions are the seam to replace.

   UI: reuses the portal's own pieces — .panel, .b2cd KPI/card blocks,
   .filter-bar, .table-wrap, .pagination (renderPagination), .modal-overlay,
   .form-grid/.form-field and the Visa desk's .vza-* modal/tab/switch styles.
   Cab-only rules live in admin-cab.css (.cba-*). */
(function () {
  'use strict';

  const S = window.CabStore;
  if (!S) return;
  const PER_PAGE = 10;
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s == null ? '' : s))
    : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
  const inr = n => '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN');
  const fmtDate = s => { const d = S.parseLocal(s); return d && !isNaN(d) ? d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'; };
  const fmtTime = s => { const d = S.parseLocal(s); return d && !isNaN(d) ? d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }) : ''; };
  const fmtDT = s => { const d = new Date(s); return isNaN(d) ? '—' : d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }); };
  const me = () => { try { return localStorage.getItem('jwt_user_name') || 'Admin'; } catch (e) { return 'Admin'; } };
  const opts = (list, cur) => list.map(o => {
    const v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o;
    return `<option value="${esc(v)}"${String(v) === String(cur) ? ' selected' : ''}>${esc(t)}</option>`;
  }).join('');
  const field = (label, control, wide) => `<div class="form-field${wide ? ' vza-wide' : ''}"><label>${esc(label)}</label>${control}</div>`;
  const statusBadge = code => { const s = S.status(code); return `<span class="cba-st" data-st="${esc(s.code)}">${esc(s.label)}</span>`; };
  const payBadge = code => `<span class="cba-pay" data-pay="${esc(code)}">${esc(S.paymentLabel(code))}</span>`;
  const refundBadge = code => `<span class="cba-ref" data-ref="${esc(code)}">${esc(S.refundLabel(code))}</span>`;
  const AVAIL = { available: 'Available', on_trip: 'On trip', off_duty: 'Off duty' };
  const VAVAIL = { available: 'Available', maintenance: 'In maintenance', inactive: 'Inactive' };
  const availBadge = (code, map) => `<span class="cba-av" data-av="${esc(code)}">${esc((map || AVAIL)[code] || code)}</span>`;
  const routeText = b => esc(b.pickup.name) + (b.drop ? ' → ' + esc(b.drop.name) : ' · ' + esc((S.RENTAL_PACKAGES.find(p => p.id === b.rentalPkg) || {}).label || 'Rental'));

  function toast(msg) {
    let t = document.getElementById('vzaToast');
    if (!t) { t = document.createElement('div'); t.id = 'vzaToast'; t.className = 'vza-toast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
    t.textContent = msg; t.classList.add('is-on');
    clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('is-on'), 2600);
  }
  const demoNote = `<div class="vza-banner cba-banner" role="note"><b>Demo mode — sample data.</b> Cab Management runs on browser storage for this frontend phase: bookings made on the website's /cabs page in <i>this browser</i> appear here, and changes here appear in the customer's My Cab Bookings. Data does not sync across browsers, devices or website addresses. Payments and refunds are simulated.</div>`;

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

  /* After any change, re-render whichever cab screen is showing. */
  let current = null;
  function refresh() { if (current) current(); }
  S.onChange(() => {
    const active = document.querySelector('.section.active');
    if (!modalOpen && active && /^section-cab-/.test(active.id) && current) current();
  });

  /* ========================================================= DASHBOARD */
  function initCabDashboard() {
    current = initCabDashboard;
    const host = document.getElementById('cbaDashBody');
    const all = S.listBookings();
    const n = codes => all.filter(b => codes.indexOf(b.status) !== -1).length;
    const ACTIVE = ['confirmed', 'driver_assigned', 'on_trip'];
    const revenue = all.reduce((sum, b) => {
      if (b.paymentStatus === 'demo_paid') return sum + b.fare.total;
      if (b.status === 'cancelled' && b.cancellation) return sum + (b.cancellation.charge || 0);
      return sum;
    }, 0);
    const drivers = S.listDrivers();
    const avail = drivers.filter(d => d.availability === 'available').length;
    const kpi = (label, val, sub, tone, go, money) => `<button type="button" class="b2cd-kpi vza-kpi tone-${tone}" data-go="${go}">
      <span class="b2cd-kpi-label">${esc(label)}</span><span class="b2cd-kpi-val${money ? ' is-money' : ''}">${val}</span><span class="b2cd-kpi-sub">${esc(sub)}</span></button>`;
    const soon = all.filter(b => b.status === 'confirmed' && !b.driverId && S.hoursToPickup(b) < 48 && S.hoursToPickup(b) > -6);
    const unpaid = all.filter(b => b.status === 'pending');
    const refunds = all.filter(b => b.status === 'cancelled' && ['initiated', 'processing'].indexOf(b.refundStatus) !== -1);
    const today = all.filter(b => ['cancelled'].indexOf(b.status) === -1 && b.pickupAt.slice(0, 10) === S.localStamp(new Date()).slice(0, 10));
    const byCat = S.CATEGORIES.map(c => [c, all.filter(b => b.vehicle.category === c.id).length]);
    const maxCat = Math.max(1, ...byCat.map(x => x[1]));
    const byStatus = S.STATUSES.map(s => [s, all.filter(b => b.status === s.code).length]);
    const recent = all.slice(0, 8);
    host.innerHTML = demoNote + `
      <div class="b2cd-kpis cba-kpis">
        ${kpi('Total bookings', all.length, 'All cab bookings', 'slate', 'all')}
        ${kpi('Confirmed', n(ACTIVE), 'Confirmed, driver assigned or on trip', 'blue', 'active')}
        ${kpi('Pending', n(['pending']), 'Awaiting payment / confirmation', 'amber', 'pending')}
        ${kpi('Completed trips', n(['completed']), 'Trips finished', 'green', 'completed')}
        ${kpi('Cancelled', n(['cancelled']), 'Customer or admin cancelled', 'red', 'cancelled')}
        ${kpi('Demo revenue', inr(revenue), 'Demo-paid fares + retained charges', 'teal', 'paid', true)}
        ${kpi('Available drivers', avail + ' / ' + drivers.length, 'Ready for assignment', 'indigo', 'drivers')}
      </div>
      <div class="vza-dash-grid">
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Needs attention</h3></div>
          <ul class="vza-todo">
            <li><span>Confirmed, pickup within 48 h, no driver</span><b>${soon.length}</b><button type="button" class="btn btn-ghost btn-sm" data-go="nodriver">Open</button></li>
            <li><span>Pending payment</span><b>${unpaid.length}</b><button type="button" class="btn btn-ghost btn-sm" data-go="pending">Open</button></li>
            <li><span>Refunds to process</span><b>${refunds.length}</b><button type="button" class="btn btn-ghost btn-sm" data-go="refunds">Open</button></li>
            <li><span>Pickups today</span><b>${today.length}</b><button type="button" class="btn btn-ghost btn-sm" data-go="today">Open</button></li>
          </ul></section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Bookings by status</h3></div>
          <ul class="vza-bars">${byStatus.map(([s, c]) => `<li><span>${esc(s.label)}</span><span class="vza-bar"><i class="cba-bar" data-st="${s.code}" style="width:${Math.round(c / Math.max(1, all.length) * 100)}%"></i></span><b>${c}</b></li>`).join('')}</ul></section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Bookings by cab category</h3></div>
          <ul class="vza-bars">${byCat.map(([c, v]) => `<li><span>${esc(c.label)}</span><span class="vza-bar"><i style="width:${Math.round(v / maxCat * 100)}%"></i></span><b>${v}</b></li>`).join('')}</ul></section>
      </div>
      <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Recent bookings</h3><button type="button" class="btn btn-ghost btn-sm" data-go="all">View all</button></div>
        <div class="table-wrap"><table><thead><tr><th>Booking ID</th><th>Customer</th><th>Route</th><th>Travel date</th><th>Category</th><th class="num">Fare</th><th>Status</th><th></th></tr></thead><tbody>
        ${recent.map(b => `<tr><td class="vza-ref"><button type="button" class="vza-linkbtn" data-open="${esc(b.ref)}">${esc(b.ref)}</button></td>
          <td>${esc(b.customer.name)}<small class="vza-sub">${esc(b.customer.phone)}</small></td><td>${routeText(b)}</td>
          <td>${fmtDate(b.pickupAt)}<small class="vza-sub">${fmtTime(b.pickupAt)}</small></td><td>${esc(S.category(b.vehicle.category).label)}</td>
          <td class="num">${inr(b.fare.total)}</td><td>${statusBadge(b.status)}</td><td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-open="${esc(b.ref)}">View</button></td></tr>`).join('') || '<tr><td colspan="8" class="vza-empty">No bookings yet.</td></tr>'}
        </tbody></table></div></section>
      <p class="cba-reset"><button type="button" class="btn btn-ghost btn-sm" id="cbaReset">Reset sample data</button> <span class="vza-mini">Restores the sample drivers, vehicles, suppliers, pricing and sample bookings. Customer-created bookings are kept.</span></p>`;
    host.querySelectorAll('[data-go]').forEach(b => b.addEventListener('click', () => {
      const g = b.dataset.go;
      if (g === 'drivers') { drvState.avail = 'available'; return goSection('cab-drivers'); }
      Object.assign(listState, { status: 'all', q: '', trip: '', cat: '', pay: '', from: '', to: '', special: '', page: 1 });
      if (['all', 'active', 'pending', 'completed', 'cancelled'].indexOf(g) !== -1) listState.status = g;
      else if (g === 'paid') listState.pay = 'demo_paid';
      else listState.special = g;
      detailRef = null;
      goSection('cab-bookings');
    }));
    host.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => { detailRef = b.dataset.open; goSection('cab-bookings'); }));
    document.getElementById('cbaReset').addEventListener('click', () => {
      if (!window.confirm('Reset cab sample data? Sample drivers, vehicles, suppliers, pricing and sample bookings return to their original state. Bookings made on the website are kept.')) return;
      S.resetSamples(); toast('Sample data restored'); initCabDashboard();
    });
  }
  function goSection(name) {
    if (typeof navigateToSection === 'function') navigateToSection(name);
  }

  /* ========================================================== BOOKINGS */
  const listState = { status: 'all', q: '', trip: '', cat: '', pay: '', from: '', to: '', special: '', sort: 'created_desc', page: 1 };
  let detailRef = null;
  const SPECIAL = { nodriver: 'Confirmed, pickup within 48 h, no driver', refunds: 'Refunds to process', today: 'Pickups today' };
  function filterBookings(all) {
    const q = listState.q.trim().toLowerCase();
    const ACTIVE = ['confirmed', 'driver_assigned', 'on_trip'];
    let rows = all.filter(b => {
      if (listState.status === 'active' && ACTIVE.indexOf(b.status) === -1) return false;
      if (listState.status !== 'all' && listState.status !== 'active' && b.status !== listState.status) return false;
      if (listState.trip && b.tripType !== listState.trip) return false;
      if (listState.cat && b.vehicle.category !== listState.cat) return false;
      if (listState.pay && b.paymentStatus !== listState.pay) return false;
      const d = b.pickupAt.slice(0, 10);
      if (listState.from && d < listState.from) return false;
      if (listState.to && d > listState.to) return false;
      if (listState.special === 'nodriver' && !(b.status === 'confirmed' && !b.driverId && S.hoursToPickup(b) < 48 && S.hoursToPickup(b) > -6)) return false;
      if (listState.special === 'refunds' && !(b.status === 'cancelled' && ['initiated', 'processing'].indexOf(b.refundStatus) !== -1)) return false;
      if (listState.special === 'today' && !(b.status !== 'cancelled' && d === S.localStamp(new Date()).slice(0, 10))) return false;
      if (q) {
        const drv = b.driverId ? S.getDriver(b.driverId) : null;
        const hay = [b.ref, b.customer.name, b.customer.phone, b.customer.email, b.pickup.name, b.drop ? b.drop.name : '', b.vehicle.name, drv ? drv.name : ''].join(' ').toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });
    const sorters = {
      created_desc: (a, b) => (a.createdAt < b.createdAt ? 1 : -1),
      pickup_asc: (a, b) => (a.pickupAt < b.pickupAt ? -1 : 1),
      pickup_desc: (a, b) => (a.pickupAt < b.pickupAt ? 1 : -1),
      fare_desc: (a, b) => b.fare.total - a.fare.total,
      fare_asc: (a, b) => a.fare.total - b.fare.total,
      ref_asc: (a, b) => a.ref.localeCompare(b.ref),
    };
    return rows.sort(sorters[listState.sort] || sorters.created_desc);
  }

  function initCabBookings() {
    current = initCabBookings;
    if (detailRef) return renderDetail(detailRef);
    const host = document.getElementById('cbaBkBody');
    const all = S.listBookings();
    const TABS = [['all', 'All'], ['active', 'Confirmed & active']].concat(S.STATUSES.map(s => [s.code, s.label]));
    const tabCount = code => code === 'all' ? all.length : code === 'active' ? all.filter(b => ['confirmed', 'driver_assigned', 'on_trip'].indexOf(b.status) !== -1).length : all.filter(b => b.status === code).length;
    host.innerHTML = demoNote + `
      <div class="vza-tabs" role="tablist" aria-label="Filter by status">${TABS.map(t => `<button type="button" role="tab" class="vza-tab${listState.status === t[0] ? ' is-on' : ''}" aria-selected="${listState.status === t[0]}" data-tab="${t[0]}">${esc(t[1])}<span>${tabCount(t[0])}</span></button>`).join('')}</div>
      ${listState.special ? `<div class="cba-chip">Showing: <b>${esc(SPECIAL[listState.special])}</b> <button type="button" class="vza-linkbtn" id="cbaClrSpecial">Clear</button></div>` : ''}
      <div class="filter-bar vza-filters">
        <input type="text" id="cbaQ" placeholder="Search booking ID, customer, phone, email, location, driver" value="${esc(listState.q)}" aria-label="Search bookings">
        <select id="cbaFTrip" aria-label="Trip type"><option value="">All trip types</option>${opts(S.TRIP_TYPES.map(t => [t.id, t.label]), listState.trip)}</select>
        <select id="cbaFCat" aria-label="Cab category"><option value="">All categories</option>${opts(S.CATEGORIES.map(c => [c.id, c.label]), listState.cat)}</select>
        <select id="cbaFPay" aria-label="Payment status"><option value="">Any payment</option>${opts(Object.keys(S.PAYMENT_STATUSES).map(k => [k, S.PAYMENT_STATUSES[k]]), listState.pay)}</select>
        <label class="vza-date">Travel from <input type="date" id="cbaFFrom" value="${esc(listState.from)}"></label>
        <label class="vza-date">to <input type="date" id="cbaFTo" value="${esc(listState.to)}"></label>
        <select id="cbaSort" aria-label="Sort">${opts([['created_desc', 'Newest booked'], ['pickup_asc', 'Travel date: soonest'], ['pickup_desc', 'Travel date: latest'], ['fare_desc', 'Fare: high to low'], ['fare_asc', 'Fare: low to high'], ['ref_asc', 'Booking ID']], listState.sort)}</select>
        <button type="button" class="btn btn-ghost btn-sm" id="cbaResetF">Reset</button>
      </div>
      <div class="table-wrap"><table class="vza-table cba-table"><thead><tr><th>Booking ID</th><th>Customer</th><th>Pickup → Drop</th><th>Travel date</th><th>Cab</th><th>Driver</th><th class="num">Fare</th><th>Status</th><th></th></tr></thead>
      <tbody id="cbaRows"></tbody></table></div>
      <div class="pagination" id="cbaPager"></div>`;
    const paint = () => {
      const rows = filterBookings(all);
      const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
      if (listState.page > pages) listState.page = pages;
      const slice = rows.slice((listState.page - 1) * PER_PAGE, listState.page * PER_PAGE);
      document.getElementById('cbaRows').innerHTML = slice.length ? slice.map(b => {
        const d = b.driverId ? S.getDriver(b.driverId) : null;
        return `<tr>
          <td class="vza-ref"><button type="button" class="vza-linkbtn" data-open="${esc(b.ref)}">${esc(b.ref)}</button>${b.source === 'customer' ? '<small class="vza-sub cba-web">Website</small>' : ''}</td>
          <td><b>${esc(b.customer.name)}</b><small class="vza-sub">${esc(b.customer.phone)}</small><small class="vza-sub">${esc(b.customer.email)}</small></td>
          <td>${routeText(b)}<small class="vza-sub">${esc(S.tripType(b.tripType).label)} · ${b.fare.distanceKm} km</small></td>
          <td>${fmtDate(b.pickupAt)}<small class="vza-sub">${fmtTime(b.pickupAt)}</small></td>
          <td>${esc(S.category(b.vehicle.category).label)}<small class="vza-sub">${esc(b.vehicle.name)}</small></td>
          <td>${d ? esc(d.name) : '<span class="vza-muted">Not assigned</span>'}</td>
          <td class="num">${inr(b.fare.total)}<small class="vza-sub">${esc(S.paymentLabel(b.paymentStatus))}</small></td>
          <td>${statusBadge(b.status)}</td>
          <td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-open="${esc(b.ref)}">View</button>
            <button type="button" class="btn btn-ghost btn-sm" data-manage="${esc(b.ref)}">Manage</button></td></tr>`;
      }).join('') : '<tr><td colspan="9" class="vza-empty">No bookings match these filters.</td></tr>';
      if (typeof renderPagination === 'function') renderPagination('cbaPager', listState.page, pages, rows.length, p => { listState.page = p; paint(); });
      else document.getElementById('cbaPager').textContent = rows.length + ' bookings';
    };
    paint();
    host.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', () => { listState.status = b.dataset.tab; listState.page = 1; initCabBookings(); }));
    let t;
    document.getElementById('cbaQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { listState.q = e.target.value; listState.page = 1; paint(); }, 200); });
    const bindF = (id, key) => document.getElementById(id).addEventListener('change', e => { listState[key] = e.target.value; listState.page = 1; paint(); });
    bindF('cbaFTrip', 'trip'); bindF('cbaFCat', 'cat'); bindF('cbaFPay', 'pay'); bindF('cbaFFrom', 'from'); bindF('cbaFTo', 'to'); bindF('cbaSort', 'sort');
    document.getElementById('cbaResetF').addEventListener('click', () => { Object.assign(listState, { status: 'all', q: '', trip: '', cat: '', pay: '', from: '', to: '', special: '', sort: 'created_desc', page: 1 }); initCabBookings(); });
    const clr = document.getElementById('cbaClrSpecial');
    if (clr) clr.addEventListener('click', () => { listState.special = ''; initCabBookings(); });
    host.querySelector('#cbaRows').addEventListener('click', e => {
      const o = e.target.closest('[data-open]'); if (o) { detailRef = o.dataset.open; renderDetail(detailRef); window.scrollTo(0, 0); return; }
      const m = e.target.closest('[data-manage]'); if (m) manageModal(m.dataset.manage);
    });
  }

  /* "Manage" — every action available for this booking, from the list. */
  function manageModal(ref) {
    const b = S.getBooking(ref); if (!b) return;
    const acts = actionsFor(b);
    modal(modalHead('Manage ' + b.ref, esc(b.customer.name) + ' · ' + routeText(b) + ' · ' + statusBadge(b.status))
      + `<div class="vza-mbody"><div class="cba-acts">${acts.map(a => `<button type="button" class="btn ${a.cls || 'btn-ghost'}" data-act="${a.id}">${esc(a.label)}</button>`).join('')}</div>
        <div class="modal-actions"><button type="button" class="btn btn-ghost" data-close>Close</button></div></div>`,
    (body, close) => body.querySelectorAll('[data-act]').forEach(btn => btn.addEventListener('click', () => { close(); runAction(btn.dataset.act, b.ref); })));
  }
  function actionsFor(b) {
    const a = [{ id: 'view', label: 'View details' }];
    if (['pending', 'confirmed', 'driver_assigned'].indexOf(b.status) !== -1) a.push({ id: 'assign', label: b.driverId ? 'Reassign driver & vehicle' : 'Assign driver & vehicle', cls: 'btn-navy' });
    if (b.status !== 'cancelled') a.push({ id: 'status', label: 'Update status' });
    if (['completed', 'cancelled', 'no_show'].indexOf(b.status) === -1) a.push({ id: 'cancel', label: 'Cancel booking', cls: 'btn-danger' });
    if (b.status === 'cancelled' && b.refundStatus !== 'not_applicable') a.push({ id: 'refund', label: 'Update refund status' });
    a.push({ id: 'note', label: 'Add internal note' });
    return a;
  }
  function runAction(act, ref) {
    const after = () => refresh();
    if (act === 'view') { detailRef = ref; if (document.querySelector('#section-cab-bookings.active')) renderDetail(ref); else goSection('cab-bookings'); }
    if (act === 'assign') assignModal(ref, after);
    if (act === 'status') statusModal(ref, after);
    if (act === 'cancel') cancelModal(ref, after);
    if (act === 'refund') refundModal(ref, after);
    if (act === 'note') noteModal(ref, after);
  }

  /* ------------------------------------------------------------ detail */
  function renderDetail(ref) {
    current = () => renderDetail(ref);
    const host = document.getElementById('cbaBkBody');
    const b = S.getBooking(ref);
    if (!b) { detailRef = null; return initCabBookings(); }
    const drv = b.driverId ? S.getDriver(b.driverId) : null;
    const veh = b.vehicleId ? S.getVehicle(b.vehicleId) : null;
    const sup = b.supplierId ? S.getSupplier(b.supplierId) : null;
    const pkg = S.RENTAL_PACKAGES.find(p => p.id === b.rentalPkg);
    const f = b.fare;
    const dl = pairs => `<dl class="vza-dl">${pairs.filter(Boolean).map(p => `<div><dt>${esc(p[0])}</dt><dd>${p[1]}</dd></div>`).join('')}</dl>`;
    const card = (title, inner, extra) => `<section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>${esc(title)}</h3>${extra || ''}</div>${inner}</section>`;
    const fr = (k, v, cls) => `<div class="cba-fr${cls ? ' ' + cls : ''}"><span>${k}</span><b>${v}</b></div>`;
    const acts = actionsFor(b).filter(a => a.id !== 'view');
    host.innerHTML = `
      <div class="vza-dhead">
        <button type="button" class="btn btn-ghost btn-sm" id="vzaBack">← All bookings</button>
        <div class="vza-dtitle"><h2>${esc(b.ref)}</h2><p>${routeText(b)} · ${esc(S.tripType(b.tripType).label)} · booked ${fmtDT(b.createdAt)}${b.source === 'customer' ? ' on the website' : ' (sample)'}</p></div>
        <div class="vza-dstatus">${statusBadge(b.status)} ${payBadge(b.paymentStatus)}</div>
        <div class="vza-dactions">${acts.map(a => `<button type="button" class="btn ${a.cls || 'btn-ghost'} btn-sm" data-act="${a.id}">${esc(a.label)}</button>`).join('')}</div>
      </div>
      <div class="vza-dgrid"><div>
        ${card('Customer information', dl([['Name', esc(b.customer.name)], ['Mobile', esc(b.customer.phone)], ['Email', esc(b.customer.email)], ['Passengers', b.passengers], ['Pickup address', esc(b.pickupAddress || '—')], b.notes ? ['Special requests', esc(b.notes)] : null]))}
        ${card('Journey', dl([['Trip type', esc(S.tripType(b.tripType).label)], ['Pickup', esc(b.pickup.name) + `<small class="vza-sub">${esc(b.pickup.sub || '')}</small>`],
          b.drop ? ['Drop', esc(b.drop.name) + `<small class="vza-sub">${esc(b.drop.sub || '')}</small>`] : ['Package', esc(pkg ? pkg.label : '—')],
          ['Pickup date & time', fmtDate(b.pickupAt) + ' · ' + fmtTime(b.pickupAt)], b.returnDate ? ['Return date', fmtDate(b.returnDate)] : null,
          ['Distance', f.distanceKm + ' km' + (b.tripType === 'round' ? ' each way' : '')], ['Est. duration', S.fmtDuration(f.durationMin)], b.tripType === 'round' ? ['Days', f.days] : null]))}
        ${card('Vehicle & driver', `<div class="cba-vd"><div><p class="cba-lbl">Booked cab</p><b>${esc(b.vehicle.name)}</b><small class="vza-sub">${esc(S.category(b.vehicle.category).label)} · ${b.vehicle.seats} seats · ${b.vehicle.luggage} bags · ${b.vehicle.ac ? 'AC' : 'Non-AC'} · ${esc(b.vehicle.fuel)}</small></div>
          <div><p class="cba-lbl">Assigned vehicle</p>${veh ? `<b>${esc(veh.model)}</b> <span class="cba-plate">${esc(veh.regNo)}</span><small class="vza-sub">${esc(S.category(veh.category).label)} · ${veh.seats} seats · ${veh.ac ? 'AC' : 'Non-AC'}</small>` : '<span class="vza-muted">Not assigned</span>'}</div>
          <div><p class="cba-lbl">Driver</p>${drv ? `<b>${esc(drv.name)}</b><small class="vza-sub">${esc(drv.phone)} · ★ ${drv.rating.toFixed(1)} · ${drv.experienceYears} yrs</small><small class="vza-sub">Licence ${esc(drv.licenceNo)}</small>` : '<span class="vza-muted">Not assigned</span>'}</div>
          <div><p class="cba-lbl">Supplier</p>${sup ? `<b>${esc(sup.name)}</b><small class="vza-sub">${esc(sup.city)} · ${esc(sup.phone)}</small>` : '<span class="vza-muted">—</span>'}</div></div>`,
          ['pending', 'confirmed', 'driver_assigned'].indexOf(b.status) !== -1 ? `<button type="button" class="btn btn-ghost btn-sm" data-act="assign">${drv ? 'Reassign' : 'Assign'}</button>` : '')}
        ${b.cancellation ? card('Cancellation & refund', dl([['Cancelled by', esc(b.cancellation.by)], ['When', fmtDT(b.cancellation.at)], ['Reason', esc(b.cancellation.reason)], ['Policy', esc(b.cancellation.rule || '—')],
          ['Cancellation charge', inr(b.cancellation.charge || 0)], ['Refund amount', inr(b.cancellation.refundAmount || 0)], ['Refund status', refundBadge(b.refundStatus)]]),
          b.refundStatus !== 'not_applicable' ? '<button type="button" class="btn btn-ghost btn-sm" data-act="refund">Update refund</button>' : '') : ''}
      </div><div>
        ${card('Fare breakdown', fr('Base fare', inr(f.baseFare)) + fr((f.rentalPkg ? 'Package km' : 'Distance') + ` (${f.billableKm} km × ₹${f.perKm})`, inr(f.kmCharge))
          + (f.driverAllowance ? fr('Driver allowance', inr(f.driverAllowance)) : '') + (f.nightCharge ? fr('Night charges', inr(f.nightCharge)) : '')
          + (f.tollCharge ? fr('Tolls & state tax (est.)', inr(f.tollCharge)) : '') + (f.airportFee ? fr('Airport entry & parking', inr(f.airportFee)) : '')
          + fr(`GST (${f.gstPct}%)`, inr(f.gst)) + (f.discount ? fr('Coupon ' + esc(f.couponCode), '− ' + inr(f.discount), 'is-save') : '') + fr('Total', inr(f.total), 'is-total')
          + '<p class="vza-mini">Fare is fixed at the time of booking; later pricing changes do not alter it.</p>')}
        ${card('Payment', dl([['Status', payBadge(b.paymentStatus)], ['Method', esc(b.paymentMethod ? b.paymentMethod + ' (demo)' : '—')], ['Transaction', esc(b.txnId || '—')], ['Paid at', b.paidAt ? fmtDT(b.paidAt) : '—']]).replace('vza-dl', 'vza-dl cba-dl2'))}
        ${card('Booking history', `<ol class="vza-hist">${(b.history || []).slice().reverse().map(h => `<li><b>${esc(S.status(h.status).label)}</b><p>${esc(h.note || '')}</p><small>${fmtDT(h.at)} · ${esc(h.by)}</small></li>`).join('')}</ol>`,
          '<button type="button" class="btn btn-ghost btn-sm" data-act="note">Add note</button>')}
      </div></div>`;
    document.getElementById('vzaBack').addEventListener('click', () => { detailRef = null; initCabBookings(); });
    host.querySelectorAll('[data-act]').forEach(btn => btn.addEventListener('click', () => runAction(btn.dataset.act, b.ref)));
  }

  /* ----------------------------------------------------------- actions */
  function assignModal(ref, done) {
    const b = S.getBooking(ref); if (!b) return;
    const sups = Object.fromEntries(S.listSuppliers().map(s => [s.id, s]));
    const activeSup = id => sups[id] && sups[id].status === 'active';
    const drivers = S.listDrivers().filter(d => activeSup(d.supplierId));
    const vehicles = S.listVehicles().filter(v => activeSup(v.supplierId) && v.availability === 'available' && v.seats >= b.passengers);
    const sameCat = vehicles.filter(v => v.category === b.vehicle.category);
    const otherCat = vehicles.filter(v => v.category !== b.vehicle.category);
    const busy = id => S.listBookings().filter(x => x.driverId === id && x.ref !== b.ref && ['driver_assigned', 'on_trip', 'confirmed'].indexOf(x.status) !== -1
      && Math.abs(S.parseLocal(x.pickupAt) - S.parseLocal(b.pickupAt)) < 8 * 3600000);
    const vOpt = v => [v.id, `${v.model} · ${v.regNo} · ${S.category(v.category).label} · ${v.seats} seats${v.ac ? '' : ' · Non-AC'} · ${sups[v.supplierId] ? sups[v.supplierId].name : ''}`];
    modal(modalHead((b.driverId ? 'Reassign' : 'Assign') + ' driver & vehicle', esc(b.ref) + ' · ' + routeText(b) + ' · ' + fmtDate(b.pickupAt) + ' ' + fmtTime(b.pickupAt) + ' · booked: ' + esc(b.vehicle.name) + ' (' + esc(S.category(b.vehicle.category).label) + ')')
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Driver', `<select name="driver" required><option value="">Choose driver</option>${drivers.map(d => `<option value="${d.id}"${d.id === b.driverId ? ' selected' : ''}${d.availability === 'off_duty' ? ' disabled' : ''}>${esc(d.name)} — ${esc(AVAIL[d.availability])}${busy(d.id).length ? ' · has a trip within 8 h' : ''} · ${esc(sups[d.supplierId].name)}</option>`).join('')}</select>`, true)}
        ${field('Vehicle', `<select name="vehicle" required><option value="">Choose vehicle</option>
          <optgroup label="${esc(S.category(b.vehicle.category).label)} (booked category)">${opts(sameCat.map(vOpt), b.vehicleId)}</optgroup>
          ${otherCat.length ? `<optgroup label="Other categories (upgrade / substitute)">${opts(otherCat.map(vOpt), b.vehicleId)}</optgroup>` : ''}</select>`, true)}
        </div>
        <p class="vza-hint">Only active suppliers' drivers and available vehicles with at least ${b.passengers} seats are listed. Off-duty drivers cannot be chosen. Choosing a driver pre-selects their own vehicle when it fits.</p>
        <p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Save assignment</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => {
      const form = body.querySelector('form');
      form.driver.addEventListener('change', () => {
        const d = S.getDriver(form.driver.value);
        if (d && d.vehicleId && vehicles.some(v => v.id === d.vehicleId)) form.vehicle.value = d.vehicleId;
        const clash = d ? busy(d.id) : [];
        formErr(body, clash.length ? 'Note: ' + d.name + ' already has ' + clash.map(x => x.ref).join(', ') + ' within 8 hours of this pickup.' : '');
      });
      form.addEventListener('submit', e => {
        e.preventDefault();
        if (!form.driver.value || !form.vehicle.value) return formErr(body, 'Choose both a driver and a vehicle.');
        S.assign(b.ref, form.driver.value, form.vehicle.value, me());
        close(); toast('Driver and vehicle assigned — visible to the customer'); done();
      });
    });
  }

  function statusModal(ref, done) {
    const b = S.getBooking(ref); if (!b) return;
    const choices = S.STATUSES.filter(s => s.code !== 'cancelled' && s.code !== b.status);
    modal(modalHead('Update booking status', esc(b.ref) + ' · currently ' + statusBadge(b.status))
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('New status', `<select name="status">${opts(choices.map(s => [s.code, s.label]))}</select>`)}
        ${field('Note (optional, shown in booking history)', '<textarea name="note" rows="3" placeholder="e.g. Customer picked up at 07:05"></textarea>', true)}
        </div><p class="vza-hint">To cancel a booking use “Cancel booking”, which also records the refund. Driver Assigned, On Trip and Completed need a driver and vehicle.</p>
        <p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Save status</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const f = e.target, st = f.status.value;
      if (['driver_assigned', 'on_trip', 'completed'].indexOf(st) !== -1 && !b.driverId) return formErr(body, 'Assign a driver and vehicle first.');
      if (st === 'confirmed' && b.paymentStatus !== 'demo_paid' && !window.confirm('This booking has no successful payment yet. Confirm it anyway (e.g. pay-on-pickup)?')) return;
      S.setStatus(b.ref, st, me(), f.note.value.trim() || null);
      close(); toast('Status updated to ' + S.status(st).label); done();
    }));
  }

  function cancelModal(ref, done) {
    const b = S.getBooking(ref); if (!b) return;
    const pol = S.refundPolicy(b);
    modal(modalHead('Cancel booking ' + b.ref, esc(b.customer.name) + ' · ' + routeText(b) + ' · ' + fmtDate(b.pickupAt) + ' ' + fmtTime(b.pickupAt))
      + `<form class="vza-mbody" novalidate>
        <div class="cba-pol"><div><span>Paid (demo)</span><b>${inr(pol.paid)}</b></div><div><span>Policy charge</span><b>${inr(pol.charge)}</b></div><div><span>Policy refund</span><b>${inr(pol.refund)}</b></div></div>
        <p class="vza-hint">${esc(pol.rule)}.${pol.paid ? ' You may override the refund amount (e.g. a goodwill refund when the operator cancels).' : ' No payment was taken, so no refund is due.'}</p>
        <div class="form-grid">
        ${field('Reason', `<select name="reason">${opts(['Customer requested cancellation', 'No vehicle available', 'Driver unavailable', 'Payment not received', 'Duplicate booking', 'Weather / road conditions', 'Other'])}</select>`)}
        ${pol.paid ? field('Refund amount (₹)', `<input type="number" name="refund" min="0" max="${pol.paid}" step="1" value="${pol.refund}">`) : ''}
        ${field('Additional note (optional)', '<textarea name="note" rows="2"></textarea>', true)}
        </div><p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-danger">Cancel booking</button><button type="button" class="btn btn-ghost" data-close>Keep booking</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const f = e.target;
      let refund = null;
      if (f.refund) {
        refund = +f.refund.value;
        if (!(refund >= 0 && refund <= pol.paid)) return formErr(body, 'Refund must be between ₹0 and ' + inr(pol.paid) + '.');
      }
      const reason = f.reason.value + (f.note.value.trim() ? ' — ' + f.note.value.trim() : '');
      S.cancelBooking(b.ref, { by: me() + ' (Admin)', reason, refundAmount: refund });
      close(); toast('Booking cancelled' + (pol.paid ? ' — refund ' + inr(refund) + ' initiated' : '')); done();
    }));
  }

  function refundModal(ref, done) {
    const b = S.getBooking(ref); if (!b) return;
    const choices = S.REFUND_STATUSES.filter(r => r.code !== 'not_applicable');
    modal(modalHead('Update refund status', esc(b.ref) + ' · refund ' + inr(b.cancellation ? b.cancellation.refundAmount : 0) + ' · currently ' + refundBadge(b.refundStatus))
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Refund status', `<select name="st">${opts(choices.map(r => [r.code, r.label]), b.refundStatus)}</select>`)}
        ${field('Note (optional)', '<input name="note" placeholder="e.g. Demo refund reference RFD-1029">')}
        </div><p class="vza-hint">Simulated — no money moves. The customer sees this status on their booking.</p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Save refund status</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      S.setRefundStatus(b.ref, e.target.st.value, me(), e.target.note.value.trim());
      close(); toast('Refund status updated'); done();
    }));
  }

  function noteModal(ref, done) {
    const b = S.getBooking(ref); if (!b) return;
    modal(modalHead('Add internal note', esc(b.ref))
      + `<form class="vza-mbody" novalidate>${field('Note', '<textarea name="note" rows="4" required></textarea>', true)}<p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Add note</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const v = e.target.note.value.trim(); if (!v) return formErr(body, 'Write a note first.');
      S.addNote(b.ref, v, me()); close(); toast('Note added'); done();
    }));
  }

  /* ============================================================ DRIVERS */
  const drvState = { q: '', avail: '', sup: '', page: 1 };
  function initCabDrivers() {
    current = initCabDrivers;
    const host = document.getElementById('cbaDrvBody');
    const sups = S.listSuppliers();
    const supName = id => (sups.find(s => s.id === id) || { name: '—' }).name;
    host.innerHTML = `<div class="vza-toolbar"><div class="filter-bar vza-filters">
        <input type="text" id="cbaDQ" placeholder="Search name, phone, licence" value="${esc(drvState.q)}" aria-label="Search drivers">
        <select id="cbaDA" aria-label="Availability"><option value="">Any availability</option>${opts(Object.keys(AVAIL).map(k => [k, AVAIL[k]]), drvState.avail)}</select>
        <select id="cbaDS" aria-label="Supplier"><option value="">All suppliers</option>${opts(sups.map(s => [s.id, s.name]), drvState.sup)}</select>
      </div><button type="button" class="btn btn-coral btn-sm" id="cbaDAdd">+ Add driver</button></div>
      <div class="table-wrap"><table class="vza-table"><thead><tr><th>Driver</th><th>Contact</th><th>Assigned vehicle</th><th>Supplier</th><th>Availability</th><th class="num">Completed trips</th><th class="num">Rating</th><th></th></tr></thead><tbody id="cbaDRows"></tbody></table></div>
      <div class="pagination" id="cbaDPager"></div>`;
    const paint = () => {
      const q = drvState.q.trim().toLowerCase();
      const rows = S.listDrivers().filter(d => (!drvState.avail || d.availability === drvState.avail) && (!drvState.sup || d.supplierId === drvState.sup)
        && (!q || [d.name, d.phone, d.licenceNo, d.email].join(' ').toLowerCase().indexOf(q) !== -1)).sort((a, b) => a.name.localeCompare(b.name));
      const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
      if (drvState.page > pages) drvState.page = pages;
      document.getElementById('cbaDRows').innerHTML = rows.slice((drvState.page - 1) * PER_PAGE, drvState.page * PER_PAGE).map(d => {
        const v = d.vehicleId ? S.getVehicle(d.vehicleId) : null;
        return `<tr><td><b>${esc(d.name)}</b><small class="vza-sub">Licence ${esc(d.licenceNo)} · ${d.experienceYears} yrs</small><small class="vza-sub">${esc(d.languages)}</small></td>
          <td>${esc(d.phone)}${d.email ? `<small class="vza-sub">${esc(d.email)}</small>` : ''}</td>
          <td>${v ? `${esc(v.model)}<small class="vza-sub">${esc(v.regNo)}</small>` : '<span class="vza-muted">None</span>'}</td>
          <td>${esc(supName(d.supplierId))}</td><td>${availBadge(d.availability)}</td>
          <td class="num">${S.driverTrips(d.id)}</td><td class="num">★ ${Number(d.rating || 0).toFixed(1)}</td>
          <td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-edit="${d.id}">Edit</button></td></tr>`;
      }).join('') || '<tr><td colspan="8" class="vza-empty">No drivers match.</td></tr>';
      if (typeof renderPagination === 'function') renderPagination('cbaDPager', drvState.page, pages, rows.length, p => { drvState.page = p; paint(); });
    };
    paint();
    let t;
    document.getElementById('cbaDQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { drvState.q = e.target.value; drvState.page = 1; paint(); }, 200); });
    document.getElementById('cbaDA').addEventListener('change', e => { drvState.avail = e.target.value; drvState.page = 1; paint(); });
    document.getElementById('cbaDS').addEventListener('change', e => { drvState.sup = e.target.value; drvState.page = 1; paint(); });
    document.getElementById('cbaDAdd').addEventListener('click', () => driverModal(null));
    host.querySelector('#cbaDRows').addEventListener('click', e => { const b = e.target.closest('[data-edit]'); if (b) driverModal(b.dataset.edit); });
  }
  function driverModal(id) {
    const d = id ? S.getDriver(id) : { name: '', phone: '', email: '', licenceNo: '', experienceYears: 1, languages: 'Telugu, Hindi', vehicleId: '', supplierId: 'sup-own', availability: 'available', rating: 4.5, baseTrips: 0 };
    const sups = S.listSuppliers();
    const takenBy = vid => S.listDrivers().find(x => x.vehicleId === vid && x.id !== id);
    modal(modalHead(id ? 'Edit driver' : 'Add driver', id ? esc(d.name) : 'New driver for cab assignments')
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Full name *', `<input name="name" value="${esc(d.name)}" required>`)}
        ${field('Mobile *', `<input name="phone" value="${esc(d.phone)}" placeholder="+91 98xxx xxxxx" required>`)}
        ${field('Email', `<input name="email" type="email" value="${esc(d.email || '')}">`)}
        ${field('Driving licence no. *', `<input name="licenceNo" value="${esc(d.licenceNo)}" placeholder="TS0920190012345" required>`)}
        ${field('Experience (years)', `<input name="experienceYears" type="number" min="0" max="50" value="${esc(d.experienceYears)}">`)}
        ${field('Languages', `<input name="languages" value="${esc(d.languages)}">`)}
        ${field('Supplier', `<select name="supplierId">${opts(sups.map(s => [s.id, s.name + (s.status === 'inactive' ? ' (inactive)' : '')]), d.supplierId)}</select>`)}
        ${field('Assigned vehicle', `<select name="vehicleId"></select>`)}
        ${field('Availability', `<select name="availability">${opts(Object.keys(AVAIL).map(k => [k, AVAIL[k]]), d.availability)}</select>`)}
        ${field('Rating', `<input name="rating" type="number" min="1" max="5" step="0.1" value="${esc(d.rating)}">`)}
        </div><p class="vza-hint">Completed trips: ${id ? S.driverTrips(id) : 0} (counted automatically from completed bookings).</p><p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${id ? 'Save changes' : 'Add driver'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => {
      const f = body.querySelector('form');
      const fillVeh = () => {
        const list = S.listVehicles().filter(v => v.supplierId === f.supplierId.value);
        f.vehicleId.innerHTML = '<option value="">No vehicle</option>' + list.map(v => {
          const other = takenBy(v.id);
          return `<option value="${v.id}"${v.id === d.vehicleId ? ' selected' : ''}>${esc(v.model)} · ${esc(v.regNo)}${other ? ' (with ' + esc(other.name) + ')' : ''}</option>`;
        }).join('');
      };
      fillVeh();
      f.supplierId.addEventListener('change', () => { d.vehicleId = ''; fillVeh(); });
      f.addEventListener('submit', e => {
        e.preventDefault();
        const v = k => f[k].value.trim();
        if (v('name').length < 2) return formErr(body, 'Enter the driver’s name.');
        if (!/^(\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}$/.test(v('phone'))) return formErr(body, 'Enter a valid Indian mobile number.');
        if (v('email') && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v('email'))) return formErr(body, 'Enter a valid email or leave it blank.');
        if (v('licenceNo').replace(/\s/g, '').length < 10) return formErr(body, 'Enter the driving licence number.');
        const dup = S.listDrivers().find(x => x.id !== id && x.licenceNo.replace(/\s/g, '').toUpperCase() === v('licenceNo').replace(/\s/g, '').toUpperCase());
        if (dup) return formErr(body, 'Licence number already belongs to ' + dup.name + '.');
        const other = v('vehicleId') ? takenBy(v('vehicleId')) : null;
        if (other && !window.confirm(other.name + ' is currently assigned this vehicle. Move it to this driver?')) return;
        if (other) S.saveDriver(Object.assign({}, other, { vehicleId: '' }));
        const rec = Object.assign({}, id ? d : { baseTrips: 0 }, {
          id: id || undefined, name: v('name'), phone: v('phone'), email: v('email'), licenceNo: v('licenceNo').toUpperCase(), experienceYears: +v('experienceYears') || 0,
          languages: v('languages'), supplierId: v('supplierId'), vehicleId: v('vehicleId'), availability: v('availability'), rating: Math.min(5, Math.max(1, +v('rating') || 4.5)),
        });
        S.saveDriver(rec); close(); toast(id ? 'Driver updated' : 'Driver added'); refresh();
      });
    });
  }

  /* =========================================================== VEHICLES */
  const vehState = { q: '', cat: '', sup: '', avail: '', page: 1 };
  function initCabVehicles() {
    current = initCabVehicles;
    const host = document.getElementById('cbaVehBody');
    const sups = S.listSuppliers();
    const supName = id => (sups.find(s => s.id === id) || { name: '—' }).name;
    host.innerHTML = `<div class="vza-toolbar"><div class="filter-bar vza-filters">
        <input type="text" id="cbaVQ" placeholder="Search model or registration" value="${esc(vehState.q)}" aria-label="Search vehicles">
        <select id="cbaVC" aria-label="Category"><option value="">All categories</option>${opts(S.CATEGORIES.map(c => [c.id, c.label]), vehState.cat)}</select>
        <select id="cbaVS" aria-label="Supplier"><option value="">All suppliers</option>${opts(sups.map(s => [s.id, s.name]), vehState.sup)}</select>
        <select id="cbaVA" aria-label="Availability"><option value="">Any availability</option>${opts(Object.keys(VAVAIL).map(k => [k, VAVAIL[k]]), vehState.avail)}</select>
      </div><button type="button" class="btn btn-coral btn-sm" id="cbaVAdd">+ Add vehicle</button></div>
      <div class="table-wrap"><table class="vza-table"><thead><tr><th>Vehicle model</th><th>Registration</th><th>Category</th><th class="num">Seats</th><th class="num">Luggage</th><th>AC</th><th>Supplier</th><th>Driver</th><th>Availability</th><th></th></tr></thead><tbody id="cbaVRows"></tbody></table></div>
      <div class="pagination" id="cbaVPager"></div>`;
    const paint = () => {
      const q = vehState.q.trim().toLowerCase();
      const drivers = S.listDrivers();
      const rows = S.listVehicles().filter(v => (!vehState.cat || v.category === vehState.cat) && (!vehState.sup || v.supplierId === vehState.sup) && (!vehState.avail || v.availability === vehState.avail)
        && (!q || (v.model + ' ' + v.regNo).toLowerCase().indexOf(q) !== -1)).sort((a, b) => a.category.localeCompare(b.category) || a.model.localeCompare(b.model));
      const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
      if (vehState.page > pages) vehState.page = pages;
      document.getElementById('cbaVRows').innerHTML = rows.slice((vehState.page - 1) * PER_PAGE, vehState.page * PER_PAGE).map(v => {
        const d = drivers.find(x => x.vehicleId === v.id);
        return `<tr><td><b>${esc(v.model)}</b><small class="vza-sub">${esc(v.fuel)}${v.year ? ' · ' + v.year : ''}</small></td><td><span class="cba-plate">${esc(v.regNo)}</span></td>
          <td>${esc(S.category(v.category).label)}</td><td class="num">${v.seats}</td><td class="num">${v.luggage}</td><td>${v.ac ? 'AC' : '<span class="cba-nonac">Non-AC</span>'}</td>
          <td>${esc(supName(v.supplierId))}</td><td>${d ? esc(d.name) : '<span class="vza-muted">—</span>'}</td><td>${availBadge(v.availability, VAVAIL)}</td>
          <td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-edit="${v.id}">Edit</button></td></tr>`;
      }).join('') || '<tr><td colspan="10" class="vza-empty">No vehicles match.</td></tr>';
      if (typeof renderPagination === 'function') renderPagination('cbaVPager', vehState.page, pages, rows.length, p => { vehState.page = p; paint(); });
    };
    paint();
    let t;
    document.getElementById('cbaVQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { vehState.q = e.target.value; vehState.page = 1; paint(); }, 200); });
    [['cbaVC', 'cat'], ['cbaVS', 'sup'], ['cbaVA', 'avail']].forEach(([elId, k]) => document.getElementById(elId).addEventListener('change', e => { vehState[k] = e.target.value; vehState.page = 1; paint(); }));
    document.getElementById('cbaVAdd').addEventListener('click', () => vehicleModal(null));
    host.querySelector('#cbaVRows').addEventListener('click', e => { const b = e.target.closest('[data-edit]'); if (b) vehicleModal(b.dataset.edit); });
  }
  function vehicleModal(id) {
    const m0 = S.MODELS[4];
    const v = id ? S.getVehicle(id) : { modelId: m0.id, model: m0.name, regNo: '', category: m0.category, seats: m0.seats, luggage: m0.luggage, ac: m0.ac, fuel: m0.fuel, supplierId: 'sup-own', availability: 'available', year: new Date().getFullYear() };
    const sups = S.listSuppliers();
    modal(modalHead(id ? 'Edit vehicle' : 'Add vehicle', id ? esc(v.model) + ' · ' + esc(v.regNo) : 'Add a car to the fleet')
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Vehicle model *', `<select name="modelId">${opts(S.MODELS.map(m => [m.id, m.name]), v.modelId)}</select>`)}
        ${field('Registration number *', `<input name="regNo" value="${esc(v.regNo)}" placeholder="TS 09 EA 4521" required>`)}
        ${field('Category', `<select name="category">${opts(S.CATEGORIES.map(c => [c.id, c.label]), v.category)}</select>`)}
        ${field('Seating capacity', `<input name="seats" type="number" min="2" max="12" value="${esc(v.seats)}">`)}
        ${field('Luggage capacity (bags)', `<input name="luggage" type="number" min="0" max="10" value="${esc(v.luggage)}">`)}
        ${field('AC', `<select name="ac">${opts([['1', 'AC'], ['0', 'Non-AC']], v.ac ? '1' : '0')}</select>`)}
        ${field('Fuel', `<select name="fuel">${opts(['Petrol', 'Diesel', 'CNG', 'Hybrid', 'Electric'], v.fuel)}</select>`)}
        ${field('Year', `<input name="year" type="number" min="2010" max="${new Date().getFullYear() + 1}" value="${esc(v.year || '')}">`)}
        ${field('Supplier', `<select name="supplierId">${opts(sups.map(s => [s.id, s.name + (s.status === 'inactive' ? ' (inactive)' : '')]), v.supplierId)}</select>`)}
        ${field('Availability', `<select name="availability">${opts(Object.keys(VAVAIL).map(k => [k, VAVAIL[k]]), v.availability)}</select>`)}
        </div><p class="vza-hint">Choosing a model fills in its usual category, seats, luggage, AC and fuel; adjust them if this car differs.</p><p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${id ? 'Save changes' : 'Add vehicle'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => {
      const f = body.querySelector('form');
      f.modelId.addEventListener('change', () => {
        const m = S.model(f.modelId.value); if (!m) return;
        f.category.value = m.category; f.seats.value = m.seats; f.luggage.value = m.luggage; f.ac.value = m.ac ? '1' : '0'; f.fuel.value = m.fuel;
      });
      f.addEventListener('submit', e => {
        e.preventDefault();
        const reg = f.regNo.value.trim().toUpperCase().replace(/\s+/g, ' ');
        if (!/^[A-Z]{2}\s?\d{1,2}\s?[A-Z]{0,3}\s?\d{1,4}$/.test(reg)) return formErr(body, 'Enter a registration number like TS 09 EA 4521.');
        const norm = s => s.replace(/\s/g, '');
        const dup = S.listVehicles().find(x => x.id !== id && norm(x.regNo) === norm(reg));
        if (dup) return formErr(body, 'That registration number is already in the fleet (' + dup.model + ').');
        const seats = +f.seats.value;
        if (!(seats >= 2 && seats <= 12)) return formErr(body, 'Seating capacity must be between 2 and 12.');
        const m = S.model(f.modelId.value);
        S.saveVehicle(Object.assign({}, id ? v : {}, { id: id || undefined, modelId: m.id, model: m.name, regNo: reg, category: f.category.value, seats, luggage: +f.luggage.value || 0,
          ac: f.ac.value === '1', fuel: f.fuel.value, year: +f.year.value || null, supplierId: f.supplierId.value, availability: f.availability.value }));
        close(); toast(id ? 'Vehicle updated' : 'Vehicle added'); refresh();
      });
    });
  }

  /* ========================================================== SUPPLIERS */
  const supState = { q: '', status: '' };
  function initCabSuppliers() {
    current = initCabSuppliers;
    const host = document.getElementById('cbaSupBody');
    host.innerHTML = `<div class="vza-toolbar"><div class="filter-bar vza-filters">
        <input type="text" id="cbaSQ" placeholder="Search supplier, contact, city" value="${esc(supState.q)}" aria-label="Search suppliers">
        <select id="cbaSS" aria-label="Status"><option value="">Active and inactive</option>${opts([['active', 'Active'], ['inactive', 'Inactive']], supState.status)}</select>
      </div><button type="button" class="btn btn-coral btn-sm" id="cbaSAdd">+ Add supplier</button></div>
      <div class="table-wrap"><table class="vza-table"><thead><tr><th>Supplier</th><th>Contact</th><th>City</th><th class="num">Vehicles</th><th class="num">Drivers</th><th class="num">Bookings</th><th class="num">Commission</th><th>Active</th><th></th></tr></thead><tbody id="cbaSRows"></tbody></table></div>`;
    const paint = () => {
      const q = supState.q.trim().toLowerCase();
      const veh = S.listVehicles(), drv = S.listDrivers(), bks = S.listBookings();
      const rows = S.listSuppliers().filter(s => (!supState.status || s.status === supState.status) && (!q || [s.name, s.contact, s.city, s.email, s.phone].join(' ').toLowerCase().indexOf(q) !== -1));
      document.getElementById('cbaSRows').innerHTML = rows.map(s => `<tr>
        <td><b>${esc(s.name)}</b><small class="vza-sub">GSTIN ${esc(s.gstin || '—')}</small></td>
        <td>${esc(s.contact)}<small class="vza-sub">${esc(s.phone)}</small><small class="vza-sub">${esc(s.email)}</small></td><td>${esc(s.city)}</td>
        <td class="num">${veh.filter(v => v.supplierId === s.id).length}</td><td class="num">${drv.filter(d => d.supplierId === s.id).length}</td>
        <td class="num">${bks.filter(b => b.supplierId === s.id).length}</td><td class="num">${s.commissionPct}%</td>
        <td><label class="vza-switch" title="${s.status === 'active' ? 'Active' : 'Inactive'}"><input type="checkbox" data-toggle="${s.id}"${s.status === 'active' ? ' checked' : ''} aria-label="${esc(s.name)} active"><span></span></label></td>
        <td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-view="${s.id}">View</button><button type="button" class="btn btn-ghost btn-sm" data-edit="${s.id}">Edit</button></td></tr>`).join('')
        || '<tr><td colspan="9" class="vza-empty">No suppliers match.</td></tr>';
    };
    paint();
    let t;
    document.getElementById('cbaSQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { supState.q = e.target.value; paint(); }, 200); });
    document.getElementById('cbaSS').addEventListener('change', e => { supState.status = e.target.value; paint(); });
    document.getElementById('cbaSAdd').addEventListener('click', () => supplierModal(null));
    const rowsEl = host.querySelector('#cbaSRows');
    rowsEl.addEventListener('click', e => {
      const ed = e.target.closest('[data-edit]'); if (ed) return supplierModal(ed.dataset.edit);
      const vw = e.target.closest('[data-view]'); if (vw) return supplierView(vw.dataset.view);
    });
    rowsEl.addEventListener('change', e => {
      const tg = e.target.closest('[data-toggle]'); if (!tg) return;
      const s = S.getSupplier(tg.dataset.toggle);
      S.saveSupplier(Object.assign({}, s, { status: tg.checked ? 'active' : 'inactive' }));
      toast(s.name + (tg.checked ? ' activated' : ' deactivated — its cars and drivers are no longer offered for assignment'));
    });
  }
  function supplierModal(id) {
    const s = id ? S.getSupplier(id) : { name: '', contact: '', phone: '', email: '', city: 'Hyderabad', gstin: '', commissionPct: 10, status: 'active', since: S.localStamp(new Date()).slice(0, 10) };
    modal(modalHead(id ? 'Edit supplier' : 'Add supplier', id ? esc(s.name) : 'Partner cab operator')
      + `<form class="vza-mbody" novalidate><div class="form-grid">
        ${field('Supplier / company name *', `<input name="name" value="${esc(s.name)}" required>`, true)}
        ${field('Contact person *', `<input name="contact" value="${esc(s.contact)}" required>`)}
        ${field('Phone *', `<input name="phone" value="${esc(s.phone)}" required>`)}
        ${field('Email *', `<input name="email" type="email" value="${esc(s.email)}" required>`)}
        ${field('City', `<input name="city" value="${esc(s.city)}">`)}
        ${field('GSTIN', `<input name="gstin" value="${esc(s.gstin)}" placeholder="36ABCDE1234F1Z5">`)}
        ${field('Commission (%)', `<input name="commissionPct" type="number" min="0" max="50" step="0.5" value="${esc(s.commissionPct)}">`)}
        ${field('Status', `<select name="status">${opts([['active', 'Active'], ['inactive', 'Inactive']], s.status)}</select>`)}
        ${field('Partner since', `<input name="since" type="date" value="${esc(s.since || '')}">`)}
        </div><p class="vza-ferr" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${id ? 'Save changes' : 'Add supplier'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div></form>`,
    (body, close) => body.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      const f = e.target, v = k => f[k].value.trim();
      if (v('name').length < 2) return formErr(body, 'Enter the supplier name.');
      if (v('contact').length < 2) return formErr(body, 'Enter a contact person.');
      if (v('phone').replace(/\D/g, '').length < 10) return formErr(body, 'Enter a valid phone number.');
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v('email'))) return formErr(body, 'Enter a valid email.');
      if (v('gstin') && !/^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]$/i.test(v('gstin'))) return formErr(body, 'GSTIN should be 15 characters, e.g. 36ABCDE1234F1Z5.');
      S.saveSupplier(Object.assign({}, id ? s : {}, { id: id || undefined, name: v('name'), contact: v('contact'), phone: v('phone'), email: v('email'), city: v('city'),
        gstin: v('gstin').toUpperCase(), commissionPct: +v('commissionPct') || 0, status: v('status'), since: v('since') }));
      close(); toast(id ? 'Supplier updated' : 'Supplier added'); refresh();
    }));
  }
  function supplierView(id) {
    const s = S.getSupplier(id); if (!s) return;
    const veh = S.listVehicles().filter(v => v.supplierId === id);
    const drv = S.listDrivers().filter(d => d.supplierId === id);
    const bks = S.listBookings().filter(b => b.supplierId === id);
    const earned = bks.filter(b => b.paymentStatus === 'demo_paid' && b.status !== 'cancelled').reduce((t, b) => t + b.fare.total, 0);
    modal(modalHead(s.name, esc(s.city) + ' · ' + (s.status === 'active' ? 'Active' : 'Inactive') + ' · partner since ' + fmtDate(s.since))
      + `<div class="vza-mbody">
        <dl class="vza-dl"><div><dt>Contact</dt><dd>${esc(s.contact)}</dd></div><div><dt>Phone</dt><dd>${esc(s.phone)}</dd></div><div><dt>Email</dt><dd>${esc(s.email)}</dd></div>
          <div><dt>GSTIN</dt><dd>${esc(s.gstin || '—')}</dd></div><div><dt>Commission</dt><dd>${s.commissionPct}%</dd></div><div><dt>Demo booking value</dt><dd>${inr(earned)}</dd></div></dl>
        <h3 class="cba-h3">Vehicles (${veh.length})</h3>
        <div class="table-wrap"><table><thead><tr><th>Model</th><th>Registration</th><th>Category</th><th>Availability</th></tr></thead><tbody>
          ${veh.map(v => `<tr><td>${esc(v.model)}</td><td><span class="cba-plate">${esc(v.regNo)}</span></td><td>${esc(S.category(v.category).label)}</td><td>${availBadge(v.availability, VAVAIL)}</td></tr>`).join('') || '<tr><td colspan="4" class="vza-empty">No vehicles.</td></tr>'}
        </tbody></table></div>
        <h3 class="cba-h3">Drivers (${drv.length})</h3><p class="vza-mini">${drv.map(d => esc(d.name) + ' (' + esc(AVAIL[d.availability]) + ')').join(', ') || 'No drivers.'}</p>
        <h3 class="cba-h3">Bookings handled (${bks.length})</h3>
        <div class="table-wrap"><table><thead><tr><th>Booking</th><th>Route</th><th>Travel date</th><th class="num">Fare</th><th>Status</th></tr></thead><tbody>
          ${bks.map(b => `<tr><td class="vza-ref"><button type="button" class="vza-linkbtn" data-open="${esc(b.ref)}">${esc(b.ref)}</button></td><td>${routeText(b)}</td><td>${fmtDate(b.pickupAt)}</td><td class="num">${inr(b.fare.total)}</td><td>${statusBadge(b.status)}</td></tr>`).join('') || '<tr><td colspan="5" class="vza-empty">No bookings assigned to this supplier yet.</td></tr>'}
        </tbody></table></div>
        <div class="modal-actions"><button type="button" class="btn btn-coral" data-edit>Edit supplier</button><button type="button" class="btn btn-ghost" data-close>Close</button></div></div>`,
    (body, close) => {
      body.querySelector('[data-edit]').addEventListener('click', () => { close(); supplierModal(id); });
      body.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => { close(); detailRef = b.dataset.open; goSection('cab-bookings'); }));
    });
  }

  /* ============================================================ PRICING */
  function initCabPricing() {
    current = initCabPricing;
    const host = document.getElementById('cbaPrcBody');
    const P = S.getPricing();
    const F = [['baseFare', 'Base fare (₹)'], ['perKm', 'Per km (₹)'], ['driverAllowance', 'Driver allowance / day (₹)'], ['nightCharge', 'Night charge (₹)'], ['tollPer100Km', 'Toll & state tax / 100 km (₹)']];
    const num = (name, val, step, min, max) => `<input type="number" name="${name}" value="${esc(val)}" step="${step || 1}" min="${min == null ? 0 : min}"${max ? ` max="${max}"` : ''} required>`;
    const sample = { tripType: 'oneway', pickup: 'hyd-city', drop: 'tg-warangal', pickupAt: S.localStamp(new Date(Date.now() + 86400000)).slice(0, 10) + 'T07:00', passengers: 2 };
    host.innerHTML = demoNote + `<form id="cbaPrcForm" novalidate>
      <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Fares by cab category</h3></div>
        <div class="table-wrap"><table class="cba-prc"><thead><tr><th>Category</th>${F.map(x => `<th>${esc(x[1])}</th>`).join('')}</tr></thead><tbody>
        ${S.CATEGORIES.map(c => `<tr><th scope="row">${esc(c.label)}</th>${F.map(x => `<td>${num(c.id + '.' + x[0], P.categories[c.id][x[0]], x[0] === 'perKm' ? 0.5 : 1)}</td>`).join('')}</tr>`).join('')}
        </tbody></table></div>
        <p class="vza-mini">Each car model scales its category's base fare and per-km rate (e.g. Innova Crysta is 1.15× the SUV rate). Night charge applies to pickups between ${P.nightStart}:00 and 0${P.nightEnd}:00.</p></section>
      <div class="vza-dash-grid cba-prc-grid">
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Trip rules</h3></div><div class="form-grid">
          ${field('Airport entry & parking (₹)', num('airportFee', P.airportFee))}
          ${field('Round trip minimum km / day', num('minKmPerDay', P.minKmPerDay, 10))}
          ${field('GST (%)', num('gstPct', P.gstPct, 0.5, 0, 28))}</div></section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Cancellation charges</h3></div><div class="form-grid">
          ${field('Free cancellation up to (hours before pickup)', num('freeHours', P.cancellation.freeHours, 1, 1, 72))}
          ${field('Charge after that (% of fare)', num('partialPct', P.cancellation.partialPct, 1, 0, 100))}
          ${field('No refund within (hours before pickup)', num('noRefundHours', P.cancellation.noRefundHours, 1, 0, 48))}</div></section>
        <section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Preview</h3></div>
          <p class="vza-mini">Hyderabad → Warangal, one way, tomorrow 7:00 AM, Swift Dzire:</p>
          <p class="cba-preview"><span>Current</span><b id="cbaPrevNow">${inr(S.priceFor(S.model('dzire'), sample, P).total)}</b><span>With unsaved changes</span><b id="cbaPrevNew">—</b></p></section>
      </div>
      <p class="vza-ferr" hidden></p>
      <div class="cba-prc-actions"><button type="submit" class="btn btn-coral">Save pricing</button><button type="button" class="btn btn-ghost" id="cbaPrcDefaults">Restore default values</button>
        <span class="vza-mini">${P.updatedAt ? 'Last saved ' + fmtDT(P.updatedAt) + ' by ' + esc(P.updatedBy) : 'Using default sample pricing'}. New customer searches use the saved pricing; existing bookings keep the fare they were booked at.</span></div>
      </form>`;
    const form = document.getElementById('cbaPrcForm');
    const collect = () => {
      const next = { categories: {}, cancellation: {} };
      S.CATEGORIES.forEach(c => { next.categories[c.id] = {}; F.forEach(x => { next.categories[c.id][x[0]] = +form.elements[c.id + '.' + x[0]].value; }); });
      ['airportFee', 'minKmPerDay', 'gstPct'].forEach(k => { next[k] = +form.elements[k].value; });
      ['freeHours', 'partialPct', 'noRefundHours'].forEach(k => { next.cancellation[k] = +form.elements[k].value; });
      return next;
    };
    const check = next => {
      for (const c of S.CATEGORIES) for (const x of F) { const v = next.categories[c.id][x[0]]; if (!(v >= 0) || (x[0] === 'perKm' && !(v > 0))) return c.label + ': ' + x[1] + ' must be a positive number.'; }
      if (!(next.minKmPerDay > 0)) return 'Round trip minimum km must be positive.';
      if (!(next.gstPct >= 0 && next.gstPct <= 28)) return 'GST must be between 0 and 28%.';
      if (!(next.cancellation.noRefundHours < next.cancellation.freeHours)) return '“No refund within” hours must be less than the free-cancellation hours.';
      if (!(next.cancellation.partialPct >= 0 && next.cancellation.partialPct <= 100)) return 'Cancellation charge must be 0–100%.';
      return '';
    };
    const preview = () => {
      const next = collect();
      if (check(next)) { document.getElementById('cbaPrevNew').textContent = '—'; return; }
      const merged = Object.assign(S.getPricing(), next);
      document.getElementById('cbaPrevNew').textContent = inr(S.priceFor(S.model('dzire'), sample, merged).total);
    };
    form.addEventListener('input', preview);
    preview();
    form.addEventListener('submit', e => {
      e.preventDefault();
      const next = collect(); const err = check(next);
      const box = form.querySelector('.vza-ferr'); box.textContent = err; box.hidden = !err;
      if (err) return;
      S.savePricing(next, me()); toast('Pricing saved — new searches use it'); initCabPricing();
    });
    document.getElementById('cbaPrcDefaults').addEventListener('click', () => {
      if (!window.confirm('Restore the default sample pricing? This takes effect for new searches once saved.')) return;
      const D = S.DEFAULT_PRICING;
      S.CATEGORIES.forEach(c => F.forEach(x => { form.elements[c.id + '.' + x[0]].value = D.categories[c.id][x[0]]; }));
      form.elements.airportFee.value = D.airportFee; form.elements.minKmPerDay.value = D.minKmPerDay; form.elements.gstPct.value = D.gstPct;
      form.elements.freeHours.value = D.cancellation.freeHours; form.elements.partialPct.value = D.cancellation.partialPct; form.elements.noRefundHours.value = D.cancellation.noRefundHours;
      preview(); toast('Defaults filled in — click Save pricing to apply');
    });
  }

  /* Sidebar badge: confirmed bookings with no driver + pending. */
  function paintBadge() {
    const el = document.getElementById('cbaNavBadge'); if (!el) return;
    const n = S.listBookings().filter(b => b.status === 'pending' || (b.status === 'confirmed' && !b.driverId)).length;
    el.textContent = n; el.hidden = !n;
  }
  S.onChange(paintBadge);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', paintBadge); else paintBadge();

  /* A sidebar click on Cab Bookings always opens the list, even if a booking
     detail was the last thing shown. Capture phase on document runs before
     admin.js's own handler on the link. */
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('.nav-item[data-section="cab-bookings"]')) detailRef = null; }, true);

  Object.assign(window, { initCabDashboard, initCabBookings, initCabDrivers, initCabVehicles, initCabSuppliers, initCabPricing });
})();
