'use strict';
/* ===========================================================================
   fare-alerts.js — Customer Fare Alerts (Flight Product E, Phase 9 UI).

   A standing price watch: the customer sets route / dates / party / target and
   is notified (demo: in-app only) when a comparable fare drops or hits target.
   It MOVES NO MONEY, books nothing, reserves no fare. The baseline is captured
   and owned by the SERVER — this client never sends a price, fare family,
   refundability, baggage or supplier field (the backend forbids it).

   Talks to the backend ONLY through BookingApi's fare-alert methods
   (/api/customer/fare-alerts/*), which carry the customer bearer token and the
   401-refresh. Pure render helpers (data -> HTML string) are exported for tests;
   the controller (mount) is browser-only. No fabricated prices, trends or charts.
   =========================================================================== */
const FareAlerts = (function () {

  // ---- primitives ----------------------------------------------------------
  function esc(v) {
    if (v === null || v === undefined) return '';
    return String(v)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  var SYMBOL = { INR: '₹', USD: '$', EUR: '€', GBP: '£', AED: 'AED ' };

  function money(minor, cur) {
    if (minor === null || minor === undefined || minor === '' || isNaN(Number(minor))) return '—';
    var sym = SYMBOL[(cur || 'INR').toUpperCase()] || ((cur ? cur.toUpperCase() : '') + ' ');
    var major = Number(minor) / 100;
    var s = major.toLocaleString('en-IN', { maximumFractionDigits: 2 });
    return sym + s;
  }

  function fmtDate(iso) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  function fmtWhen(iso) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return d.toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  // ---- domain helpers ------------------------------------------------------
  var STATUS = {
    active:    { label: 'Active',     tone: 'active' },
    paused:    { label: 'Paused',     tone: 'paused' },
    triggered: { label: 'Target hit', tone: 'hit'    },
    expired:   { label: 'Expired',    tone: 'muted'  },
    deleted:   { label: 'Deleted',    tone: 'muted'  }
  };
  function statusMeta(s) { return STATUS[s] || { label: s || '—', tone: 'muted' }; }

  function isDemo(obj) { return !!(obj && obj.mode === 'demo'); }
  function demoChip(obj) { return isDemo(obj) ? '<span class="fa-chip fa-chip--demo" title="Demonstration only">Demo</span>' : ''; }

  function paxSummary(a) {
    if (!a) return '';
    var parts = [];
    var ad = Number(a.adults || 0), ch = Number(a.children || 0), inf = Number(a.infants || 0);
    if (ad) parts.push(ad + ' adult' + (ad > 1 ? 's' : ''));
    if (ch) {
      var ages = (a.child_ages || []).length ? ' (age' + (a.child_ages.length > 1 ? 's' : '') + ' ' + a.child_ages.join(', ') + ')' : '';
      parts.push(ch + ' child' + (ch > 1 ? 'ren' : '') + ages);
    }
    if (inf) parts.push(inf + ' infant' + (inf > 1 ? 's' : ''));
    return parts.join(', ');
  }

  function journeyLabel(a) {
    return (a && a.journey_type === 'round_trip') ? 'Round trip' : 'One way';
  }

  /* The honest difference: ONLY when there is a comparable last observed price.
     last_price_minor is the last COMPARABLE observation (the service only sets
     it from a comparable check). Returns null when there is nothing meaningful
     to show — we never invent a trend. */
  function difference(a) {
    if (!a || a.last_price_minor === null || a.last_price_minor === undefined) return null;
    if (a.baseline_price_minor === null || a.baseline_price_minor === undefined) return null;
    var delta = Number(a.last_price_minor) - Number(a.baseline_price_minor);
    return { delta: delta, direction: delta < 0 ? 'down' : (delta > 0 ? 'up' : 'flat') };
  }

  // ---- notification delivery honesty ---------------------------------------
  /* NEVER report a suppressed, failed, pending or queued message as delivered. */
  function deliveryState(item) {
    if (!item) return { label: 'Unknown', tone: 'muted', delivered: false };
    if (item.source === 'in_app') return { label: 'In-app', tone: 'inapp', delivered: true };
    var ch = (item.channel || '').toLowerCase();
    var st = (item.status || '').toLowerCase();
    var channel = ch === 'in_app' ? 'In-app' : (ch === 'email' ? 'Email' : (ch === 'sms' ? 'SMS' : (ch ? ch.toUpperCase() : 'Notification')));
    if (st === 'sent' || st === 'accepted' || st === 'delivered')
      return { label: channel + ' · Sent', tone: 'sent', delivered: true };
    if (st === 'suppressed')
      return { label: channel + ' · Suppressed (demo)', tone: 'suppressed', delivered: false };
    if (st === 'failed' || st === 'rejected' || st === 'bounced')
      return { label: channel + ' · Failed', tone: 'failed', delivered: false };
    if (st === 'uncertain')
      return { label: channel + ' · Uncertain', tone: 'muted', delivered: false };
    // queued / pending / anything else -> pending, NOT delivered
    return { label: channel + ' · Pending', tone: 'pending', delivered: false };
  }

  // ---- capability ----------------------------------------------------------
  /* Fail-closed: creation is allowed ONLY when the server says available===true. */
  function canCreate(cap) { return !!(cap && cap.available === true); }

  function capabilityNotice(cap) {
    if (canCreate(cap)) return '';
    var msg;
    if (!cap) msg = 'Fare Alerts is unavailable right now. Please try again later.';
    else if (cap.built === false) msg = 'Fare Alerts is not available yet.';
    else if (cap.enabled === false) msg = 'Fare Alerts is currently switched off. Please check back later.';
    else msg = 'Fare Alerts is unavailable right now. Please try again later.';
    return '<div class="fa-notice fa-notice--closed" role="status"><p>' + esc(msg) + '</p></div>';
  }

  function demoBanner(cap) {
    if (cap && cap.mode === 'demo')
      return '<p class="fa-demobanner" role="note">Demonstration mode — prices and observations are internal demo data. ' +
             'No live fares are monitored and no real email, SMS or WhatsApp message is sent.</p>';
    return '';
  }

  // ---- KPI stats -----------------------------------------------------------
  function counts(alerts) {
    var c = { active: 0, paused: 0, completed: 0, total: (alerts || []).length };
    (alerts || []).forEach(function (a) {
      if (a.status === 'active') c.active++;
      else if (a.status === 'paused') c.paused++;
      else if (a.status === 'triggered') c.completed++;
    });
    return c;
  }

  function renderStats(c) {
    c = c || { active: 0, paused: 0, completed: 0 };
    var row = function (k, v) { return '<div><dt>' + esc(k) + '</dt><dd>' + esc(v) + '</dd></div>'; };
    return '<dl class="fa-stats">' +
      row('Active', c.active) + row('Paused', c.paused) + row('Target hit', c.completed) +
      '</dl>';
  }

  // ---- alert card ----------------------------------------------------------
  function renderAlertCard(a) {
    if (!a) return '';
    var sm = statusMeta(a.status);
    var route = esc(a.origin) + ' → ' + esc(a.destination);
    var dates = fmtDate(a.departure_date) + (a.return_date ? ' – ' + fmtDate(a.return_date) : '');
    var latest = (a.last_price_minor !== null && a.last_price_minor !== undefined)
      ? '<div><dt>Latest comparable</dt><dd>' + esc(money(a.last_price_minor, a.currency)) + '</dd></div>' : '';
    return '<article class="fa-card is-' + esc(sm.tone) + '" data-fa-ref="' + esc(a.alert_ref) + '" tabindex="0" role="button" aria-label="Open fare alert ' + esc(a.origin) + ' to ' + esc(a.destination) + '">' +
      '<div class="fa-card__head">' +
        '<span class="fa-route">' + route + '</span>' +
        '<span class="fa-status is-' + esc(sm.tone) + '">' + esc(sm.label) + '</span>' +
        demoChip(a) +
      '</div>' +
      '<dl class="fa-card__facts">' +
        '<div><dt>Dates</dt><dd>' + esc(dates) + '</dd></div>' +
        '<div><dt>Travellers</dt><dd>' + esc(paxSummary(a)) + ' · ' + esc(journeyLabel(a)) + '</dd></div>' +
        '<div><dt>Baseline fare</dt><dd>' + esc(money(a.baseline_price_minor, a.currency)) + '</dd></div>' +
        '<div><dt>Target</dt><dd>' + esc(money(a.target_price_minor, a.currency)) + '</dd></div>' +
        latest +
        '<div><dt>Last checked</dt><dd>' + esc(a.last_checked_at ? fmtWhen(a.last_checked_at) : 'Not yet') + '</dd></div>' +
      '</dl>' +
      '<span class="fa-card__cue" aria-hidden="true">View details</span>' +
    '</article>';
  }

  function renderList(alerts) {
    if (!alerts || !alerts.length) return '';
    return '<div class="fa-list">' + alerts.map(renderAlertCard).join('') + '</div>';
  }

  function renderEmpty() {
    return '<div class="fa-empty" role="status">' +
      '<h3>No fare alerts yet</h3>' +
      '<p>Create a fare alert to watch a route and get told when a comparable fare drops or reaches your target. ' +
      'Nothing is reserved — an alert only watches and notifies.</p>' +
      '<button type="button" class="ds-btn ds-btn--primary" data-fa="create">Create a fare alert</button>' +
    '</div>';
  }

  // ---- create form ---------------------------------------------------------
  var CABINS = ['economy', 'premium_economy', 'business', 'first'];
  function cabinLabel(c) {
    return ({ economy: 'Economy', premium_economy: 'Premium economy', business: 'Business', first: 'First' })[c] || c;
  }

  function renderCreateForm(cap) {
    var opts = CABINS.map(function (c) { return '<option value="' + esc(c) + '">' + esc(cabinLabel(c)) + '</option>'; }).join('');
    return '<form class="fa-form" novalidate aria-describedby="faBaselineNote">' +
      '<p class="fa-form__intro">Set the route, dates, travellers and the price you are hoping for. ' +
      'The current fare (your <strong>baseline</strong>) is read and stored by our server at creation — ' +
      'you cannot set or change it, which keeps every comparison honest.</p>' +
      demoBanner(cap) +
      '<div class="fa-grid">' +
        '<label class="fa-field"><span>From</span><input name="origin" autocomplete="off" required maxlength="10" placeholder="e.g. HYD"></label>' +
        '<label class="fa-field"><span>To</span><input name="destination" autocomplete="off" required maxlength="10" placeholder="e.g. DEL"></label>' +
        '<label class="fa-field"><span>Journey</span><select name="journey_type">' +
          '<option value="one_way">One way</option><option value="round_trip">Round trip</option></select></label>' +
        '<label class="fa-field"><span>Cabin</span><select name="cabin_class">' + opts + '</select></label>' +
        '<label class="fa-field"><span>Departure date</span><input type="date" name="departure_date" required></label>' +
        '<label class="fa-field" data-fa-return hidden><span>Return date</span><input type="date" name="return_date"></label>' +
        '<label class="fa-field"><span>Adults</span><input type="number" name="adults" min="1" max="9" value="1" inputmode="numeric"></label>' +
        '<label class="fa-field"><span>Children</span><input type="number" name="children" min="0" max="8" value="0" inputmode="numeric"></label>' +
        '<label class="fa-field fa-field--wide" data-fa-childages hidden><span>Child ages (years, comma-separated)</span>' +
          '<input name="child_ages" placeholder="e.g. 4, 9"></label>' +
        '<label class="fa-field"><span>Target price (₹, whole)</span>' +
          '<input type="number" name="target_price" min="1" step="1" inputmode="numeric" required placeholder="e.g. 5000"></label>' +
        '<label class="fa-field fa-field--check"><input type="checkbox" name="flexible_dates"><span>Watch nearby dates too</span></label>' +
      '</div>' +
      '<p class="fa-note" id="faBaselineNote">You never enter the baseline price, fare family, refundability or baggage — the server captures them.</p>' +
      '<div class="fa-form__actions">' +
        '<button type="button" class="ds-btn" data-fa="cancel-create">Cancel</button>' +
        '<button type="submit" class="ds-btn ds-btn--primary" data-fa="submit-create">Create fare alert</button>' +
      '</div>' +
      '<div class="fa-form__msg" data-fa-msg role="alert" aria-live="assertive"></div>' +
    '</form>';
  }

  /* Client-side validation mirrors the backend rules so a bad form never leaves
     the browser; the SERVER remains authoritative (it re-validates and may still
     422). Returns { ok, errors:{field:message}, firstMessage }. */
  function validateCreate(d) {
    d = d || {};
    var e = {};
    var origin = (d.origin || '').trim().toUpperCase();
    var dest = (d.destination || '').trim().toUpperCase();
    if (!origin || !dest) e.route = 'Both an origin and a destination are required.';
    else if (origin === dest) e.route = 'Origin and destination must differ.';
    if (!d.departure_date) e.departure_date = 'A departure date is required.';
    var jt = d.journey_type === 'round_trip' ? 'round_trip' : 'one_way';
    if (jt === 'round_trip') {
      if (!d.return_date) e.return_date = 'A return date is required for a round trip.';
      else if (d.departure_date && d.return_date < d.departure_date) e.return_date = 'The return date cannot be before departure.';
    }
    var adults = Number(d.adults);
    if (!(adults >= 1)) e.adults = 'At least one adult is required.';
    var children = Number(d.children || 0);
    if (children < 0) e.children = 'Children cannot be negative.';
    var infants = Number(d.infants || 0);
    if (infants > adults) e.infants = 'There cannot be more infants than adults.';
    var ages = parseChildAges(d.child_ages);
    if (children > 0) {
      if (ages === null) e.child_ages = 'Enter each child’s age (whole years), comma-separated.';
      else if (ages.length !== children) e.child_ages = 'Give exactly ' + children + ' child age' + (children > 1 ? 's' : '') + '.';
      else if (ages.some(function (x) { return x < 0 || x > 17; })) e.child_ages = 'A child age must be between 0 and 17.';
    }
    var target = Number(d.target_price);
    if (!(target >= 1)) e.target_price = 'Enter a target price of at least 1.';
    var ok = Object.keys(e).length === 0;
    return { ok: ok, errors: e, firstMessage: ok ? '' : e[Object.keys(e)[0]] };
  }

  /* "4, 9" -> [4,9]; "" -> []; "x" -> null (invalid). */
  function parseChildAges(raw) {
    if (raw === null || raw === undefined) return [];
    if (Array.isArray(raw)) return raw.map(Number);
    var s = String(raw).trim();
    if (!s) return [];
    var parts = s.split(',').map(function (x) { return x.trim(); }).filter(function (x) { return x !== ''; });
    var out = [];
    for (var i = 0; i < parts.length; i++) {
      if (!/^\d+$/.test(parts[i])) return null;
      out.push(parseInt(parts[i], 10));
    }
    return out;
  }

  /* Map the validated form to the EXACT backend body. Only allowed fields; no
     baseline/criteria evidence is ever sent. */
  function buildCreatePayload(d) {
    d = d || {};
    var jt = d.journey_type === 'round_trip' ? 'round_trip' : 'one_way';
    var children = Number(d.children || 0);
    var body = {
      origin: (d.origin || '').trim().toUpperCase(),
      destination: (d.destination || '').trim().toUpperCase(),
      journey_type: jt,
      departure_date: d.departure_date || '',
      cabin_class: d.cabin_class || 'economy',
      adults: Number(d.adults || 1),
      children: children,
      infants: Number(d.infants || 0),
      track_mode: 'comparable',
      target_price_minor: Math.round(Number(d.target_price || 0) * 100),
      flexible_dates: !!d.flexible_dates
    };
    if (jt === 'round_trip' && d.return_date) body.return_date = d.return_date;
    if (children > 0) body.child_ages = parseChildAges(d.child_ages) || [];
    return body;
  }

  // ---- detail --------------------------------------------------------------
  function renderDetail(a, searchLink) {
    if (!a) return '';
    var sm = statusMeta(a.status);
    var diff = difference(a);
    var diffRow = '';
    if (diff) {
      var word = diff.direction === 'down' ? 'below' : (diff.direction === 'up' ? 'above' : 'same as');
      var abs = Math.abs(diff.delta);
      diffRow = '<div><dt>Vs baseline</dt><dd class="fa-diff is-' + esc(diff.direction) + '">' +
        (diff.direction === 'flat' ? 'Same as baseline' : (esc(money(abs, a.currency)) + ' ' + word + ' baseline')) +
        '</dd></div>';
    }
    var latest = (a.last_price_minor !== null && a.last_price_minor !== undefined)
      ? '<div><dt>Latest comparable fare</dt><dd>' + esc(money(a.last_price_minor, a.currency)) + ' ' + demoChip(a) + '</dd></div>'
      : '<div><dt>Latest comparable fare</dt><dd class="fa-muted">No comparable observation yet</dd></div>';
    var actions = renderActions(a);
    return '<section class="fa-detail" data-fa-ref="' + esc(a.alert_ref) + '">' +
      '<div class="fa-detail__head">' +
        '<div><span class="fa-route fa-route--lg">' + esc(a.origin) + ' → ' + esc(a.destination) + '</span> ' + demoChip(a) + '</div>' +
        '<span class="fa-status is-' + esc(sm.tone) + '">' + esc(sm.label) + '</span>' +
      '</div>' +
      '<p class="fa-ref">Reference <code>' + esc(a.alert_ref) + '</code></p>' +
      '<dl class="fa-detail__facts">' +
        '<div><dt>Travel</dt><dd>' + esc(fmtDate(a.departure_date)) + (a.return_date ? ' – ' + esc(fmtDate(a.return_date)) : '') + ' · ' + esc(journeyLabel(a)) + '</dd></div>' +
        '<div><dt>Travellers</dt><dd>' + esc(paxSummary(a)) + '</dd></div>' +
        '<div><dt>Cabin</dt><dd>' + esc(cabinLabel(a.cabin_class)) + '</dd></div>' +
        '<div><dt>Immutable baseline</dt><dd>' + esc(money(a.baseline_price_minor, a.currency)) +
          (a.baseline_captured_at ? ' <span class="fa-muted">(captured ' + esc(fmtWhen(a.baseline_captured_at)) + ')</span>' : '') + '</dd></div>' +
        '<div><dt>Target</dt><dd>' + esc(money(a.target_price_minor, a.currency)) + '</dd></div>' +
        latest + diffRow +
        '<div><dt>Last checked</dt><dd>' + esc(a.last_checked_at ? fmtWhen(a.last_checked_at) : 'Not yet') + '</dd></div>' +
        '<div><dt>Created</dt><dd>' + esc(fmtWhen(a.created_at)) + '</dd></div>' +
        '<div><dt>Updated</dt><dd>' + esc(fmtWhen(a.updated_at)) + '</dd></div>' +
      '</dl>' +
      '<p class="fa-note">The route, dates and travellers are fixed for this alert. To watch different criteria, create a new alert.</p>' +
      (searchLink ? '<p><a class="ds-btn ds-btn--ghost" href="' + esc(searchLink) + '">Re-run this search — nothing is reserved</a></p>' : '') +
      actions +
      '<div class="fa-detail__msg" data-fa-msg role="alert" aria-live="assertive"></div>' +
      '<div class="fa-tabs" role="tablist">' +
        '<button type="button" class="fa-tab is-on" data-fa-tab="history" role="tab" aria-selected="true">Monitoring history</button>' +
        '<button type="button" class="fa-tab" data-fa-tab="notifications" role="tab" aria-selected="false">Notifications</button>' +
      '</div>' +
      '<div class="fa-tabpanel" data-fa-panel="history" aria-busy="true"></div>' +
      '<div class="fa-tabpanel" data-fa-panel="notifications" hidden></div>' +
    '</section>';
  }

  function renderActions(a) {
    var btns = [];
    if (a.status === 'active' || a.status === 'paused' || a.status === 'triggered') {
      btns.push('<button type="button" class="ds-btn ds-btn--sm" data-fa="edit">Edit target / flexibility</button>');
    }
    if (a.status === 'active') btns.push('<button type="button" class="ds-btn ds-btn--sm" data-fa="pause">Pause</button>');
    if (a.status === 'paused' || a.status === 'triggered') btns.push('<button type="button" class="ds-btn ds-btn--sm" data-fa="resume">Resume</button>');
    if (a.status !== 'deleted') btns.push('<button type="button" class="ds-btn ds-btn--sm ds-btn--danger" data-fa="delete">Delete</button>');
    if (!btns.length) return '';
    return '<div class="fa-actions" role="group" aria-label="Alert actions">' + btns.join('') + '</div>';
  }

  function renderEditForm(a) {
    a = a || {};
    return '<form class="fa-editform" novalidate>' +
      '<div class="fa-grid">' +
        '<label class="fa-field"><span>Target price (₹, whole)</span>' +
          '<input type="number" name="target_price" min="1" step="1" value="' + esc((Number(a.target_price_minor) / 100) || '') + '" required></label>' +
        '<label class="fa-field fa-field--check"><input type="checkbox" name="flexible_dates"' + (a.flexible_dates ? ' checked' : '') + '><span>Watch nearby dates too</span></label>' +
      '</div>' +
      '<div class="fa-form__actions">' +
        '<button type="button" class="ds-btn" data-fa="cancel-edit">Cancel</button>' +
        '<button type="submit" class="ds-btn ds-btn--primary" data-fa="save-edit">Save</button>' +
      '</div>' +
      '<div class="fa-form__msg" data-fa-msg role="alert" aria-live="assertive"></div>' +
    '</form>';
  }

  // ---- history (factual list, NEVER a chart) -------------------------------
  function renderHistory(observations) {
    if (!observations || !observations.length) {
      return '<p class="fa-muted fa-pad">No price observations yet. The monitor records one line here each time it checks.</p>';
    }
    var rows = observations.map(function (o) {
      var comparable = o.comparable
        ? '<span class="fa-tag fa-tag--ok">Comparable</span>'
        : '<span class="fa-tag fa-tag--muted" title="Not like-for-like with your baseline; never triggers a drop">Not comparable</span>';
      var drop = o.drop_detected ? '<span class="fa-tag fa-tag--hit">Drop</span>' : '';
      var price = (o.observed_price_minor !== null && o.observed_price_minor !== undefined)
        ? money(o.observed_price_minor, o.currency) : (o.status === 'error' ? 'Check failed' : (o.status === 'not_found' ? 'No fare found' : '—'));
      return '<li class="fa-obs">' +
        '<span class="fa-obs__when">' + esc(fmtWhen(o.observed_at)) + '</span>' +
        '<span class="fa-obs__price">' + esc(price) + '</span>' +
        '<span class="fa-obs__tags">' + comparable + drop + (isDemo(o) ? '<span class="fa-tag fa-tag--demo">Demo</span>' : '') + '</span>' +
      '</li>';
    }).join('');
    return '<p class="fa-muted fa-pad">A factual record of each monitoring check — not a projected price trend. ' +
      'Only comparable observations can ever trigger a drop.</p><ul class="fa-obslist">' + rows + '</ul>';
  }

  // ---- notifications (delivery-honest) -------------------------------------
  function renderNotifications(items) {
    if (!items || !items.length) {
      return '<p class="fa-muted fa-pad">No notifications yet. In demo mode, alerts show in-app here; email and SMS are not sent.</p>';
    }
    var rows = items.map(function (n) {
      var ds = deliveryState(n);
      var title = n.source === 'in_app' ? (n.title || 'Notification') : (n.event_type || 'Fare alert');
      var body = n.source === 'in_app' ? (n.message || '') : '';
      return '<li class="fa-notif is-' + esc(ds.tone) + '">' +
        '<div class="fa-notif__top"><span class="fa-notif__title">' + esc(title) + '</span>' +
          '<span class="fa-deliv is-' + esc(ds.tone) + '">' + esc(ds.label) + '</span>' +
          (n.is_demo ? '<span class="fa-tag fa-tag--demo">Demo</span>' : '') + '</div>' +
        (body ? '<p class="fa-notif__body">' + esc(body) + '</p>' : '') +
        '<span class="fa-notif__when">' + esc(fmtWhen(n.created_at)) + '</span>' +
      '</li>';
    }).join('');
    return '<ul class="fa-notiflist">' + rows + '</ul>';
  }

  // ---- error mapping -------------------------------------------------------
  function errorMessage(err, fallback) {
    fallback = fallback || 'Something went wrong. Please try again.';
    if (!err) return fallback;
    var status = err.status;
    var data = err.data;
    var detail = data && (data.detail || data);
    var msg = detail && (detail.message || (typeof detail === 'string' ? detail : null));
    if (status === 401) return 'Please sign in to use Fare Alerts.';
    if (status === 403) return msg || 'Fare Alerts is not available right now.';
    if (status === 404) return 'This fare alert no longer exists.';
    if (status === 409) return msg || 'An active alert for these criteria already exists — edit or delete it first.';
    if (status === 422 || status === 400) return msg || 'Please check the details and try again.';
    return msg || fallback;
  }

  var exported = {
    _esc: esc, _money: money, _fmtDate: fmtDate, _fmtWhen: fmtWhen,
    _statusMeta: statusMeta, _paxSummary: paxSummary, _difference: difference,
    _parseChildAges: parseChildAges, _deliveryState: deliveryState, _counts: counts,
    canCreate: canCreate, capabilityNotice: capabilityNotice, demoBanner: demoBanner,
    renderStats: renderStats, renderAlertCard: renderAlertCard, renderList: renderList,
    renderEmpty: renderEmpty, renderCreateForm: renderCreateForm, validateCreate: validateCreate,
    buildCreatePayload: buildCreatePayload, renderDetail: renderDetail, renderActions: renderActions,
    renderEditForm: renderEditForm, renderHistory: renderHistory, renderNotifications: renderNotifications,
    errorMessage: errorMessage
  };

  // ---- controller (browser only) -------------------------------------------
  if (typeof document !== 'undefined') {
    var _detailAlert = null;

    exported.mount = function (root) {
      var Api = (typeof BookingApi !== 'undefined') ? BookingApi : null;
      if (!root || !Api) return;
      var cap = null;

      function busy(html) { root.innerHTML = '<div class="fa-pad" aria-busy="true"><p class="fa-muted">' + (html || 'Loading…') + '</p></div>'; }
      function toast(msg) { if (typeof showToast === 'function') showToast(msg); }

      function requireSignIn() {
        root.innerHTML = '<div class="fa-notice" role="status"><p>Please sign in to view and create fare alerts.</p>' +
          '<p><a class="ds-btn ds-btn--primary" href="/login?next=/fare-alerts">Sign in</a></p></div>';
      }

      function showOverview() {
        if (Api.isSignedIn && !Api.isSignedIn()) { requireSignIn(); return; }
        busy('Loading your fare alerts…');
        Api.fareAlertCapability().then(function (c) { cap = c; }, function () { cap = null; })
          .then(function () { return Api.listFareAlerts({ limit: 100 }); })
          .then(function (res) { paintOverview((res && res.alerts) || []); })
          .catch(function (err) {
            if (err && err.status === 401) { requireSignIn(); return; }
            root.innerHTML = '<div class="fa-notice fa-notice--closed" role="alert"><p>' + esc(errorMessage(err, 'Could not load your fare alerts.')) + '</p>' +
              '<p><button type="button" class="ds-btn" data-fa="retry">Try again</button></p></div>';
          });
      }

      function paintOverview(alerts) {
        var create = canCreate(cap)
          ? '<button type="button" class="ds-btn ds-btn--primary" data-fa="create">Create fare alert</button>'
          : '';
        root.innerHTML =
          capabilityNotice(cap) + demoBanner(cap) +
          '<div class="fa-overviewbar">' + renderStats(counts(alerts)) +
            '<div class="fa-overviewbar__cta">' + create + '</div></div>' +
          (alerts.length ? renderList(alerts) : renderEmpty());
        if (typeof JPIcon !== 'undefined') JPIcon.mount(root);
      }

      function showCreate() {
        if (!canCreate(cap)) { showOverview(); return; }
        root.innerHTML = '<div class="fa-pagehead"><button type="button" class="fa-back" data-fa="back">← Back</button><h2>Create a fare alert</h2></div>' + renderCreateForm(cap);
      }

      function readForm(form) {
        var fd = new FormData(form);
        return {
          origin: fd.get('origin'), destination: fd.get('destination'),
          journey_type: fd.get('journey_type'), cabin_class: fd.get('cabin_class'),
          departure_date: fd.get('departure_date'), return_date: fd.get('return_date'),
          adults: fd.get('adults'), children: fd.get('children'), infants: 0,
          child_ages: fd.get('child_ages'), target_price: fd.get('target_price'),
          flexible_dates: !!fd.get('flexible_dates')
        };
      }

      function submitCreate(form) {
        var msg = form.querySelector('[data-fa-msg]');
        var data = readForm(form);
        var v = validateCreate(data);
        if (!v.ok) { if (msg) { msg.textContent = v.firstMessage; msg.className = 'fa-form__msg is-error'; } return; }
        var btn = form.querySelector('[data-fa="submit-create"]');
        if (btn) { if (btn.disabled) return; btn.disabled = true; }
        if (msg) { msg.textContent = 'Creating…'; msg.className = 'fa-form__msg'; }
        var idem = 'fa-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        Api.createFareAlert(buildCreatePayload(data), idem).then(function (res) {
          var a = res && res.alert;
          _detailAlert = a || null;
          toast('Fare alert created. Baseline captured by the server.');
          if (a && a.alert_ref) openDetail(a.alert_ref, res.search_link, a);
          else showOverview();
        }).catch(function (err) {
          if (btn) btn.disabled = false;
          if (msg) { msg.textContent = errorMessage(err, 'Could not create the fare alert.'); msg.className = 'fa-form__msg is-error'; }
        });
      }

      function openDetail(ref, searchLink, preloaded) {
        if (preloaded) _detailAlert = preloaded;
        busy('Loading alert…');
        var p = preloaded ? Promise.resolve({ alert: preloaded, search_link: searchLink }) : Api.getFareAlert(ref);
        p.then(function (res) {
          var a = res && res.alert; _detailAlert = a || null;
          root.innerHTML = '<div class="fa-pagehead"><button type="button" class="fa-back" data-fa="back">← Back</button><h2>Fare alert</h2></div>' + renderDetail(a, res && res.search_link);
          loadPanel(ref, 'history');
        }).catch(function (err) {
          if (err && err.status === 404) { toast('That alert no longer exists.'); showOverview(); return; }
          root.innerHTML = '<div class="fa-notice fa-notice--closed" role="alert"><p>' + esc(errorMessage(err)) + '</p></div>';
        });
      }

      function loadPanel(ref, which) {
        var panel = root.querySelector('[data-fa-panel="' + which + '"]');
        if (!panel) return;
        panel.setAttribute('aria-busy', 'true');
        var call = which === 'history' ? Api.fareAlertHistory(ref, { limit: 100 }) : Api.fareAlertNotifications(ref, { limit: 100 });
        call.then(function (res) {
          panel.removeAttribute('aria-busy');
          panel.innerHTML = which === 'history' ? renderHistory(res && res.observations) : renderNotifications(res && res.notifications);
        }).catch(function (err) {
          panel.removeAttribute('aria-busy');
          panel.innerHTML = '<p class="fa-muted fa-pad">' + esc(errorMessage(err, 'Could not load this history.')) + '</p>';
        });
      }

      function currentRef() {
        var el = root.querySelector('[data-fa-ref]');
        return el ? el.getAttribute('data-fa-ref') : null;
      }

      function doAction(ref, action) {
        var msg = root.querySelector('.fa-detail .fa-detail__msg');
        var confirmMsg = action === 'delete' ? 'Delete this fare alert? It stops watching and moves to your deleted alerts.'
          : (action === 'pause' ? 'Pause this fare alert? It stops checking until you resume.'
          : (action === 'resume' ? 'Resume watching this fare alert?' : null));
        if (confirmMsg && !window.confirm(confirmMsg)) return;
        var call = action === 'pause' ? Api.pauseFareAlert(ref)
          : action === 'resume' ? Api.resumeFareAlert(ref)
          : action === 'delete' ? Api.deleteFareAlert(ref) : null;
        if (!call) return;
        call.then(function () {
          toast('Done.');
          if (action === 'delete') showOverview(); else openDetail(ref);
        }).catch(function (err) {
          if (msg) { msg.textContent = errorMessage(err); msg.className = 'fa-detail__msg is-error'; }
          else toast(errorMessage(err));
        });
      }

      function submitEdit(form, ref) {
        var msg = form.querySelector('[data-fa-msg]');
        var fd = new FormData(form);
        var target = Number(fd.get('target_price'));
        if (!(target >= 1)) { if (msg) { msg.textContent = 'Enter a target price of at least 1.'; msg.className = 'fa-form__msg is-error'; } return; }
        var btn = form.querySelector('[data-fa="save-edit"]');
        if (btn) { if (btn.disabled) return; btn.disabled = true; }
        Api.editFareAlert(ref, { target_price_minor: Math.round(target * 100), flexible_dates: !!fd.get('flexible_dates') })
          .then(function () { toast('Updated.'); openDetail(ref); })
          .catch(function (err) { if (btn) btn.disabled = false; if (msg) { msg.textContent = errorMessage(err); msg.className = 'fa-form__msg is-error'; } });
      }

      root.addEventListener('click', function (ev) {
        var actionEl = ev.target.closest('[data-fa]');
        if (actionEl) {
          var act = actionEl.getAttribute('data-fa');
          if (act === 'create') { showCreate(); return; }
          if (act === 'back' || act === 'retry' || act === 'cancel-create') { showOverview(); return; }
          if (act === 'pause' || act === 'resume' || act === 'delete') { doAction(currentRef(), act); return; }
          if (act === 'edit') { var host = root.querySelector('.fa-actions'); if (host && !root.querySelector('.fa-editform')) host.insertAdjacentHTML('afterend', renderEditForm(_detailAlert)); actionEl.disabled = true; return; }
          if (act === 'cancel-edit') { var f = ev.target.closest('.fa-editform'); if (f) f.remove(); var eb = root.querySelector('[data-fa="edit"]'); if (eb) eb.disabled = false; return; }
          return;
        }
        var tab = ev.target.closest('[data-fa-tab]');
        if (tab) {
          var which = tab.getAttribute('data-fa-tab');
          root.querySelectorAll('[data-fa-tab]').forEach(function (t) { var on = t === tab; t.classList.toggle('is-on', on); t.setAttribute('aria-selected', on ? 'true' : 'false'); });
          root.querySelectorAll('[data-fa-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-fa-panel') !== which; });
          var panel = root.querySelector('[data-fa-panel="' + which + '"]');
          if (panel && !panel.innerHTML.trim()) loadPanel(currentRef(), which);
          return;
        }
        var openCard = ev.target.closest('.fa-card[data-fa-ref]');
        if (openCard) { openDetail(openCard.getAttribute('data-fa-ref')); }
      });

      root.addEventListener('keydown', function (ev) {
        if (ev.key !== 'Enter' && ev.key !== ' ') return;
        var card = ev.target.closest && ev.target.closest('.fa-card[data-fa-ref]');
        if (card) { ev.preventDefault(); openDetail(card.getAttribute('data-fa-ref')); }
      });

      root.addEventListener('submit', function (ev) {
        var form = ev.target;
        if (form.classList.contains('fa-form')) { ev.preventDefault(); submitCreate(form); }
        else if (form.classList.contains('fa-editform')) { ev.preventDefault(); submitEdit(form, currentRef()); }
      });

      root.addEventListener('change', function (ev) {
        var form = ev.target.closest('.fa-form'); if (!form) return;
        if (ev.target.name === 'journey_type') { var r = form.querySelector('[data-fa-return]'); if (r) r.hidden = ev.target.value !== 'round_trip'; }
        if (ev.target.name === 'children') { var c = form.querySelector('[data-fa-childages]'); if (c) c.hidden = Number(ev.target.value || 0) <= 0; }
      });

      showOverview();
    };

    document.addEventListener('DOMContentLoaded', function () {
      var root = document.getElementById('faRoot');
      if (root) exported.mount(root);
    });
    if (typeof window !== 'undefined') window.FareAlerts = exported;
  }

  return exported;
})();

if (typeof module !== 'undefined' && module.exports) module.exports = FareAlerts;
