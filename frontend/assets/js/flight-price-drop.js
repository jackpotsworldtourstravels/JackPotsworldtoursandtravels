'use strict';
/* ===========================================================================
   flight-price-drop.js — Price Drop Protection customer UI.
   ===========================================================================
   IIFE module matching the FlightPriceHold pattern. Pure render functions
   + mount helpers. The module never promises a guaranteed fare reduction;
   it shows what the server reports and nothing else.

   CSS prefix: fpd-*   (see flight-price-drop.css)
   API base:   /api/customer/price-drop-protections
   Auth:       same customerToken() chain as FlightPriceHold
   =========================================================================== */

const FlightPriceDrop = (function () {

  /* --- helpers (same as FlightPriceHold) --- */
  const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  function money(minor, cur) {
    if (minor == null) return '—';
    const n = Number(minor) / 100;
    const sym = (cur === 'USD') ? '$' : '₹';
    return sym + n.toLocaleString('en-IN', { maximumFractionDigits: 0 });
  }

  function fmtWhen(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d)) return esc(iso);
    return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })
      + ' ' + d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false });
  }

  function fmtDate(iso) {
    if (!iso) return '—';
    const d = new Date(iso.length > 10 ? iso : iso + 'T00:00:00');
    return isNaN(d) ? esc(iso)
      : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  function customerToken() {
    try {
      if (typeof getCustomerToken === 'function') { var t = getCustomerToken(); if (t) return t; }
      if (typeof getCustomerSession === 'function') { var s = getCustomerSession(); if (s && s.access) return s.access; }
      if (typeof getCustomerAuth === 'function') { var a = getCustomerAuth(); if (a && a.access) return a.access; }
    } catch (e) { /* auth unavailable */ }
    return null;
  }

  function api(path, opts) {
    opts = opts || {};
    var base = (typeof window !== 'undefined' && (window.CUSTOMER_API_BASE || window.API_BASE)) || '';
    var url = base + '/api/customer/price-drop-protections' + (path || '');
    var headers = { 'Content-Type': 'application/json' };
    var token = customerToken();
    if (token) headers['Authorization'] = 'Bearer ' + token;
    return fetch(url, Object.assign({ headers: headers }, opts)).then(function (r) {
      if (!r.ok) return r.json().catch(function () { return { detail: r.statusText }; }).then(function (j) {
        var err = new Error(j.detail || j.message || r.statusText);
        err.status = r.status;
        err.body = j;
        throw err;
      });
      if (r.status === 204) return null;
      return r.json();
    });
  }

  /* --- status labels and tones --- */
  var STATUS_LABEL = {
    active: 'Active', pending: 'Pending', expired: 'Expired',
    cancelled: 'Cancelled', claimed: 'Claimed',
  };
  var STATUS_TONE = {
    active: 'active', pending: 'pending', expired: 'expired',
    cancelled: 'cancelled', claimed: 'claimed',
  };

  /* ===================================================================
     RENDER: Offer card — shown on booking confirmation or My Trips
     =================================================================== */
  function renderOffer(quote) {
    if (!quote || !quote.available) {
      var msg = (quote && quote.message) || 'Price Drop Protection is not currently available.';
      return '<div class="fpd fpd--off"><p class="fpd-msg">' + esc(msg) + '</p></div>';
    }

    var demo = quote.mode === 'demo'
      ? '<span class="fpd-chip">Demo</span>' : '';
    var termsHtml = '';
    if (quote.terms && quote.terms.length) {
      termsHtml = '<ol class="fpd-terms">' +
        quote.terms.map(function (t) { return '<li>' + esc(t) + '</li>'; }).join('') +
        '</ol>';
    }

    return '<div class="fpd">' +
      '<div class="fpd-head">' +
        '<span class="fpd-ttl">' + esc(quote.label || 'Price Drop Protection') + '</span>' +
        demo +
      '</div>' +
      '<p class="fpd-lead">If the fare drops after you book, we pay the difference — up to ' +
        esc(money(quote.max_benefit_minor, quote.currency)) + '.</p>' +
      termsHtml +
      (quote.mode === 'demo'
        ? '<p class="fpd-demo">This is an internal demo. No real payment is taken and no live fare is monitored.</p>'
        : '') +
      '<div class="fpd-actions">' +
        '<button class="fpd-btn" data-fpd-purchase>' +
          'Protect for ' + esc(money(quote.fee_minor, quote.currency)) +
        '</button>' +
      '</div>' +
    '</div>';
  }

  /* ===================================================================
     RENDER: Protection card — shows current protection status
     =================================================================== */
  function renderProtection(prot) {
    if (!prot) return '';
    var st = prot.status || 'active';
    var tone = STATUS_TONE[st] || 'pending';
    var label = STATUS_LABEL[st] || st;
    var demo = prot.mode === 'demo' ? '<span class="fpd-chip">Demo</span>' : '';

    var body = '';
    if (st === 'active') {
      body = '<div class="fpd-card-body">' +
        '<span class="fpd-price">' + esc(money(prot.max_benefit_minor, prot.currency)) + '</span>' +
        '<span class="fpd-meta">max benefit · ' + esc(prot.monitoring_hours || 72) + 'h monitoring</span>' +
      '</div>' +
      '<p class="fpd-meta">Expires ' + esc(fmtWhen(prot.expires_at)) + '</p>' +
      '<div class="fpd-actions">' +
        '<button class="fpd-btn fpd-btn--ghost" data-fpd-cancel="' + esc(prot.protection_ref) + '">Cancel Protection</button>' +
      '</div>';
    } else if (st === 'claimed') {
      body = '<div class="fpd-card-body">' +
        '<span class="fpd-price">' + esc(money(prot.max_benefit_minor, prot.currency)) + '</span>' +
        '<span class="fpd-meta">max benefit</span>' +
      '</div>' +
      '<p class="fpd-note">A price drop was detected. Check your claims for details.</p>';
    } else if (st === 'expired') {
      body = '<p class="fpd-note">Monitoring ended ' + esc(fmtWhen(prot.expires_at)) +
        '. No qualifying drop was found.</p>';
    } else if (st === 'cancelled') {
      body = '<p class="fpd-note">This protection was cancelled.</p>';
    } else {
      body = '<p class="fpd-note">Status: ' + esc(label) + '</p>';
    }

    return '<div class="fpd-card">' +
      '<div class="fpd-card-top">' +
        '<span class="fpd-route">' + esc(prot.booking_ref) + '</span>' +
        demo +
        '<span class="fpd-state fpd-state--' + esc(tone) + '">' + esc(label) + '</span>' +
      '</div>' +
      body +
    '</div>';
  }

  /* ===================================================================
     RENDER: Protection list (My Trips section)
     =================================================================== */
  function renderProtectionList(prots) {
    if (!prots || !prots.length) {
      return '<div class="fpd-list"><p class="fpd-empty">No protections yet.</p></div>';
    }
    return '<div class="fpd-list">' +
      '<h3 class="fpd-list-ttl">Price Drop Protections</h3>' +
      prots.map(renderProtection).join('') +
    '</div>';
  }

  /* ===================================================================
     RENDER: Claim card — customer-facing claim status
     =================================================================== */
  var CLAIM_LABEL = {
    detected: 'Detected', confirmed: 'Confirmed', demo_confirmed: 'Demo Confirmed',
    pending_review: 'Under Review', approved: 'Approved',
    benefit_pending: 'Benefit Pending', benefit_processing: 'Processing',
    benefit_paid: 'Paid', rejected: 'Rejected', expired: 'Expired',
  };
  var CLAIM_TONE = {
    detected: 'pending', confirmed: 'active', demo_confirmed: 'pending',
    pending_review: 'pending', approved: 'active',
    benefit_pending: 'pending', benefit_processing: 'pending',
    benefit_paid: 'paid', rejected: 'cancelled', expired: 'expired',
  };

  function renderClaim(claim) {
    if (!claim) return '';
    var st = claim.status || 'detected';
    var tone = CLAIM_TONE[st] || 'pending';
    var label = CLAIM_LABEL[st] || st;

    var benefitLine = '';
    if (claim.benefit_minor != null && claim.benefit_minor > 0) {
      benefitLine = '<div class="fpd-card-body">' +
        '<span class="fpd-price">' + esc(money(claim.benefit_minor, claim.currency)) + '</span>' +
        '<span class="fpd-meta">benefit amount</span>' +
      '</div>';
    }
    if (claim.drop_amount_minor != null && claim.drop_amount_minor > 0) {
      benefitLine += '<p class="fpd-meta">Fare drop: ' +
        esc(money(claim.drop_amount_minor, claim.currency)) + '</p>';
    }

    var historyHtml = '';
    if (claim.refund_history && claim.refund_history.length) {
      historyHtml = '<div class="fpd-history">' +
        '<h4 class="fpd-history-ttl">Refund History</h4>' +
        claim.refund_history.map(function (a) {
          return '<div class="fpd-history-row">' +
            '<span class="fpd-history-num">#' + esc(a.attempt_number) + '</span>' +
            '<span class="fpd-state fpd-state--' + esc(CLAIM_TONE[a.status] || 'pending') + '">' +
              esc(CLAIM_LABEL[a.status] || a.status) + '</span>' +
            '<span class="fpd-meta">' + esc(money(a.amount_minor, claim.currency)) + '</span>' +
            '<span class="fpd-meta">' + esc(fmtDate(a.created_at)) + '</span>' +
          '</div>';
        }).join('') +
      '</div>';
    }

    var paidNote = '';
    if (st === 'benefit_paid') {
      paidNote = '<p class="fpd-note fpd-note--ok">Benefit paid — confirmed by provider.</p>';
    } else if (st === 'rejected') {
      paidNote = '<p class="fpd-note fpd-note--warn">Claim rejected' +
        (claim.rejection_reason ? ': ' + esc(claim.rejection_reason) : '') + '.</p>';
    } else if (st === 'demo_confirmed') {
      paidNote = '<p class="fpd-demo">Demo claim — no real benefit is paid.</p>';
    }

    return '<div class="fpd-card">' +
      '<div class="fpd-card-top">' +
        '<span class="fpd-route">' + esc(claim.claim_ref) + '</span>' +
        '<span class="fpd-state fpd-state--' + esc(tone) + '">' + esc(label) + '</span>' +
      '</div>' +
      benefitLine +
      paidNote +
      historyHtml +
    '</div>';
  }

  function renderClaimList(claims) {
    if (!claims || !claims.length) {
      return '<div class="fpd-list"><p class="fpd-empty">No claims yet.</p></div>';
    }
    return '<div class="fpd-list">' +
      '<h3 class="fpd-list-ttl">Price Drop Claims</h3>' +
      claims.map(renderClaim).join('') +
    '</div>';
  }

  /* ===================================================================
     MOUNT: Offer — attaches to a host element on booking confirmation
     =================================================================== */
  function mount(host, context, opts) {
    opts = opts || {};
    var bookingRef = context && context.bookingRef;
    if (!host || !bookingRef) return;

    host.innerHTML = '<div class="fpd fpd--loading"><p class="fpd-msg">Checking availability…</p></div>';

    var token = customerToken();
    if (!token) {
      host.innerHTML = '';
      return;
    }

    Promise.all([
      api('/eligibility?booking_ref=' + encodeURIComponent(bookingRef)),
      api('/quote'),
      api('/terms'),
    ]).then(function (results) {
      var elig = results[0];
      var quoteData = results[1];
      var termsData = results[2];

      if (!elig || !elig.eligible) {
        if (opts.hideWhenUnavailable) { host.innerHTML = ''; return; }
        host.innerHTML = renderOffer({
          available: false,
          message: (elig && elig.reason) || 'Price Drop Protection is not available for this booking.',
        });
        return;
      }

      host.innerHTML = renderOffer({
        available: true,
        mode: quoteData.mode,
        label: 'Price Drop Protection',
        fee_minor: quoteData.purchase_fee_minor,
        currency: quoteData.currency,
        max_benefit_minor: quoteData.max_benefit_minor,
        monitoring_hours: quoteData.monitoring_window_hours,
        terms: termsData.terms,
      });

      host.addEventListener('click', function handler(e) {
        var btn = e.target.closest('[data-fpd-purchase]');
        if (!btn) return;
        btn.disabled = true;
        btn.textContent = 'Purchasing…';
        api('', {
          method: 'POST',
          body: JSON.stringify({ booking_ref: bookingRef }),
        }).then(function (prot) {
          host.innerHTML = renderProtection(prot);
          _bindCancel(host);
          if (opts.onPurchase) opts.onPurchase(prot);
        }).catch(function (err) {
          btn.disabled = false;
          btn.textContent = 'Protect for ' + money(quoteData.purchase_fee_minor, quoteData.currency);
          if (opts.onError) opts.onError(err);
        });
      });
    }).catch(function () {
      if (opts.hideWhenUnavailable) { host.innerHTML = ''; return; }
      host.innerHTML = renderOffer({ available: false, message: 'Could not check availability.' });
    });
  }

  /* ===================================================================
     MOUNT: Protection list (My Trips)
     =================================================================== */
  function mountList(host, opts) {
    opts = opts || {};
    if (!host) return;

    var token = customerToken();
    if (!token) { host.innerHTML = ''; return; }

    host.innerHTML = '<div class="fpd fpd--loading"><p class="fpd-msg">Loading protections…</p></div>';

    api('').then(function (data) {
      var items = (data && data.items) || [];
      host.innerHTML = renderProtectionList(items);
      _bindCancel(host);
    }).catch(function () {
      host.innerHTML = '<div class="fpd-list"><p class="fpd-empty">Could not load protections.</p></div>';
    });
  }

  /* ===================================================================
     MOUNT: Claim list (customer claim history)
     =================================================================== */
  function mountClaims(host, opts) {
    opts = opts || {};
    if (!host) return;

    var token = customerToken();
    if (!token) { host.innerHTML = ''; return; }

    host.innerHTML = '<div class="fpd fpd--loading"><p class="fpd-msg">Loading claims…</p></div>';

    var base = (typeof window !== 'undefined' && (window.CUSTOMER_API_BASE || window.API_BASE)) || '';
    var url = base + '/api/customer/price-drop-claims';
    var headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = 'Bearer ' + token;

    fetch(url, { headers: headers }).then(function (r) {
      if (!r.ok) throw new Error(r.statusText);
      return r.json();
    }).then(function (data) {
      var items = (data && data.items) || [];
      host.innerHTML = renderClaimList(items);
    }).catch(function () {
      host.innerHTML = '<div class="fpd-list"><p class="fpd-empty">Could not load claims.</p></div>';
    });
  }

  /* --- internal: bind cancel buttons inside a container --- */
  function _bindCancel(container) {
    container.querySelectorAll('[data-fpd-cancel]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var ref = btn.dataset.fpdCancel;
        if (!ref) return;
        btn.disabled = true;
        btn.textContent = 'Cancelling…';
        api('/' + encodeURIComponent(ref) + '/cancel', { method: 'POST' })
          .then(function (prot) {
            var card = btn.closest('.fpd-card');
            if (card) card.outerHTML = renderProtection(prot);
          })
          .catch(function () {
            btn.disabled = false;
            btn.textContent = 'Cancel Protection';
          });
      });
    });
  }

  /* --- public API --- */
  var mod = {
    renderOffer: renderOffer,
    renderProtection: renderProtection,
    renderProtectionList: renderProtectionList,
    renderClaim: renderClaim,
    renderClaimList: renderClaimList,
    mount: mount,
    mountList: mountList,
    mountClaims: mountClaims,
    // test-only helpers (prefixed with _ to signal internal)
    _esc: esc,
    _money: money,
    _fmtWhen: fmtWhen,
    _STATUS_TONE: STATUS_TONE,
    _CLAIM_TONE: CLAIM_TONE,
    _CLAIM_LABEL: CLAIM_LABEL,
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = mod;
  if (typeof window !== 'undefined') window.FlightPriceDrop = mod;
  return mod;
})();
