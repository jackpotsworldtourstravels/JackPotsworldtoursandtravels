/* Admin — B2C Flight Products (Phase 5)
   ==================================================================
   The visual desk for the additional flight products. Only Product A —
   Internal Price Hold — is built; the rest are shown as "not built yet" so the
   catalogue is complete but nothing unbuilt can be surfaced.

   TWO JOBS on one screen:
     1. CONFIG — enable/disable each product and edit Internal Price Hold's fee,
        duration, expiry (fee-refundability) policy and eligible-fare note. The
        generated customer terms are shown read-only so the desk sees exactly
        what the customer is told. Writes require b2c.flight_products.manage.
     2. HOLDS — every Internal Price Hold in Active / Converted / Cancelled /
        Expired buckets, searchable, with a detail + audit-trail drawer and the
        config change-history. Read requires b2c.flight_products.view.

   NO MONEY action lives here — a fee refund rides the existing b2c.refunds.*
   maker-checker. This desk never books, charges or refunds.

   APIs (all server-permission-gated):
     GET  /api/admin/flight-products                     list config + capability
     PUT  /api/admin/flight-products/{code}              enable/disable + settings
     GET  /api/admin/flight-products/price-lock/holds    ?status&q&page
     GET  /api/admin/flight-products/price-lock/holds/{ref}
     GET  /api/admin/flight-products/config-audit

   Shares admin.js helpers (API_BASE, authHeaders, escapeHtml, fmtDateTime,
   rowsSkeleton, showToast, hasPerm, axios). Loaded after admin.js, which
   dispatches initB2CFlightProducts() when the Flight Products section opens. */

const FPROD_HOLD_TABS = [
  ['active', 'Active'], ['converted', 'Converted'],
  ['cancelled', 'Cancelled'], ['expired', 'Expired'], ['all', 'All'],
];
const FPROD_TONE = {
  held: 'pending', active: 'pending', converted: 'refunded',
  cancelled: 'cancelled', expired: 'cancelled', pending_payment: 'pending',
};
const fprodState = { status: 'active', search: '', canManage: false };
let fprodWired = false;

function fpMoney(minor, cur) {
  const n = Math.round(Number(minor || 0)) / 100;
  const prefix = (cur && cur !== 'INR') ? (escapeHtml(cur) + ' ') : '₹';
  return prefix + n.toLocaleString('en-IN', { maximumFractionDigits: 0 });
}

function fpErrText(err, fallback) {
  const d = err && err.response && err.response.data && err.response.data.detail;
  if (d && typeof d === 'object') return d.message || fallback;
  return d || fallback;
}

function fprodPill(status) {
  const label = status ? status.charAt(0).toUpperCase() + status.slice(1).replace('_', ' ') : '';
  return `<span class="badge ${FPROD_TONE[status] || 'pending'}">${escapeHtml(label)}</span>`;
}

async function initB2CFlightProducts() {
  if (!fprodWired) {
    fprodWired = true;
    try { fprodState.canManage = await hasPerm('b2c.flight_products.manage'); }
    catch (_e) { fprodState.canManage = false; }

    const tabs = document.getElementById('fprodHoldTabs');
    tabs.innerHTML = FPROD_HOLD_TABS.map(([value, label]) => `
      <button type="button" role="tab" class="ops-tab${value === fprodState.status ? ' active' : ''}"
              data-fprod-tab="${escapeHtml(value)}">${escapeHtml(label)}
        <span class="ops-count" data-fprod-count="${escapeHtml(value)}"></span></button>`).join('');
    tabs.querySelectorAll('[data-fprod-tab]').forEach(b => b.addEventListener('click', () => {
      fprodState.status = b.dataset.fprodTab;
      tabs.querySelectorAll('.ops-tab').forEach(t => t.classList.toggle('active', t === b));
      loadFprodHolds();
    }));

    const search = document.getElementById('fprodSearch');
    let timer = null;
    search.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => { fprodState.search = search.value.trim(); loadFprodHolds(); }, 300);
    });

    document.getElementById('fprodHoldTable').addEventListener('click', e => {
      const btn = e.target.closest('[data-fprod-open]');
      if (btn) openFprodHoldDetail(btn.dataset.fprodOpen);
    });

    const auditBtn = document.getElementById('fprodAuditBtn');
    if (auditBtn) auditBtn.addEventListener('click', openFprodConfigAudit);

    document.getElementById('fprodConfig').addEventListener('click', e => {
      if (e.target.closest('[data-fprod-save]')) saveFprodConfig();
      else if (e.target.closest('[data-sf-save]')) saveSpecialFaresConfig();
    });
  }
  await Promise.all([loadFprodConfig(), loadFprodHolds()]);
}

// --- configuration ----------------------------------------------------------
async function loadFprodConfig() {
  const host = document.getElementById('fprodConfig');
  host.innerHTML = rowsSkeleton(3);
  let products;
  try {
    const { data } = await axios.get(`${API_BASE}/api/admin/flight-products`, { headers: authHeaders() });
    products = data.products || [];
  } catch (err) {
    host.innerHTML = `<p class="msg error">${escapeHtml(fpErrText(err, 'Could not load product configuration.'))}</p>`;
    return;
  }
  const pl = products.find(p => p.product === 'price_lock');
  const sf = products.find(p => p.product === 'special_fares');
  const others = products.filter(p => p.product !== 'price_lock' && p.product !== 'special_fares');
  host.innerHTML = renderPriceLockConfig(pl) + renderSpecialFaresConfig(sf) + renderOtherProducts(others);
}

function capabilityNote(cap) {
  if (!cap) return '';
  const mode = cap.mode === 'live' ? 'Live' : 'Demonstration';
  const tone = cap.available ? (cap.mode === 'live' ? 'refunded' : 'pending') : 'cancelled';
  return `<span class="badge ${tone}">${escapeHtml(cap.available ? mode : 'Off')}</span>`;
}

function renderPriceLockConfig(pl) {
  if (!pl) return '';
  const s = pl.settings || {};
  const cap = pl.capability || {};
  const fee = s.fee_minor != null ? (Number(s.fee_minor) / 100) : 199;
  const dur = s.duration_hours != null ? s.duration_hours : 48;
  const cur = s.currency || 'INR';
  const refundable = !!s.fee_refundable_on_expiry;
  const eligible = s.eligible_fares || '';
  const ro = fprodState.canManage ? '' : 'disabled';
  const expiryPolicy = refundable
    ? 'Fee is refunded if the hold expires unused.'
    : 'Fee is forfeited if the hold expires unused.';

  return `
  <div class="panel" style="margin-bottom:20px;">
    <div class="panel-head">
      <h2>Internal Price Hold ${capabilityNote(cap)}</h2>
      <span class="ops-sub">${escapeHtml(cap.message || '')}</span>
    </div>
    <p class="cp-readonly-note">
      An <strong>internal price hold</strong>, never a guaranteed fare lock: the platform holds the
      price it showed for a fee and a duration and re-checks the live fare at conversion. In
      demonstration mode no real payment is taken. Any fee refund rides the existing Cancellations
      &amp; Refunds maker-checker — this desk never moves money.
    </p>
    <div class="detail-grid" style="margin-top:14px;">
      <div class="form-field">
        <label for="fprodEnabled">Internal Price Hold</label>
        <select id="fprodEnabled" class="status-select" ${ro}>
          <option value="false"${pl.enabled ? '' : ' selected'}>Disabled</option>
          <option value="true"${pl.enabled ? ' selected' : ''}>Enabled</option>
        </select>
      </div>
      <div class="form-field">
        <label for="fprodFee">Fixed hold fee (${escapeHtml(cur)})</label>
        <input type="number" id="fprodFee" min="0" step="1" value="${escapeHtml(String(fee))}" ${ro}>
      </div>
      <div class="form-field">
        <label for="fprodDuration">Hold duration (hours)</label>
        <input type="number" id="fprodDuration" min="1" step="1" value="${escapeHtml(String(dur))}" ${ro}>
      </div>
      <div class="form-field">
        <label for="fprodCurrency">Currency</label>
        <input type="text" id="fprodCurrency" maxlength="3" value="${escapeHtml(cur)}" ${ro}>
      </div>
      <div class="form-field">
        <label for="fprodRefundable">Expiry policy</label>
        <select id="fprodRefundable" class="status-select" ${ro}>
          <option value="false"${refundable ? '' : ' selected'}>Forfeit fee on expiry</option>
          <option value="true"${refundable ? ' selected' : ''}>Refund fee on expiry</option>
        </select>
      </div>
      <div class="form-field" style="grid-column:1 / -1;">
        <label for="fprodEligible">Eligible fare types / routes <span class="cell-sub">(recorded for live activation; not enforced in demo)</span></label>
        <input type="text" id="fprodEligible" placeholder="e.g. domestic economy; all routes" value="${escapeHtml(eligible)}" ${ro}>
      </div>
    </div>
    <div class="info-item" style="margin-top:8px;">
      <label>Customer terms &amp; expiry policy (generated — ${escapeHtml(expiryPolicy)})</label>
      <ul class="fph-terms" id="fprodTermsPreview">
        <li>This is an Internal Price Hold, not a guaranteed fare lock.</li>
        <li>The hold fee is ${fpMoney(Math.round(fee * 100), cur)} and holds the price for ${escapeHtml(String(dur))} hours.</li>
        <li>If you book before the hold expires, the fee is credited toward your booking amount.</li>
        <li>The fee is ${refundable ? 'refunded' : 'forfeited'} if it expires unused.</li>
        <li>We re-check the live fare before you book; if it changed you must confirm the new amount.</li>
      </ul>
    </div>
    <div class="modal-actions" style="margin-top:4px;">
      <span class="msg" id="fprodConfigMsg"></span>
      ${fprodState.canManage
        ? '<button type="button" class="btn btn-navy" data-fprod-save>Save configuration</button>'
        : '<span class="cell-sub">You have view-only access — ask for b2c.flight_products.manage to edit.</span>'}
    </div>
  </div>`;
}

function _sfCat(cats, key) { return (cats && cats[key]) || {}; }

function renderSpecialFaresConfig(sf) {
  if (!sf) return '';
  const cap = sf.capability || {};
  const cats = (sf.settings || {}).categories || {};
  const ro = fprodState.canManage ? '' : 'disabled';
  const st = _sfCat(cats, 'student'), sr = _sfCat(cats, 'senior');
  const co = _sfCat(cats, 'corporate'), pr = _sfCat(cats, 'promotional');
  const sel = (v) => (v ? ' selected' : '');
  const num = (v) => (v == null ? '' : escapeHtml(String(v)));
  return `
  <div class="panel" style="margin-bottom:20px;">
    <div class="panel-head">
      <h2>Special Fares ${capabilityNote(cap)}</h2>
      <span class="ops-sub">${escapeHtml(cap.message || '')}</span>
    </div>
    <p class="cp-readonly-note">
      Special Fares is <strong>demonstration-only</strong> today. Student, senior and promotional
      categories can be demonstrated (a configured percentage off the fare, clearly labelled as a demo).
      <strong>Corporate needs a live negotiated supplier fare</strong>, so it is unavailable in demo, and
      <strong>no category goes live</strong> until a supplier is connected and its special-fare support is
      proven — demo prices are never presented as real supplier offers. Armed-forces fares are deferred.
      Ages and discounts set here are applied server-side; an unset value keeps that category unavailable.
    </p>
    <div class="form-field" style="max-width:280px;margin-top:12px;">
      <label for="sfEnabled">Special Fares product</label>
      <select id="sfEnabled" class="status-select" ${ro}>
        <option value="false"${sel(!sf.enabled)}>Disabled</option>
        <option value="true"${sel(sf.enabled)}>Enabled</option>
      </select>
    </div>
    <div class="table-wrap" style="margin-top:14px;"><table><thead><tr>
      <th>Category</th><th>Status</th><th>Min age</th><th>Max age</th><th>Demo discount %</th>
    </tr></thead><tbody>
      <tr>
        <td><strong>Student</strong></td>
        <td><select id="sfStudentEnabled" class="status-select" ${ro}><option value="false"${sel(!st.enabled)}>Off</option><option value="true"${sel(st.enabled)}>On</option></select></td>
        <td><input type="number" id="sfStudentMin" min="0" max="120" step="1" value="${num(st.min_age)}" ${ro}></td>
        <td><input type="number" id="sfStudentMax" min="0" max="120" step="1" value="${num(st.max_age)}" ${ro}></td>
        <td><input type="number" id="sfStudentPct" min="0" max="100" step="1" value="${num(st.demo_discount_pct)}" ${ro}></td>
      </tr>
      <tr>
        <td><strong>Senior citizen</strong></td>
        <td><select id="sfSeniorEnabled" class="status-select" ${ro}><option value="false"${sel(!sr.enabled)}>Off</option><option value="true"${sel(sr.enabled)}>On</option></select></td>
        <td><input type="number" id="sfSeniorMin" min="0" max="120" step="1" value="${num(sr.min_age)}" ${ro}></td>
        <td class="cell-sub">—</td>
        <td><input type="number" id="sfSeniorPct" min="0" max="100" step="1" value="${num(sr.demo_discount_pct)}" ${ro}></td>
      </tr>
      <tr>
        <td><strong>Promotional</strong> <span class="cell-sub">(supplier-returned)</span></td>
        <td><select id="sfPromoEnabled" class="status-select" ${ro}><option value="false"${sel(!pr.enabled)}>Off</option><option value="true"${sel(pr.enabled)}>On</option></select></td>
        <td class="cell-sub">—</td>
        <td class="cell-sub">—</td>
        <td><input type="number" id="sfPromoPct" min="0" max="100" step="1" value="${num(pr.demo_discount_pct)}" ${ro}></td>
      </tr>
      <tr>
        <td><strong>Corporate</strong> <span class="badge cancelled">Supplier-only</span></td>
        <td><select id="sfCorpEnabled" class="status-select" ${ro}><option value="false"${sel(!co.enabled)}>Off</option><option value="true"${sel(co.enabled)}>On</option></select></td>
        <td colspan="3" class="cell-sub">Needs a live negotiated supplier fare — unavailable in demo even when enabled.</td>
      </tr>
    </tbody></table></div>
    <div class="modal-actions" style="margin-top:8px;">
      <span class="msg" id="sfConfigMsg"></span>
      ${fprodState.canManage
        ? '<button type="button" class="btn btn-navy" data-sf-save>Save Special Fares</button>'
        : '<span class="cell-sub">You have view-only access — ask for b2c.flight_products.manage to edit.</span>'}
    </div>
  </div>`;
}

async function saveSpecialFaresConfig() {
  const msg = document.getElementById('sfConfigMsg');
  if (msg) { msg.textContent = ''; msg.className = 'msg'; }
  const intOrNull = (id) => {
    const raw = (document.getElementById(id).value || '').trim();
    if (raw === '') return null;
    const n = parseInt(raw, 10);
    return Number.isFinite(n) ? n : null;
  };
  const payload = {
    enabled: document.getElementById('sfEnabled').value === 'true',
    settings: { categories: {
      student: { enabled: document.getElementById('sfStudentEnabled').value === 'true',
                 min_age: intOrNull('sfStudentMin'), max_age: intOrNull('sfStudentMax'),
                 demo_discount_pct: intOrNull('sfStudentPct') },
      senior: { enabled: document.getElementById('sfSeniorEnabled').value === 'true',
                min_age: intOrNull('sfSeniorMin'), demo_discount_pct: intOrNull('sfSeniorPct') },
      promotional: { enabled: document.getElementById('sfPromoEnabled').value === 'true',
                     demo_discount_pct: intOrNull('sfPromoPct') },
      corporate: { enabled: document.getElementById('sfCorpEnabled').value === 'true' },
    } },
  };
  const btn = document.querySelector('[data-sf-save]');
  if (btn) btn.disabled = true;
  try {
    // Product D config save. Use the generic per-product config route
    // (PUT /api/admin/flight-products/{code}) exactly like every other product
    // (see saveFprodConfig) rather than a hard-coded literal path: the backend
    // {code} handler already enforces b2c.flight_products.manage, runs
    // special_fares_service.validate_config (fail-closed on unknown fields) and
    // audits the change. Interpolating the code keeps one config route + one
    // storage path and satisfies the frontend/backend route contract.
    const SF_CODE = 'special_fares';
    await axios.put(`${API_BASE}/api/admin/flight-products/${SF_CODE}`, payload, { headers: authHeaders() });
    if (typeof showToast === 'function') showToast('Special Fares configuration saved.');
    await loadFprodConfig();
  } catch (err) {
    // Surface the backend's server-side validation error (validate_config).
    if (msg) { msg.textContent = fpErrText(err, 'Could not save Special Fares configuration.'); msg.className = 'msg error'; }
    if (btn) btn.disabled = false;
  }
}

function renderOtherProducts(others) {
  if (!others.length) return '';
  const rows = others.map(p => `
    <tr>
      <td><strong>${escapeHtml(p.label)}</strong></td>
      <td>${p.built ? 'Built' : '<span class="cell-sub">Not built yet</span>'}</td>
      <td>${capabilityNote(p.capability)}</td>
      <td class="cell-sub">${escapeHtml((p.capability && p.capability.message) || '')}</td>
    </tr>`).join('');
  return `
  <div class="panel">
    <div class="panel-head"><h2>Other flight products</h2>
      <span class="ops-sub">Listed so the catalogue is complete; cannot be surfaced until built and enabled.</span></div>
    <div class="table-wrap"><table><thead><tr>
      <th>Product</th><th>Status</th><th>Mode</th><th>Note</th>
    </tr></thead><tbody>${rows}</tbody></table></div>
  </div>`;
}

async function saveFprodConfig() {
  const msg = document.getElementById('fprodConfigMsg');
  if (msg) { msg.textContent = ''; msg.className = 'msg'; }
  const feeRupees = Number(document.getElementById('fprodFee').value);
  const duration = parseInt(document.getElementById('fprodDuration').value, 10);
  const currency = (document.getElementById('fprodCurrency').value || 'INR').toUpperCase().slice(0, 3);
  if (!(feeRupees >= 0) || !(duration >= 1)) {
    if (msg) { msg.textContent = 'Enter a non-negative fee and a duration of at least 1 hour.'; msg.className = 'msg error'; }
    return;
  }
  const payload = {
    enabled: document.getElementById('fprodEnabled').value === 'true',
    settings: {
      fee_minor: Math.round(feeRupees * 100),
      duration_hours: duration,
      currency,
      fee_refundable_on_expiry: document.getElementById('fprodRefundable').value === 'true',
      eligible_fares: document.getElementById('fprodEligible').value.trim(),
    },
  };
  const btn = document.querySelector('[data-fprod-save]');
  if (btn) btn.disabled = true;
  const code = 'price_lock';
  try {
    await axios.put(`${API_BASE}/api/admin/flight-products/${code}`, payload, { headers: authHeaders() });
    if (typeof showToast === 'function') showToast('Internal Price Hold configuration saved.');
    await loadFprodConfig();
  } catch (err) {
    if (msg) { msg.textContent = fpErrText(err, 'Could not save configuration.'); msg.className = 'msg error'; }
    if (btn) btn.disabled = false;
  }
}

// --- holds ------------------------------------------------------------------
async function loadFprodHolds() {
  const tbody = document.querySelector('#fprodHoldTable tbody');
  tbody.innerHTML = `<tr><td colspan="7">${rowsSkeleton(6)}</td></tr>`;
  let data;
  try {
    const res = await axios.get(`${API_BASE}/api/admin/flight-products/price-lock/holds`, {
      headers: authHeaders(),
      params: { status: fprodState.status, q: fprodState.search || undefined },
    });
    data = res.data;
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-state">${escapeHtml(fpErrText(err, 'Could not load holds.'))}</td></tr>`;
    return;
  }
  const counts = data.counts || {};
  FPROD_HOLD_TABS.forEach(([value]) => {
    const el = document.querySelector(`[data-fprod-count="${value}"]`);
    if (el) el.textContent = counts[value] != null ? ` ${counts[value]}` : '';
  });
  const summary = document.getElementById('fprodHoldSummary');
  if (summary) summary.textContent = `${data.total} hold${data.total === 1 ? '' : 's'}`;
  if (!data.items.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No holds match this filter.</td></tr>`;
    return;
  }
  tbody.innerHTML = data.items.map(r => `
    <tr>
      <td><strong>${escapeHtml(r.lock_ref)}</strong><div class="cell-sub">${escapeHtml(r.fee_mode)}</div></td>
      <td>${escapeHtml(r.customer.name || '—')}<div class="cell-sub">${escapeHtml(r.customer.email || r.customer.customer_code || '')}</div></td>
      <td>${escapeHtml(r.route.from || '—')} → ${escapeHtml(r.route.to || '—')}<div class="cell-sub">${escapeHtml(r.travel_date || '')}</div></td>
      <td class="num">${fpMoney(r.locked_price_minor, r.currency)}</td>
      <td class="num">${fpMoney(r.fee_minor, r.currency)}<div class="cell-sub">${escapeHtml(r.fee_status)}</div></td>
      <td>${fprodPill(r.effective_status)}</td>
      <td><button type="button" class="btn btn-ghost btn-sm" data-fprod-open="${escapeHtml(r.lock_ref)}">View</button></td>
    </tr>`).join('');
}

// --- detail + audit ---------------------------------------------------------
function fpInfoItem(label, value) {
  return `<div class="info-item"><label>${escapeHtml(label)}</label><div>${value}</div></div>`;
}

function wireFprodModal(overlay) {
  if (overlay.dataset.fprodWired === '1') return;
  overlay.dataset.fprodWired = '1';
  const close = () => overlay.classList.remove('open');
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  overlay.addEventListener('click', e => { if (e.target.closest('[data-fprod-close]')) close(); });
}

async function openFprodHoldDetail(ref) {
  const overlay = document.getElementById('fprodModalOverlay');
  const body = document.getElementById('fprodModalBody');
  if (!overlay || !body) return;
  overlay.classList.add('open');
  wireFprodModal(overlay);
  body.innerHTML = `<div class="modal-head"><h3>Price Hold</h3>
    <button type="button" class="modal-close" data-fprod-close aria-label="Close">&times;</button></div>
    <div class="modal-body">${rowsSkeleton(4)}</div>`;
  let d;
  try {
    const res = await axios.get(
      `${API_BASE}/api/admin/flight-products/price-lock/holds/${encodeURIComponent(ref)}`,
      { headers: authHeaders() });
    d = res.data;
  } catch (err) {
    body.innerHTML = `<div class="modal-head"><h3>Price Hold</h3>
      <button type="button" class="modal-close" data-fprod-close aria-label="Close">&times;</button></div>
      <div class="modal-body"><p class="msg error">${escapeHtml(fpErrText(err, 'Could not load this hold.'))}</p></div>`;
    return;
  }
  const audit = (d.audit || []).map(a => `
    <tr><td class="cell-sub">${escapeHtml(fmtDateTime(a.created_at))}</td>
        <td>${escapeHtml(a.action || '')}</td>
        <td class="cell-sub">${escapeHtml(a.description || '')}</td></tr>`).join('');
  body.innerHTML = `
    <div class="modal-head"><h3>${escapeHtml(d.lock_ref)} ${fprodPill(d.effective_status)}</h3>
      <button type="button" class="modal-close" data-fprod-close aria-label="Close">&times;</button></div>
    <div class="modal-body">
      <div class="detail-grid">
        ${fpInfoItem('Customer', `${escapeHtml(d.customer.name || '—')}<br><span class="cell-sub">${escapeHtml(d.customer.email || '')} · ${escapeHtml(d.customer.customer_code || '')}</span>`)}
        ${fpInfoItem('Route', `${escapeHtml(d.route.from || '—')} → ${escapeHtml(d.route.to || '—')}<br><span class="cell-sub">${escapeHtml(d.journey_type || '')} · ${escapeHtml(d.travel_date || '')}</span>`)}
        ${fpInfoItem('Flight', `${escapeHtml(d.airline || '—')} ${escapeHtml(d.flight_number || '')}`)}
        ${fpInfoItem('Held price', fpMoney(d.locked_price_minor, d.currency))}
        ${fpInfoItem('Hold fee', `${fpMoney(d.fee_minor, d.currency)} <span class="cell-sub">(${escapeHtml(d.fee_mode)} · ${escapeHtml(d.fee_status)})</span>`)}
        ${fpInfoItem('Credited', d.credited_minor != null ? fpMoney(d.credited_minor, d.currency) : '—')}
        ${fpInfoItem('Held at', fmtDateTime(d.locked_at))}
        ${fpInfoItem('Expires', fmtDateTime(d.expires_at))}
        ${fpInfoItem('Converted booking', d.converted_booking_ref ? escapeHtml(d.converted_booking_ref) : '—')}
        ${d.cancel_reason ? fpInfoItem('Cancel reason', escapeHtml(d.cancel_reason)) : ''}
        ${fpInfoItem('Terms version', escapeHtml(d.terms_version || '—'))}
      </div>
      <h4 style="margin:18px 0 8px;">Audit history</h4>
      ${audit
        ? `<div class="table-wrap"><table><thead><tr><th>When</th><th>Action</th><th>Detail</th></tr></thead><tbody>${audit}</tbody></table></div>`
        : '<p class="empty-state">No activity recorded for this hold.</p>'}
      <p class="cp-readonly-note">Read-only. A fee refund (platform fault) is raised on the Cancellations &amp; Refunds desk under the maker-checker — never here.</p>
    </div>`;
}

async function openFprodConfigAudit() {
  const overlay = document.getElementById('fprodModalOverlay');
  const body = document.getElementById('fprodModalBody');
  if (!overlay || !body) return;
  overlay.classList.add('open');
  wireFprodModal(overlay);
  body.innerHTML = `<div class="modal-head"><h3>Configuration change history</h3>
    <button type="button" class="modal-close" data-fprod-close aria-label="Close">&times;</button></div>
    <div class="modal-body">${rowsSkeleton(4)}</div>`;
  let items;
  try {
    const res = await axios.get(`${API_BASE}/api/admin/flight-products/config-audit`, { headers: authHeaders() });
    items = res.data.items || [];
  } catch (err) {
    body.innerHTML = `<div class="modal-head"><h3>Configuration change history</h3>
      <button type="button" class="modal-close" data-fprod-close aria-label="Close">&times;</button></div>
      <div class="modal-body"><p class="msg error">${escapeHtml(fpErrText(err, 'Could not load the change history.'))}</p></div>`;
    return;
  }
  const rows = items.map(a => `
    <tr><td class="cell-sub">${escapeHtml(fmtDateTime(a.created_at))}</td>
        <td>${escapeHtml(a.admin_name || a.admin_email || '—')}</td>
        <td>${escapeHtml(a.product || '')}</td>
        <td>${a.enabled == null ? '<span class="cell-sub">—</span>' : (a.enabled ? '<span class="badge refunded">Enabled</span>' : '<span class="badge cancelled">Disabled</span>')}</td>
        <td class="cell-sub">${escapeHtml((a.changed || []).join(', '))}</td></tr>`).join('');
  body.innerHTML = `
    <div class="modal-head"><h3>Configuration change history</h3>
      <button type="button" class="modal-close" data-fprod-close aria-label="Close">&times;</button></div>
    <div class="modal-body">
      ${rows
        ? `<div class="table-wrap"><table><thead><tr><th>When</th><th>Admin</th><th>Product</th><th>State</th><th>Changed</th></tr></thead><tbody>${rows}</tbody></table></div>`
        : '<p class="empty-state">No configuration changes recorded yet.</p>'}
      <p class="cp-readonly-note">This trail is append-only — entries cannot be edited or deleted.</p>
    </div>`;
}

// CommonJS export for the node --test render tests (no-op in the browser, which
// has no `module`). Exposes the pure render helpers + the mutable state object.
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { renderSpecialFaresConfig, renderPriceLockConfig, renderOtherProducts, capabilityNote, fprodState };
}
