/* Admin — B2C Flight Reschedules (Phase 3C)
   ==================================================================
   The reschedule sibling of admin-b2c-refunds.js, one desk over. A customer's
   date-change request moves: requested -> approved (the booking is rewritten) ,
   or -> rejected. There is no money workflow here — a reschedule is payable, not
   a refund — so this screen only lists, opens, and approves/rejects.

   APIs (all server-permission-gated: require_b2c_access + customer.view):
     GET   /api/admin/reschedules            list (optional ?status, ?search)
     GET   /api/admin/reschedules/{ref}       one request
     PATCH /api/admin/reschedules/{ref}       {action: approve|reject, admin_notes?}

   Shares the admin-common helpers (API_BASE, authHeaders, escapeHtml,
   fmtDateTime, rowsSkeleton, moneyStr, showToast). Loaded after admin.js, which
   dispatches initB2CReschedules() when the Reschedules section opens. */

const RSH_TABS = [
  ['', 'All'], ['requested', 'Requested'], ['approved', 'Approved'], ['rejected', 'Rejected'],
];
const rshState = { status: '', search: '' };
let rshWired = false;

// Same badge vocabulary the cancellations screen uses.
const RSH_TONE = { requested: 'pending', approved: 'refunded', rejected: 'cancelled' };
function rshPill(status) {
  const label = status ? status.charAt(0).toUpperCase() + status.slice(1) : '';
  return `<span class="badge ${RSH_TONE[status] || 'pending'}">${escapeHtml(label)}</span>`;
}

function rshDate(v) {
  return v ? fmtDateTime(v) : '—';
}

function rshFlightLine(fn, date) {
  return `<strong>${escapeHtml(fn || '—')}</strong><div class="cell-sub">${date ? escapeHtml(date) : ''}</div>`;
}

async function initB2CReschedules() {
  if (!rshWired) {
    rshWired = true;
    const tabs = document.getElementById('rshTabs');
    tabs.innerHTML = RSH_TABS.map(([value, label]) => `
      <button type="button" role="tab" class="ops-tab${value === rshState.status ? ' active' : ''}"
              data-rsh-tab="${escapeHtml(value)}">${escapeHtml(label)}</button>`).join('');
    tabs.querySelectorAll('[data-rsh-tab]').forEach(b => b.addEventListener('click', () => {
      rshState.status = b.dataset.rshTab;
      tabs.querySelectorAll('.ops-tab').forEach(t => t.classList.toggle('active', t === b));
      loadB2CReschedules();
    }));

    const search = document.getElementById('rshSearch');
    let timer = null;
    search.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => { rshState.search = search.value.trim(); loadB2CReschedules(); }, 300);
    });

    document.getElementById('rshTable').addEventListener('click', e => {
      const btn = e.target.closest('[data-rsh-open]');
      if (btn) openRescheduleDetail(btn.dataset.rshOpen);
    });
  }
  await loadB2CReschedules();
}

async function loadB2CReschedules() {
  const tbody = document.querySelector('#rshTable tbody');
  tbody.innerHTML = `<tr><td colspan="8">${rowsSkeleton(6)}</td></tr>`;
  try {
    const { data } = await axios.get(`${API_BASE}/api/admin/reschedules`, {
      headers: authHeaders(),
      params: { search: rshState.search || undefined, status: rshState.status || undefined },
    });
    const summary = document.getElementById('rshSummary');
    if (summary) summary.textContent = `${data.total} request${data.total === 1 ? '' : 's'}`;
    if (!data.items.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No reschedule requests match this filter.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.items.map(r => `
      <tr>
        <td><strong>${escapeHtml(r.reschedule_ref)}</strong></td>
        <td>${escapeHtml(r.booking_ref)}</td>
        <td>${escapeHtml(r.customer.name)}<div class="cell-sub">${escapeHtml(r.customer.email)}</div></td>
        <td>${rshFlightLine(r.original_flight_number, r.original_travel_date)}</td>
        <td>${rshFlightLine(r.new_flight_number, r.new_travel_date)}</td>
        <td class="num">${r.amount_payable != null ? moneyStr(r.amount_payable) : '—'}</td>
        <td>${rshPill(r.status)}</td>
        <td><button type="button" class="btn btn-ghost btn-sm" data-rsh-open="${escapeHtml(r.reschedule_ref)}">View</button></td>
      </tr>`).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Failed to load reschedule requests.</td></tr>`;
  }
}

function rshInfoItem(label, value) {
  return `<div class="info-item"><label>${escapeHtml(label)}</label><div>${value}</div></div>`;
}

function rshErrorText(err, fallback) {
  const d = err && err.response && err.response.data && err.response.data.detail;
  if (d && typeof d === 'object') return d.message || fallback;
  return d || fallback;
}

function wireRshModalChrome(overlay) {
  if (overlay.dataset.rshWired === '1') return;
  overlay.dataset.rshWired = '1';
  const close = () => overlay.classList.remove('open');
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  overlay.addEventListener('click', e => { if (e.target.closest('[data-rsh-close]')) close(); });
}

async function openRescheduleDetail(ref) {
  const overlay = document.getElementById('rshModalOverlay');
  const body = document.getElementById('rshModalBody');
  if (!overlay || !body) return;
  overlay.classList.add('open');
  wireRshModalChrome(overlay);
  body.innerHTML = `<div class="modal-head"><h3>Reschedule Request</h3>
    <button type="button" class="modal-close" data-rsh-close aria-label="Close">&times;</button></div>
    <div class="modal-body">${rowsSkeleton(4)}</div>`;
  let d;
  try {
    const res = await axios.get(`${API_BASE}/api/admin/reschedules/${encodeURIComponent(ref)}`, { headers: authHeaders() });
    d = res.data;
  } catch (err) {
    body.innerHTML = `<div class="modal-head"><h3>Reschedule Request</h3>
      <button type="button" class="modal-close" data-rsh-close aria-label="Close">&times;</button></div>
      <div class="modal-body"><p class="msg error">${escapeHtml(rshErrorText(err, 'Could not load this request.'))}</p></div>`;
    return;
  }
  renderRescheduleDetail(d);
}

function renderRescheduleDetail(d) {
  const body = document.getElementById('rshModalBody');
  const num = v => (v != null ? moneyStr(v) : '—');

  let actionsHtml = '';
  if (d.status === 'requested') {
    actionsHtml = `
      <div class="form-field" style="max-width:none;">
        <label for="rshNotes">Admin Notes</label>
        <textarea id="rshNotes" rows="2" placeholder="What was decided, and why."></textarea>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-ghost" id="rshRejectBtn">Reject</button>
        <button type="button" class="btn btn-navy" id="rshApproveBtn">Approve &amp; Reschedule</button>
      </div>
      <p class="cp-readonly-note">Approving rewrites the booking's flight and travel date and recomputes its fare. The original itinerary is kept on this request as history. Demo mode: the amount payable is not collected.</p>`;
  } else {
    actionsHtml = `<p class="empty-state">This request is ${escapeHtml(d.status)} — no further action.</p>`;
  }

  body.innerHTML = `
    <div class="modal-head"><h3>${escapeHtml(d.reschedule_ref)} ${rshPill(d.status)}</h3>
      <button type="button" class="modal-close" data-rsh-close aria-label="Close">&times;</button></div>
    <div class="modal-body">
      <div class="detail-grid">
        ${rshInfoItem('Booking', escapeHtml(d.booking_ref))}
        ${rshInfoItem('Customer', `${escapeHtml(d.customer.name)}<br><span class="cell-sub">${escapeHtml(d.customer.email)}</span>`)}
        ${rshInfoItem('Requested', fmtDateTime(d.created_at))}
        ${rshInfoItem('Original itinerary', `${escapeHtml(d.original_flight_number || '—')}<br><span class="cell-sub">${escapeHtml(d.original_travel_date || '')}</span>`)}
        ${rshInfoItem('Requested new itinerary', `${escapeHtml(d.new_flight_number || '—')}<br><span class="cell-sub">${escapeHtml(d.new_travel_date || '')}</span>`)}
        ${rshInfoItem('Fare difference', num(d.fare_difference))}
        ${rshInfoItem('Change fee', num(d.change_fee))}
        ${rshInfoItem('Total payable (estimate)', num(d.amount_payable))}
        ${rshInfoItem('Reason', d.reason ? escapeHtml(d.reason) : '<span class="cell-sub">No reason given</span>')}
        ${d.admin_notes ? rshInfoItem('Admin Notes', escapeHtml(d.admin_notes)) : ''}
      </div>
      <div class="msg" id="rshActionMsg"></div>
      ${actionsHtml}
    </div>`;

  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.addEventListener('click', fn); };
  on('rshApproveBtn', () => rshDecide(d.reschedule_ref, 'approve'));
  on('rshRejectBtn', () => rshDecide(d.reschedule_ref, 'reject'));
}

async function rshDecide(ref, action) {
  const msg = document.getElementById('rshActionMsg');
  if (msg) { msg.textContent = ''; msg.className = 'msg'; }
  const notesEl = document.getElementById('rshNotes');
  const payload = { action };
  if (notesEl && notesEl.value.trim()) payload.admin_notes = notesEl.value.trim();
  const buttons = document.querySelectorAll('#rshModalBody .modal-actions button');
  buttons.forEach(b => { b.disabled = true; });
  try {
    const { data } = await axios.patch(`${API_BASE}/api/admin/reschedules/${encodeURIComponent(ref)}`,
      payload, { headers: authHeaders() });
    renderRescheduleDetail(data);
    if (typeof showToast === 'function') showToast(`Reschedule request ${action === 'approve' ? 'approved' : 'rejected'}.`);
    loadB2CReschedules();
  } catch (err) {
    if (msg) { msg.textContent = rshErrorText(err, 'Could not complete this action.'); msg.className = 'msg error'; }
    buttons.forEach(b => { b.disabled = false; });
  }
}
