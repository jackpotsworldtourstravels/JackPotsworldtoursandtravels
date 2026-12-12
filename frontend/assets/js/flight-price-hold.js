/* Phase 5 Product A — Internal Price Hold (customer component).

   Renders the "hold this price" offer and a customer's held prices from the
   backend `/api/customer/flights/price-lock` endpoints. Honest by construction:

     - It is always labelled "Internal Price Hold", NEVER "guaranteed fare lock".
     - When the product is unavailable (default, or demo-not-enabled) it renders
       the server's honest message, not a disabled-looking offer.
     - In demo mode it states plainly that no real payment is taken.
     - Every number shown (fee, held price, credit) comes from the server; the
       component invents no price and no saving.

   The render functions are PURE (data -> HTML) so a node test can feed them a
   mocked server response. `mount()` does the fetch, the actions and the wiring.
*/
const FlightPriceHold = (function () {
  'use strict';

  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  const LABEL = 'Internal Price Hold';

  // minor units (paise) -> "₹1,234"
  const money = (minor, cur) => {
    const n = Math.round(Number(minor || 0)) / 100;
    return (cur && cur !== 'INR' ? esc(cur) + ' ' : '₹') +
      n.toLocaleString('en-IN', { maximumFractionDigits: 0 });
  };

  const fmtWhen = iso => {
    if (!iso) return '';
    const d = new Date(iso);
    if (isNaN(d)) return esc(String(iso));
    return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
  };

  /* The offer, before the customer holds. `quote` is the server's quote body. */
  function renderOffer(quote) {
    if (!quote || !quote.available) {
      return '<div class="fph fph--off" role="note">'
        + '<span class="fph-ttl">' + esc(LABEL) + '</span>'
        + '<p class="fph-msg">' + esc((quote && quote.message) || (LABEL + ' is not currently available.')) + '</p>'
        + '</div>';
    }
    const demo = quote.mode === 'demo';
    const terms = Array.isArray(quote.terms) ? quote.terms : [];
    return '<div class="fph fph--offer">'
      + '<div class="fph-head">'
      + '<span class="fph-ttl">' + esc(LABEL) + '</span>'
      + (demo ? '<span class="fph-chip" title="No real payment is taken in demonstration mode.">Demo</span>' : '')
      + '</div>'
      + '<p class="fph-lead">Hold this fare for <b>' + esc(quote.duration_hours) + ' hours</b> for '
      + '<b>' + money(quote.fee_minor, quote.currency) + '</b>.</p>'
      + '<ul class="fph-terms">' + terms.map(t => '<li>' + esc(t) + '</li>').join('') + '</ul>'
      + (demo ? '<p class="fph-demo">Demonstration mode — no real payment is taken.</p>' : '')
      + '<button type="button" class="fph-btn" data-fph-hold>Hold this price — ' + money(quote.fee_minor, quote.currency) + '</button>'
      + '</div>';
  }

  /* A price-change banner shown after a re-check (revalidate). Honest: every
     number is the server's, and an unchanged fare says so plainly. */
  function renderRevalBanner(reval) {
    if (!reval) return '';
    const cur = reval.currency;
    if (reval.changed) {
      return '<div class="fph-reval fph-reval--changed" role="status">'
        + 'The fare changed since you held it: was <b>' + money(reval.held_price_minor, cur) + '</b>, '
        + 'now <b>' + money(reval.new_price_minor, cur) + '</b>. '
        + 'You will be asked to confirm the new amount before booking.'
        + '</div>';
    }
    return '<div class="fph-reval fph-reval--same" role="status">'
      + 'Re-checked — your held price of <b>' + money(reval.held_price_minor, cur) + '</b> still stands.'
      + '</div>';
  }

  /* One held price (a lock view from the server). `reval` (optional) is the
     result of a re-check, shown inline. */
  function renderHeld(lock, reval) {
    if (!lock) return '';
    const st = esc(lock.status);
    const expired = lock.expired || lock.status === 'expired';
    const route = esc(lock.from || '') + ' → ' + esc(lock.to || '');
    let foot = '';
    if (lock.status === 'held' && !expired) {
      foot = renderRevalBanner(reval)
        + '<div class="fph-actions">'
        + '<button type="button" class="fph-btn" data-fph-convert="' + esc(lock.lock_ref) + '">Book now</button>'
        + '<button type="button" class="fph-btn fph-btn--ghost" data-fph-revalidate="' + esc(lock.lock_ref) + '">Re-check price</button>'
        + '<button type="button" class="fph-btn fph-btn--ghost" data-fph-cancel="' + esc(lock.lock_ref) + '">Release hold</button>'
        + '</div>';
    } else if (lock.status === 'converted') {
      foot = '<p class="fph-note">Booked as ' + esc(lock.converted_booking_ref || '') + '. '
        + 'The ' + money(lock.credited_minor, lock.currency) + ' hold fee was credited toward it.</p>';
    } else if (expired) {
      foot = '<p class="fph-note">This hold has expired.</p>';
    } else if (lock.status === 'cancelled') {
      foot = '<p class="fph-note">Released.</p>';
    }
    return '<div class="fph-card" data-fph-ref="' + esc(lock.lock_ref) + '">'
      + '<div class="fph-card-top">'
      + '<span class="fph-route">' + route + '</span>'
      + '<span class="fph-state fph-state--' + st + (expired ? ' fph-state--expired' : '') + '">'
      + (expired && lock.status === 'held' ? 'expired' : st) + '</span>'
      + '</div>'
      + '<div class="fph-card-body">'
      + '<span class="fph-price">' + money(lock.locked_price_minor, lock.currency) + '</span>'
      + '<span class="fph-meta">held until ' + esc(fmtWhen(lock.expires_at)) + '</span>'
      + '</div>'
      + foot
      + '</div>';
  }

  function renderHeldList(locks) {
    // Each item is either a lock, or a [lock, reval] pair (reval = a re-check
    // result to show inline). Tolerates both so callers can pass either.
    const rows = (locks || []).map(item =>
      Array.isArray(item) ? renderHeld(item[0], item[1]) : renderHeld(item)
    ).join('');
    return '<div class="fph-list">'
      + '<h3 class="fph-list-ttl">' + esc(LABEL) + 's</h3>'
      + (rows || '<p class="fph-empty">You have no held prices.</p>')
      + '</div>';
  }

  // --- API (browser only) ---------------------------------------------------
  // The customer session token lives under auth.js's getCustomerAuth/
  // getCustomerSession (localStorage jwt_customer_*). Use that — a bare
  // window.getCustomerToken was never defined, so without this the calls went
  // out unauthenticated and the offer silently rendered nothing.
  function customerToken() {
    if (typeof window === 'undefined') return null;
    try {
      if (typeof window.getCustomerToken === 'function') return window.getCustomerToken();
      if (typeof window.getCustomerSession === 'function') {
        const s = window.getCustomerSession();
        if (s && s.access) return s.access;
      }
      if (typeof window.getCustomerAuth === 'function') {
        const a = window.getCustomerAuth();
        if (a && a.access) return a.access;
      }
    } catch (e) { /* no session */ }
    return null;
  }

  function api(path, opts) {
    const w = (typeof window !== 'undefined') ? window : {};
    const base = w.CUSTOMER_API_BASE || w.API_BASE || '';
    const headers = { 'Content-Type': 'application/json' };
    const tok = customerToken();
    if (tok) headers['Authorization'] = 'Bearer ' + tok;
    return fetch(base + '/api/customer/flights/price-lock' + path, Object.assign({ headers }, opts))
      .then(r => r.json().then(b => ({ ok: r.ok, status: r.status, body: b })));
  }

  function revalidate(ref) {
    return api('/' + encodeURIComponent(ref) + '/revalidate', { method: 'POST' })
      .then(res => (res.ok ? res.body : null));
  }

  function cancel(ref) {
    return api('/' + encodeURIComponent(ref) + '/cancel',
      { method: 'POST', body: JSON.stringify({ reason: 'customer_released' }) })
      .then(res => (res.ok ? res.body : null));
  }

  /* Starting a booking from a held price needs the normal passenger/payment
     step, so the component hands conversion back to the host (`opts.onConvert`)
     or routes to a host-supplied booking URL (`opts.bookHref`). It NEVER claims
     to have booked when it has not. A re-check always runs first so the customer
     sees the current fare (and is told when it changed) before continuing. */
  function startConvert(ref, context, opts, onReval) {
    return revalidate(ref).then(reval => {
      if (typeof onReval === 'function') onReval(reval);
      const confirmPriceChange = !!(reval && reval.changed);
      if (typeof opts.onConvert === 'function') {
        opts.onConvert(ref, { reval: reval, confirmPriceChange: confirmPriceChange });
      } else if (typeof opts.bookHref === 'function' && typeof window !== 'undefined') {
        window.location.href = opts.bookHref(ref, context, reval);
      }
      return reval;
    });
  }

  function mount(host, context, opts) {
    if (!host) return null;
    opts = opts || {};
    const paint = html => { host.innerHTML = html; };
    let current = null;   // the held lock currently shown, so a re-check can re-render it

    // On a live results page we render NOTHING when the product is unavailable,
    // so a disabled product never clutters the page. The demo page calls
    // renderOffer() directly to show the unavailable state on purpose.
    api('/quote', { method: 'POST', body: JSON.stringify(context || {}) })
      .then(res => {
        if (!res.ok || !res.body || !res.body.available) { paint(''); return; }
        paint(renderOffer(res.body));
      })
      .catch(() => paint(''));

    const onClick = ev => {
      const hold = ev.target.closest('[data-fph-hold]');
      const conv = ev.target.closest('[data-fph-convert]');
      const reva = ev.target.closest('[data-fph-revalidate]');
      const canc = ev.target.closest('[data-fph-cancel]');
      if (hold) {
        hold.disabled = true;
        api('', { method: 'POST', body: JSON.stringify(context || {}) }).then(res => {
          if (res.ok) {
            current = res.body;
            paint(renderHeld(current));
            if (typeof opts.onHeld === 'function') opts.onHeld(res.body);
          } else {
            hold.disabled = false;
          }
        });
      } else if (reva) {
        revalidate(reva.getAttribute('data-fph-revalidate'))
          .then(reval => { if (current) paint(renderHeld(current, reval)); });
      } else if (conv) {
        startConvert(conv.getAttribute('data-fph-convert'), context, opts,
          reval => { if (current && reval && reval.changed) paint(renderHeld(current, reval)); });
      } else if (canc) {
        cancel(canc.getAttribute('data-fph-cancel'))
          .then(body => { if (body) { current = body; paint(renderHeld(body)); } });
      }
    };
    if (host.__fphClick) host.removeEventListener('click', host.__fphClick);
    host.__fphClick = onClick;
    host.addEventListener('click', onClick);
    return { refresh: () => mount(host, context, opts) };
  }

  /* The "Held prices" list in My Trips. Unlike the one-shot offer, this is a
     list of the customer's holds, each with a working Re-check / Book now /
     Release. A re-check's result is held per-ref and shown inline. */
  function mountList(host, opts) {
    if (!host) return;
    opts = opts || {};
    let locks = [];
    const revalByRef = {};
    const paint = () => {
      host.innerHTML = renderHeldList(locks.map(l => [l, revalByRef[l.lock_ref]]));
    };
    const reload = () => api('', { method: 'GET' })
      .then(res => {
        locks = (res.ok && res.body ? res.body.locks : []);
        paint();
        if (typeof opts.onLoad === 'function') opts.onLoad(locks);
      })
      .catch(() => { locks = []; paint(); if (typeof opts.onLoad === 'function') opts.onLoad(locks); });

    if (!host.__fphListClick) {
      host.__fphListClick = ev => {
        const conv = ev.target.closest('[data-fph-convert]');
        const reva = ev.target.closest('[data-fph-revalidate]');
        const canc = ev.target.closest('[data-fph-cancel]');
        if (reva) {
          const ref = reva.getAttribute('data-fph-revalidate');
          revalidate(ref).then(reval => { if (reval) { revalByRef[ref] = reval; paint(); } });
        } else if (conv) {
          const ref = conv.getAttribute('data-fph-convert');
          startConvert(ref, opts.context || {}, opts,
            reval => { if (reval) { revalByRef[ref] = reval; paint(); } });
        } else if (canc) {
          cancel(canc.getAttribute('data-fph-cancel')).then(() => reload());
        }
      };
      host.addEventListener('click', host.__fphListClick);
    }
    reload();
  }

  return {
    LABEL, renderOffer, renderHeld, renderHeldList, renderRevalBanner,
    mount, mountList, revalidate, cancel,
    _money: money, _fmtWhen: fmtWhen,
  };
})();

if (typeof module !== 'undefined' && module.exports) module.exports = FlightPriceHold;
if (typeof window !== 'undefined') window.FlightPriceHold = FlightPriceHold;
