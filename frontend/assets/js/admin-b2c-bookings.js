/* Admin — B2C Bookings (Phase 2 of the B2C Admin Portal build-out)
   ==================================================================
   This is the module that answers "when a customer books a flight, hotel or
   package from the B2C site, where does admin see it?" — every row here is a
   real customer_bookings / customer_hotel_bookings / customer_package_
   bookings row, merged the same way the Customer Payments screen already
   merges its three products.

   GAMING PACKAGES ALWAYS SHOWS EMPTY HERE, ON PURPOSE. The public Gaming
   Packages page is a call-back enquiry form, not a bookable product — there
   is no gaming booking table. A lead that becomes a real trip is tracked on
   the Gaming Tour Packages screen (Converted Bookings), not here; the tab
   exists for symmetry with Catalogue Management, not because rows can appear
   under it.

   ENDPOINTS:
     GET   /api/admin/customer-bookings              paged, filterable list
     GET   /api/admin/customer-bookings/counts        counts per product
     GET   /api/admin/customer-bookings/{id}          one booking, in full
     PATCH /api/admin/customer-bookings/{id}/status   the one write this
                                                       module has

   Loaded after admin.js and reuses its helpers (API_BASE, authHeaders,
   escapeHtml, fmtDateTime, rowsSkeleton, renderPagination, PAGE_SIZE,
   navigateToSection) and moneyStr from shared/formatters.js, plus
   openCustomerDetail from admin-b2c-customers.js for the "View Customer"
   cross-link. Nothing here restates them. */

const BKG_SERVICE_TABS = [
  ['', 'All'],
  ['flight', 'Flights'],
  ['hotel', 'Hotels'],
  ['package', 'Tour Packages'],
  ['gaming', 'Gaming Packages'],
];

const BKG_STATUS_TONE = {
  CONFIRMED: 'confirmed', COMPLETED: 'confirmed',
  PENDING: 'pending', CANCELLED: 'cancelled',
};
const BKG_PAYMENT_TONE = {
  CAPTURED: 'confirmed', SUCCESS: 'confirmed',
  PENDING: 'pending', PROCESSING: 'pending', AUTHORIZED: 'pending',
  FAILED: 'cancelled', CANCELLED: 'cancelled', EXPIRED: 'cancelled',
  REFUNDED: 'refunded', NO_PAYMENT: 'pending',
};

const bkgState = { service: '', status: '', search: '', payment: '', travelFrom: '', travelTo: '', page: 1 };
let bkgWired = false;

function bkgPill(value, toneMap) {
  const tone = toneMap[value] || 'pending';
  return `<span class="badge ${tone}">${escapeHtml(value)}</span>`;
}

function bkgDate(v) {
  if (!v) return '—';
  try {
    return new Date(v).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  } catch { return escapeHtml(v); }
}

async function initB2CBookings() {
  if (!bkgWired) {
    bkgWired = true;
    const tabs = document.getElementById('bkgServiceTabs');
    tabs.innerHTML = BKG_SERVICE_TABS.map(([value, label]) => `
      <button type="button" role="tab" class="ops-tab${value === bkgState.service ? ' active' : ''}"
              data-bkg-tab="${escapeHtml(value)}">${escapeHtml(label)}</button>`).join('');
    tabs.querySelectorAll('[data-bkg-tab]').forEach(b => b.addEventListener('click', () => {
      bkgState.service = b.dataset.bkgTab;
      bkgState.page = 1;
      tabs.querySelectorAll('.ops-tab').forEach(t => t.classList.toggle('active', t === b));
      loadB2CBookings();
    }));

    document.getElementById('bkgStatusFilter').addEventListener('change', e => {
      bkgState.status = e.target.value;
      bkgState.page = 1;
      loadB2CBookings();
    });

    /* Payment-status and travel-date filters (Phase 2 — Booking Management). */
    const bindFilter = (id, key) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener('change', e => {
        bkgState[key] = e.target.value;
        bkgState.page = 1;
        loadB2CBookings();
      });
    };
    bindFilter('bkgPaymentFilter', 'payment');
    bindFilter('bkgTravelFrom', 'travelFrom');
    bindFilter('bkgTravelTo', 'travelTo');

    const search = document.getElementById('bkgSearch');
    let timer = null;
    search.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        bkgState.search = search.value.trim();
        bkgState.page = 1;
        loadB2CBookings();
      }, 300);
    });

    document.getElementById('bkgTable').addEventListener('click', e => {
      const btn = e.target.closest('[data-bkg-open]');
      if (btn) openBookingDetail(btn.dataset.bkgOpen);
    });
  }
  await loadB2CBookings();
}

async function loadB2CBookings(page = bkgState.page) {
  bkgState.page = page;
  const tbody = document.querySelector('#bkgTable tbody');
  tbody.innerHTML = `<tr><td colspan="9">${rowsSkeleton(6)}</td></tr>`;
  try {
    const { data } = await axios.get(`${API_BASE}/api/admin/customer-bookings`, {
      headers: authHeaders(),
      params: {
        search: bkgState.search || undefined,
        service_type: bkgState.service || undefined,
        status: bkgState.status || undefined,
        payment_status: bkgState.payment || undefined,
        travel_from: bkgState.travelFrom || undefined,
        travel_to: bkgState.travelTo || undefined,
        page, page_size: PAGE_SIZE,
      },
    });
    const summary = document.getElementById('bkgSummary');
    if (summary) summary.textContent = `${data.total} booking${data.total === 1 ? '' : 's'}`;
    if (!data.items.length) {
      /* The one non-generic empty state: Gaming Packages has no booking
         table at all, and saying so beats a bare "no results" that reads
         like a search that merely came up short. */
      const msg = bkgState.service === 'gaming'
        ? 'Gaming Packages has no bookings — it is a call-back enquiry, tracked on the Gaming Tour Packages screen.'
        : 'No bookings match this filter.';
      tbody.innerHTML = `<tr><td colspan="9" class="empty-state">${escapeHtml(msg)}</td></tr>`;
    } else {
      tbody.innerHTML = data.items.map(b => `
        <tr>
          <td><strong>${escapeHtml(b.booking_id)}</strong></td>
          <td>${escapeHtml(b.customer.name)}<div class="cell-sub">${escapeHtml(b.customer.email)}</div></td>
          <td>${escapeHtml(b.service_type)}</td>
          <td>${escapeHtml(b.destination)}</td>
          <td>${bkgDate(b.travel_date)}</td>
          <td class="num">${moneyStr(b.amount)}</td>
          <td>${bkgPill(b.booking_status, BKG_STATUS_TONE)}</td>
          <td>${bkgPill(b.payment_status, BKG_PAYMENT_TONE)}</td>
          <td><button type="button" class="btn btn-ghost btn-sm" data-bkg-open="${escapeHtml(b.booking_id)}">View</button></td>
        </tr>`).join('');
    }
    renderPagination('bkgPagination', data.page, data.total_pages, data.total, loadB2CBookings);
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">Failed to load bookings.</td></tr>`;
  }
}

function bkgInfoItem(label, value) {
  return `<div class="info-item"><label>${escapeHtml(label)}</label><div>${value}</div></div>`;
}

async function openBookingDetail(bookingId) {
  const overlay = document.getElementById('bkgModalOverlay');
  const body = document.getElementById('bkgModalBody');
  if (!overlay || !body) return;
  overlay.classList.add('open');
  wireBkgModalChrome(overlay);
  body.innerHTML = `<div class="modal-head"><h3>Booking</h3>
    <button type="button" class="modal-close" data-bkg-close aria-label="Close">&times;</button></div>
    <div class="modal-body">${rowsSkeleton(4)}</div>`;

  let d;
  try {
    const res = await axios.get(`${API_BASE}/api/admin/customer-bookings/${encodeURIComponent(bookingId)}`,
      { headers: authHeaders() });
    d = res.data;
  } catch (err) {
    body.innerHTML = `<div class="modal-head"><h3>Booking</h3>
      <button type="button" class="modal-close" data-bkg-close aria-label="Close">&times;</button></div>
      <div class="modal-body"><p class="msg error">${escapeHtml(
        (err.response && err.response.data && err.response.data.detail) || 'Could not load this booking.')}</p></div>`;
    return;
  }
  renderBookingDetail(d);
}

function renderBookingDetail(d) {
  const body = document.getElementById('bkgModalBody');
  const passengers = d.passengers.length
    ? `<ul class="ge-side-list">${d.passengers.map(p =>
        `<li>${escapeHtml(p.name)} <span class="cell-sub">(${escapeHtml(p.type)})</span></li>`).join('')}</ul>`
    : '<p class="empty-state">No traveller details recorded.</p>';

  /* Phase 2 — price breakdown, supplier reference and timeline. Each section is
     shown only when there is something to show (flights carry a base fare and
     supplier cost; hotels/packages carry only the total). */
  const bd = d.breakdown || {};
  const fareRows = [];
  if (bd.base_fare != null && Number(bd.base_fare) > 0) fareRows.push(['Base fare', moneyStr(bd.base_fare)]);
  if (bd.supplier_cost != null) fareRows.push(['Supplier cost', moneyStr(bd.supplier_cost)]);
  fareRows.push(['Total', `${moneyStr(bd.total != null ? bd.total : d.amount)} ${escapeHtml(d.currency)}`]);
  const fareHtml = `<h4 class="cp-events-title">Fare breakdown</h4>
      <div class="detail-grid">${fareRows.map(([l, v]) => bkgInfoItem(l, v)).join('')}</div>`;

  const sup = d.supplier || {};
  const supHtml = (sup.reference || sup.status)
    ? `<h4 class="cp-events-title">Supplier</h4>
      <div class="detail-grid">
        ${sup.reference ? bkgInfoItem('Reference', `<span class="mono">${escapeHtml(sup.reference)}</span>`) : ''}
        ${sup.status ? bkgInfoItem('Supplier status', escapeHtml(sup.status)) : ''}
      </div>` : '';

  const tl = d.timeline || [];
  const tlHtml = tl.length
    ? `<h4 class="cp-events-title">Timeline</h4>
      <ul class="ge-side-list">${tl.map(e =>
        `<li>${escapeHtml(e.label)} <span class="cell-sub">${e.when ? escapeHtml(fmtDateTime(e.when)) : ''}</span></li>`).join('')}</ul>`
    : '';

  /* Flight-only identifiers (airline / flight number / PNR), shown for flight
     bookings and omitted for hotels and packages. */
  const fl = d.flight;
  const flightHtml = fl
    ? `<h4 class="cp-events-title">Flight details</h4>
      <div class="detail-grid">
        ${fl.airline ? bkgInfoItem('Airline', escapeHtml(fl.airline)) : ''}
        ${fl.flight_number ? bkgInfoItem('Flight no.', escapeHtml(fl.flight_number)) : ''}
        ${fl.pnr ? bkgInfoItem('PNR', `<span class="mono">${escapeHtml(fl.pnr)}</span>`) : ''}
      </div>` : '';

  body.innerHTML = `
    <div class="modal-head"><h3>${escapeHtml(d.booking_id)} <span class="cell-sub">(${escapeHtml(d.service_type)})</span></h3>
      <button type="button" class="modal-close" data-bkg-close aria-label="Close">&times;</button></div>
    <div class="modal-body">
      <h4 class="cp-events-title">Customer Information</h4>
      <div class="detail-grid">
        ${bkgInfoItem('Name', escapeHtml(d.customer.name))}
        ${bkgInfoItem('Email', `<a href="mailto:${escapeHtml(d.customer.email)}">${escapeHtml(d.customer.email)}</a>`)}
        ${bkgInfoItem('Mobile', d.customer.mobile ? `<a href="tel:${escapeHtml(d.customer.mobile)}">${escapeHtml(d.customer.mobile)}</a>` : '—')}
      </div>

      <h4 class="cp-events-title">Trip Information</h4>
      <div class="detail-grid">
        ${bkgInfoItem('Service', escapeHtml(d.service_type))}
        ${bkgInfoItem('Destination', escapeHtml(d.destination))}
        ${bkgInfoItem('Travel Date', bkgDate(d.travel_date))}
        ${bkgInfoItem('Booked On', fmtDateTime(d.created_at))}
      </div>
      ${flightHtml}
      <p class="cp-events-title" style="margin-bottom:6px;">Passengers</p>
      ${passengers}

      <h4 class="cp-events-title">Payment</h4>
      <div class="detail-grid">
        ${bkgInfoItem('Amount', `${moneyStr(d.amount)} ${escapeHtml(d.currency)}`)}
        ${bkgInfoItem('Transaction ID', d.payment.transaction_id ? `<span class="mono">${escapeHtml(d.payment.transaction_id)}</span>` : '—')}
        ${bkgInfoItem('Method', d.payment.method ? escapeHtml(d.payment.method) : '—')}
        ${bkgInfoItem('Payment Status', bkgPill(d.payment.status, BKG_PAYMENT_TONE))}
      </div>

      ${fareHtml}
      ${supHtml}
      ${tlHtml}

      <div id="bkgStatusArea"></div>
      <div class="msg" id="bkgSaveMsg"></div>
      <div class="modal-actions">
        <button type="button" class="btn btn-ghost" id="bkgViewCustomerBtn">View Customer</button>
      </div>
    </div>`;

  document.getElementById('bkgViewCustomerBtn').addEventListener('click', () => {
    document.getElementById('bkgModalOverlay').classList.remove('open');
    navigateToSection('b2c-customers', () => openCustomerDetail(d.customer.id));
  });
  renderBkgStatusControls(d);
}

/* Phase 13 — status changes (owner decisions D1, D3-D5, C3). Convenience only:
   the server is the authority, refuses every other transition with a 409 that
   explains what to do instead, and audits refusals.
     pending   -> confirmed  (only through payment confirmation: a captured
                              payment equal to the total; flights also need the
                              supplier reservation)
     pending   -> cancelled  (the product's own cancellation; NO refund is issued)
     confirmed -> cancelled
   Confirmed -> Completed is blocked until a completion-evidence workflow is
   approved (C3); cancelled and completed bookings are final. Cancellation here
   IS the shared cancellation path — there is no separate workflow. */
const BKG_ALLOWED_TARGETS = {
  pending: ['confirmed', 'cancelled'],
  confirmed: ['cancelled'],
};
const BKG_TARGET_HINT = {
  confirmed: 'Confirming needs a captured payment equal to the booking total.',
  cancelled: 'Cancelling releases the booking and notifies the customer in-app. No refund is issued from here.',
};

async function renderBkgStatusControls(d) {
  const area = document.getElementById('bkgStatusArea');
  if (!area) return;
  const allowed = typeof adminCan === 'function' ? await adminCan('b2c.customers.manage') : false;
  // The modal may have been re-rendered or closed while /api/auth/me resolved.
  if (!allowed || !document.body.contains(area)) return;   // no scope -> no controls

  const current = String(d.booking_status || '').toLowerCase();
  const targets = BKG_ALLOWED_TARGETS[current] || [];
  if (!targets.length) {
    area.innerHTML = `<h4 class="cp-events-title">Update Status</h4>
      <p class="empty-state" id="bkgStatusFinal">This booking is ${escapeHtml(current || 'in a final state')}; its status can no longer be changed.</p>`;
    return;
  }
  const label = s => s.charAt(0).toUpperCase() + s.slice(1);
  area.innerHTML = `
    <h4 class="cp-events-title">Update Status</h4>
    <div class="form-field" style="max-width:none;">
      <label for="bkgStatusSelect">Change status from ${escapeHtml(label(current))} to</label>
      <select id="bkgStatusSelect" class="status-select">
        ${targets.map(s => `<option value="${s}">${label(s)}</option>`).join('')}
      </select>
      <p class="cell-sub" id="bkgStatusHint">${escapeHtml(BKG_TARGET_HINT[targets[0]] || '')}</p>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-navy" id="bkgSaveStatusBtn">Save</button>
    </div>`;
  const select = document.getElementById('bkgStatusSelect');
  select.addEventListener('change', () => {
    document.getElementById('bkgStatusHint').textContent = BKG_TARGET_HINT[select.value] || '';
  });
  document.getElementById('bkgSaveStatusBtn').addEventListener('click', () => saveBookingStatus(d.booking_id));
}

async function saveBookingStatus(bookingId) {
  const select = document.getElementById('bkgStatusSelect');
  const msg = document.getElementById('bkgSaveMsg');
  const btn = document.getElementById('bkgSaveStatusBtn');
  if (!select || !btn) return;
  if (select.value === 'cancelled'
      && !window.confirm('Cancel this booking? The customer will be notified in-app. No refund is issued from this screen.')) {
    return;
  }
  btn.disabled = true;
  msg.textContent = '';
  msg.className = 'msg';
  try {
    const { data } = await axios.patch(
      `${API_BASE}/api/admin/customer-bookings/${encodeURIComponent(bookingId)}/status`,
      { status: select.value }, { headers: authHeaders() },
    );
    renderBookingDetail(data);
    if (typeof showToast === 'function') showToast('Booking status updated.');
    loadB2CBookings(bkgState.page);
  } catch (err) {
    const code = err.response && err.response.status;
    const detail = err.response && err.response.data && err.response.data.detail;
    // 409 = the server refused this transition and says why (e.g. no captured
    // payment); 403 = the scope was withdrawn since the page loaded.
    msg.textContent = code === 403
      ? 'You do not have permission to change booking status (b2c.customers.manage).'
      : (typeof detail === 'string' && detail) || 'Could not save this change.';
    msg.className = 'msg error';
    btn.disabled = false;
  }
}

function wireBkgModalChrome(overlay) {
  if (overlay.dataset.bkgWired === '1') return;
  overlay.dataset.bkgWired = '1';
  const close = () => overlay.classList.remove('open');
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  overlay.addEventListener('click', e => { if (e.target.closest('[data-bkg-close]')) close(); });
}
