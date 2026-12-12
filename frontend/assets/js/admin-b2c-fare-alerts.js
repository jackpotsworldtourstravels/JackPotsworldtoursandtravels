/* Admin Fare Alerts desk (Product E, Phase 6).
 *
 * Loaded after admin.js — reuses its globals: API_BASE, authHeaders, escapeHtml,
 * fmtDateTime, showToast, hasPerm, axios. Read-only dashboard/search/detail under
 * b2c.flight_products.view; pause/resume/config/monitor under .manage (the SERVER
 * enforces it — this portal has no client-side permission gating). Black/gold/white
 * brand only; no fabricated KPIs, no fake charts, demo-mode warned prominently.
 *
 * Endpoints:
 *   GET  /api/admin/fare-alerts/dashboard
 *   GET  /api/admin/fare-alerts/alerts?q&status&track_mode&mode&origin&destination&page&page_size&sort&descending
 *   GET  /api/admin/fare-alerts/alerts/{ref}  (+ /observations /triggers /notifications)
 *   POST /api/admin/fare-alerts/alerts/{ref}/pause|resume
 *   GET/PUT /api/admin/fare-alerts/config
 *   POST /api/admin/fare-alerts/monitor?max_alerts
 */
(function () {
  'use strict';
  var esc = (typeof escapeHtml === 'function') ? escapeHtml : function (s) { return String(s == null ? '' : s); };

  var faState = { page: 1, page_size: 25, q: '', status: '', track_mode: '', mode: '' };

  function faMoney(minor, cur) {
    if (minor == null) return '—';
    var prefix = (cur && cur !== 'INR') ? (esc(cur) + ' ') : '₹';
    return prefix + (Number(minor) / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  var FA_TONE = { active: 'refunded', paused: 'pending', triggered: 'navy', expired: 'cancelled', deleted: 'cancelled' };
  function faStatusPill(status) {
    return '<span class="badge ' + (FA_TONE[status] || 'pending') + '">' + esc(status || '—') + '</span>';
  }

  /* A prominent demo-mode banner — demo events are simulated and suppressed. */
  function faDemoBanner(summary) {
    if (!summary || summary.mode !== 'demo') return '';
    return '<div class="panel" style="border:1px solid var(--gold,#c8a24a);background:rgba(200,162,74,.08);margin-bottom:16px;">' +
      '<strong style="color:var(--gold,#c8a24a);">DEMO MODE</strong> — Fare Alerts is running in demonstration mode. ' +
      'Prices are simulated, nothing is reserved, and no email/SMS is sent to customers (external notifications are suppressed).' +
      '</div>';
  }

  function _kpi(label, value, sub) {
    return '<div class="info-item"><span class="info-label">' + esc(label) + '</span>' +
      '<span class="info-value">' + esc(String(value)) + '</span>' +
      (sub ? '<span class="cell-sub">' + esc(sub) + '</span>' : '') + '</div>';
  }

  function faRenderKpis(s) {
    if (!s) return '<p class="empty-state">No Fare Alerts data yet.</p>';
    var a = s.alerts, m = s.monitoring, n = s.notifications, t = s.triggers;
    return '<div class="detail-grid">' +
      _kpi('Total alerts', a.total) + _kpi('Active', a.active) + _kpi('Paused', a.paused) +
      _kpi('Target-hit', a.target_hit) + _kpi('Expired', a.expired) +
      _kpi('Checks completed', m.checks_completed) + _kpi('Monitoring failures', m.failures) +
      _kpi('Triggers', t.total, t.target_hit + ' target, ' + t.price_drop + ' drop') +
      _kpi('Notifications pending', n.pending) + _kpi('Delivered', n.delivered) +
      _kpi('Failed', n.failed) + _kpi('Suppressed (demo)', n.suppressed) +
      '</div>';
  }

  function faRenderMonitoring(s) {
    if (!s) return '';
    return '<div class="panel"><div class="panel-head"><h2>Monitoring operations</h2>' +
      faStatusPill(s.mode) + '</div>' +
      '<div class="detail-grid">' +
      _kpi('Monitoring enabled', s.monitoring_enabled ? 'Yes' : 'No') +
      _kpi('Mode', s.mode) +
      _kpi('Alerts checked', s.monitoring.checks_completed) +
      _kpi('Comparable', s.monitoring.comparable) +
      _kpi('Failures', s.monitoring.failures) +
      _kpi('Demo / Live obs', s.monitoring.demo + ' / ' + s.monitoring.live) +
      '</div>' +
      (hasPermSafe('b2c.flight_products.manage')
        ? '<div class="modal-actions" style="margin-top:10px;"><button type="button" class="btn btn-navy" data-fa-monitor>Run monitoring now</button><span class="msg" data-fa-monitor-msg></span></div>'
        : '') +
      '</div>';
  }

  function faRenderAlertsTable(data) {
    var items = (data && data.items) || [];
    if (!items.length) return '<p class="empty-state">No fare alerts match these filters.</p>';
    var rows = items.map(function (x) {
      return '<tr>' +
        '<td><a href="#" data-fa-view="' + esc(x.alert_ref) + '">' + esc(x.alert_ref) + '</a></td>' +
        '<td>' + esc(x.customer_name || x.customer_code || ('#' + x.customer_id)) + '</td>' +
        '<td>' + esc(x.origin) + '→' + esc(x.destination) + '</td>' +
        '<td class="cell-sub">' + esc(x.departure_date || '') + '</td>' +
        '<td class="cell-sub">' + esc(x.pax.adults + 'A ' + x.pax.children + 'C ' + x.pax.infants + 'I') + '</td>' +
        '<td class="cell-sub">' + esc(x.track_mode) + '</td>' +
        '<td>' + faMoney(x.baseline_price_minor, x.currency) + '</td>' +
        '<td>' + faMoney(x.target_price_minor, x.currency) + '</td>' +
        '<td>' + faStatusPill(x.status) + '</td>' +
        '<td>' + faStatusPill(x.mode) + '</td>' +
        '<td class="cell-sub">' + esc(x.last_checked_at ? fmtDateTimeSafe(x.last_checked_at) : '—') + '</td>' +
        '</tr>';
    }).join('');
    return '<div class="table-wrap"><table><thead><tr>' +
      '<th>Ref</th><th>Customer</th><th>Route</th><th>Travel</th><th>Pax</th><th>Track</th>' +
      '<th>Baseline</th><th>Target</th><th>Status</th><th>Mode</th><th>Last check</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<div class="cell-sub" style="margin-top:8px;">' + esc(data.total) + ' alert(s) · page ' + esc(data.page) + '</div>';
  }

  function faRenderDetail(d) {
    if (!d) return '';
    var canManage = hasPermSafe('b2c.flight_products.manage');
    var diff = d.difference_from_baseline_minor;
    return '<div class="panel"><div class="panel-head"><h3>Alert ' + esc(d.alert_ref) + '</h3>' + faStatusPill(d.status) + '</div>' +
      '<div class="detail-grid">' +
      _kpi('Customer', d.customer_name || d.customer_code || ('#' + d.customer_id)) +
      _kpi('Route', esc(d.origin) + '→' + esc(d.destination)) +
      _kpi('Travel', d.departure_date + (d.return_date ? (' – ' + d.return_date) : '')) +
      _kpi('Cabin / Track', d.cabin_class + ' / ' + d.track_mode) +
      _kpi('Mode', d.mode) +
      _kpi('Baseline', faMoney(d.baseline.price_minor, d.currency)) +
      _kpi('Target', faMoney(d.target_price_minor, d.currency)) +
      _kpi('Latest comparable', faMoney(d.latest_comparable_minor, d.currency),
        diff == null ? '' : (diff <= 0 ? 'down ' : 'up ') + faMoney(Math.abs(diff), d.currency)) +
      '</div>' +
      (canManage
        ? '<div class="modal-actions" style="margin-top:10px;">' +
          (d.status === 'active' ? '<button type="button" class="btn" data-fa-pause="' + esc(d.alert_ref) + '">Pause</button>' : '') +
          (d.status === 'paused' ? '<button type="button" class="btn btn-navy" data-fa-resume="' + esc(d.alert_ref) + '">Resume</button>' : '') +
          '</div>'
        : '') +
      '</div>';
  }

  function faRenderConfig(cfg) {
    if (!cfg) return '';
    var ro = hasPermSafe('b2c.flight_products.manage') ? '' : 'disabled';
    var s = cfg.settings || {};
    var warn = (ro === '' && cfg.settings && cfg.settings.monitoring_enabled === false)
      ? '<p class="msg error">Monitoring is currently disabled — no alerts will be checked.</p>' : '';
    return '<div class="panel"><div class="panel-head"><h2>Configuration</h2>' + faStatusPill(cfg.mode) + '</div>' +
      warn +
      '<div class="detail-grid">' +
      '<div class="form-field"><label>Product enabled</label><select data-fa-cfg="enabled" class="status-select" ' + ro + '>' +
        '<option value="true"' + (cfg.enabled ? ' selected' : '') + '>Enabled</option>' +
        '<option value="false"' + (!cfg.enabled ? ' selected' : '') + '>Disabled</option></select></div>' +
      '<div class="form-field"><label>Monitoring enabled</label><select data-fa-cfg="monitoring_enabled" class="status-select" ' + ro + '>' +
        '<option value="true"' + (s.monitoring_enabled !== false ? ' selected' : '') + '>Enabled</option>' +
        '<option value="false"' + (s.monitoring_enabled === false ? ' selected' : '') + '>Disabled</option></select></div>' +
      '<div class="form-field"><label>Check interval (minutes)</label><input data-fa-cfg="check_interval_minutes" type="number" min="1" value="' + esc(s.check_interval_minutes || '') + '" ' + ro + '></div>' +
      '<div class="form-field"><label>Flexible-date interval (minutes)</label><input data-fa-cfg="flex_check_interval_minutes" type="number" min="1" value="' + esc(s.flex_check_interval_minutes || '') + '" ' + ro + '></div>' +
      '<div class="form-field"><label>Notification throttle (hours)</label><input data-fa-cfg="throttle_hours" type="number" min="1" value="' + esc(s.throttle_hours || '') + '" ' + ro + '></div>' +
      '<div class="form-field"><label>Max active alerts / customer</label><input data-fa-cfg="max_active_alerts" type="number" min="1" placeholder="no cap" value="' + esc(s.max_active_alerts == null ? '' : s.max_active_alerts) + '" ' + ro + '></div>' +
      '</div>' +
      '<p class="cp-readonly-note">Live mode is derived from supplier availability and cannot be enabled here while no authorized supplier exists.</p>' +
      (ro === '' ? '<div class="modal-actions"><button type="button" class="btn btn-navy" data-fa-cfg-save>Save configuration</button><span class="msg" data-fa-cfg-msg></span></div>' : '') +
      '</div>';
  }

  // ── helpers tolerant of the browser globals not existing in node tests ──────
  function hasPermSafe(p) { try { return (typeof hasPerm === 'function') ? hasPerm(p) : true; } catch (e) { return true; } }
  function fmtDateTimeSafe(v) { try { return (typeof fmtDateTime === 'function') ? fmtDateTime(v) : String(v); } catch (e) { return String(v); } }

  // ── live wiring (browser only) ──────────────────────────────────────────────
  function _get(path) { return axios.get(API_BASE + path, { headers: authHeaders() }).then(function (r) { return r.data; }); }

  async function loadDashboard() {
    var host = document.getElementById('faDashboard');
    if (!host) return;
    try {
      var s = await _get('/api/admin/fare-alerts/dashboard');
      host.innerHTML = faDemoBanner(s) + '<div class="panel"><div class="panel-head"><h2>Fare Alerts overview</h2></div>' + faRenderKpis(s) + '</div>' + faRenderMonitoring(s);
    } catch (err) {
      host.innerHTML = '<p class="msg error">Could not load the dashboard.</p>';
    }
  }

  async function loadAlerts() {
    var host = document.getElementById('faAlerts');
    if (!host) return;
    host.innerHTML = '<p class="cell-sub">Loading…</p>';
    var qp = 'page=' + faState.page + '&page_size=' + faState.page_size +
      '&q=' + encodeURIComponent(faState.q) + '&status=' + encodeURIComponent(faState.status) +
      '&track_mode=' + encodeURIComponent(faState.track_mode) + '&mode=' + encodeURIComponent(faState.mode);
    try {
      host.innerHTML = faRenderAlertsTable(await _get('/api/admin/fare-alerts/alerts?' + qp));
    } catch (err) {
      host.innerHTML = '<p class="msg error">Could not load alerts.</p>';
    }
  }

  async function loadConfig() {
    var host = document.getElementById('faConfig');
    if (!host) return;
    try { host.innerHTML = faRenderConfig(await _get('/api/admin/fare-alerts/config')); }
    catch (err) { host.innerHTML = '<p class="msg error">Could not load configuration.</p>'; }
  }

  async function showDetail(ref) {
    var host = document.getElementById('faDetail');
    if (!host) return;
    host.innerHTML = '<p class="cell-sub">Loading…</p>';
    try { host.innerHTML = faRenderDetail(await _get('/api/admin/fare-alerts/alerts/' + encodeURIComponent(ref))); }
    catch (err) { host.innerHTML = '<p class="msg error">Could not load the alert.</p>'; }
  }

  async function doAction(path, confirmMsg) {
    if (!window.confirm(confirmMsg)) return null;
    return axios.post(API_BASE + path, {}, { headers: authHeaders() });
  }

  function wire() {
    var root = document.getElementById('section-b2c-fare-alerts');
    if (!root || root.dataset.faWired) return;
    root.dataset.faWired = '1';
    root.addEventListener('click', async function (e) {
      var t = e.target;
      if (t.dataset.faView) { e.preventDefault(); return showDetail(t.dataset.faView); }
      if (t.dataset.faPause) {
        try { await doAction('/api/admin/fare-alerts/alerts/' + encodeURIComponent(t.dataset.faPause) + '/pause', 'Pause this alert?'); showDetail(t.dataset.faPause); loadAlerts(); loadDashboard(); }
        catch (err) { showToastSafe('Could not pause the alert.'); }
      }
      if (t.dataset.faResume) {
        try { await doAction('/api/admin/fare-alerts/alerts/' + encodeURIComponent(t.dataset.faResume) + '/resume', 'Resume this alert?'); showDetail(t.dataset.faResume); loadAlerts(); loadDashboard(); }
        catch (err) { showToastSafe((err && err.response && err.response.data && err.response.data.detail && err.response.data.detail.message) || 'Could not resume the alert.'); }
      }
      if (t.hasAttribute && t.hasAttribute('data-fa-monitor')) {
        try { var r = await doAction('/api/admin/fare-alerts/monitor', 'Run a monitoring sweep now?'); if (r) { showToastSafe('Monitoring run complete.'); loadDashboard(); loadAlerts(); } }
        catch (err) { showToastSafe('Monitoring run failed.'); }
      }
      if (t.hasAttribute && t.hasAttribute('data-fa-cfg-save')) saveConfig();
    });
    var search = document.getElementById('faSearch');
    if (search) search.addEventListener('input', debounce(function () { faState.q = search.value; faState.page = 1; loadAlerts(); }, 300));
    ['faFilterStatus', 'faFilterMode', 'faFilterTrack'].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.addEventListener('change', function () {
        faState.status = document.getElementById('faFilterStatus').value;
        faState.mode = document.getElementById('faFilterMode').value;
        faState.track_mode = document.getElementById('faFilterTrack').value;
        faState.page = 1; loadAlerts();
      });
    });
  }

  async function saveConfig() {
    var settings = {};
    document.querySelectorAll('[data-fa-cfg]').forEach(function (el) {
      var k = el.dataset.faCfg;
      if (k === 'enabled') return;
      if (k === 'monitoring_enabled') { settings[k] = el.value === 'true'; return; }
      if (el.value !== '') settings[k] = Number(el.value);
    });
    var enabled = (document.querySelector('[data-fa-cfg="enabled"]') || {}).value === 'true';
    try {
      await axios.put(API_BASE + '/api/admin/fare-alerts/config', { enabled: enabled, settings: settings }, { headers: authHeaders() });
      showToastSafe('Configuration saved.'); loadConfig(); loadDashboard();
    } catch (err) {
      var m = (err && err.response && err.response.data && err.response.data.detail && err.response.data.detail.message) || 'Could not save configuration.';
      showToastSafe(m);
    }
  }

  function showToastSafe(m) { try { if (typeof showToast === 'function') showToast(m); } catch (e) {} }
  function debounce(fn, ms) { var h; return function () { clearTimeout(h); h = setTimeout(fn, ms); }; }

  function initB2CFareAlerts() {
    wire();
    loadDashboard(); loadAlerts(); loadConfig();
    var host = document.getElementById('faDetail');
    if (host) host.innerHTML = '<p class="cell-sub">Select an alert to view its price history, triggers and notifications.</p>';
  }

  if (typeof window !== 'undefined') window.initB2CFareAlerts = initB2CFareAlerts;

  // CommonJS export for node --test (pure render helpers + state).
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      faMoney: faMoney, faStatusPill: faStatusPill, faDemoBanner: faDemoBanner,
      faRenderKpis: faRenderKpis, faRenderMonitoring: faRenderMonitoring,
      faRenderAlertsTable: faRenderAlertsTable, faRenderDetail: faRenderDetail,
      faRenderConfig: faRenderConfig, faState: faState,
    };
  }
})();
