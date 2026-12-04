/* Admin — B2C Flight Management (Phase 2, Module 2 of the Version 2.0 build)
   ==========================================================================
   Two things in one screen:

   1. SUPPLIER / INTEGRATION STATUS. Flights are supplier-driven: every search
      is answered live and nothing about a flight is stocked, so there is no
      inventory to create or price. What an admin needs to see is the wiring —
      which supplier answers, whether it is configured, and that TBO is not yet
      connected. Live search history and sanitised TBO request/response logs
      are shown as PENDING INTEGRATION rather than faked.
        GET /api/admin/catalogue/flights/supplier   (reads config; calls no supplier)

   2. FLIGHT BOOKINGS (the operational view the Version 2.0 doc asks for: route,
      travel date, passengers, fare, PNR, supplier/ticket status, and failed /
      pending investigation). This REUSES the Booking Management API scoped to
      flights — no new endpoint, no new table:
        GET /api/admin/customer-bookings?service_type=flight&...
      and opens the shared, enriched booking detail (fare breakdown, flight
      details incl. PNR, supplier reference/status, timeline) via
      openBookingDetail() from admin-b2c-bookings.js (loaded before this file).

   Uses admin-b2c-catalogue-common.js (catApi/catErr) and admin.js helpers. */

const fltState = { search: '', status: '', payment: '', from: '', to: '', page: 1 };

function fltRenderSupplier(s) {
  const mode = s.live
    ? '<span class="badge confirmed">Live supplier</span>'
    : '<span class="badge pending">Demo data</span>';
  return `
    <div class="detail-grid">
      <div class="detail-item"><span class="detail-label">Answering flight searches</span>
        <span class="detail-value">${escapeHtml(s.active_provider)} ${mode}</span></div>
      <div class="detail-item"><span class="detail-label">Flight inventory stored</span>
        <span class="detail-value">${s.inventory_stored ? 'Yes' : 'None — by design'}</span></div>
    </div>
    <p class="cp-readonly-note" style="margin-top:14px;">${escapeHtml(s.summary)}</p>

    <h3 style="margin:22px 0 8px; font-size:14px;">${s.live
      ? 'How a flight reaches a customer'
      : 'How flights will reach customers once a live supplier is connected'}</h3>
    <ol style="margin:0 0 6px 18px; padding:0; font-size:13.5px; line-height:1.7;">
      ${s.flow.map(step => `<li>${escapeHtml(step)}</li>`).join('')}
    </ol>

    <h3 style="margin:22px 0 8px; font-size:14px;">Suppliers</h3>
    <div class="table-wrap"><table><thead><tr>
      <th>Supplier</th><th>Adapter built</th><th>Configured</th><th>Status</th><th>Notes</th>
    </tr></thead><tbody>
      ${s.suppliers.map(x => `<tr>
        <td><strong>${escapeHtml(x.label)}</strong><div class="cell-sub">${escapeHtml(x.code)}</div></td>
        <td>${x.integrated ? 'Yes' : '<span class="cell-sub">Not yet</span>'}</td>
        <td>${x.configured ? 'Yes' : '<span class="cell-sub">No</span>'}</td>
        <td>${x.active ? '<span class="badge confirmed">In force</span>' : '<span class="cell-sub">Not in use</span>'}</td>
        <td>${escapeHtml(x.note)}</td>
      </tr>`).join('')}
    </tbody></table></div>
    <h3 style="margin:22px 0 8px; font-size:14px;">Live search &amp; supplier API logs</h3>
    <p class="cp-readonly-note">Search history and sanitised request/response logs appear here once a live flight supplier (TBO) is connected. Pending integration.</p>`;
}

function fltBookingsShell() {
  return `
    <hr style="border:0; border-top:1px solid var(--border-color); margin:26px 0 18px;">
    <div class="panel-head" style="margin-bottom:6px;">
      <h2 style="font-size:15px;">Flight bookings</h2>
      <span class="ops-sub" id="fltSummary"></span>
    </div>
    <p class="ops-sub" style="margin:0 0 12px;">Every flight a customer has booked. Open one for route, passengers, fare breakdown, PNR and supplier status. Use the filters to investigate failed or pending bookings.</p>
    <div class="filter-bar" style="margin:0 0 16px;">
      <input type="text" id="fltSearch" placeholder="Search booking ID, customer, email or route…" aria-label="Search flight bookings">
      <select id="fltStatus" class="status-select" aria-label="Filter by booking status">
        <option value="">All statuses</option>
        <option value="pending">Pending</option>
        <option value="confirmed">Confirmed</option>
        <option value="cancelled">Cancelled</option>
        <option value="completed">Completed</option>
      </select>
      <select id="fltPayment" class="status-select" aria-label="Filter by payment status">
        <option value="">All payments</option>
        <option value="captured">Captured</option>
        <option value="pending">Pending</option>
        <option value="failed">Failed</option>
        <option value="refunded">Refunded</option>
        <option value="no_payment">No payment</option>
      </select>
      <input type="date" id="fltFrom" title="Travel date from" aria-label="Travel date from">
      <input type="date" id="fltTo" title="Travel date to" aria-label="Travel date to">
    </div>
    <div class="table-wrap"><table id="fltTable"><thead><tr>
      <th>Booking ID</th><th>Customer</th><th>Route</th><th>Travel Date</th>
      <th class="num">Amount</th><th>Status</th><th>Payment</th><th>Actions</th>
    </tr></thead><tbody></tbody></table></div>
    <div class="pagination" id="fltPagination"></div>`;
}

function fltWire() {
  const search = document.getElementById('fltSearch');
  let timer = null;
  if (search) search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => { fltState.search = search.value.trim(); fltState.page = 1; loadFlightBookings(); }, 300);
  });
  const bind = (id, key) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('change', e => { fltState[key] = e.target.value; fltState.page = 1; loadFlightBookings(); });
  };
  bind('fltStatus', 'status');
  bind('fltPayment', 'payment');
  bind('fltFrom', 'from');
  bind('fltTo', 'to');

  const table = document.getElementById('fltTable');
  if (table) table.addEventListener('click', e => {
    const btn = e.target.closest('[data-flt-open]');
    if (btn && typeof openBookingDetail === 'function') openBookingDetail(btn.dataset.fltOpen);
  });
}

async function loadFlightBookings(page = fltState.page) {
  fltState.page = page;
  const tbody = document.querySelector('#fltTable tbody');
  if (!tbody) return;
  tbody.innerHTML = `<tr><td colspan="8">${rowsSkeleton(5)}</td></tr>`;
  try {
    const { data } = await axios.get(`${API_BASE}/api/admin/customer-bookings`, {
      headers: authHeaders(),
      params: {
        service_type: 'flight',
        search: fltState.search || undefined,
        status: fltState.status || undefined,
        payment_status: fltState.payment || undefined,
        travel_from: fltState.from || undefined,
        travel_to: fltState.to || undefined,
        page, page_size: PAGE_SIZE,
      },
    });
    const summary = document.getElementById('fltSummary');
    if (summary) summary.textContent = `${data.total} flight booking${data.total === 1 ? '' : 's'}`;
    if (!data.items.length) {
      tbody.innerHTML = '<tr><td colspan="8" class="empty-state">No flight bookings match this filter.</td></tr>';
    } else {
      tbody.innerHTML = data.items.map(b => `
        <tr>
          <td><strong>${escapeHtml(b.booking_id)}</strong></td>
          <td>${escapeHtml(b.customer.name)}<div class="cell-sub">${escapeHtml(b.customer.email)}</div></td>
          <td>${escapeHtml(b.destination)}</td>
          <td>${bkgDate(b.travel_date)}</td>
          <td class="num">${moneyStr(b.amount)}</td>
          <td>${bkgPill(b.booking_status, BKG_STATUS_TONE)}</td>
          <td>${bkgPill(b.payment_status, BKG_PAYMENT_TONE)}</td>
          <td><button type="button" class="btn btn-ghost btn-sm" data-flt-open="${escapeHtml(b.booking_id)}">View</button></td>
        </tr>`).join('');
    }
    renderPagination('fltPagination', data.page, data.total_pages, data.total, loadFlightBookings);
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="8" class="empty-state">Failed to load flight bookings.</td></tr>';
  }
}

async function initB2CFlights() {
  const host = document.getElementById('catFlightsBody');
  host.innerHTML = rowsSkeleton(5);
  let supplierHtml;
  try {
    supplierHtml = fltRenderSupplier(await catApi('get', '/flights/supplier'));
  } catch (err) {
    // The supplier panel failing must not hide the bookings below it.
    supplierHtml = `<p class="empty-state">${escapeHtml(catErr(err, 'Could not load the flight supplier status.'))}</p>`;
  }
  host.innerHTML = supplierHtml + fltBookingsShell();
  fltWire();
  await loadFlightBookings();
}
