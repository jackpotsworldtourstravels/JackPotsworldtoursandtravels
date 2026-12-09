'use strict';
/* ===========================================================================
   hotel-map.js — the Map view of Hotel Results (H3.2).
   ===========================================================================
   A thin controller over Leaflet (vendored at assets/vendor/leaflet, served
   from 'self' so it needs no external script and trips no CSP rule) drawing the
   SAME rows the list shows, as price markers on OpenStreetMap tiles.

   WHAT THIS FILE WILL NOT DO, BY DESIGN:

     * It never invents a location. A hotel reaches a marker only through
       validCoord(): a real, finite, in-range latitude/longitude that is not the
       null-island 0,0. Everything else stays in the list and is counted by
       withoutCoords() so the UI can say "N hotels are not shown on the map" —
       the honest alternative to dropping them silently or parking them at 0,0.

     * The price on a marker is the price the card shows. markerData() reads the
       row's own pricePerNight and formats it with the caller's own formatter, so
       the map can never disagree with the list about what a stay costs.

   The helpers above validCoord()/markerData()/withoutCoords()/inBounds()/
   boundsOf()/filterByBounds() are PURE — no Leaflet, no DOM — so the Node test
   harness can load this file and check the marker data without a browser. The
   Leaflet lifecycle (ensure/mount/setRows/select) is guarded so loading the file
   with no document and no window.L simply defines the module.
   =========================================================================== */
(function (global) {

  /* ------------------------------------------------------------------ pure -- */

  /** A finite number within [lo, hi]. Rejects NaN, Infinity, null, '' and strings
   *  that only look numeric at the edges. */
  function _num(v, lo, hi) {
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    if (!isFinite(n) || n < lo || n > hi) return null;
    return n;
  }

  /** The row's point, or null when it has no usable one. 0,0 (null island in the
   *  Atlantic) is treated as "no coordinate": it is the value a bad import leaves
   *  behind, and no hotel this business sells is there. */
  function point(h) {
    if (!h) return null;
    const lat = _num(h.latitude !== undefined ? h.latitude : h.lat, -90, 90);
    const lng = _num(h.longitude !== undefined ? h.longitude : h.lng, -180, 180);
    if (lat === null || lng === null) return null;
    if (lat === 0 && lng === 0) return null;
    return { lat: lat, lng: lng };
  }

  /** Does this row have a point we can put on the map? */
  function validCoord(h) {
    return point(h) !== null;
  }

  /** The rows that cannot be mapped — kept for the "not shown on map" note. */
  function withoutCoords(rows) {
    return (rows || []).filter(function (h) { return !validCoord(h); });
  }

  /** Marker inputs for every mappable row, in input order. `priceFmt` formats the
   *  nightly price for the pill; a plain '₹12,500'-style default is used when the
   *  caller passes none, so the helper is usable (and testable) on its own. */
  function markerData(rows, priceFmt) {
    const fmt = (typeof priceFmt === 'function') ? priceFmt : _defaultPrice;
    const out = [];
    (rows || []).forEach(function (h) {
      const p = point(h);
      if (!p) return;
      const price = Number(h.pricePerNight);
      out.push({
        id: String(h.id),
        name: String(h.name || ''),
        lat: p.lat,
        lng: p.lng,
        price: isFinite(price) ? price : null,
        priceLabel: isFinite(price) && price > 0 ? fmt(price) : 'On request',
        stars: Number(h.stars) || 0,
        location: String(h.location || ''),
        nearestAirport: h.nearest_airport || null,
      });
    });
    return out;
  }

  function _defaultPrice(n) {
    // Indian digit grouping (1,23,456) without depending on the page's formatter.
    const s = String(Math.round(n));
    const last3 = s.slice(-3);
    const rest = s.slice(0, -3);
    return '₹' + (rest ? rest.replace(/\B(?=(\d\d)+(?!\d))/g, ',') + ',' + last3 : last3);
  }

  /** Is a point inside a bounds box {minLat,minLng,maxLat,maxLng}? */
  function inBounds(pt, b) {
    if (!pt || !b) return false;
    return pt.lat >= b.minLat && pt.lat <= b.maxLat
        && pt.lng >= b.minLng && pt.lng <= b.maxLng;
  }

  /** The tightest box containing every mappable row, or null when none map. */
  function boundsOf(rows) {
    let mnLat = Infinity, mnLng = Infinity, mxLat = -Infinity, mxLng = -Infinity, seen = 0;
    (rows || []).forEach(function (h) {
      const p = point(h);
      if (!p) return;
      seen++;
      if (p.lat < mnLat) mnLat = p.lat;
      if (p.lat > mxLat) mxLat = p.lat;
      if (p.lng < mnLng) mnLng = p.lng;
      if (p.lng > mxLng) mxLng = p.lng;
    });
    if (!seen) return null;
    return { minLat: mnLat, minLng: mnLng, maxLat: mxLat, maxLng: mxLng };
  }

  /** The subset of rows whose point is inside the box — the viewport filter. Rows
   *  without a point are never "inside" a viewport, so they drop out here (they
   *  are shown via the list + the not-on-map note, not via the map). */
  function filterByBounds(rows, b) {
    return (rows || []).filter(function (h) { return inBounds(point(h), b); });
  }

  /* -------------------------------------------------------------- leaflet -- */
  // Everything below needs a browser. It is written so that on a server (no
  // document, no window.L) the functions simply no-op or reject, and the pure
  // helpers above remain available to the test harness.

  const LEAFLET_CSS = 'assets/vendor/leaflet/leaflet.css';
  const LEAFLET_JS = 'assets/vendor/leaflet/leaflet.js';
  // OpenStreetMap standard tiles. Free, no key, https (allowed by the CSP's
  // img-src https:). Attribution is mandatory and is rendered by Leaflet.
  const TILES = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  const TILE_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

  let _leafletPromise = null;

  /** Load the vendored Leaflet once, lazily — only when the map is first opened,
   *  so a visitor who never switches to Map never downloads it. */
  function ensureLeaflet() {
    if (typeof document === 'undefined') return Promise.reject(new Error('no document'));
    if (global.L) return Promise.resolve(global.L);
    if (_leafletPromise) return _leafletPromise;
    _leafletPromise = new Promise(function (resolve, reject) {
      if (!document.querySelector('link[data-leaflet]')) {
        const link = document.createElement('link');
        link.rel = 'stylesheet';
        link.href = LEAFLET_CSS;
        link.setAttribute('data-leaflet', '1');
        document.head.appendChild(link);
      }
      const s = document.createElement('script');
      s.src = LEAFLET_JS;
      s.async = true;
      s.onload = function () { global.L ? resolve(global.L) : reject(new Error('Leaflet failed to initialise')); };
      s.onerror = function () { reject(new Error('Leaflet failed to load')); };
      document.head.appendChild(s);
    });
    return _leafletPromise;
  }

  function _esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /** A controller bound to one container element. */
  function create(el, opts) {
    opts = opts || {};
    let map = null, L = null, layer = null;
    const markers = {};   // id -> L.marker
    let current = null;   // selected id

    function pin(m, selected) {
      const cls = 'hm-pin' + (selected ? ' is-selected' : '');
      return L.divIcon({
        className: 'hm-pin-wrap',
        html: '<span class="' + cls + '">' + _esc(m.priceLabel) + '</span>',
        iconSize: null,
      });
    }

    function popupHtml(m) {
      const stars = m.stars ? '<span class="hm-pop-stars">' + '★'.repeat(m.stars) + '</span>' : '';
      const air = m.nearestAirport
        ? '<p class="hm-pop-air">~' + _esc(m.nearestAirport.distanceKm) + ' km from ' + _esc(m.nearestAirport.city) + ' airport</p>'
        : '';
      return '<div class="hm-pop">'
        + '<p class="hm-pop-name">' + _esc(m.name) + '</p>'
        + stars
        + '<p class="hm-pop-loc">' + _esc(m.location) + '</p>'
        + '<p class="hm-pop-price">' + _esc(m.priceLabel) + ' <span>/ night</span></p>'
        + air
        + '<button type="button" class="hm-pop-cta" data-hm-open="' + _esc(m.id) + '">View details</button>'
        + '</div>';
    }

    const api = {
      /** Build/replace all markers from `rows`, fit the view, keep selection. */
      setRows: function (rows, state) {
        state = state || {};
        return ensureLeaflet().then(function (leaflet) {
          L = leaflet;
          if (!map) {
            map = L.map(el, { scrollWheelZoom: true, zoomControl: true });
            layer = L.layerGroup().addTo(map);
            L.tileLayer(TILES, { attribution: TILE_ATTR, maxZoom: 19 }).addTo(map);
            // The popup's own CTA → the caller's open handler.
            el.addEventListener('click', function (e) {
              const b = e.target.closest ? e.target.closest('[data-hm-open]') : null;
              if (b && typeof opts.onOpen === 'function') opts.onOpen(b.getAttribute('data-hm-open'));
            });
            if (typeof opts.onViewportChange === 'function') {
              map.on('moveend', function () {
                const bb = map.getBounds();
                opts.onViewportChange({
                  minLat: bb.getSouth(), minLng: bb.getWest(),
                  maxLat: bb.getNorth(), maxLng: bb.getEast(),
                });
              });
            }
          }
          layer.clearLayers();
          for (const k in markers) delete markers[k];
          const data = markerData(rows, opts.priceFmt);
          data.forEach(function (m) {
            const mk = L.marker([m.lat, m.lng], { icon: pin(m, String(m.id) === String(state.selectedId)), keyboard: true, title: m.name });
            mk.bindPopup(popupHtml(m), { closeButton: true });
            mk.on('click', function () { if (typeof opts.onSelect === 'function') opts.onSelect(m.id); });
            mk._hmLabel = m.priceLabel;   // kept so select() can restyle the pin
            mk.addTo(layer);
            markers[String(m.id)] = mk;
          });
          // Only (re)frame the map when asked to — a refresh triggered by the
          // user panning (fit:false) must not yank the view back.
          if (state.fit !== false) {
            const b = boundsOf(rows);
            if (b) {
              map.fitBounds([[b.minLat, b.minLng], [b.maxLat, b.maxLng]], { padding: [40, 40], maxZoom: 14 });
            } else if (!map._hmFramed) {
              map.setView([20.5937, 78.9629], 4);  // India, so an empty map is not a grey void
            }
            map._hmFramed = true;
          }
          if (state.selectedId) api.select(state.selectedId, false);
          // Leaflet measures the container on creation; if it was hidden, re-measure.
          setTimeout(function () { if (map) map.invalidateSize(); }, 0);
          return data.length;
        });
      },

      /** Reflect a selection coming from the list: restyle pins, open the popup. */
      select: function (id, pan) {
        current = id == null ? null : String(id);
        Object.keys(markers).forEach(function (k) {
          markers[k].setIcon(L.divIcon({
            className: 'hm-pin-wrap',
            html: '<span class="hm-pin' + (k === current ? ' is-selected' : '') + '">'
              + _esc(markers[k]._hmLabel || '') + '</span>',
            iconSize: null,
          }));
        });
        const mk = current && markers[current];
        if (mk && pan !== false) { map.panTo(mk.getLatLng()); mk.openPopup(); }
        return !!mk;
      },

      /** The current viewport as {minLat,minLng,maxLat,maxLng}, or null before
       *  the map exists — used to seed a "search as I move the map" query. */
      getBounds: function () {
        if (!map) return null;
        const b = map.getBounds();
        return { minLat: b.getSouth(), minLng: b.getWest(), maxLat: b.getNorth(), maxLng: b.getEast() };
      },
      invalidate: function () { if (map) map.invalidateSize(); },
      destroy: function () { if (map) { map.remove(); map = null; } },
    };
    return api;
  }

  global.HotelMap = {
    // pure (tested in Node)
    validCoord: validCoord,
    point: point,
    markerData: markerData,
    withoutCoords: withoutCoords,
    inBounds: inBounds,
    boundsOf: boundsOf,
    filterByBounds: filterByBounds,
    // browser
    ensureLeaflet: ensureLeaflet,
    create: create,
  };

  // CommonJS export for the Node test harness, without disturbing the browser.
  if (typeof module !== 'undefined' && module.exports) module.exports = global.HotelMap;

})(typeof window !== 'undefined' ? window : globalThis);
