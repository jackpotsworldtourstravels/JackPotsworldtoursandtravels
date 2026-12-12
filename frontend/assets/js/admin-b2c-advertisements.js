/* Admin — Advertisement Banners (Demo Enhancement Pack, Feature 6)
   ============================================================================
   The management desk for the storefront's promotional banners. Per banner:
     • create / edit / delete (draft only)
     • lifecycle: publish, pause, schedule (and automatic expiry)
     • display priority (higher shows first within a placement)
     • preview the exact customer render
     • read aggregate impressions / clicks (no per-viewer data exists)

   Banners are DEMO marketing content and carry NO bank/card or payment offers.

   ENDPOINTS (reads need b2c.advertisements.view; writes need .manage; a super
   admin holds both):
     GET    /api/admin/ad-banners                 list
     POST   /api/admin/ad-banners                 create (draft)
     PATCH  /api/admin/ad-banners/{id}            edit
     DELETE /api/admin/ad-banners/{id}            delete (draft only)
     POST   /api/admin/ad-banners/{id}/publish    go live now
     POST   /api/admin/ad-banners/{id}/pause      stop displaying
     POST   /api/admin/ad-banners/{id}/schedule   set a run window
     GET    /api/admin/ad-banners/{id}/preview    public render payload
     GET    /api/admin/ad-banners/{id}/stats      aggregate counters

   Loaded after admin.js and admin-b2c-catalogue-common.js. */

const ADB_PLACEMENTS = [
  ['homepage', 'Homepage'],
  ['hotels_listing', 'Hotels listing'],
  ['hotel_detail', 'Hotel detail'],
];
const ADB_PLACEMENT_LABEL = Object.fromEntries(ADB_PLACEMENTS);
const ADB_STATUS_TONE = {
  published: 'green', scheduled: 'blue', paused: 'amber', draft: 'indigo', expired: 'slate',
};
const ADB_STATUS_LABEL = {
  published: 'Published', scheduled: 'Scheduled', paused: 'Paused', draft: 'Draft', expired: 'Expired',
};

const adbState = { rows: [] };
let adbWired = false;
let adbCanManage = false;

async function adbApi(method, path, { data } = {}) {
  const res = await axios({ method, url: `${API_BASE}/api/admin/ad-banners${path}`, headers: authHeaders(), data });
  return res.data;
}

function adbKpi(tone, label, value) {
  return `<div class="b2cd-kpi"><span class="b2cd-kpi-label">${catE(label)}</span>
    <span class="b2cd-kpi-val" style="color:var(--t-${tone});">${value}</span></div>`;
}

function adbStatusBadge(status) {
  const tone = ADB_STATUS_TONE[status] || 'blue';
  return `<span class="badge" style="background:var(--t-${tone}-bg,#eef); color:var(--t-${tone},#334);">${catE(ADB_STATUS_LABEL[status] || status)}</span>`;
}

async function initB2CAdvertisements() {
  if (!adbWired) {
    adbWired = true;
    adbCanManage = adminCan('b2c.advertisements.manage');
    const body = document.getElementById('adbBody');
    if (body) body.addEventListener('click', adbClick);
  }
  loadB2CAdvertisements();
}

async function loadB2CAdvertisements() {
  const body = document.getElementById('adbBody');
  if (!body) return;
  body.innerHTML = '<p class="cell-sub" style="padding:12px 0;">Loading…</p>';
  try {
    adbState.rows = (await adbApi('get', '')) || [];
    body.innerHTML = adbRender();
  } catch (err) {
    body.innerHTML = `<p class="msg error" style="margin:12px 0;">${catE(catErr(err, 'Could not load banners.'))}</p>`;
  }
}

function adbRowActions(r) {
  if (!adbCanManage) return '<span class="cell-sub">View only</span>';
  const eff = r.effective_status;
  const btns = [`<button class="btn btn-ghost btn-sm" data-adb-preview="${r.banner_id}">Preview</button>`,
                `<button class="btn btn-ghost btn-sm" data-adb-edit="${r.banner_id}">Edit</button>`];
  if (eff === 'published' || eff === 'scheduled') {
    btns.push(`<button class="btn btn-ghost btn-sm" data-adb-pause="${r.banner_id}">Pause</button>`);
  }
  if (eff === 'draft' || eff === 'paused' || eff === 'scheduled') {
    btns.push(`<button class="btn btn-ghost btn-sm" data-adb-publish="${r.banner_id}">Publish</button>`);
  }
  btns.push(`<button class="btn btn-ghost btn-sm" data-adb-schedule="${r.banner_id}">Schedule</button>`);
  if (r.status === 'draft') {
    btns.push(`<button class="btn btn-ghost btn-sm" data-adb-delete="${r.banner_id}">Delete</button>`);
  }
  return btns.join(' ');
}

function adbRender() {
  const rows = adbState.rows;
  const live = rows.filter(r => r.is_live).length;
  const scheduled = rows.filter(r => r.effective_status === 'scheduled').length;
  const paused = rows.filter(r => r.effective_status === 'paused').length;

  const kpis = `<div class="b2cd-kpis">
    ${adbKpi('indigo', 'Banners', rows.length)}
    ${adbKpi('green', 'Live now', live)}
    ${adbKpi('blue', 'Scheduled', scheduled)}
    ${adbKpi('amber', 'Paused', paused)}
  </div>`;

  const newBtn = adbCanManage
    ? '<button class="btn btn-navy btn-sm" data-adb-new style="float:right;">+ New banner</button>' : '';

  const body = rows.length ? rows.map(r => `<tr>
      <td><strong>${catE(r.headline)}</strong><div class="cell-sub">${catE(r.name)}${r.is_demo ? ' · <span class="badge" style="background:#f3e2c6;color:#7a5a1f;">Demo</span>' : ''}</div></td>
      <td>${catE(ADB_PLACEMENT_LABEL[r.placement] || r.placement)}</td>
      <td>${adbStatusBadge(r.effective_status)}</td>
      <td style="text-align:center;">${catE(r.priority)}</td>
      <td style="text-align:right;">${Number(r.impressions || 0).toLocaleString('en-IN')}</td>
      <td style="text-align:right;">${Number(r.clicks || 0).toLocaleString('en-IN')}</td>
      <td style="text-align:right; white-space:nowrap;">${adbRowActions(r)}</td>
    </tr>`).join('')
    : `<tr><td colspan="7" class="cell-sub" style="padding:14px 0; text-align:center;">No banners yet.${adbCanManage ? ' Use “New banner” to create one.' : ''}</td></tr>`;

  const table = `<div class="b2cd-card" style="grid-column:1 / -1;">
    <div class="b2cd-card-head"><span class="b2cd-card-ic tone-indigo">▣</span><h3>Advertisement banners</h3>${newBtn}</div>
    <p class="b2cd-note" style="margin:0 0 8px;">Published banners show on the live site immediately. Scheduled banners go live automatically when their window opens; paused and expired banners never display. Statistics are aggregate counts only — no visitor is identified.</p>
    <div class="table-wrap"><table>
      <thead><tr><th>Banner</th><th>Placement</th><th>Status</th><th style="text-align:center;">Priority</th><th style="text-align:right;">Impressions</th><th style="text-align:right;">Clicks</th><th style="text-align:right;">Actions</th></tr></thead>
      <tbody>${body}</tbody>
    </table></div>
    ${adbCanManage ? '' : '<p class="b2cd-note" style="color:var(--text-muted);">You have view-only access. Managing banners requires the <code>b2c.advertisements.manage</code> permission.</p>'}
  </div>`;

  return kpis + `<div class="b2cd-cards" style="margin-top:16px;">${table}</div>`;
}

/* --------------------------------------------------------------- actions */
function adbClick(e) {
  const t = sel => e.target.closest(`[${sel}]`);
  const by = (el, attr) => el.getAttribute(attr);
  let el;
  if ((el = t('data-adb-new'))) return adbFormModal(null);
  if ((el = t('data-adb-edit'))) return adbFormModal(adbFind(by(el, 'data-adb-edit')));
  if ((el = t('data-adb-preview'))) return adbPreviewModal(by(el, 'data-adb-preview'));
  if ((el = t('data-adb-publish'))) return adbLifecycle(by(el, 'data-adb-publish'), 'publish');
  if ((el = t('data-adb-pause'))) return adbLifecycle(by(el, 'data-adb-pause'), 'pause');
  if ((el = t('data-adb-schedule'))) return adbScheduleModal(adbFind(by(el, 'data-adb-schedule')));
  if ((el = t('data-adb-delete'))) return adbDelete(adbFind(by(el, 'data-adb-delete')));
}

function adbFind(id) {
  return adbState.rows.find(r => String(r.banner_id) === String(id));
}

async function adbLifecycle(id, action) {
  if (!adbCanManage) return;
  try {
    await adbApi('post', `/${encodeURIComponent(id)}/${action}`);
    if (typeof showToast === 'function') showToast(`Banner ${action === 'publish' ? 'published' : 'paused'}`);
    loadB2CAdvertisements();
  } catch (err) {
    if (typeof showToast === 'function') showToast(catErr(err, `Could not ${action} the banner.`), true);
  }
}

async function adbDelete(row) {
  if (!adbCanManage || !row) return;
  if (!window.confirm(`Delete the draft banner “${row.name}”? This cannot be undone.`)) return;
  try {
    await adbApi('delete', `/${encodeURIComponent(row.banner_id)}`);
    if (typeof showToast === 'function') showToast('Draft deleted');
    loadB2CAdvertisements();
  } catch (err) {
    if (typeof showToast === 'function') showToast(catErr(err, 'Could not delete the banner.'), true);
  }
}

function adbFormModal(row) {
  if (!adbCanManage) return;
  const r = row || {};
  const body = `
    ${catField('Internal name (admin only)', catInput('adbName', r.name, { attrs: 'maxlength="120" placeholder="e.g. spring-promo"' }))}
    ${catField('Headline', catInput('adbHeadline', r.headline, { attrs: 'maxlength="160"' }))}
    ${catField('Description', catTextarea('adbDesc', r.description, 2))}
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
      ${catField('Desktop image URL', catInput('adbDesktop', r.desktop_image_url, { attrs: 'maxlength="600" placeholder="/assets/destinations/goa-1600.webp"' }))}
      ${catField('Mobile image URL (optional)', catInput('adbMobile', r.mobile_image_url, { attrs: 'maxlength="600" placeholder="/assets/destinations/goa-480.webp"' }))}
    </div>
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
      ${catField('CTA text (optional)', catInput('adbCta', r.cta_text, { attrs: 'maxlength="40" placeholder="Explore stays"' }))}
      ${catField('Destination URL', catInput('adbTarget', r.target_url, { attrs: 'maxlength="600" placeholder="/hotels"' }))}
    </div>
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
      ${catField('Placement', catSelect('adbPlacement', ADB_PLACEMENTS, r.placement || 'homepage'))}
      ${catField('Priority (higher shows first)', catInput('adbPriority', r.priority != null ? r.priority : 0, { type: 'number', attrs: 'min="0" max="1000"' }))}
    </div>
    <p class="b2cd-note" style="margin:0;">Images must be a site-relative path or an http(s) URL ending in .jpg/.jpeg/.png/.webp/.gif/.avif. Text may not contain &lt; or &gt;. No bank/card or payment offers.</p>
    <div id="catMsg" class="msg"></div>
    <div style="display:flex; gap:10px; justify-content:flex-end; margin-top:8px;">
      <button type="button" class="btn btn-ghost" data-cat-close>Cancel</button>
      <button type="button" class="btn btn-navy" id="adbSave">${row ? 'Save changes' : 'Create draft'}</button>
    </div>`;
  const root = catOpenModal(catModalShell(row ? `Edit “${catE(r.name)}”` : 'New advertisement banner', body));
  if (!root) return;
  document.getElementById('adbSave').addEventListener('click', e => adbFormSubmit(e.currentTarget, row));
}

async function adbFormSubmit(btn, row) {
  const payload = {
    name: catTrim('adbName'),
    headline: catTrim('adbHeadline'),
    description: catNullable('adbDesc'),
    desktop_image_url: catTrim('adbDesktop'),
    mobile_image_url: catNullable('adbMobile'),
    cta_text: catNullable('adbCta'),
    target_url: catTrim('adbTarget'),
    placement: catVal('adbPlacement'),
    priority: Number(catTrim('adbPriority') || 0),
  };
  if (!payload.name) return catMsg('Enter an internal name.', true);
  if (!payload.headline) return catMsg('Enter a headline.', true);
  if (!payload.desktop_image_url) return catMsg('Enter a desktop image URL.', true);
  if (!payload.target_url) return catMsg('Enter a destination URL.', true);

  const call = row
    ? () => adbApi('patch', `/${encodeURIComponent(row.banner_id)}`, { data: payload })
    : () => adbApi('post', '', { data: payload });
  const result = await catSave(btn, call, row ? 'Banner saved' : 'Draft created');
  if (result) { catCloseModal(); loadB2CAdvertisements(); }
}

function adbScheduleModal(row) {
  if (!adbCanManage || !row) return;
  const toLocal = iso => {
    if (!iso) return '';
    const d = new Date(iso);
    if (isNaN(d)) return '';
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };
  const body = `
    <p class="b2cd-note" style="margin:0 0 8px;">The banner moves to <strong>Scheduled</strong> and goes live automatically when the window opens. Leave the end empty for an open-ended run.</p>
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
      ${catField('Start', catInput('adbStart', toLocal(row.start_at), { type: 'datetime-local' }))}
      ${catField('End (optional)', catInput('adbEnd', toLocal(row.end_at), { type: 'datetime-local' }))}
    </div>
    <div id="catMsg" class="msg"></div>
    <div style="display:flex; gap:10px; justify-content:flex-end; margin-top:8px;">
      <button type="button" class="btn btn-ghost" data-cat-close>Cancel</button>
      <button type="button" class="btn btn-navy" id="adbSchedSave">Schedule</button>
    </div>`;
  const root = catOpenModal(catModalShell(`Schedule “${catE(row.name)}”`, body));
  if (!root) return;
  document.getElementById('adbSchedSave').addEventListener('click', e => adbScheduleSubmit(e.currentTarget, row));
}

async function adbScheduleSubmit(btn, row) {
  const start = catVal('adbStart');
  const end = catVal('adbEnd');
  if (!start) return catMsg('Choose a start date and time.', true);
  const payload = { start_at: start, end_at: end || null };
  const result = await catSave(btn,
    () => adbApi('post', `/${encodeURIComponent(row.banner_id)}/schedule`, { data: payload }), 'Banner scheduled');
  if (result) { catCloseModal(); loadB2CAdvertisements(); }
}

async function adbPreviewModal(id) {
  let p;
  try {
    p = await adbApi('get', `/${encodeURIComponent(id)}/preview`);
  } catch (err) {
    if (typeof showToast === 'function') showToast(catErr(err, 'Could not load the preview.'), true);
    return;
  }
  const cta = p.cta_text
    ? `<span class="adb-cta" style="display:inline-block;margin-top:10px;padding:8px 16px;border-radius:8px;background:#0b1f3a;color:#fff;font-weight:600;">${catE(p.cta_text)}</span>` : '';
  const body = `
    <p class="b2cd-note" style="margin:0 0 10px;">This is exactly what the storefront renders. ${p.is_demo ? 'Demo content.' : ''}</p>
    <div style="border:1px solid var(--line,#e4e4e7);border-radius:12px;overflow:hidden;">
      <div style="position:relative;aspect-ratio:21/9;background:#0b0b0d;">
        <img src="${catE(p.desktop_image_url)}" alt="" style="width:100%;height:100%;object-fit:cover;"
             onerror="this.style.display='none';this.parentNode.style.background='#222';">
        <div style="position:absolute;inset:auto 0 0 0;padding:18px;background:linear-gradient(to top,rgba(0,0,0,.72),transparent);color:#fff;">
          <strong style="font-size:20px;">${catE(p.headline)}</strong>
          ${p.description ? `<p style="margin:6px 0 0;opacity:.92;">${catE(p.description)}</p>` : ''}
          ${cta}
        </div>
      </div>
    </div>
    <p class="cell-sub" style="margin-top:8px;">Destination: <code>${catE(p.target_url)}</code> · Placement: ${catE(ADB_PLACEMENT_LABEL[p.placement] || p.placement)}</p>
    <div style="display:flex; justify-content:flex-end; margin-top:10px;">
      <button type="button" class="btn btn-ghost" data-cat-close>Close</button>
    </div>`;
  catOpenModal(catModalShell('Banner preview', body));
}

/* Node test surface — the pure render helpers plus a setter for the module's
   list + permission state, so the table / badges / per-row actions can be
   asserted without a DOM (see frontend/tests/admin-advertisements.test.js). */
if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    adbStatusBadge, adbRowActions, adbRender,
    __setState: (rows, canManage) => { adbState.rows = rows || []; adbCanManage = !!canManage; },
  };
}
