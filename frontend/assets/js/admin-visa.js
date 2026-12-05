/* Admin Portal — Visa Management
   ============================================================================
   Five sidebar items under B2C › Travel Operations › Visa Management:
     visa-dashboard · visa-enquiries (list + detail) · visa-destinations ·
     visa-types · visa-documents · visa-support ("Talk to an expert" call-backs)
   Registered in admin.js (sectionTitles, B2C_RELOAD_ON_VISIT, loadSection).

   DATA: everything goes through window.VisaService (visa-data.js) in admin
   mode — /api/admin/visa/*. Enquiries submitted on the website arrive here;
   every change is stored and written to the enquiry's history.

   RBAC (enforced by the backend): `b2c.visa.view` reads, `b2c.visa.manage`
   changes; super_admin holds both. The buttons are disabled here without
   manage only as a courtesy. Visa is a manual service: no screen here approves
   a visa; "Approved" records the destination authority's decision. */
(function () {
  'use strict';

  const VS = window.VisaService;
  if (VS) VS.useAdmin();
  const SCOPE = 'b2c.visa.manage';
  let staffCache = null;
  const staff = () => (staffCache = staffCache || VS.listStaff().then(l => l.map(m => [String(m.id), m.name])).catch(() => { staffCache = null; return []; }));
  const PER_PAGE = 10;
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s == null ? '' : s))
    : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
  const inr = n => '₹' + Number(n).toLocaleString('en-IN');
  const fmtDate = s => s ? new Date(s.length <= 10 ? s + 'T00:00:00' : s).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—';
  const fmtDT = s => s ? new Date(s).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—';
  const can = () => (typeof adminCan === 'function' ? adminCan(SCOPE) : Promise.resolve(true));
  /* A small status line of our own — the portal has no shared toast helper. */
  function toast(msg) {
    let t = document.getElementById('vzaToast');
    if (!t) { t = document.createElement('div'); t.id = 'vzaToast'; t.className = 'vza-toast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
    t.textContent = msg; t.classList.add('is-on');
    clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('is-on'), 2600);
  }
  const statusBadge = code => { const s = VS.statusOf(code); return `<span class="vza-st" data-st="${esc(s.code)}">${esc(s.label)}</span>`; };

  /* A failed load shows the reason in the section instead of a blank screen. */
  const failBox = err => `<div class="vza-banner" role="alert"><b>Could not load visa data.</b> ${esc(err && err.message ? err.message : 'Please try again.')}</div>`;
  /* Every write goes through here: the server's message is shown, never swallowed. */
  async function attempt(body, fn) {
    try { return await fn(); } catch (err) { if (body) formErr(body, err.message); else toast(err.message); throw err; }
  }

  /* -------------------------------------------------------------- modal */
  function modal(html, onMount) {
    const ov = document.getElementById('vzaModalOverlay');
    const body = document.getElementById('vzaModalBody');
    body.innerHTML = html;
    ov.classList.add('open');
    const close = () => { ov.classList.remove('open'); body.innerHTML = ''; document.removeEventListener('keydown', onKey); };
    const onKey = e => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    ov.onclick = e => { if (e.target === ov) close(); };
    body.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', close));
    const first = body.querySelector('input:not([type=hidden]),select,textarea,button');
    if (first) setTimeout(() => first.focus(), 30);
    if (onMount) onMount(body, close);
    return close;
  }
  const modalHead = (title, sub) => `<div class="vza-mh"><div><h2>${esc(title)}</h2>${sub ? `<p>${sub}</p>` : ''}</div>
    <button type="button" class="vza-x" data-close aria-label="Close">×</button></div>`;
  const field = (label, control, wide) => `<div class="form-field${wide ? ' vza-wide' : ''}"><label>${esc(label)}</label>${control}</div>`;
  const opts = (list, cur) => list.map(o => {
    const v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o;
    return `<option value="${esc(v)}"${String(v) === String(cur) ? ' selected' : ''}>${esc(t)}</option>`;
  }).join('');
  const formErr = (body, msg) => { const e = body.querySelector('.vza-ferr'); if (e) { e.textContent = msg; e.hidden = !msg; } };

  /* ========================================================= DASHBOARD */
  async function initVisaDashboard() {
    const host = document.getElementById('vzaDashBody');
    const [enqs, dests, types] = await Promise.all([VS.listEnquiries(), VS.listDestinations({ includeInactive: true }), VS.listVisaTypes(null, { includeInactive: true })]);
    const count = st => enqs.filter(e => e.status === st).length;
    const open = enqs.filter(e => ['new', 'under_review', 'documents_pending', 'documents_received', 'processing'].indexOf(e.status) !== -1);
    const decided = count('approved') + count('rejected');
    const kpi = (label, val, sub, tone, go) => `<button type="button" class="b2cd-kpi vza-kpi tone-${tone}" data-go-status="${go || ''}">
      <span class="b2cd-kpi-label">${esc(label)}</span><span class="b2cd-kpi-val">${val}</span><span class="b2cd-kpi-sub">${esc(sub)}</span></button>`;
    const byDest = {};
    enqs.forEach(e => { byDest[e.dest] = (byDest[e.dest] || 0) + 1; });
    const destName = slug => (dests.find(d => d.slug === slug) || {}).short || slug;
    const topDest = Object.keys(byDest).sort((a, b) => byDest[b] - byDest[a]).slice(0, 6);
    const maxDest = Math.max.apply(null, topDest.map(k => byDest[k]).concat([1]));
    const recent = enqs.slice().sort((a, b) => b.submitted_at.localeCompare(a.submitted_at)).slice(0, 6);
    const unassignedNew = enqs.filter(e => e.status === 'new' && !e.assigned_to).length;

    host.innerHTML = `
      <div class="b2cd-kpis vza-kpis">
        ${kpi('Total enquiries', enqs.length, 'All time', 'slate', 'all')}
        ${kpi('New', count('new'), 'Awaiting first review', 'blue', 'new')}
        ${kpi('Documents pending', count('documents_pending'), 'Waiting on customer', 'amber', 'documents_pending')}
        ${kpi('In progress', open.length, 'Review → processing', 'indigo', 'open')}
        ${kpi('Approved', count('approved'), decided ? Math.round(count('approved') / decided * 100) + '% of decided' : '—', 'green', 'approved')}
        ${kpi('Rejected', count('rejected'), 'By the authority', 'red', 'rejected')}
      </div>
      <div class="vza-dash-grid">
        <div class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Needs attention</h3></div>
          <ul class="vza-todo">
            <li><span>New enquiries not assigned</span><b>${unassignedNew}</b><button type="button" class="btn btn-ghost btn-sm" data-go-status="new">Open</button></li>
            <li><span>Waiting for customer documents</span><b>${count('documents_pending')}</b><button type="button" class="btn btn-ghost btn-sm" data-go-status="documents_pending">Open</button></li>
            <li><span>Documents received — ready to check</span><b>${count('documents_received')}</b><button type="button" class="btn btn-ghost btn-sm" data-go-status="documents_received">Open</button></li>
          </ul></div>
        <div class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Enquiries by status</h3></div>
          <ul class="vza-bars">${VS.STATUSES.map(s => { const n = count(s.code); return `<li><span class="vza-bar-l">${esc(s.label)}</span>
            <span class="vza-bar"><i data-st="${s.code}" style="width:${enqs.length ? Math.max(n ? 4 : 0, n / enqs.length * 100) : 0}%"></i></span><b>${n}</b></li>`; }).join('')}</ul></div>
        <div class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Top destinations</h3></div>
          <ul class="vza-bars">${topDest.map(k => `<li><span class="vza-bar-l">${esc(destName(k))}</span><span class="vza-bar"><i style="width:${byDest[k] / maxDest * 100}%"></i></span><b>${byDest[k]}</b></li>`).join('')}</ul>
          <p class="vza-mini">${dests.filter(d => d.active).length} active destinations · ${types.filter(t => t.active).length} active visa types</p></div>
      </div>
      <div class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>Recent enquiries</h3><button type="button" class="btn btn-ghost btn-sm" data-go-status="all">View all</button></div>
        <div class="table-wrap"><table><thead><tr><th>Reference</th><th>Applicant</th><th>Destination</th><th>Submitted</th><th>Status</th><th></th></tr></thead>
        <tbody>${recent.map(e => `<tr><td class="vza-ref">${esc(e.id)}</td><td>${esc(e.applicant.full_name)}</td><td>${esc(destName(e.dest))}</td>
          <td>${fmtDT(e.submitted_at)}</td><td>${statusBadge(e.status)}</td><td><button type="button" class="btn btn-ghost btn-sm" data-open="${esc(e.id)}">View</button></td></tr>`).join('')}</tbody></table></div></div>`;

    host.querySelectorAll('[data-go-status]').forEach(b => b.addEventListener('click', () => {
      listState.status = b.dataset.goStatus || 'all'; listState.page = 1; detailId = null;
      navigateToSection('visa-enquiries');
    }));
    host.querySelectorAll('[data-open]').forEach(b => b.addEventListener('click', () => {
      detailId = b.dataset.open; navigateToSection('visa-enquiries');
    }));
  }

  /* ========================================================= ENQUIRIES */
  const listState = { status: 'all', q: '', dest: '', type: '', assigned: '', from: '', to: '', page: 1 };
  let detailId = null;

  async function initVisaEnquiries() {
    if (detailId) return renderDetail(detailId);
    const host = document.getElementById('vzaEnqBody');
    const [enqs, dests, types, STAFF] = await Promise.all([VS.listEnquiries(), VS.listDestinations({ includeInactive: true }), VS.listVisaTypes(null, { includeInactive: true }), staff()]);
    const destName = slug => (dests.find(d => d.slug === slug) || {}).short || slug;
    const typeName = id => (types.find(t => t.id === id) || {}).name || id;
    const OPEN = ['new', 'under_review', 'documents_pending', 'documents_received', 'processing'];

    const filtered = () => {
      const q = listState.q.trim().toLowerCase();
      return enqs.filter(e => {
        if (listState.status === 'open' ? OPEN.indexOf(e.status) === -1 : (listState.status !== 'all' && e.status !== listState.status)) return false;
        if (listState.dest && e.dest !== listState.dest) return false;
        if (listState.type && e.visa_type !== listState.type) return false;
        if (listState.assigned === '__none' ? !!e.assigned_to_id : (listState.assigned && String(e.assigned_to_id) !== listState.assigned)) return false;
        const day = e.submitted_at.slice(0, 10);
        if (listState.from && day < listState.from) return false;
        if (listState.to && day > listState.to) return false;
        if (q && (e.id + ' ' + e.applicant.full_name + ' ' + e.applicant.email + ' ' + e.applicant.mobile + ' ' + e.passport.number).toLowerCase().indexOf(q) === -1) return false;
        return true;
      }).sort((a, b) => b.submitted_at.localeCompare(a.submitted_at));
    };
    const tabCount = code => code === 'all' ? enqs.length : code === 'open' ? enqs.filter(e => OPEN.indexOf(e.status) !== -1).length : enqs.filter(e => e.status === code).length;
    const TABS = [['all', 'All'], ['open', 'Open']].concat(VS.STATUSES.map(s => [s.code, s.label]));
    const typesFor = slug => types.filter(t => !slug || t.dest === slug);

    host.innerHTML = `
      <div class="vza-tabs" role="tablist" aria-label="Filter by status">${TABS.map(t => `<button type="button" role="tab" class="vza-tab${listState.status === t[0] ? ' is-on' : ''}" aria-selected="${listState.status === t[0]}" data-tab="${t[0]}">${esc(t[1])}<span>${tabCount(t[0])}</span></button>`).join('')}</div>
      <div class="filter-bar vza-filters">
        <input type="text" id="vzaQ" placeholder="Search reference, name, email, mobile, passport" value="${esc(listState.q)}" aria-label="Search enquiries">
        <select id="vzaFDest" aria-label="Destination"><option value="">All destinations</option>${opts(dests.map(d => [d.slug, d.short]), listState.dest)}</select>
        <select id="vzaFType" aria-label="Visa type"><option value="">All visa types</option>${opts(typesFor(listState.dest).map(t => [t.id, (listState.dest ? '' : destName(t.dest) + ' · ') + t.name]), listState.type)}</select>
        <select id="vzaFAssign" aria-label="Assigned to"><option value="">Anyone</option><option value="__none"${listState.assigned === '__none' ? ' selected' : ''}>Unassigned</option>${opts(STAFF, listState.assigned)}</select>
        <label class="vza-date">From <input type="date" id="vzaFFrom" value="${esc(listState.from)}"></label>
        <label class="vza-date">To <input type="date" id="vzaFTo" value="${esc(listState.to)}"></label>
        <button type="button" class="btn btn-ghost btn-sm" id="vzaReset">Reset</button>
        <button type="button" class="btn btn-ghost btn-sm" id="vzaExport">Export CSV</button>
      </div>
      <div class="table-wrap"><table class="vza-table"><thead><tr><th>Reference</th><th>Applicant</th><th>Destination / visa</th><th class="num">Pax</th><th>Travel</th><th>Submitted</th><th>Status</th><th>Assigned</th><th></th></tr></thead>
      <tbody id="vzaRows"></tbody></table></div>
      <div class="pagination" id="vzaPager"></div>`;

    const paint = () => {
      const rows = filtered();
      const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
      if (listState.page > pages) listState.page = pages;
      const slice = rows.slice((listState.page - 1) * PER_PAGE, listState.page * PER_PAGE);
      document.getElementById('vzaRows').innerHTML = slice.length ? slice.map(e => `<tr>
          <td class="vza-ref"><button type="button" class="vza-linkbtn" data-open="${esc(e.id)}">${esc(e.id)}</button></td>
          <td><b>${esc(e.applicant.full_name)}</b><small class="vza-sub">${esc(e.applicant.mobile)}</small></td>
          <td>${esc(destName(e.dest))}<small class="vza-sub">${esc(e.visa_type_name || typeName(e.visa_type))}</small></td>
          <td class="num">${e.travellers}</td>
          <td>${fmtDate(e.arrival)}</td>
          <td>${fmtDT(e.submitted_at)}</td>
          <td>${statusBadge(e.status)}</td>
          <td>${e.assigned_to ? esc(e.assigned_to) : '<span class="vza-muted">Unassigned</span>'}</td>
          <td class="vza-actions"><button type="button" class="btn btn-ghost btn-sm" data-open="${esc(e.id)}">View</button>
            <button type="button" class="btn btn-ghost btn-sm" data-status="${esc(e.id)}">Status</button></td></tr>`).join('')
        : '<tr><td colspan="9" class="vza-empty">No enquiries match these filters.</td></tr>';
      renderPagination('vzaPager', listState.page, pages, rows.length, p => { listState.page = p; paint(); });
    };
    paint();

    host.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', () => { listState.status = b.dataset.tab; listState.page = 1; initVisaEnquiries(); }));
    let t;
    document.getElementById('vzaQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { listState.q = e.target.value; listState.page = 1; paint(); }, 200); });
    const bindF = (id, key, rerender) => document.getElementById(id).addEventListener('change', e => {
      listState[key] = e.target.value; listState.page = 1;
      if (rerender) { if (key === 'dest') listState.type = ''; initVisaEnquiries(); } else paint();
    });
    bindF('vzaFDest', 'dest', true); bindF('vzaFType', 'type'); bindF('vzaFAssign', 'assigned'); bindF('vzaFFrom', 'from'); bindF('vzaFTo', 'to');
    document.getElementById('vzaReset').addEventListener('click', () => { Object.assign(listState, { status: 'all', q: '', dest: '', type: '', assigned: '', from: '', to: '', page: 1 }); initVisaEnquiries(); });
    document.getElementById('vzaExport').addEventListener('click', () => exportCsv(filtered(), destName, typeName));
    host.addEventListener('click', e => {
      const o = e.target.closest('[data-open]'); if (o) { detailId = o.dataset.open; renderDetail(detailId); return; }
      const s = e.target.closest('[data-status]'); if (s) statusModal(s.dataset.status, () => initVisaEnquiries());
    });
  }

  function exportCsv(rows, destName, typeName) {
    const cell = v => '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"';
    const lines = [['Reference', 'Applicant', 'Email', 'Mobile', 'Destination', 'Visa type', 'Travellers', 'Arrival', 'Departure', 'Submitted', 'Status', 'Assigned to']]
      .concat(rows.map(e => [e.id, e.applicant.full_name, e.applicant.email, e.applicant.mobile, destName(e.dest), typeName(e.visa_type), e.travellers,
        e.arrival, e.departure, e.submitted_at, VS.statusOf(e.status).label, e.assigned_to]));
    const blob = new Blob(['﻿' + lines.map(r => r.map(cell).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'visa-enquiries-' + new Date().toISOString().slice(0, 10) + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  /* ------------------------------------------------------------ detail */
  async function renderDetail(id) {
    const host = document.getElementById('vzaEnqBody');
    const e = await VS.getEnquiry(id);
    if (!e) { detailId = null; return initVisaEnquiries(); }
    const [d, t, manage, STAFF] = await Promise.all([VS.getDestination(e.dest), VS.getVisaType(e.visa_type), can(), staff()]);
    document.getElementById('pageTitle').textContent = 'Visa Enquiry ' + e.id;
    const row = (k, v) => `<div><dt>${esc(k)}</dt><dd>${v == null || v === '' ? '<span class="vza-muted">—</span>' : esc(v)}</dd></div>`;
    const card = (title, inner, extra) => `<section class="b2cd-card vza-card"><div class="b2cd-card-head"><h3>${esc(title)}</h3>${extra || ''}</div>${inner}</section>`;
    const docState = s => ({ verified: ['Verified', 'approved'], pending: ['To check', 'documents_received'], reupload: ['Re-upload asked', 'documents_pending'], requested: ['Requested', 'documents_pending'] }[s] || [s, 'cancelled']);
    const dis = manage ? '' : ' disabled title="You need the Visa management permission"';

    host.innerHTML = `
      <div class="vza-dhead">
        <button type="button" class="btn btn-ghost btn-sm" id="vzaBack">← All enquiries</button>
        <div class="vza-dtitle"><h2>${esc(e.applicant.full_name)}</h2><p><span class="vza-ref">${esc(e.id)}</span> · ${esc(d ? d.short : e.dest_name)} · ${esc(e.visa_type_name)} · submitted ${fmtDT(e.submitted_at)}</p></div>
        <div class="vza-dstatus">${statusBadge(e.status)}</div>
        <div class="vza-dactions">
          <button type="button" class="btn btn-coral btn-sm" id="vzaUpd"${dis}>Update status</button>
          <button type="button" class="btn btn-ghost btn-sm" id="vzaReq"${dis}>Request documents</button>
          <button type="button" class="btn btn-ghost btn-sm" id="vzaEdit"${dis}>Edit</button>
        </div>
      </div>
      <div class="vza-dgrid">
        <div class="vza-dmain">
          ${card('Trip', `<dl class="vza-dl">${row('Destination', d ? d.name : e.dest_name)}${row('Visa type', e.visa_type_name)}${row('Travellers', e.travellers)}
            ${row('Arrival', fmtDate(e.arrival))}${row('Departure', fmtDate(e.departure))}${row('Purpose', e.travel.purpose)}
            ${row('Processing (indicative)', t && t.processing)}${row('Fee (per traveller)', t ? (t.price ? inr(t.price) : 'On request') : '')}</dl>`)}
          ${card('Applicant', `<dl class="vza-dl">${row('Full name', e.applicant.full_name)}${row('Gender', e.applicant.gender)}${row('Date of birth', fmtDate(e.applicant.dob))}
            ${row('Nationality', e.applicant.nationality)}${row('Residence', e.applicant.residence)}${row('Place of birth', e.applicant.birth_place)}${row('Marital status', e.applicant.marital)}</dl>`)}
          ${card('Contact', `<dl class="vza-dl">${row('Email', e.applicant.email)}${row('Mobile', e.applicant.mobile)}${row('WhatsApp', e.applicant.whatsapp)}
            ${row('Address', e.applicant.address)}${row('City / State', [e.applicant.city, e.applicant.state].filter(Boolean).join(', '))}${row('PIN', e.applicant.postal)}${row('Country', e.applicant.country)}</dl>`)}
          ${card('Passport', `<dl class="vza-dl">${row('Number', e.passport.number)}${row('Type', e.passport.type)}${row('Issued', fmtDate(e.passport.issued))}
            ${row('Expiry', fmtDate(e.passport.expiry))}${row('Issuing country', e.passport.country)}${row('Place of issue', e.passport.place)}</dl>`)}
          ${card('Travel history & employment', `<dl class="vza-dl">${row('Previous travel', e.travel.history)}
            ${row('Occupation', e.employment.type)}${row('Company', e.employment.company)}${row('Designation', e.employment.designation)}${row('Monthly income', e.employment.income)}${row('Paid by', e.employment.sponsor)}</dl>`)}
          ${card('Documents', `<div class="table-wrap"><table><thead><tr><th>Document</th><th>File</th><th>State</th><th></th></tr></thead><tbody>
            ${e.documents.map(x => { const st = docState(x.state); return `<tr><td>${esc(VS.docName(x.doc))}${x.reason ? `<small class="vza-sub">${esc(x.reason)}</small>` : ''}</td>
              <td>${x.uploaded ? `${esc(x.file)}<small class="vza-sub">${esc(x.size)}</small>` : '<span class="vza-muted">Waiting for customer</span>'}</td><td><span class="vza-st" data-st="${st[1]}">${esc(st[0])}</span></td>
              <td>${x.uploaded ? `<button type="button" class="btn btn-ghost btn-sm" data-doc="${esc(x.doc)}">View</button>` : ''}</td></tr>`; }).join('') || '<tr><td colspan="4" class="vza-empty">No documents.</td></tr>'}</tbody></table></div>`,
            `<span class="vza-mini">${e.documents.filter(x => x.state === 'verified').length}/${e.documents.length} verified</span>`)}
        </div>
        <aside class="vza-dside">
          ${card('Assignment', `<div class="form-field"><label for="vzaAssign">Visa executive</label><select id="vzaAssign"${dis}><option value="">Unassigned</option>${opts(STAFF, e.assigned_to_id == null ? '' : e.assigned_to_id)}</select></div>`)}
          ${card('Internal notes', `<ul class="vza-notes">${e.notes.length ? e.notes.slice().reverse().map(n => `<li><p>${esc(n.text)}</p><small>${esc(n.by)} · ${fmtDT(n.at)}</small></li>`).join('') : '<li class="vza-muted">No notes yet.</li>'}</ul>
            <form id="vzaNoteForm" class="vza-noteform"><textarea id="vzaNote" rows="2" maxlength="1000" placeholder="Add a note — visible to staff only"${dis}></textarea>
            <button type="submit" class="btn btn-ghost btn-sm"${dis}>Add note</button></form>`)}
          ${card('Status history', `<ol class="vza-hist">${e.history.slice().reverse().map(h => `<li>${statusBadge(h.status)}<small>${esc(h.by)} · ${fmtDT(h.at)}${h.customer_visible ? ' · <span title="Shown on the customer\'s tracking page">customer sees this</span>' : ''}</small>${h.note ? `<p>${esc(h.note)}</p>` : ''}</li>`).join('')}</ol>`)}
        </aside>
      </div>`;

    const refresh = () => renderDetail(id);
    document.getElementById('vzaBack').addEventListener('click', () => { detailId = null; document.getElementById('pageTitle').textContent = sectionTitles['visa-enquiries']; initVisaEnquiries(); });
    if (!manage) { host.querySelectorAll('[data-doc]').forEach(b => b.addEventListener('click', () => docModal(e, b.dataset.doc, refresh, false))); return; }
    document.getElementById('vzaUpd').addEventListener('click', () => statusModal(id, refresh));
    document.getElementById('vzaReq').addEventListener('click', () => requestDocsModal(e, refresh));
    document.getElementById('vzaEdit').addEventListener('click', () => editModal(e, refresh));
    host.querySelectorAll('[data-doc]').forEach(b => b.addEventListener('click', () => docModal(e, b.dataset.doc, refresh, true)));
    document.getElementById('vzaAssign').addEventListener('change', async ev => {
      try { await attempt(null, () => VS.assign(id, ev.target.value ? Number(ev.target.value) : null)); } catch (err) { return refresh(); }
      toast('Assignment saved'); refresh();
    });
    document.getElementById('vzaNoteForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const txt = document.getElementById('vzaNote').value.trim();
      if (!txt) return;
      try { await attempt(null, () => VS.addNote(id, txt)); } catch (err) { return; }
      toast('Note added'); refresh();
    });
  }

  function statusModal(id, done) {
    VS.getEnquiry(id).then(e => modal(modalHead('Update status', esc(e.id) + ' · ' + esc(e.applicant.full_name)) + `
      <form class="vza-mbody" id="vzaStForm">
        <p class="vza-mini">Current: ${statusBadge(e.status)}</p>
        <div class="form-grid">
          ${field('New status', `<select id="vzaStSel">${opts(VS.STATUSES.map(s => [s.code, s.label]), e.status)}</select>`)}
        </div>
        <p class="vza-hint" id="vzaStHint"></p>
        ${field('Note for the history', '<textarea id="vzaStNote" rows="3" maxlength="500" placeholder="What changed and why"></textarea>', true)}
        <label class="vza-check"><input type="checkbox" id="vzaStNotify"> Email the customer about this change <span class="vza-muted">(your note is included; leave blank for a standard message)</span></label>
        <p class="vza-ferr" role="alert" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Save status</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div>
      </form>`, (body, close) => {
      const sel = body.querySelector('#vzaStSel'), hint = body.querySelector('#vzaStHint');
      const paintHint = () => {
        const v = sel.value;
        hint.textContent = v === 'approved' ? 'Record "Approved" only after the destination authority has granted the visa.'
          : v === 'rejected' ? 'Record "Rejected" only after the authority has refused the visa. A note is required.'
            : v === 'cancelled' ? 'Use when the customer withdraws. A note is required.' : VS.statusOf(v).hint;
      };
      sel.addEventListener('change', paintHint); paintHint();
      body.querySelector('#vzaStForm').addEventListener('submit', async ev => {
        ev.preventDefault();
        const v = sel.value, note = body.querySelector('#vzaStNote').value.trim();
        if (v === e.status && !note) return formErr(body, 'Choose a different status or add a note.');
        if (['rejected', 'cancelled'].indexOf(v) !== -1 && !note) return formErr(body, 'Add a note explaining this status.');
        const notify = body.querySelector('#vzaStNotify').checked;
        try { await attempt(body, () => VS.updateStatus(e.id, v, note, notify)); } catch (err) { return; }
        close(); toast('Status updated to ' + VS.statusOf(v).label + (notify ? ' — customer emailed' : '')); done && done();
      });
    }));
  }

  async function requestDocsModal(e, done) {
    const docs = await VS.listDocuments();
    modal(modalHead('Request documents', esc(e.id) + ' · ' + esc(e.applicant.full_name)) + `
      <form class="vza-mbody" id="vzaRqForm">
        <p class="vza-mini">Tick what the customer still needs to send. The enquiry moves to <b>Documents Pending</b>.</p>
        <div class="vza-checks">${docs.map(d => { const has = e.documents.find(x => x.doc === d.code); const flag = has && has.state === 'reupload';
          return `<label class="vza-check"><input type="checkbox" value="${esc(d.code)}"${flag ? ' checked' : ''}> ${esc(d.name)}${has ? ` <span class="vza-muted">(${({ verified: 'verified', reupload: 're-upload asked', requested: 'already requested', pending: 'received' })[has.state] || has.state})</span>` : ''}</label>`; }).join('')}</div>
        ${field('Message to customer', '<textarea id="vzaRqMsg" rows="3" maxlength="600" placeholder="e.g. Please upload a photo with a plain white background."></textarea>', true)}
        <label class="vza-check"><input type="checkbox" id="vzaRqNotify" checked> Email the customer a link to upload these</label>
        <p class="vza-ferr" role="alert" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Record request</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div>
      </form>`, (body, close) => {
      body.querySelector('#vzaRqForm').addEventListener('submit', async ev => {
        ev.preventDefault();
        const picked = Array.prototype.slice.call(body.querySelectorAll('.vza-checks input:checked')).map(i => i.value);
        if (!picked.length) return formErr(body, 'Tick at least one document.');
        const notify = body.querySelector('#vzaRqNotify').checked;
        try { await attempt(body, () => VS.requestDocuments(e.id, picked, body.querySelector('#vzaRqMsg').value.trim(), notify)); } catch (err) { return; }
        close(); toast('Document request saved' + (notify ? ' — customer emailed' : '')); done && done();
      });
    });
  }

  function docModal(e, code, done, manage) {
    const x = e.documents.find(y => y.doc === code);
    const isImg = /^image\//.test(x.content_type || '');
    modal(modalHead(VS.docName(code), esc(x.file) + ' · ' + esc(x.size)) + `
      <div class="vza-mbody">
        <div class="vza-preview" id="vzaPrev"><div class="vza-preview-ph"><b>Loading ${isImg ? 'image' : 'PDF'}…</b></div></div>
        <p class="vza-mini"><a href="#" id="vzaDl">Download ${esc(x.file)}</a></p>
        ${x.reason ? `<p class="vza-mini">Last re-upload reason: ${esc(x.reason)}</p>` : ''}
        ${manage ? `${field('Reason (if asking for a re-upload)', '<input type="text" id="vzaDocReason" maxlength="200" placeholder="e.g. Background must be plain white">', true)}
        <p class="vza-ferr" role="alert" hidden></p>
        <div class="modal-actions"><button type="button" class="btn btn-coral" data-act="verified">Mark verified</button>
          <button type="button" class="btn btn-ghost" data-act="reupload">Ask for re-upload</button><button type="button" class="btn btn-ghost" data-close>Close</button></div>`
        : '<div class="modal-actions"><button type="button" class="btn btn-ghost" data-close>Close</button></div>'}
      </div>`, (body, close) => {
      /* The file is fetched with the admin's token and shown from a blob: URL,
         so it never needs a public link. Revoked when the modal closes. */
      let url = null;
      const prev = body.querySelector('#vzaPrev');
      VS.documentFile(e.id, code).then(blob => {
        url = URL.createObjectURL(blob);
        prev.innerHTML = isImg ? `<img src="${url}" alt="${esc(VS.docName(code))}" class="vza-preview-img">`
          /* PDFs open in a new tab: the site CSP allows no framed blob: content (frame-src). */
          : `<div class="vza-preview-ph"><b>PDF document</b><span>${esc(x.file)} · ${esc(x.size)}</span>
              <button type="button" class="btn btn-coral btn-sm" id="vzaOpenPdf">Open PDF in a new tab</button></div>`;
        const op = body.querySelector('#vzaOpenPdf');
        if (op) op.addEventListener('click', () => window.open(url, '_blank', 'noopener'));
        body.querySelector('#vzaDl').addEventListener('click', ev => { ev.preventDefault(); const a = document.createElement('a'); a.href = url; a.download = x.file || 'document'; document.body.appendChild(a); a.click(); a.remove(); });
      }).catch(err => { prev.innerHTML = `<div class="vza-preview-ph"><b>Could not load the file</b><span>${esc(err.message)}</span></div>`; });
      const ov = document.getElementById('vzaModalOverlay');
      const obs = new MutationObserver(() => { if (!ov.classList.contains('open')) { if (url) URL.revokeObjectURL(url); obs.disconnect(); } });
      obs.observe(ov, { attributes: true, attributeFilter: ['class'] });
      body.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', async () => {
        const reason = (body.querySelector('#vzaDocReason') || {}).value || '';
        if (b.dataset.act === 'reupload' && !reason.trim()) return formErr(body, 'Give the customer a reason for the re-upload.');
        try { await attempt(body, () => VS.setDocumentState(e.id, code, b.dataset.act, reason.trim(), true)); } catch (err) { return; }
        close(); toast(b.dataset.act === 'verified' ? 'Document marked verified' : 'Re-upload requested — customer emailed'); done && done();
      }));
    });
  }

  async function editModal(e, done) {
    const types = await VS.listVisaTypes(e.dest, { includeInactive: true });
    modal(modalHead('Edit enquiry', esc(e.id)) + `
      <form class="vza-mbody" id="vzaEdForm">
        <div class="form-grid">
          ${field('Visa type', `<select id="edType">${opts(types.map(t => [t.id, t.name + ' · ' + t.entry]), e.visa_type)}</select>`)}
          ${field('Travellers', `<input type="number" id="edTrav" min="1" max="9" value="${e.travellers}">`)}
          ${field('Arrival', `<input type="date" id="edArr" value="${esc(e.arrival)}">`)}
          ${field('Departure', `<input type="date" id="edDep" value="${esc(e.departure)}">`)}
          ${field('Full name', `<input type="text" id="edName" maxlength="80" value="${esc(e.applicant.full_name)}">`)}
          ${field('Email', `<input type="email" id="edEmail" maxlength="120" value="${esc(e.applicant.email)}">`)}
          ${field('Mobile', `<input type="text" id="edMobile" maxlength="16" value="${esc(e.applicant.mobile)}">`)}
          ${field('Purpose', `<input type="text" id="edPurpose" maxlength="60" value="${esc(e.travel.purpose)}">`)}
        </div>
        ${field('Reason for the change', '<input type="text" id="edReason" maxlength="200" placeholder="Recorded in the status history">', true)}
        <p class="vza-ferr" role="alert" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">Save changes</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div>
      </form>`, (body, close) => {
      body.querySelector('#vzaEdForm').addEventListener('submit', async ev => {
        ev.preventDefault();
        const v = id => body.querySelector('#' + id).value.trim();
        const n = parseInt(v('edTrav'), 10);
        if (!v('edName')) return formErr(body, 'Full name is required.');
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v('edEmail'))) return formErr(body, 'Enter a valid email.');
        if (!(n >= 1 && n <= 9)) return formErr(body, 'Travellers must be between 1 and 9.');
        if (!v('edArr') || !v('edDep') || v('edDep') < v('edArr')) return formErr(body, 'Departure must be on or after arrival.');
        if (!v('edReason')) return formErr(body, 'Give a reason for the change.');
        try {
          await attempt(body, () => VS.updateEnquiry(e.id, { visa_type: v('edType'), travellers: n, arrival: v('edArr'), departure: v('edDep'),
            applicant: { full_name: v('edName'), email: v('edEmail'), mobile: v('edMobile') }, travel: { purpose: v('edPurpose') } }, v('edReason')));
        } catch (err) { return; }
        close(); toast('Enquiry updated'); done && done();
      });
    });
  }

  /* ====================================================== DESTINATIONS */
  async function initVisaDestinations() {
    const host = document.getElementById('vzaDestBody');
    const [dests, manage] = await Promise.all([VS.listDestinations({ includeInactive: true }), can()]);
    const dis = manage ? '' : ' disabled';
    host.innerHTML = `
      <div class="vza-toolbar"><p class="vza-mini">${dests.filter(d => d.active).length} of ${dests.length} destinations shown on the website. Trending ones appear on the Visa landing page.</p>
        <button type="button" class="btn btn-coral btn-sm" id="vzaAddDest"${dis}>+ Add destination</button></div>
      <div class="table-wrap"><table><thead><tr><th class="num">#</th><th>Destination</th><th>Region</th><th class="num">Visa types</th><th>From</th><th>Photo</th><th>Trending</th><th>Shown on site</th><th></th></tr></thead><tbody>
      ${dests.map(d => `<tr><td class="num">${d.order}</td><td><span class="vza-code">${esc(d.code)}</span> <b>${esc(d.short)}</b><small class="vza-sub">/visa?dest=${esc(d.slug)}</small></td>
        <td>${esc(d.region)}</td><td class="num">${d.visaTypeCount}</td><td>${d.fromPrice ? inr(d.fromPrice) : '<span class="vza-muted">On request</span>'}</td>
        <td>${d.imageSmall ? `<img class="vza-thumb" src="${esc(d.imageSmall)}" alt="" loading="lazy">` : '<span class="vza-st" data-st="documents_pending">Photo needed</span>'}</td>
        <td><label class="vza-switch"><input type="checkbox" data-flag="trending" data-slug="${esc(d.slug)}"${d.trending ? ' checked' : ''}${dis}><span></span><i class="vza-sr">Trending</i></label></td>
        <td><label class="vza-switch"><input type="checkbox" data-flag="active" data-slug="${esc(d.slug)}"${d.active ? ' checked' : ''}${dis}><span></span><i class="vza-sr">Shown on site</i></label></td>
        <td><button type="button" class="btn btn-ghost btn-sm" data-edit="${esc(d.slug)}"${dis}>Edit</button></td></tr>`).join('')}
      </tbody></table></div>`;
    if (!manage) return;
    host.querySelectorAll('[data-flag]').forEach(cb => cb.addEventListener('change', async () => {
      try { await attempt(null, () => VS.saveDestination({ slug: cb.dataset.slug, [cb.dataset.flag]: cb.checked }, false)); } catch (err) { return initVisaDestinations(); }
      toast('Saved'); initVisaDestinations();
    }));
    document.getElementById('vzaAddDest').addEventListener('click', () => destModal(null));
    host.querySelectorAll('[data-edit]').forEach(b => b.addEventListener('click', async () => destModal(await VS.getDestination(b.dataset.edit))));
  }

  function destModal(d) {
    const isNew = !d;
    d = d || { name: '', slug: '', code: '', region: 'Asia', tagline: '', intro: '', facts: { processing: '', passport: '6+ months recommended' }, trending: false, active: false, order: '' };
    modal(modalHead(isNew ? 'Add destination' : 'Edit ' + d.short, isNew ? 'New destinations start hidden until they have at least one visa type.' : '') + `
      <form class="vza-mbody" id="vzaDForm">
        <div class="form-grid">
          ${field('Country / destination name', `<input type="text" id="dName" maxlength="60" value="${esc(d.name)}">`)}
          ${field('Short name (cards)', `<input type="text" id="dShort" maxlength="30" value="${esc(d.short || '')}">`)}
          ${field('URL slug', `<input type="text" id="dSlug" maxlength="40" value="${esc(d.slug)}"${isNew ? '' : ' readonly'}>`)}
          ${field('Country code (2 letters)', `<input type="text" id="dCode" maxlength="2" value="${esc(d.code)}">`)}
          ${field('Region', `<select id="dRegion">${opts(['Asia', 'Middle East', 'Europe', 'Americas', 'Africa', 'Oceania'], d.region)}</select>`)}
          ${field('Display order', `<input type="number" id="dOrder" min="1" max="99" value="${esc(d.order)}">`)}
          ${field('Typical processing', `<input type="text" id="dProc" maxlength="40" value="${esc(d.facts.processing || '')}">`)}
          ${field('Passport validity note', `<input type="text" id="dPass" maxlength="40" value="${esc(d.facts.passport || '')}">`)}
        </div>
        ${field('Tagline', `<input type="text" id="dTag" maxlength="80" value="${esc(d.tagline)}">`, true)}
        ${field('Intro (destination page)', `<textarea id="dIntro" rows="3" maxlength="400">${esc(d.intro)}</textarea>`, true)}
        <div class="vza-inline"><label class="vza-check"><input type="checkbox" id="dTrend"${d.trending ? ' checked' : ''}> Trending on the Visa page</label>
          <label class="vza-check"><input type="checkbox" id="dActive"${d.active ? ' checked' : ''}> Shown on the website</label></div>
        ${isNew ? '<p class="vza-mini vza-muted">Add a photo after saving. Destinations without a photo show a code tile.</p>'
          : `<div class="form-field vza-wide"><label for="dPhoto">Photo (JPEG, PNG or WebP, landscape)</label>
            <div class="vza-inline">${d.imageSmall ? `<img class="vza-thumb vza-thumb--lg" src="${esc(d.imageSmall)}" alt="">` : ''}
            <input type="file" id="dPhoto" accept="image/jpeg,image/png,image/webp">
            ${d.hasUploadedPhoto ? '<button type="button" class="btn btn-ghost btn-sm" id="dPhotoRm">Remove uploaded photo</button>' : ''}</div>
            <small class="vza-mini vza-muted">Replaces the photo on the Visa pages as soon as it is saved.</small></div>`}
        <p class="vza-ferr" role="alert" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${isNew ? 'Add destination' : 'Save'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div>
      </form>`, (body, close) => {
      const $ = id => body.querySelector('#' + id);
      if ($('dPhotoRm')) $('dPhotoRm').addEventListener('click', async () => {
        try { await attempt(body, () => VS.removeDestinationPhoto(d.slug)); } catch (err) { return; }
        close(); toast('Uploaded photo removed'); initVisaDestinations();
      });
      if (isNew) $('dName').addEventListener('input', () => { $('dSlug').value = $('dName').value.toLowerCase().replace(/\(.*?\)/g, '').trim().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''); });
      body.querySelector('#vzaDForm').addEventListener('submit', async ev => {
        ev.preventDefault();
        const v = id => $(id).value.trim();
        if (!v('dName')) return formErr(body, 'Name is required.');
        if (!/^[a-z0-9-]{2,40}$/.test(v('dSlug'))) return formErr(body, 'Slug: lowercase letters, numbers and hyphens.');
        if (!/^[A-Za-z]{2}$/.test(v('dCode'))) return formErr(body, 'Country code must be 2 letters.');
        try {
          await attempt(body, () => VS.saveDestination({ name: v('dName'), short: v('dShort') || '', slug: v('dSlug'), code: v('dCode').toUpperCase(), region: v('dRegion'),
            order: parseInt(v('dOrder'), 10) || 99, tagline: v('dTag'), intro: v('dIntro'), facts: { processing: v('dProc'), passport: v('dPass') },
            trending: $('dTrend').checked, active: $('dActive').checked }, isNew));
          const photo = $('dPhoto') && $('dPhoto').files[0];
          if (photo) await attempt(body, () => VS.uploadDestinationPhoto(v('dSlug'), photo));
        } catch (err) { return; }
        close(); toast(isNew ? 'Destination added' : 'Destination saved'); initVisaDestinations();
      });
    });
  }

  /* ======================================================== VISA TYPES */
  let typesDest = '';
  async function initVisaTypes() {
    const host = document.getElementById('vzaTypesBody');
    const [dests, types, manage] = await Promise.all([VS.listDestinations({ includeInactive: true }), VS.listVisaTypes(typesDest || null, { includeInactive: true }), can()]);
    const dn = slug => (dests.find(d => d.slug === slug) || {}).short || slug;
    const dis = manage ? '' : ' disabled';
    host.innerHTML = `
      <div class="vza-toolbar"><div class="filter-bar"><select id="vzaTDest" aria-label="Destination"><option value="">All destinations</option>${opts(dests.map(d => [d.slug, d.short]), typesDest)}</select>
        <span class="vza-mini">${types.length} visa types</span></div>
        <button type="button" class="btn btn-coral btn-sm" id="vzaAddType"${dis}>+ Add visa type</button></div>
      <div class="table-wrap"><table><thead><tr><th>Visa type</th><th>Destination</th><th>Validity</th><th>Entry</th><th>Stay</th><th>Processing</th><th class="num">Fee</th><th class="num">Docs</th><th>Shown</th><th></th></tr></thead><tbody>
      ${types.length ? types.map(t => `<tr><td><b>${esc(t.name)}</b>${t.tag ? ` <span class="vza-tag">${esc(t.tag)}</span>` : ''}<small class="vza-sub">${esc(t.category)}</small></td>
        <td>${esc(dn(t.dest))}</td><td>${esc(t.duration)}</td><td>${esc(t.entry)}</td><td>${esc(t.stay)}</td><td>${esc(t.processing)}</td>
        <td class="num">${t.price ? inr(t.price) : '<span class="vza-muted">On request</span>'}</td>
        <td class="num"><button type="button" class="vza-linkbtn" data-docs="${esc(t.id)}">${t.requirements.filter(r => r.enabled).length}</button></td>
        <td><label class="vza-switch"><input type="checkbox" data-active="${esc(t.id)}"${t.active ? ' checked' : ''}${dis}><span></span><i class="vza-sr">Shown on site</i></label></td>
        <td><button type="button" class="btn btn-ghost btn-sm" data-edit="${esc(t.id)}"${dis}>Edit</button></td></tr>`).join('')
        : '<tr><td colspan="10" class="vza-empty">No visa types for this destination yet.</td></tr>'}
      </tbody></table></div>`;
    document.getElementById('vzaTDest').addEventListener('change', e => { typesDest = e.target.value; initVisaTypes(); });
    host.querySelectorAll('[data-docs]').forEach(b => b.addEventListener('click', () => { docsTypeId = b.dataset.docs; navigateToSection('visa-documents'); }));
    if (!manage) return;
    host.querySelectorAll('[data-active]').forEach(cb => cb.addEventListener('change', async () => {
      try { await attempt(null, () => VS.saveVisaType({ id: cb.dataset.active, active: cb.checked }, false)); } catch (err) { return initVisaTypes(); }
      toast('Saved'); initVisaTypes();
    }));
    document.getElementById('vzaAddType').addEventListener('click', () => typeModal(null, dests));
    host.querySelectorAll('[data-edit]').forEach(b => b.addEventListener('click', async () => typeModal(await VS.getVisaType(b.dataset.edit), dests)));
  }

  function typeModal(t, dests) {
    const isNew = !t;
    t = t || { dest: typesDest || dests[0].slug, name: '', category: 'Tourist', duration: '', entry: 'Single Entry', stay: '', processing: '', price: null, tag: '', description: '', active: true };
    modal(modalHead(isNew ? 'Add visa type' : 'Edit visa type', 'Durations, fees and processing times are shown to customers as indicative.') + `
      <form class="vza-mbody" id="vzaTForm">
        <div class="form-grid">
          ${field('Destination', `<select id="tDest"${isNew ? '' : ' disabled'}>${opts(dests.map(d => [d.slug, d.short]), t.dest)}</select>`)}
          ${field('Visa name', `<input type="text" id="tName" maxlength="60" value="${esc(t.name)}" placeholder="e.g. 30 Days Tourist Visa">`)}
          ${field('Category', `<select id="tCat">${opts(['Tourist', 'Business', 'Transit', 'Student', 'Work', 'Other'], t.category)}</select>`)}
          ${field('Validity', `<input type="text" id="tDur" maxlength="30" value="${esc(t.duration)}" placeholder="e.g. 30 Days">`)}
          ${field('Entry', `<select id="tEntry">${opts(['Single Entry', 'Double Entry', 'Multiple Entry'], t.entry)}</select>`)}
          ${field('Stay allowed', `<input type="text" id="tStay" maxlength="40" value="${esc(t.stay)}">`)}
          ${field('Processing time', `<input type="text" id="tProc" maxlength="40" value="${esc(t.processing)}">`)}
          ${field('Fee per traveller (₹) — blank = on request', `<input type="number" id="tPrice" min="0" step="1" value="${t.price == null ? '' : t.price}">`)}
          ${field('Badge (optional)', `<input type="text" id="tTag" maxlength="24" value="${esc(t.tag || '')}" placeholder="e.g. Most chosen">`)}
        </div>
        ${field('Description', `<textarea id="tDesc" rows="2" maxlength="300">${esc(t.description)}</textarea>`, true)}
        <label class="vza-check"><input type="checkbox" id="tActive"${t.active ? ' checked' : ''}> Shown on the website</label>
        ${isNew ? '<p class="vza-mini vza-muted">New visa types start with passport (front/back) and photo as required documents — adjust in Document Requirements.</p>' : ''}
        <p class="vza-ferr" role="alert" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${isNew ? 'Add visa type' : 'Save'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div>
      </form>`, (body, close) => {
      body.querySelector('#vzaTForm').addEventListener('submit', async ev => {
        ev.preventDefault();
        const v = id => body.querySelector('#' + id).value.trim();
        if (!v('tName')) return formErr(body, 'Visa name is required.');
        if (!v('tDur')) return formErr(body, 'Validity is required.');
        if (!v('tProc')) return formErr(body, 'Processing time is required.');
        const price = v('tPrice') === '' ? null : Number(v('tPrice'));
        if (price !== null && !(price >= 0)) return formErr(body, 'Fee must be a positive number.');
        const out = { dest: isNew ? v('tDest') : t.dest, name: v('tName'), category: v('tCat'), duration: v('tDur'), entry: v('tEntry'), stay: v('tStay'),
          processing: v('tProc'), price: price, tag: v('tTag') || '', description: v('tDesc'), active: body.querySelector('#tActive').checked };
        if (!isNew) out.id = t.id;
        try { await attempt(body, () => VS.saveVisaType(out, isNew)); } catch (err) { return; }
        close(); toast(isNew ? 'Visa type added' : 'Visa type saved'); initVisaTypes();
      });
    });
  }

  /* ============================================ DOCUMENT REQUIREMENTS */
  let docsTypeId = '';
  async function initVisaDocuments() {
    const host = document.getElementById('vzaDocsBody');
    const [dests, types, docs, manage] = await Promise.all([VS.listDestinations({ includeInactive: true }), VS.listVisaTypes(null, { includeInactive: true }), VS.listDocuments(), can()]);
    if (!docsTypeId || !types.find(t => t.id === docsTypeId)) docsTypeId = types[0] ? types[0].id : '';
    const t = types.find(x => x.id === docsTypeId);
    const dn = slug => (dests.find(d => d.slug === slug) || {}).short || slug;
    const dis = manage ? '' : ' disabled';
    const reqOf = code => t.requirements.find(r => r.doc === code);

    host.innerHTML = `
      <div class="vza-toolbar"><div class="filter-bar"><label class="vza-mini" for="vzaDType">Visa type</label>
        <select id="vzaDType">${dests.map(d => { const ts = types.filter(x => x.dest === d.slug); return ts.length ? `<optgroup label="${esc(d.short)}">${opts(ts.map(x => [x.id, x.name + ' · ' + x.entry]), docsTypeId)}</optgroup>` : ''; }).join('')}</select></div>
        <button type="button" class="btn btn-ghost btn-sm" id="vzaAddDoc"${dis}>+ New document kind</button></div>
      ${t ? `<p class="vza-mini">Documents asked for <b>${esc(dn(t.dest))} — ${esc(t.name)}</b> on the customer enquiry form. Required documents must be uploaded before the form can be sent.</p>
      <div class="table-wrap"><table><thead><tr><th>Ask for it</th><th>Document</th><th>Formats</th><th class="num">Max size</th><th>Required</th><th></th></tr></thead><tbody>
      ${docs.map(d => { const r = reqOf(d.code); const on = !!(r && r.enabled); return `<tr data-row="${esc(d.code)}">
        <td><label class="vza-switch"><input type="checkbox" data-en="${esc(d.code)}"${on ? ' checked' : ''}${dis}><span></span><i class="vza-sr">Ask for ${esc(d.name)}</i></label></td>
        <td><b>${esc(d.name)}</b><small class="vza-sub">${esc(d.help)}</small></td><td>${d.formats.map(f => f.toUpperCase()).join(', ')}</td><td class="num">${d.maxMB} MB</td>
        <td><select data-mand="${esc(d.code)}"${on && manage ? '' : ' disabled'}><option value="1"${r && r.mandatory ? ' selected' : ''}>Required</option><option value="0"${r && !r.mandatory ? ' selected' : ''}>Optional</option></select></td>
        <td><button type="button" class="btn btn-ghost btn-sm" data-editdoc="${esc(d.code)}"${dis}>Edit</button></td></tr>`; }).join('')}
      </tbody></table></div>
      <div class="modal-actions"><button type="button" class="btn btn-coral" id="vzaSaveReq"${dis}>Save requirements</button><span class="vza-mini" id="vzaReqState"></span></div>` : '<p class="vza-empty">Add a visa type first.</p>'}`;

    document.getElementById('vzaDType').addEventListener('change', e => { docsTypeId = e.target.value; initVisaDocuments(); });
    if (!manage || !t) return;
    const dirty = () => { document.getElementById('vzaReqState').textContent = 'Unsaved changes'; };
    host.querySelectorAll('[data-en]').forEach(cb => cb.addEventListener('change', () => {
      host.querySelector('[data-mand="' + cb.dataset.en + '"]').disabled = !cb.checked; dirty();
    }));
    host.querySelectorAll('[data-mand]').forEach(s => s.addEventListener('change', dirty));
    document.getElementById('vzaSaveReq').addEventListener('click', async () => {
      const reqs = Array.prototype.slice.call(host.querySelectorAll('[data-en]')).filter(cb => cb.checked)
        .map(cb => ({ doc: cb.dataset.en, mandatory: host.querySelector('[data-mand="' + cb.dataset.en + '"]').value === '1', enabled: true }));
      if (!reqs.some(r => r.mandatory)) { document.getElementById('vzaReqState').textContent = 'At least one document must be required.'; return; }
      try { await attempt(null, () => VS.saveRequirements(t.id, reqs)); } catch (err) { return; }
      toast('Requirements saved'); initVisaDocuments();
    });
    document.getElementById('vzaAddDoc').addEventListener('click', () => docKindModal(null));
    host.querySelectorAll('[data-editdoc]').forEach(b => b.addEventListener('click', () => docKindModal(docs.find(d => d.code === b.dataset.editdoc))));
  }

  function docKindModal(d) {
    const isNew = !d;
    d = d || { code: '', name: '', help: '', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 };
    const FMT = ['pdf', 'jpg', 'jpeg', 'png'];
    modal(modalHead(isNew ? 'New document kind' : 'Edit ' + d.name, 'Available to every visa type; switch it on per visa type in the table.') + `
      <form class="vza-mbody" id="vzaKForm">
        <div class="form-grid">
          ${field('Document name', `<input type="text" id="kName" maxlength="60" value="${esc(d.name)}">`)}
          ${field('Max file size (MB, up to 10)', `<input type="number" id="kMax" min="1" max="10" value="${d.maxMB}">`)}
        </div>
        ${field('Help text for the customer', `<input type="text" id="kHelp" maxlength="120" value="${esc(d.help)}">`, true)}
        <fieldset class="vza-inline"><legend class="vza-mini">Accepted formats</legend>${FMT.map(f => `<label class="vza-check"><input type="checkbox" value="${f}"${d.formats.indexOf(f) !== -1 ? ' checked' : ''}> ${f.toUpperCase()}</label>`).join('')}</fieldset>
        <p class="vza-ferr" role="alert" hidden></p>
        <div class="modal-actions"><button type="submit" class="btn btn-coral">${isNew ? 'Add' : 'Save'}</button><button type="button" class="btn btn-ghost" data-close>Cancel</button></div>
      </form>`, (body, close) => {
      body.querySelector('#vzaKForm').addEventListener('submit', async ev => {
        ev.preventDefault();
        const name = body.querySelector('#kName').value.trim();
        const max = parseInt(body.querySelector('#kMax').value, 10);
        const formats = Array.prototype.slice.call(body.querySelectorAll('fieldset input:checked')).map(i => i.value);
        if (!name) return formErr(body, 'Name is required.');
        if (!(max >= 1 && max <= 10)) return formErr(body, 'Max size must be 1–10 MB.');
        if (!formats.length) return formErr(body, 'Pick at least one format.');
        try { await attempt(body, () => VS.saveDocument({ code: d.code, name: name, help: body.querySelector('#kHelp').value.trim(), formats: formats, maxMB: max }, isNew)); } catch (err) { return; }
        close(); toast(isNew ? 'Document kind added' : 'Document kind saved'); initVisaDocuments();
      });
    });
  }

  /* ======================================================= VISA SUPPORT
     "Talk to an expert" call-back requests from the Visa page. Staff call the
     customer back, then record the outcome: status, a call note, the assignee. */
  const CB_STATUSES = [['new', 'New'], ['contacted', 'Contacted'], ['not_reachable', 'Not reachable'], ['resolved', 'Resolved']];
  const cbBadge = (code, label) => `<span class="vza-st" data-st="cb-${esc(code)}">${esc(label)}</span>`;
  const supState = { status: 'all', q: '', country: '', assigned: '', sel: null };

  async function initVisaSupport() {
    const host = document.getElementById('vzaSupBody');
    const [data, STAFF, manage] = await Promise.all([VS.listCallbacks(), staff(), can()]);
    const items = data.items;
    const countries = Array.from(new Set(items.map(c => c.country))).sort();
    const filtered = () => {
      const q = supState.q.trim().toLowerCase();
      return items.filter(c => (supState.status === 'all' || c.status === supState.status)
        && (!supState.country || c.country === supState.country)
        && (supState.assigned === '__none' ? !c.assigned_admin_id : (!supState.assigned || String(c.assigned_admin_id) === supState.assigned))
        && (!q || (c.reference + ' ' + c.full_name + ' ' + c.mobile).toLowerCase().indexOf(q) !== -1));
    };
    if (!supState.sel || !items.some(c => c.reference === supState.sel)) {
      const first = items.find(c => c.status === 'new') || items[0];
      supState.sel = first ? first.reference : null;
    }
    const avg = data.stats.avg_minutes_to_first_call;
    const kpi = (n, label) => `<div class="b2cd-card vza-skpi"><b>${n}</b><span>${esc(label)}</span></div>`;

    host.innerHTML = `
      <div class="vza-skpis">${kpi(data.counts.new, 'New · waiting for a call')}${kpi(data.stats.contacted_today, 'Contacted today')}
        ${kpi(data.counts.not_reachable, 'Not reachable')}${kpi(avg == null ? '—' : (avg < 60 ? avg + ' min' : (avg / 60).toFixed(1) + ' h'), 'Average time to first call (7 days)')}</div>
      <div class="vza-tabs" role="tablist" aria-label="Filter by status">${[['all', 'All']].concat(CB_STATUSES).map(t =>
        `<button type="button" role="tab" class="vza-tab${supState.status === t[0] ? ' is-on' : ''}" aria-selected="${supState.status === t[0]}" data-stab="${t[0]}">${esc(t[1])}<span>${data.counts[t[0]] || 0}</span></button>`).join('')}</div>
      <div class="filter-bar vza-filters">
        <input type="text" id="vzaSQ" placeholder="Search name, mobile or reference" value="${esc(supState.q)}" aria-label="Search call-back requests">
        <select id="vzaSCountry" aria-label="Country"><option value="">All countries</option>${opts(countries, supState.country)}</select>
        <select id="vzaSAssign" aria-label="Assigned to"><option value="">Anyone</option><option value="__none"${supState.assigned === '__none' ? ' selected' : ''}>Unassigned</option>${opts(STAFF, supState.assigned)}</select>
      </div>
      <div class="vza-sgrid">
        <div class="table-wrap"><table class="vza-table"><thead><tr><th>Reference</th><th>Name</th><th>Mobile</th><th>Country</th><th>Status</th><th>Requested</th><th>Assigned</th></tr></thead>
        <tbody id="vzaSRows"></tbody></table></div>
        <aside class="b2cd-card vza-sdetail" id="vzaSDetail" aria-live="polite"></aside>
      </div>`;

    const paintRows = () => {
      const rows = filtered();
      document.getElementById('vzaSRows').innerHTML = rows.length ? rows.map(c => `<tr class="vza-srow${c.reference === supState.sel ? ' is-sel' : ''}" data-sel="${esc(c.reference)}" tabindex="0">
          <td class="vza-ref">${esc(c.reference)}</td><td><b>${esc(c.full_name)}</b></td><td>${esc(c.mobile_display)}</td>
          <td>${esc(c.country)}</td><td>${cbBadge(c.status, c.status_label)}</td><td>${fmtDT(c.created_at)}</td>
          <td>${c.assigned_name ? esc(c.assigned_name) : '<span class="vza-muted">Unassigned</span>'}</td></tr>`).join('')
        : `<tr><td colspan="7" class="vza-empty">${items.length ? 'No requests match these filters.' : 'No call-back requests yet. They appear here when a customer uses “Talk to an expert” on the Visa page.'}</td></tr>`;
    };

    const paintDetail = async () => {
      const box = document.getElementById('vzaSDetail');
      if (!supState.sel) { box.innerHTML = '<p class="vza-muted">Select a request to call the customer and record the outcome.</p>'; return; }
      box.innerHTML = '<p class="vza-muted">Loading…</p>';
      let c;
      try { c = await VS.getCallback(supState.sel); } catch (err) { box.innerHTML = failBox(err); return; }
      const dis = manage ? '' : ' disabled title="You need the Visa management permission"';
      const tel = '+91' + c.mobile;
      box.innerHTML = `
        <p class="vza-sub">${esc(c.reference)}</p><h3 class="vza-sname">${esc(c.full_name)}</h3>
        <p class="vza-sub">Requested ${fmtDT(c.created_at)} · from “Talk to an expert”</p>
        <dl class="vza-srows"><div><dt>Mobile</dt><dd>${esc(c.mobile_display)}</dd></div><div><dt>Country</dt><dd>${esc(c.country)}</dd></div>
          <div><dt>Status</dt><dd>${cbBadge(c.status, c.status_label)}</dd></div></dl>
        <div class="vza-scall"><a class="btn btn-coral btn-sm" href="tel:${esc(tel)}">Call</a>
          <a class="btn btn-ghost btn-sm" href="https://wa.me/91${esc(c.mobile)}" target="_blank" rel="noopener noreferrer">WhatsApp</a></div>
        <form id="vzaSForm" class="vza-sform">
          <div class="form-field"><label for="vzaSAs">Assign to</label><select id="vzaSAs"${dis}><option value="">Unassigned</option>${opts(STAFF, c.assigned_admin_id == null ? '' : String(c.assigned_admin_id))}</select></div>
          <div class="form-field"><label for="vzaSSt">Status</label><select id="vzaSSt"${dis}>${opts(CB_STATUSES, c.status)}</select></div>
          <div class="form-field"><label for="vzaSNote">Call note (internal)</label><textarea id="vzaSNote" rows="3" maxlength="2000" placeholder="e.g. Travelling 20 Jan with family of 4 — sent the Tourist visa link"${dis}></textarea></div>
          <p class="vza-ferr" hidden></p>
          <div class="vza-sbtns"><button type="submit" class="btn btn-coral btn-sm"${dis}>Save</button>
            ${c.dest ? `<a class="btn btn-ghost btn-sm" href="/visa?dest=${encodeURIComponent(c.dest)}" target="_blank" rel="noopener">Open ${esc(c.country)} visas</a>` : ''}</div>
        </form>
        <h4 class="vza-shist">History</h4>
        <ol class="vza-stl">${c.events.slice().reverse().map(ev => `<li><b>${esc(ev.kind === 'created' ? 'Request received' : ev.kind === 'status' ? 'Status → ' + ev.status_label : ev.kind === 'assign' ? ev.note : 'Call note')}</b>
          ${ev.note && ev.kind !== 'assign' && ev.kind !== 'created' ? `<p>${esc(ev.note)}</p>` : ''}<small>${fmtDT(ev.at)} · ${esc(ev.by)}</small></li>`).join('')}</ol>`;

      document.getElementById('vzaSForm').addEventListener('submit', async e => {
        e.preventDefault();
        const body = box;
        const patch = {};
        const as = document.getElementById('vzaSAs').value;
        if (as !== (c.assigned_admin_id == null ? '' : String(c.assigned_admin_id))) { patch.assign = true; patch.admin_id = as ? +as : null; }
        const st = document.getElementById('vzaSSt').value;
        if (st !== c.status) patch.status = st;
        const note = document.getElementById('vzaSNote').value.trim();
        if (note) patch.note = note;
        if (!Object.keys(patch).length) return formErr(body, 'Change the status, the assignee or add a call note first.');
        formErr(body, '');
        try { await attempt(body, () => VS.updateCallback(c.reference, patch)); } catch (err) { return; }
        toast('Call-back request updated');
        initVisaSupport();
      });
    };

    paintRows();
    paintDetail();

    host.querySelectorAll('[data-stab]').forEach(b => b.addEventListener('click', () => { supState.status = b.dataset.stab; initVisaSupport(); }));
    let t;
    document.getElementById('vzaSQ').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { supState.q = e.target.value; paintRows(); }, 200); });
    document.getElementById('vzaSCountry').addEventListener('change', e => { supState.country = e.target.value; paintRows(); });
    document.getElementById('vzaSAssign').addEventListener('change', e => { supState.assigned = e.target.value; paintRows(); });
    const rowsEl = document.getElementById('vzaSRows');
    const pick = tr => { supState.sel = tr.dataset.sel; paintRows(); paintDetail(); };
    rowsEl.addEventListener('click', e => { const tr = e.target.closest('[data-sel]'); if (tr) pick(tr); });
    rowsEl.addEventListener('keydown', e => { const tr = e.target.closest('[data-sel]'); if (tr && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pick(tr); } });
  }

  /* Leaving the Enquiries screen from the sidebar always returns to the list. */
  document.addEventListener('click', e => {
    const link = e.target.closest && e.target.closest('.nav-item[data-section="visa-enquiries"]');
    if (link) detailId = null;
  }, true);

  const HOSTS = { initVisaDashboard: 'vzaDashBody', initVisaEnquiries: 'vzaEnqBody', initVisaDestinations: 'vzaDestBody', initVisaTypes: 'vzaTypesBody', initVisaDocuments: 'vzaDocsBody', initVisaSupport: 'vzaSupBody' };
  const guard = fn => function () {
    if (!VS) { console.error('VisaService missing — load visa-data.js before admin-visa.js'); return; }
    return Promise.resolve(fn.apply(this, arguments)).catch(err => {
      const host = document.getElementById(HOSTS[fn.name]);
      if (host) host.innerHTML = failBox(err);
      console.error(err);
    });
  };
  window.initVisaDashboard = guard(initVisaDashboard);
  window.initVisaEnquiries = guard(initVisaEnquiries);
  window.initVisaDestinations = guard(initVisaDestinations);
  window.initVisaTypes = guard(initVisaTypes);
  window.initVisaDocuments = guard(initVisaDocuments);
  window.initVisaSupport = guard(initVisaSupport);
})();
