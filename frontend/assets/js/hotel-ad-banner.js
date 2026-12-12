'use strict';
/* ===========================================================================
   hotel-ad-banner.js — customer-facing Advertisement Banners (Feature 6).
   ===========================================================================
   A small, self-contained renderer for the admin-managed promotional banners.
   Mount it on a slot element that carries the placement:

       <div class="ad-banner-slot" data-ad-placement="homepage"></div>

   then call AdBanner.mount(el) (or AdBanner.init() to mount every slot on the
   page). It fetches the LIVE banners for that placement, renders the highest
   priority one responsively (mobile image via <picture>, desktop fallback),
   records a single impression, and tracks a click before navigating.

   Degrades quietly: while loading it shows a light skeleton; on an error or an
   empty placement the slot collapses to nothing, so a page never shows a broken
   or empty promo box to a customer. Statistics are aggregate-only — the tracking
   calls send no identifier.
   =========================================================================== */
const AdBanner = (function () {
  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  const base = () => (typeof API_BASE === 'string' ? API_BASE : '');
  const counted = new Set();   // impressions counted this page view (dedupe)

  async function fetchLive(placement) {
    const res = await fetch(`${base()}/api/customer/ad-banners?placement=${encodeURIComponent(placement)}`,
      { headers: { Accept: 'application/json' } });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    return (data && data.banners) || [];
  }

  function track(kind, id) {
    /* Fire-and-forget; keepalive lets a click's beacon survive the navigation.
       No identifier is sent — the server only ever increments a counter. */
    try {
      fetch(`${base()}/api/customer/ad-banners/${encodeURIComponent(id)}/${kind}`,
        { method: 'POST', keepalive: true }).catch(() => {});
    } catch (e) { /* tracking must never break the page */ }
  }

  function bannerHtml(b) {
    const mobile = b.mobile_image_url || b.desktop_image_url;
    const demo = b.is_demo ? '<span class="adb-demo">Demo</span>' : '';
    const cta = b.cta_text
      ? `<span class="adb-cta">${esc(b.cta_text)}<i aria-hidden="true">→</i></span>` : '';
    const desc = b.description ? `<p class="adb-desc">${esc(b.description)}</p>` : '';
    return `
      <a class="adb" href="${esc(b.target_url)}" data-adb-link data-adb-id="${esc(b.banner_id)}"
         aria-label="${esc(b.headline)}">
        <picture class="adb-pic">
          <source media="(max-width: 640px)" srcset="${esc(mobile)}">
          <img class="adb-img" src="${esc(b.desktop_image_url)}" alt="" loading="lazy"
               onerror="this.closest('.adb').classList.add('adb-noimg');this.remove();">
        </picture>
        <div class="adb-overlay">
          ${demo}
          <h3 class="adb-headline">${esc(b.headline)}</h3>
          ${desc}
          ${cta}
        </div>
      </a>`;
  }

  function bind(slot) {
    slot.addEventListener('click', e => {
      const link = e.target.closest('[data-adb-link]');
      if (!link) return;
      track('click', link.getAttribute('data-adb-id'));
      /* Let the browser follow the href normally; the keepalive beacon is
         already in flight, so no need to preventDefault/navigate by hand. */
    });
  }

  function markImpression(slot, banner) {
    const id = String(banner.banner_id);
    if (counted.has(id)) return;
    const fire = () => { if (!counted.has(id)) { counted.add(id); track('impression', id); } };
    if ('IntersectionObserver' in window) {
      const io = new IntersectionObserver((entries, obs) => {
        entries.forEach(en => { if (en.isIntersecting) { fire(); obs.disconnect(); } });
      }, { threshold: 0.4 });
      io.observe(slot);
    } else {
      fire();
    }
  }

  async function mount(slot) {
    if (!slot || slot.getAttribute('data-adb-mounted') === '1') return;
    const placement = slot.getAttribute('data-ad-placement');
    if (!placement) return;
    slot.setAttribute('data-adb-mounted', '1');
    slot.classList.add('ad-banner-slot');
    slot.innerHTML = '<div class="adb-skeleton" aria-hidden="true"></div>';
    slot.hidden = false;
    let banners;
    try {
      banners = await fetchLive(placement);
    } catch (e) {
      slot.innerHTML = '';
      slot.hidden = true;            // fail quietly, collapse the slot
      slot.removeAttribute('data-adb-mounted');
      return;
    }
    if (!banners.length) {
      slot.innerHTML = '';
      slot.hidden = true;            // nothing live here right now
      return;
    }
    const banner = banners[0];       // highest priority (server-ordered)
    slot.innerHTML = bannerHtml(banner);
    slot.hidden = false;
    bind(slot);
    markImpression(slot, banner);
  }

  function init(root) {
    const scope = root || document;
    scope.querySelectorAll('.ad-banner-slot[data-ad-placement]').forEach(mount);
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', () => init());
    } else {
      init();
    }
  }

  return { mount, init, __test: { bannerHtml } };
})();

if (typeof module !== 'undefined' && module.exports) module.exports = AdBanner;
