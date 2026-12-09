/* Admin — Price Drop Claims Panel
   ==================================================================
   Lists all price-drop claims, shows detail with evidence and refund
   attempts, and provides controls for the maker-checker workflow:

     submit-review (maker) -> approve (checker) -> payout (maker)
                           \-> reject

   Follows the same conventions as admin-b2c-refunds.js: pure render
   functions, paged list, detail drawer, server-enforced permissions.

   Loaded after admin.js — reuses API_BASE, authHeaders, escapeHtml,
   fmtDateTime, rowsSkeleton, renderPagination, PAGE_SIZE, moneyStr. */

const PDC_TABS = [
  ['', 'All'],
  ['detected', 'Detected'],
  ['confirmed', 'Confirmed'],
  ['pending_review', 'Under review'],
  ['approved', 'Approved'],
  ['benefit_pending', 'Benefit pending'],
  ['benefit_paid', 'Paid'],
  ['rejected', 'Rejected'],
  ['expired', 'Expired'],
];

const PDC_TONE = {
  detected: 'pending', confirmed: 'active', demo_confirmed: 'demo',
  pending_review: 'pending', approved: 'active',
  benefit_pending: 'pending', benefit_processing: 'pending',
  benefit_paid: 'refunded', rejected: 'cancelled', expired: 'cancelled',
};
const PDC_LABEL = {
  detected: 'Detected', confirmed: 'Confirmed', demo_confirmed: 'Demo',
  pending_review: 'Under review', approved: 'Approved',
  benefit_pending: 'Benefit pending', benefit_processing: 'Processing',
  benefit_paid: 'Benefit paid', rejected: 'Rejected', expired: 'Expired',
};

const pdcState = { status: '', search: '', page: 1 };
let pdcWired = false;

function pdcPill(status) {
  return '<span class="badge ' + (PDC_TONE[status] || 'pending') + '">'
    + escapeHtml(PDC_LABEL[status] || status) + '</span>';
}

function pdcDate(v) {
  if (!v) return '\u2014';
  try {
    return new Date(v).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  } catch (e) { return escapeHtml(v); }
}

/* ---------------------------------------------------------------- pure renderers */

function pdcRowHtml(c) {
  return '<tr class="pdc-row" data-pdc-ref="' + escapeHtml(c.claim_ref) + '">'
    + '<td>' + escapeHtml(c.claim_ref) + '</td>'
    + '<td>' + escapeHtml(c.protection_ref || '\u2014') + '</td>'
    + '<td class="num">' + escapeHtml(c.customer_id) + '</td>'
    + '<td>' + pdcPill(c.status) + '</td>'
    + '<td class="num">' + moneyStr(c.benefit_minor) + '</td>'
    + '<td class="num">' + moneyStr(c.drop_amount_minor) + '</td>'
    + '<td>' + pdcDate(c.created_at) + '</td>'
    + '</tr>';
}

function pdcListHtml(items) {
  return '<table class="data-table"><thead><tr>'
    + '<th>Claim</th><th>Protection</th><th>Customer</th>'
    + '<th>Status</th><th>Benefit</th><th>Drop</th><th>Created</th>'
    + '</tr></thead><tbody>'
    + (items.length ? items.map(pdcRowHtml).join('') : '<tr><td colspan="7" class="empty">No claims found.</td></tr>')
    + '</tbody></table>';
}

function pdcDetailHtml(d) {
  if (!d) return '';
  var html = '<div class="pdc-detail">'
    + '<div class="pdc-detail-head">'
    +   '<h3>' + escapeHtml(d.claim_ref) + '</h3>'
    +   pdcPill(d.status)
    + '</div>'
    + '<dl class="pdc-detail-dl">'
    +   '<div><dt>Protection</dt><dd>' + escapeHtml(d.protection_ref || '\u2014') + '</dd></div>'
    +   '<div><dt>Customer</dt><dd>' + escapeHtml(d.customer_id) + '</dd></div>'
    +   '<div><dt>Benefit</dt><dd>' + moneyStr(d.benefit_minor) + '</dd></div>'
    +   '<div><dt>Drop amount</dt><dd>' + moneyStr(d.drop_amount_minor) + '</dd></div>'
    +   '<div><dt>Detected fare</dt><dd>' + moneyStr(d.detected_fare_minor) + '</dd></div>'
    +   '<div><dt>Created</dt><dd>' + pdcDate(d.created_at) + '</dd></div>'
    + '</dl>';

  // Evidence
  if (d.comparison_evidence) {
    html += '<div class="pdc-evidence">'
      + '<h4>Comparison evidence</h4>'
      + '<pre class="pdc-pre">' + escapeHtml(JSON.stringify(d.comparison_evidence, null, 2)) + '</pre>'
      + '</div>';
  }

  // Refund attempts
  if (d.refund_attempts && d.refund_attempts.length) {
    html += '<div class="pdc-attempts">'
      + '<h4>Refund attempts</h4>'
      + '<table class="data-table"><thead><tr>'
      + '<th>#</th><th>Status</th><th>Amount</th><th>Provider</th><th>Created</th>'
      + '</tr></thead><tbody>'
      + d.refund_attempts.map(function (a) {
          return '<tr>'
            + '<td>' + escapeHtml(a.attempt_number) + '</td>'
            + '<td><span class="badge ' + (a.status === 'succeeded' ? 'refunded' : 'pending') + '">' + escapeHtml(a.status) + '</span></td>'
            + '<td class="num">' + moneyStr(a.amount_minor) + '</td>'
            + '<td>' + escapeHtml(a.provider || '\u2014') + '</td>'
            + '<td>' + pdcDate(a.created_at) + '</td>'
            + '</tr>';
        }).join('')
      + '</tbody></table></div>';
  }

  // Action buttons — shown conditionally based on status
  html += '<div class="pdc-actions">';
  if (d.status === 'detected' || d.status === 'confirmed') {
    html += '<button type="button" class="ds-btn ds-btn--primary ds-btn--sm" data-pdc-action="submit-review"'
      + ' data-pdc-ref="' + escapeHtml(d.claim_ref) + '">Submit for review</button>';
  }
  if (d.status === 'pending_review') {
    html += '<button type="button" class="ds-btn ds-btn--primary ds-btn--sm" data-pdc-action="approve"'
      + ' data-pdc-ref="' + escapeHtml(d.claim_ref) + '">Approve</button>'
      + '<button type="button" class="ds-btn ds-btn--danger ds-btn--sm" data-pdc-action="reject"'
      + ' data-pdc-ref="' + escapeHtml(d.claim_ref) + '">Reject</button>';
  }
  if (d.status === 'approved') {
    html += '<button type="button" class="ds-btn ds-btn--primary ds-btn--sm" data-pdc-action="payout"'
      + ' data-pdc-ref="' + escapeHtml(d.claim_ref) + '">Initiate payout</button>';
  }
  html += '</div></div>';
  return html;
}

/* ---------------------------------------------------------------- wiring */

function pdcLoad() {
  var host = document.getElementById('pdcList');
  if (!host) return;
  host.innerHTML = rowsSkeleton(7);
  var qs = '?page=' + pdcState.page + '&page_size=' + PAGE_SIZE;
  if (pdcState.status) qs += '&status=' + encodeURIComponent(pdcState.status);
  fetch(API_BASE + '/api/admin/price-drop-claims' + qs, { headers: authHeaders() })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      host.innerHTML = pdcListHtml(data.items || []);
      var pag = document.getElementById('pdcPag');
      if (pag) pag.innerHTML = renderPagination(data.page, data.total, PAGE_SIZE, 'pdcPage');
    })
    .catch(function () { host.innerHTML = '<p class="msg error">Failed to load claims.</p>'; });
}

function pdcShowDetail(ref) {
  var drawer = document.getElementById('pdcDrawer');
  if (!drawer) return;
  drawer.innerHTML = '<p class="loading">Loading\u2026</p>';
  drawer.classList.add('is-open');
  fetch(API_BASE + '/api/admin/price-drop-claims/' + encodeURIComponent(ref), { headers: authHeaders() })
    .then(function (r) { return r.json(); })
    .then(function (d) { drawer.innerHTML = pdcDetailHtml(d); })
    .catch(function () { drawer.innerHTML = '<p class="msg error">Failed to load claim detail.</p>'; });
}

function pdcAction(action, ref) {
  var url = API_BASE + '/api/admin/price-drop-claims/' + encodeURIComponent(ref) + '/' + action;
  var opts = { method: 'POST', headers: authHeaders() };
  if (action === 'reject') {
    var reason = prompt('Rejection reason:');
    if (!reason) return;
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify({ reason: reason });
  }
  fetch(url, opts)
    .then(function (r) { return r.json().then(function (b) { return { ok: r.ok, body: b }; }); })
    .then(function (res) {
      if (res.ok) {
        pdcShowDetail(ref);
        pdcLoad();
      } else {
        var msg = (res.body && res.body.detail)
          ? (typeof res.body.detail === 'string' ? res.body.detail : res.body.detail.message || JSON.stringify(res.body.detail))
          : 'Action failed.';
        alert(msg);
      }
    })
    .catch(function () { alert('Network error.'); });
}

function pdcWire() {
  if (pdcWired) return;
  pdcWired = true;

  // Tab clicks
  var tabs = document.getElementById('pdcTabs');
  if (tabs) {
    tabs.innerHTML = PDC_TABS.map(function (t) {
      return '<button type="button" class="tab-btn' + (t[0] === pdcState.status ? ' is-active' : '')
        + '" data-pdc-tab="' + escapeHtml(t[0]) + '">' + escapeHtml(t[1]) + '</button>';
    }).join('');
    tabs.addEventListener('click', function (ev) {
      var btn = ev.target.closest('[data-pdc-tab]');
      if (!btn) return;
      pdcState.status = btn.getAttribute('data-pdc-tab');
      pdcState.page = 1;
      tabs.querySelectorAll('.tab-btn').forEach(function (b) { b.classList.remove('is-active'); });
      btn.classList.add('is-active');
      pdcLoad();
    });
  }

  // Row clicks for detail
  document.addEventListener('click', function (ev) {
    var row = ev.target.closest('.pdc-row');
    if (row) pdcShowDetail(row.getAttribute('data-pdc-ref'));

    var actionBtn = ev.target.closest('[data-pdc-action]');
    if (actionBtn) {
      pdcAction(actionBtn.getAttribute('data-pdc-action'), actionBtn.getAttribute('data-pdc-ref'));
    }

    var closeBtn = ev.target.closest('[data-pdc-close]');
    if (closeBtn) {
      var drawer = document.getElementById('pdcDrawer');
      if (drawer) drawer.classList.remove('is-open');
    }
  });

  // Pagination
  window.pdcPage = function (p) { pdcState.page = p; pdcLoad(); };

  pdcLoad();
}


/* ================================================================
   PROTECTION OVERVIEW — admin view of all purchased protections.
   Tabs by purchase_status, paged table. No write actions; the
   protection lifecycle is customer-driven.
   ================================================================ */

var PROT_TABS = [
  ['', 'All'], ['active', 'Active'], ['expired', 'Expired'],
  ['cancelled', 'Cancelled'], ['claimed', 'Claimed'],
];
var PROT_TONE = {
  pending: 'pending', active: 'active', expired: 'cancelled',
  cancelled: 'cancelled', claimed: 'refunded',
};

var protState = { status: '', page: 1 };
var protWired = false;

function protRowHtml(p) {
  var label = p.purchase_status ? p.purchase_status.charAt(0).toUpperCase() + p.purchase_status.slice(1) : '';
  return '<tr>'
    + '<td>' + escapeHtml(p.protection_ref) + '</td>'
    + '<td>' + escapeHtml(p.booking_ref || '—') + '</td>'
    + '<td class="num">' + escapeHtml(p.customer_id) + '</td>'
    + '<td><span class="badge ' + (PROT_TONE[p.purchase_status] || 'pending') + '">' + escapeHtml(label) + '</span></td>'
    + '<td>' + escapeHtml(p.purchase_mode || '—') + '</td>'
    + '<td class="num">' + moneyStr(p.purchase_fee_minor) + '</td>'
    + '<td>' + pdcDate(p.created_at) + '</td>'
    + '</tr>';
}

function protListHtml(items) {
  return '<table class="data-table"><thead><tr>'
    + '<th>Protection</th><th>Booking</th><th>Customer</th>'
    + '<th>Status</th><th>Mode</th><th>Fee</th><th>Created</th>'
    + '</tr></thead><tbody>'
    + (items.length ? items.map(protRowHtml).join('') : '<tr><td colspan="7" class="empty">No protections found.</td></tr>')
    + '</tbody></table>';
}

function protLoad() {
  var host = document.getElementById('protList');
  if (!host) return;
  host.innerHTML = rowsSkeleton(7);
  var qs = '?page=' + protState.page + '&page_size=' + PAGE_SIZE;
  if (protState.status) qs += '&status=' + encodeURIComponent(protState.status);
  fetch(API_BASE + '/api/admin/flight-products/price-drop/protections' + qs, { headers: authHeaders() })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      host.innerHTML = protListHtml(data.items || []);
      var pag = document.getElementById('protPag');
      if (pag) pag.innerHTML = renderPagination(data.page, data.total, PAGE_SIZE, 'protPage');
    })
    .catch(function () { host.innerHTML = '<p class="msg error">Failed to load protections.</p>'; });
}

function protWire() {
  if (protWired) return;
  protWired = true;

  var tabs = document.getElementById('protTabs');
  if (tabs) {
    tabs.innerHTML = PROT_TABS.map(function (t) {
      return '<button type="button" class="tab-btn' + (t[0] === protState.status ? ' is-active' : '')
        + '" data-prot-tab="' + escapeHtml(t[0]) + '">' + escapeHtml(t[1]) + '</button>';
    }).join('');
    tabs.addEventListener('click', function (ev) {
      var btn = ev.target.closest('[data-prot-tab]');
      if (!btn) return;
      protState.status = btn.getAttribute('data-prot-tab');
      protState.page = 1;
      tabs.querySelectorAll('.tab-btn').forEach(function (b) { b.classList.remove('is-active'); });
      btn.classList.add('is-active');
      protLoad();
    });
  }

  window.protPage = function (p) { protState.page = p; protLoad(); };
  protLoad();
}


if (typeof module !== 'undefined' && module.exports) {
  module.exports = { pdcRowHtml: pdcRowHtml, pdcListHtml: pdcListHtml, pdcDetailHtml: pdcDetailHtml, pdcPill: pdcPill, protRowHtml: protRowHtml, protListHtml: protListHtml };
}
