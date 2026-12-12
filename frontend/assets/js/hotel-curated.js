/* Curated For You (Demo Enhancement Pack, Feature 4).
 *
 * Renders the themed collections from GET /api/customer/hotels/curated into
 * #curatedRoot. Every collection shows the exact DEMO recommendation rule it used
 * (the API's `logic`), and the page carries a clear "demo recommendations" note —
 * these are suggestions over a stand-in catalogue, never a booking or price claim.
 * Cards link into the existing hotel detail view (hotels.html?hotel=<id>), so this
 * page adds a discovery surface without touching the results/booking flow. */
(function () {
  'use strict';

  var esc = (typeof escapeHtml === 'function')
    ? escapeHtml
    : function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };

  function apiBase() { return (typeof API_BASE === 'string') ? API_BASE : ''; }

  function rupees(n) {
    var v = Number(n || 0);
    try { return '₹' + v.toLocaleString('en-IN'); } catch (e) { return '₹' + v; }
  }

  function stars(n) {
    var s = Math.max(0, Math.min(5, Number(n || 0)));
    return '★'.repeat(s) + '☆'.repeat(5 - s);
  }

  function cardHtml(h) {
    var id = esc(h.id);
    var href = 'hotels?hotel=' + encodeURIComponent(h.id);
    var loc = esc(h.location || h.city || '');
    return (
      '<article class="cur-card">' +
        '<a class="cur-card-media" href="' + href + '" aria-label="View ' + esc(h.name) + '">' +
          '<span class="cur-ph" aria-hidden="true">' + esc((h.city || h.name || '?').charAt(0).toUpperCase()) + '</span>' +
          '<span class="cur-stars" title="' + stars(h.stars) + '">' + stars(h.stars) + '</span>' +
        '</a>' +
        '<div class="cur-card-body">' +
          '<h3 class="cur-name">' + esc(h.name) + '</h3>' +
          '<p class="cur-loc">' + loc + '</p>' +
          '<div class="cur-card-foot">' +
            '<span class="cur-price">' + rupees(h.pricePerNight) + ' <small>/ night</small></span>' +
            '<a class="cur-cta" href="' + href + '" data-hotel-id="' + id + '">View details</a>' +
          '</div>' +
        '</div>' +
      '</article>'
    );
  }

  function collectionHtml(c) {
    var cards = (c.hotels || []).map(cardHtml).join('');
    return (
      '<section class="cur-collection" data-key="' + esc(c.key) + '">' +
        '<div class="cur-col-head">' +
          '<h2>' + esc(c.label) + ' <span class="cur-count">' + (c.count || (c.hotels || []).length) + '</span></h2>' +
          '<p class="cur-desc">' + esc(c.description) + '</p>' +
        '</div>' +
        '<p class="cur-logic"><span class="cur-demo-badge">Demo logic</span> ' + esc(c.logic) + '</p>' +
        '<div class="cur-row">' + cards + '</div>' +
      '</section>'
    );
  }

  function render(root, data) {
    var cols = (data && data.collections) || [];
    if (!cols.length) {
      root.innerHTML = '<p class="cur-empty">No curated collections are available right now.</p>';
      return;
    }
    root.innerHTML = cols.map(collectionHtml).join('');
  }

  function load() {
    var root = document.getElementById('curatedRoot');
    if (!root) return;
    root.innerHTML = '<p class="cur-empty">Loading curated stays…</p>';
    fetch(apiBase() + '/api/customer/hotels/curated', { headers: { Accept: 'application/json' } })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (data) { render(root, data); })
      .catch(function () {
        root.innerHTML = '<p class="cur-empty">Could not load curated stays. Please try again.</p>';
      });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', load);
  } else {
    load();
  }

  // Exposed for tests.
  window.CuratedUI = { cardHtml: cardHtml, collectionHtml: collectionHtml, render: render };
})();
