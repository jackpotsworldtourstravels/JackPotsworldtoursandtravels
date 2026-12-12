'use strict';
/* ===========================================================================
   hotel-details.js — the Hotel Details screen.
   ===========================================================================
   Step 3 of the hotel journey, between Results and Room Selection. Reads the
   existing `GET /api/customer/hotels/{id}` response — description, images,
   amenities, cancellation policy and every room — and renders it against the
   approved reference layout: gallery and content on the left, the same sticky
   Booking Summary Phase 1 introduced on the right, sticky action bar below.

   WHAT THIS SCREEN CANNOT SHOW, AND DOES NOT PRETEND TO.
   The reference Details page carries several things this catalogue has no
   data for. Each is omitted rather than invented:

       "1 / 28" + thumbnail strip   every property has exactly ONE photograph
                                    (`images` holds a single slug), so there is
                                    no gallery to page through and no honest
                                    number to print. The strip renders only if
                                    a property ever has more than one image.
       Reviews tab                  no reviews table exists. The numeric guest
                                    rating is real and is shown; the count of
                                    reviews behind it is not recorded, so no
                                    "(2,348 reviews)" appears.
       Check-in / check-out times,   not columns. The Policies section shows the
       house rules                   cancellation policy, which IS real, and
                                    nothing else.
       A map                         there are no latitude/longitude columns.
                                    Location shows the real address and the
                                    real distance; see `locationPanel()` for
                                    where a map drops in when coordinates land,
                                    without the section moving.

   NO PHOTO CREDIT IS DRAWN. The photographs are Wikimedia Commons files under CC BY /
   CC BY-SA / CC0 / public domain; the credit and licence for each stay in
   assets/js/hotel-images.js and assets/hotels/CREDITS.md as the licence record, but no
   "Photo: …" line is rendered (owner decision, 2026-10; see the compliance note in CREDITS.md).
   Where the photograph stands in for the CHAIN rather than this
   property, `hotelImageMatchLevel()` reports 'brand' and the caption says so
   instead of implying the picture is of this building.
   =========================================================================== */

const HotelDetails = (function () {

  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  const rupees = n => (typeof money === 'function' ? money(n)
    : '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN'));

  /* Panels are only offered when the property has something to put in them,
     so a tab is never a dead end. `has` is evaluated per hotel. */
  const TABS = [
    { id: 'overview',  label: 'Overview',  has: d => !!d.description || (d.amenities || []).length
        || (d.highlights || []).length || (d.house_rules || []).length || (d.booking_preferences || []).length },
    { id: 'rooms',     label: 'Rooms',     has: d => (d.rooms || []).length > 0 },
    { id: 'amenities', label: 'Amenities', has: d => (d.amenities || []).length > 0 },
    { id: 'policies',  label: 'Policies',  has: d => !!d.cancellation_policy },
    { id: 'location',  label: 'Location',  has: d => !!d.location },
    /* Demo destination activities (Feature 1). Always offered; carries its own
       honest empty state when the hotel's city has no seeded content. */
    { id: 'experiences', label: 'Activities & Experiences', has: () => true },
    /* Demo destination travel guidance (Feature 5). Always offered; carries its
       own honest empty state when the hotel's city has no seeded tips. */
    { id: 'tips', label: 'Travel Tips', has: () => true },
    /* Always offered: it carries its own honest empty state when the property
       has no approved guest reviews yet (HV-06). */
    { id: 'reviews',   label: 'Guest Reviews', has: () => true },
  ];

  let detail = null;        // the API's HotelDetail
  let row = null;           // the search-result row it was opened from
  let shell = null;         // travel-explore's shared search state
  let activeTab = 'overview';
  /* Lazily-loaded approved reviews for the reviews tab:
     { loading, error, summary:{count,average,distribution}, items:[], offset, done }. */
  let reviewState = null;
  /* Lazily-loaded demo Activities & Experiences (Feature 1):
     { loading, error, data:{city,is_demo,count,groups:[]}, openId }. */
  let expState = null;
  /* Gallery Photos/Videos tabs (Feature 2):
     { tab:'photos'|'videos', loading, error, loaded, videos:[], active }. */
  let galState = null;
  /* Lazily-loaded demo Travel Tips (Feature 5):
     { loading, error, data:{city,is_demo,has_tips,tips:{…}} }. */
  let tipState = null;
  const REVIEW_PAGE = 10;
  let bound = false;
  let onBack = null;
  let onRooms = null;

  /* ---------------------------------------------------------------------
     Stay maths — the same rules Phase 1 established, imported rather than
     re-derived so the two screens cannot disagree about a total.
     --------------------------------------------------------------------- */
  const TAX_RATE = (typeof HotelResults !== 'undefined' && HotelResults.TAX_RATE) || 0.12;

  function nights() {
    const a = shell && shell.checkIn ? new Date(shell.checkIn) : null;
    const b = shell && shell.checkOut ? new Date(shell.checkOut) : null;
    if (!a || !b || isNaN(a) || isNaN(b)) return 1;
    return Math.max(1, Math.round((b - a) / 86400000));
  }
  function roomCount() { return Math.max(1, Number(shell && shell.rooms) || 1); }
  function guestCount() { return Math.max(1, Number(shell && shell.guests) || 2); }

  /** The property's lowest nightly rate, taken from its actual rooms when the
   *  detail response is in hand rather than from the summary row. */
  function lowestRate() {
    const prices = (detail.rooms || []).map(r => Number(r.price)).filter(n => n > 0);
    if (prices.length) return Math.min(...prices);
    return Number((row && row.pricePerNight) || 0);
  }

  function stayCost() {
    const roomTotal = Math.round(lowestRate() * nights() * roomCount());
    const tax = Math.round(roomTotal * TAX_RATE);
    return { room: roomTotal, tax, total: roomTotal + tax };
  }

  function fmtDay(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    return isNaN(d) ? '—' : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  }
  function fmtWeekday(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleDateString('en-IN', { weekday: 'short' });
  }
  function ratingWord(r) {
    const n = Number(r) || 0;
    if (n >= 4.5) return 'Excellent';
    if (n >= 4.0) return 'Very Good';
    if (n >= 3.5) return 'Good';
    return 'Pleasant';
  }
  function isInclusion(meal) { return !/^\s*room only\s*$/i.test(String(meal || '')); }

  const icon = (name, cls) => (typeof HotelResults !== 'undefined' && HotelResults.icon)
    ? HotelResults.icon(name, cls) : '';

  /* ---------------------------------------------------------------------
     The property hero.

     THE PHOTOGRAPH IS THE SHARED RESOLVER'S ANSWER, NOT THE API'S. The detail
     response carries `image` / `images` keys, and the seed set those to chain
     files — the Taj Mahal Palace in Mumbai for a Taj in Banjara Hills, the
     Hyatt in London for a Hyatt in Hyderabad. The old gallery trusted them and
     captioned the mismatch "Representative photograph of the group". It is
     gone: HotelPhoto shows this property's verified photograph, else the
     city's — labelled ON the picture as not the hotel — else the honest
     placeholder. With one verified photograph at most, there is no thumbnail
     strip and no "1 / N" to print.
     --------------------------------------------------------------------- */
  function areaOf() {
    const parts = String(detail.location || '').split(',').map(s => s.trim()).filter(Boolean);
    return { area: parts.length > 1 ? parts[0] : '', city: parts[parts.length - 1] || '' };
  }

  /* ---------------------------------------------------------------------
     Gallery with Photos / Videos tabs (Feature 2). Photos is the property's
     verified photograph (HotelPhoto); Videos is clearly-marked DEMO sample
     footage, lazily fetched. Native <video controls> gives accessible
     play/pause and fullscreen; a demo badge sits over the stage so a clip can
     never read as the property's own video.
     --------------------------------------------------------------------- */
  function galPhotoHtml() {
    return (typeof HotelPhoto !== 'undefined')
      ? HotelPhoto.html(detail, { surface: 'gallery', eager: true, allowDestination: false,
          sizes: '(max-width: 900px) 100vw, 1100px' })
      : '';
  }

  function galVideosStage() {
    const s = galState;
    if (!s || s.loading) return '<div class="hd-gal-loading">Loading videos…</div>';
    if (s.error) return `<div class="hd-gal-empty"><p>${esc(s.error)}</p>
      <button type="button" class="hr-btn hr-btn-secondary" data-hd-gal-retry>Try again</button></div>`;
    if (!s.videos || !s.videos.length) {
      return '<div class="hd-gal-empty"><b>No videos yet</b><p>Sample videos aren’t available for this stay.</p></div>';
    }
    const i = Math.min(s.active || 0, s.videos.length - 1);
    const v = s.videos[i];
    const poster = v.poster_url ? ` poster="${esc(v.poster_url)}"` : '';
    return `
      <span class="hd-demo-badge hd-gal-badge">Demo</span>
      <video class="hd-gal-player" controls playsinline preload="metadata"${poster}
             aria-label="${esc(v.title)} — sample demo video">
        <source src="${esc(v.video_url)}" type="video/webm">
        Your browser cannot play this sample video.
      </video>
      <p class="hd-gal-caption">${esc(v.title)} · <span>Sample footage, not actual property video</span></p>`;
  }

  function galVideoThumbs() {
    const s = galState;
    if (!s || s.tab !== 'videos' || !s.videos || s.videos.length < 2) return '';
    const i = Math.min(s.active || 0, s.videos.length - 1);
    return `<div class="hd-gal-thumbs" role="tablist" aria-label="Choose a video">${
      s.videos.map((vid, n) => `
        <button type="button" role="tab" aria-selected="${n === i}"
                class="hd-gal-thumb ${n === i ? 'is-on' : ''}" data-hd-gal-pick="${n}">
          ${vid.poster_url ? `<img src="${esc(vid.poster_url)}" alt="" loading="lazy">` : ''}
          <span>${esc(vid.title)}</span>
        </button>`).join('')}</div>`;
  }

  function galleryHtml() {
    const tab = (galState && galState.tab) || 'photos';
    return `
      <section class="hd-gallery" data-hd-gallery aria-label="Property gallery">
        <div class="hd-gal-tabs" role="tablist" aria-label="Gallery">
          <button type="button" role="tab" class="hd-gal-tab ${tab === 'photos' ? 'is-on' : ''}"
                  aria-selected="${tab === 'photos'}" data-hd-gal-tab="photos">Photos</button>
          <button type="button" role="tab" class="hd-gal-tab ${tab === 'videos' ? 'is-on' : ''}"
                  aria-selected="${tab === 'videos'}" data-hd-gal-tab="videos">Videos</button>
        </div>
        <div class="hd-gal-stage ${tab === 'videos' ? 'is-video' : 'is-photo'}">
          ${tab === 'videos' ? galVideosStage() : galPhotoHtml()}
        </div>
        ${galVideoThumbs()}
      </section>`;
  }

  function heroHtml() {
    const { area, city } = areaOf();
    const photo = (typeof HotelPhoto !== 'undefined')
      ? HotelPhoto.html(detail, { surface: 'hero', eager: true, allowDestination: false,
          sizes: '(max-width: 900px) 100vw, 1100px' }) : '';
    return `
      <section class="hd-hero" aria-labelledby="hdName">
        <div class="hd-hero-media">${photo}</div>
        <div class="hd-hero-body">
          ${area || city ? `<p class="hc-kicker">${esc(area)}${area && city ? '<i aria-hidden="true">·</i>' : ''}${esc(city)}</p>` : ''}
          <h1 class="hr-hd-name" id="hdName">${esc(detail.name)}</h1>
          <div class="hc-meta">
            ${detail.stars ? `<span class="hr-stars" role="img" aria-label="${esc(detail.stars)}-star hotel">${
              typeof JPIcon !== 'undefined' ? JPIcon.stars(detail.stars, detail.stars) : ''}</span>` : ''}
            ${detail.guest_rating != null ? `<span class="hc-score"><b>${esc(Number(detail.guest_rating).toFixed(1))}</b>${
              esc(ratingWord(detail.guest_rating))}<span class="hr-sr">guest rating out of 5</span></span>` : ''}
          </div>
        </div>
      </section>`;
  }

  /** The five facts that decide a stay, each from a column or the room list:
   *  the lowest nightly rate, how many room types, the meal plans, whether
   *  cancellation is free, and the airport distance. A missing one is absent. */
  function glanceHtml() {
    const rooms = detail.rooms || [];
    const meals = [...new Set(rooms.map(r => r.meal_plan).filter(Boolean))];
    const free = String(detail.cancellation_policy || '').trim().toLowerCase().startsWith('free cancellation');
    const cells = [
      rooms.length ? ['From', `${rupees(lowestRate())}<small>/ night</small>`] : null,
      rooms.length ? ['Room types', String(rooms.length)] : null,
      meals.length ? ['Meal plans', meals.length === 1 ? esc(meals[0]) : `${meals.length} options`] : null,
      detail.cancellation_policy ? ['Cancellation', free ? 'Free' : 'See policy', free] : null,
      detail.distanceKm != null ? ['Airport', `${esc(Number(detail.distanceKm))} km`] : null,
    ].filter(Boolean);
    if (!cells.length) return '';
    return `<dl class="hd-glance" data-ds-stagger=".07">${cells.map(c =>
      `<div data-ds-reveal class="${c[2] ? 'is-good' : ''}"><dt>${c[0]}</dt><dd>${c[1]}</dd></div>`).join('')}</dl>`;
  }

  /* ---------------------------------------------------------------------
     Tab panels
     --------------------------------------------------------------------- */
  function overviewPanel() {
    const meals = [...new Set((detail.rooms || []).map(r => r.meal_plan).filter(Boolean))];
    /* Structured attributes (Phase 2.1). Each section renders only when the
       property actually carries that data — an empty array shows nothing,
       never an empty heading. */
    const highlights = (detail.highlights || []);
    const houseRules = (detail.house_rules || []);
    const bookingPrefs = (detail.booking_preferences || []);
    return `
      ${detail.description ? `
        <h3 class="hr-panel-title">About this property</h3>
        <p class="hr-prose">${esc(detail.description)}</p>` : ''}
      ${highlights.length ? `
        <h3 class="hr-panel-title">Property highlights</h3>
        <ul class="hr-amenity-grid">
          ${highlights.map(hl => `<li>${icon('check')} ${esc(hl)}</li>`).join('')}
        </ul>` : ''}
      ${(detail.amenities || []).length ? `
        <h3 class="hr-panel-title">Popular amenities</h3>
        <ul class="hr-amenity-grid">
          ${detail.amenities.map(a => `<li>${icon('check')} ${esc(a)}</li>`).join('')}
        </ul>` : ''}
      ${meals.length ? `
        <h3 class="hr-panel-title">Meal plans available</h3>
        <ul class="hr-amenity-grid">
          ${meals.map(m => `<li>${icon('check')} ${esc(m)}</li>`).join('')}
        </ul>` : ''}
      ${houseRules.length ? `
        <h3 class="hr-panel-title">House rules</h3>
        <ul class="hr-amenity-grid">
          ${houseRules.map(hr => `<li>${icon('check')} ${esc(hr)}</li>`).join('')}
        </ul>` : ''}
      ${bookingPrefs.length ? `
        <h3 class="hr-panel-title">Booking preferences</h3>
        <ul class="hr-amenity-grid">
          ${bookingPrefs.map(bp => `<li>${icon('check')} ${esc(bp)}</li>`).join('')}
        </ul>` : ''}`;
  }

  /** The room list. Deliberately a SUMMARY with a route into Room Selection,
   *  not a second copy of that screen — the choice is made there, and making
   *  it in two places would be two states to keep in step. */
  function roomsPanel() {
    const n = nights();
    return `
      <h3 class="hr-panel-title">Room options</h3>
      <div class="hr-roomlist">
        ${(detail.rooms || []).map(r => {
          const perks = (r.perks || []);
          return `
          <div class="hr-roomrow">
            <div class="hr-roomrow-main">
              <b>${esc(r.name)}</b>
              <div class="hr-roomrow-meta">
                ${r.bed_type ? `<span>${icon('bed')} ${esc(r.bed_type)}</span>` : ''}
                ${r.max_guests ? `<span>${icon('person')} Up to ${esc(r.max_guests)} guests</span>` : ''}
                ${r.size_label ? `<span>${esc(r.size_label)}</span>` : ''}
                ${r.room_view ? `<span>${esc(r.room_view)} view</span>` : ''}
              </div>
              ${(r.room_amenities || []).length ? `<div class="hr-roomrow-perks">${
                r.room_amenities.map(a => `<i>${esc(a)}</i>`).join('')}</div>` : ''}
              ${perks.length ? `<div class="hr-roomrow-perks">${
                perks.map(p => `<i>${esc(p)}</i>`).join('')}</div>` : ''}
              ${r.meal_plan ? `<span class="${isInclusion(r.meal_plan) ? 'hr-note-ok' : 'hr-note-plain'}">
                ${isInclusion(r.meal_plan) ? icon('check') : ''} ${esc(r.meal_plan)}</span>` : ''}
            </div>
            <div class="hr-roomrow-price">
              <b>${esc(rupees(r.price))}</b>
              <span>per night</span>
              <span>${esc(rupees(Math.round(Number(r.price) * n * roomCount())))} for ${n} night${n > 1 ? 's' : ''}</span>
            </div>
          </div>`;
        }).join('')}
      </div>
      <div class="hr-panel-cta">
        <button type="button" class="hr-btn hr-btn-primary" data-hd-rooms>View Rooms</button>
      </div>`;
  }

  function amenitiesPanel() {
    return `
      <h3 class="hr-panel-title">Amenities</h3>
      <ul class="hr-amenity-grid">
        ${(detail.amenities || []).map(a => `<li>${icon('check')} ${esc(a)}</li>`).join('')}
      </ul>
      <p class="hr-panel-note">
        This is the amenity list recorded for the property. Facilities not listed
        here have not been confirmed.
      </p>`;
  }

  /** Cancellation only. There are no check-in/check-out time or house-rule
   *  columns, so this panel does not invent a "2 PM check-in" line. */
  function policiesPanel() {
    const roomPolicies = [...new Set((detail.rooms || [])
      .map(r => r.cancellation_policy).filter(Boolean))];
    return `
      <h3 class="hr-panel-title">Cancellation policy</h3>
      <p class="hr-prose">${esc(detail.cancellation_policy || '')}</p>
      ${roomPolicies.length && !(roomPolicies.length === 1 && roomPolicies[0] === detail.cancellation_policy)
        ? `<h3 class="hr-panel-title">By room type</h3>
           <ul class="hr-policy-list">${roomPolicies.map(p => `<li>${esc(p)}</li>`).join('')}</ul>`
        : ''}
      <p class="hr-panel-note">
        Check-in and check-out times are not published for this property. The
        property will confirm them on your voucher.
      </p>`;
  }

  /** Address and distance — both real columns.
   *
   *  THE MAP SLOT. `#hdMapSlot` is where an embedded map goes the moment
   *  `customer_hotels` gains latitude/longitude. It is left empty rather than
   *  filled with a picture of the wrong place, and the surrounding structure
   *  is final, so adding the map later does not move anything on this page. */
  function locationPanel() {
    return `
      <h3 class="hr-panel-title">Location</h3>
      <p class="hr-prose">${icon('pin')} ${esc(detail.location)}</p>
      ${detail.distanceKm != null ? `
        <p class="hr-panel-note">${esc(Number(detail.distanceKm))} km from the airport.</p>` : ''}
      <div id="hdMapSlot" class="hr-mapslot" hidden></div>`;
  }

  /* ---------------------------------------------------------------------
     Guest Reviews panel (HV-06). Real approved reviews only, fetched lazily
     when the tab is opened. The property's seeded catalogue rating stays in
     the hero and is NEVER shown here as if it were a review average — with no
     approved reviews this panel shows an honest empty state (HV-07 policy).
     Styled inline with the hotel theme (black / white text, metallic-gold bars).
     --------------------------------------------------------------------- */
  function reviewStars(n) {
    const r = Math.max(0, Math.min(5, Math.round(Number(n) || 0)));
    return (typeof JPIcon !== 'undefined' && JPIcon.stars) ? JPIcon.stars(r, 5)
      : '★★★★★☆☆☆☆☆'.slice(5 - r, 10 - r);
  }
  function reviewDate(iso) {
    const d = iso ? new Date(iso) : null;
    return (d && !isNaN(d.getTime()))
      ? d.toLocaleDateString('en-IN', { year: 'numeric', month: 'short', day: 'numeric' }) : '';
  }
  function reviewsLoadingHtml() {
    return `<div class="hr-reviews" aria-busy="true">
      <div class="hr-skeleton hr-skeleton-line"></div>
      <div class="hr-skeleton hr-skeleton-line"></div>
      <div class="hr-skeleton hr-skeleton-line"></div></div>`;
  }
  function reviewsErrorHtml(msg) {
    return `<div class="hr-error">
      <b>We couldn't load reviews</b>
      <p>${esc(msg || 'Please try again in a moment.')}</p>
      <button type="button" class="hr-btn hr-btn-primary" data-hd-review-retry>Try again</button></div>`;
  }
  function reviewsEmptyHtml() {
    return `<div class="hr-reviews hr-reviews-empty">
      <h3 style="margin:.2rem 0;">No guest reviews yet</h3>
      <p class="hr-panel-note">This property has no approved guest reviews on
        JackpotsWorld yet. Guests can review a stay after completing a booking here.</p></div>`;
  }
  function distributionHtml(sum) {
    const dist = sum.distribution || {};
    const total = sum.count || 0;
    return [5, 4, 3, 2, 1].map(star => {
      const n = Number(dist[star] != null ? dist[star] : (dist[String(star)] || 0));
      const pct = total ? Math.round(n / total * 100) : 0;
      return `<div style="display:flex;align-items:center;gap:.5rem;margin:.25rem 0;font-size:.9rem;">
        <span style="width:2.2rem;text-align:right;">${star}★</span>
        <span style="flex:1;height:8px;border-radius:4px;background:rgba(0,0,0,.08);overflow:hidden;">
          <span style="display:block;height:100%;width:${pct}%;background:var(--gold,#c8a24a);"></span></span>
        <span style="width:2rem;text-align:left;color:#555;">${n}</span></div>`;
    }).join('');
  }
  function reviewItemHtml(r) {
    const when = reviewDate(r.created_at);
    return `<article class="hr-rev-item" style="padding:.9rem 0;border-top:1px solid rgba(0,0,0,.08);">
      <div style="display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;">
        <b>${esc(r.user_name || 'Guest')}</b>
        <span class="hr-stars" role="img" aria-label="${esc(r.rating)} out of 5"
          style="color:var(--gold,#c8a24a);">${reviewStars(r.rating)}</span>
        ${when ? `<span style="color:#777;font-size:.85rem;">${esc(when)}</span>` : ''}
      </div>
      ${r.comment ? `<p style="margin:.4rem 0 0;">${esc(r.comment)}</p>` : ''}
      ${r.admin_reply ? `<div style="margin:.5rem 0 0;padding:.5rem .7rem;background:rgba(0,0,0,.04);border-radius:6px;">
        <b style="font-size:.85rem;">Response from JackpotsWorld</b>
        <p style="margin:.2rem 0 0;">${esc(r.admin_reply)}</p></div>` : ''}
    </article>`;
  }
  function reviewsBodyHtml(sum, items, s) {
    const avg = sum.average != null ? Number(sum.average).toFixed(1) : '—';
    return `
      <div class="hr-reviews">
        <div style="display:flex;gap:1.5rem;flex-wrap:wrap;align-items:flex-start;">
          <div style="min-width:9rem;">
            <div style="display:flex;align-items:baseline;gap:.3rem;">
              <span style="font-size:2.4rem;font-weight:800;line-height:1;">${esc(avg)}</span>
              <span style="color:#777;">/ 5</span>
            </div>
            <div class="hr-stars" role="img" aria-label="${esc(avg)} out of 5"
              style="color:var(--gold,#c8a24a);margin:.3rem 0;">${reviewStars(sum.average)}</div>
            <div style="color:#555;font-size:.9rem;">Based on ${esc(sum.count)} guest review${sum.count === 1 ? '' : 's'}</div>
          </div>
          <div style="flex:1;min-width:14rem;">${distributionHtml(sum)}</div>
        </div>
        <p class="hr-panel-note" style="margin-top:.8rem;">Ratings come from guests who reviewed a
          stay booked on JackpotsWorld, and are separate from the property's catalogue rating.</p>
        <div class="hr-rev-list">${items.map(reviewItemHtml).join('')}</div>
        ${!s.done ? `<div style="margin-top:1rem;text-align:center;">
          <button type="button" class="hr-btn hr-btn-ghost" data-hd-review-more ${s.loading ? 'disabled' : ''}>
            ${s.loading ? 'Loading…' : 'Show more reviews'}</button></div>` : ''}
      </div>`;
  }
  function reviewsPanel() {
    const s = reviewState;
    if (!s || (s.loading && !s.summary)) return reviewsLoadingHtml();
    if (s.error) return reviewsErrorHtml(s.error);
    const sum = s.summary || { count: 0, average: null, distribution: {} };
    if (!sum.count) return reviewsEmptyHtml();
    return reviewsBodyHtml(sum, s.items || [], s);
  }

  /* ---------------------------------------------------------------------
     Activities & Experiences (Feature 1) — demo destination content.
     Lazily fetched, grouped by category, with an inline "View details"
     expansion and same-category "related" links. Every card is marked DEMO
     and its price is labelled indicative; nothing here is bookable.
     --------------------------------------------------------------------- */
  const EXP_CATEGORY_CLASS = {
    sightseeing: 'is-sightseeing', city: 'is-city', adventure: 'is-adventure',
    spa: 'is-spa', attraction: 'is-attraction', family: 'is-family',
  };

  function expFlat() {
    const d = expState && expState.data;
    if (!d || !d.groups) return [];
    return d.groups.reduce((a, g) => a.concat(g.experiences || []), []);
  }

  function expById(id) {
    return expFlat().find(e => String(e.experience_id) === String(id)) || null;
  }

  function expTile(e) {
    const cls = EXP_CATEGORY_CLASS[e.category] || 'is-city';
    return `<div class="hd-exp-tile ${cls}" aria-hidden="true">
        <span class="hd-exp-tile-cat">${esc((e.category || '').replace(/^\w/, c => c.toUpperCase()))}</span>
      </div>`;
  }

  function expPrice(e) {
    return e.indicative_price_inr != null
      ? `<span class="hd-exp-price">${esc(rupees(e.indicative_price_inr))} <small>indicative</small></span>`
      : '';
  }

  function expDetail(e) {
    const flat = expFlat();
    const related = flat.filter(r => r.category === e.category
      && String(r.experience_id) !== String(e.experience_id)).slice(0, 4);
    const hl = (e.highlights || []).filter(Boolean);
    return `
      <div class="hd-exp-detail" id="hdExpDetail-${esc(e.experience_id)}">
        <p class="hd-exp-desc">${esc(e.description)}</p>
        <dl class="hd-exp-facts">
          ${e.duration ? `<div><dt>Duration</dt><dd>${esc(e.duration)}</dd></div>` : ''}
          ${e.location ? `<div><dt>Where</dt><dd>${esc(e.location)}</dd></div>` : ''}
          ${e.indicative_price_inr != null ? `<div><dt>From</dt><dd>${esc(rupees(e.indicative_price_inr))} <small>indicative, demo</small></dd></div>` : ''}
        </dl>
        ${hl.length ? `<div class="hd-exp-hl"><b>Highlights</b><ul>${
          hl.map(h => `<li>${esc(h)}</li>`).join('')}</ul></div>` : ''}
        ${related.length ? `<div class="hd-exp-related"><b>Related activities</b>
          <div class="hd-exp-related-row">${related.map(r =>
            `<button type="button" class="hd-exp-related-chip" data-hd-exp-open="${esc(r.experience_id)}">${esc(r.name)}</button>`
          ).join('')}</div></div>` : ''}
      </div>`;
  }

  function expCard(e) {
    const open = expState && String(expState.openId) === String(e.experience_id);
    return `
      <article class="hd-exp-card ${open ? 'is-open' : ''}" data-hd-exp-card="${esc(e.experience_id)}">
        ${expTile(e)}
        <div class="hd-exp-body">
          <div class="hd-exp-head">
            <h4 class="hd-exp-name">${esc(e.name)}</h4>
            ${expPrice(e)}
          </div>
          <p class="hd-exp-meta">${[e.duration, e.location].filter(Boolean).map(esc).join(' · ')}</p>
          <button type="button" class="hd-exp-toggle" data-hd-exp-toggle="${esc(e.experience_id)}"
                  aria-expanded="${open ? 'true' : 'false'}"
                  aria-controls="hdExpDetail-${esc(e.experience_id)}">
            ${open ? 'Hide details' : 'View details'}
          </button>
          ${open ? expDetail(e) : ''}
        </div>
      </article>`;
  }

  function expGroupHtml(g) {
    return `
      <section class="hd-exp-group" aria-label="${esc(g.label)}">
        <h3 class="hd-exp-group-title">${esc(g.label)}</h3>
        <div class="hd-exp-grid">${g.experiences.map(expCard).join('')}</div>
      </section>`;
  }

  function experiencesPanel() {
    const s = expState;
    if (!s || (s.loading && !s.data)) {
      return '<div class="hr-panel-loading">Loading activities & experiences…</div>';
    }
    if (s.error) {
      return `<div class="hr-panel-empty"><p>${esc(s.error)}</p>
        <button type="button" class="hr-btn hr-btn-secondary" data-hd-exp-retry>Try again</button></div>`;
    }
    const d = s.data || { groups: [], count: 0 };
    if (!d.count) {
      return `<div class="hr-panel-empty hd-exp-empty">
          <b>No activities listed for ${esc(d.city || 'this destination')} yet</b>
          <p>We're still curating things to do around this stay.</p>
        </div>`;
    }
    return `
      <div class="hd-exp">
        <p class="hd-exp-note">${d.is_demo ? '<span class="hd-demo-badge">Demo</span> ' : ''}Indicative activities around ${esc(d.city)} — sample experiences and guide prices, not bookable here.</p>
        ${d.groups.map(expGroupHtml).join('')}
      </div>`;
  }

  /* ---------------------------------------------------------------------
     Travel Tips (Feature 5) — destination guidance for the stay's city.
     Lazily fetched, read-only demo editorial content. Every section is
     general orientation — no distances, prices, opening hours or safety
     claims are stated as fact — and the panel is marked DEMO with a line
     telling the reader to verify details before travelling.
     --------------------------------------------------------------------- */
  function tipBlock(title, body) {
    return body ? `
      <section class="hd-tip-block">
        <h4 class="hd-tip-title">${esc(title)}</h4>
        <p class="hd-tip-text">${esc(body)}</p>
      </section>` : '';
  }
  function tipList(title, items) {
    const list = (items || []).filter(Boolean);
    return list.length ? `
      <section class="hd-tip-block">
        <h4 class="hd-tip-title">${esc(title)}</h4>
        <ul class="hd-tip-list">${list.map(i => `<li>${esc(i)}</li>`).join('')}</ul>
      </section>` : '';
  }
  function travelTipsPanel() {
    const s = tipState;
    if (!s || (s.loading && !s.data)) {
      return '<div class="hr-panel-loading">Loading travel tips…</div>';
    }
    if (s.error) {
      return `<div class="hr-panel-empty"><p>${esc(s.error)}</p>
        <button type="button" class="hr-btn hr-btn-secondary" data-hd-tip-retry>Try again</button></div>`;
    }
    const d = s.data || {};
    const t = d.tips;
    if (!d.has_tips || !t) {
      return `<div class="hr-panel-empty hd-tip-empty">
          <b>No travel tips for ${esc(d.city || 'this destination')} yet</b>
          <p>We're still writing a destination guide for this stay.</p>
        </div>`;
    }
    return `
      <div class="hd-tip">
        <p class="hd-tip-note">${t.is_demo !== false ? '<span class="hd-demo-badge">Demo</span> ' : ''}A general guide to ${esc(t.city || d.city)} — sample editorial content, not a guarantee. Please verify details before you travel.</p>
        ${tipBlock('Destination overview', t.overview)}
        ${tipBlock('Best time to visit', t.best_time)}
        ${tipBlock('Getting around', t.getting_around)}
        ${tipList('Nearby attractions', t.nearby_attractions)}
        ${tipList('Practical tips', t.practical)}
      </div>`;
  }

  const PANELS = {
    overview: overviewPanel, rooms: roomsPanel,
    amenities: amenitiesPanel, policies: policiesPanel, location: locationPanel,
    experiences: experiencesPanel, tips: travelTipsPanel, reviews: reviewsPanel,
  };

  /* ---------------------------------------------------------------------
     Render
     --------------------------------------------------------------------- */
  /* headerHtml() drew the identity column beside the old gallery: name,
     stars, score, every amenity, the meal and cancellation notes. The name,
     stars and score are the hero's now; the facts are the glance strip's; the
     amenities and the policy text are the Overview and Policies panels'. */

  function tabsHtml() {
    const avail = TABS.filter(t => t.has(detail));
    if (!avail.some(t => t.id === activeTab)) activeTab = (avail[0] || {}).id;
    return `
      <div class="hr-tabs" role="tablist" aria-label="About this property">
        ${avail.map(t => `
          <button type="button" role="tab" id="hdTab-${t.id}"
                  aria-controls="hdPanel-${t.id}"
                  aria-selected="${t.id === activeTab}"
                  tabindex="${t.id === activeTab ? '0' : '-1'}"
                  class="hr-tab ${t.id === activeTab ? 'is-on' : ''}"
                  data-hd-tab="${t.id}">${esc(t.label)}</button>`).join('')}
      </div>
      <div class="hr-panel" role="tabpanel" id="hdPanel-${activeTab}"
           aria-labelledby="hdTab-${activeTab}" tabindex="0">
        ${(PANELS[activeTab] || overviewPanel)()}
      </div>`;
  }

  function summaryHtml() {
    const cost = stayCost();
    const n = nights();
    const free = String(detail.cancellation_policy || '').trim().toLowerCase()
      .startsWith('free cancellation');
    return `
      <div class="hr-summary">
        <div class="hr-sum-head"><h2>Booking Summary</h2></div>
        <div class="hr-sum-body">
          <div class="hr-sum-hotel">
            <div class="hr-sum-thumb">${HotelPhoto.thumb(detail)}</div>
            <div>
              <p class="hr-sum-hotel-name">${esc(detail.name)}</p>
              ${detail.stars ? `<span class="hr-stars" role="img"
                aria-label="${esc(detail.stars)} star hotel">${typeof JPIcon !== 'undefined' ? JPIcon.stars(detail.stars, detail.stars) : ''}</span>` : ''}
              <p class="hr-sum-hotel-loc">${esc(detail.location)}</p>
            </div>
          </div>
          <div class="hr-sum-rule"></div>
          <div class="hr-sum-line"><span>Check-in</span><b>${esc(fmtDay(shell && shell.checkIn))} ${esc(fmtWeekday(shell && shell.checkIn))}</b></div>
          <div class="hr-sum-line"><span>Check-out</span><b>${esc(fmtDay(shell && shell.checkOut))} ${esc(fmtWeekday(shell && shell.checkOut))}</b></div>
          <div class="hr-sum-meta">${roomCount()} Room${roomCount() > 1 ? 's' : ''} · ${guestCount()} Guest${guestCount() > 1 ? 's' : ''}</div>
          <div class="hr-sum-meta">${n} Night${n > 1 ? 's' : ''}</div>
          <div class="hr-sum-rule"></div>
          <div class="hr-sum-sec-title">Price Details</div>
          <div class="hr-sum-line">
            <span>Room charges (${n} night${n > 1 ? 's' : ''}${roomCount() > 1 ? ` × ${roomCount()} rooms` : ''})</span>
            <b>${esc(rupees(cost.room))}</b>
          </div>
          <div class="hr-sum-line"><span>Taxes &amp; fees</span><b>${esc(rupees(cost.tax))}</b></div>
          <div class="hr-sum-total">
            <span class="hr-sum-total-label">Total Amount</span>
            <span class="hr-sum-total-value">${esc(rupees(cost.total))}</span>
          </div>
          <span class="hr-sum-note">
            Indicative, at this property's lowest nightly rate. The final price is
            confirmed once you choose a room.
          </span>
          ${free ? `
            <div class="hr-sum-callout">
              ${icon('shield')}
              <div><b>Free cancellation</b><span>${esc(detail.cancellation_policy)}</span></div>
            </div>` : ''}
        </div>
        <div class="hr-trust">
          <div class="hr-trust-row">${icon('shield')}
            <div><b>Secure booking</b><span>Your data is protected</span></div></div>
          <div class="hr-trust-row">${icon('headset')}
            <div><b>24/7 customer support</b><span>We're here to help you anytime</span></div></div>
        </div>
      </div>`;
  }

  function actionbarHtml() {
    const cost = stayCost();
    const n = nights();
    return `
      <div class="hr-actionbar-inner">
        <div class="hr-ab-item hr-ab-hide-sm">${icon('shield')}
          <div><b>Secure booking</b><span>Your data is protected</span></div></div>
        <span class="hr-ab-sep" aria-hidden="true"></span>
        <div class="hr-ab-item">${icon('calendar')}
          <div><b>${esc(fmtDay(shell && shell.checkIn))} → ${esc(fmtDay(shell && shell.checkOut))}</b>
          <span>${n} night${n > 1 ? 's' : ''}</span></div></div>
        <span class="hr-ab-sep" aria-hidden="true"></span>
        <div class="hr-ab-item hr-ab-hide-sm">${icon('bed')}
          <div><b>${roomCount()} Room${roomCount() > 1 ? 's' : ''}</b>
          <span>${guestCount()} Guest${guestCount() > 1 ? 's' : ''}</span></div></div>
        <div class="hr-ab-total">
          <b>${esc(rupees(cost.total))}</b>
          <span>From, indicative</span>
        </div>
        <div class="hr-ab-cta">
          <button type="button" class="hr-btn hr-btn-primary hr-btn-lg" data-hd-rooms>
            Continue<span class="hr-ab-long"> to Room Selection</span>
          </button>
        </div>
      </div>`;
  }

  /** The criteria bar and stepper, borrowed from the Results screen so both
   *  screens show one journey. Details is step 3 (index 2). */
  function paintChrome() {
    const HR = typeof HotelResults !== 'undefined' ? HotelResults : null;
    const sb = $('hdSearchbar');
    if (sb && HR && HR.searchbarHtml) sb.innerHTML = HR.searchbarHtml();
    const st = $('hdStepper');
    if (st && HR && HR.stepperHtml) st.innerHTML = HR.stepperHtml(2);
  }

  function paint() {
    paintChrome();
    const main = $('hdMain');
    if (main) {
      /* The hero carries the photograph AND the name over it, so the name is
         above the fold however tall the picture is; the facts follow as one
         strip, the tabs below. */
      main.innerHTML = `
        ${heroHtml()}
        ${glanceHtml()}
        ${galleryHtml()}
        <div class="ad-banner-slot" data-ad-placement="hotel_detail" hidden></div>
        ${tabsHtml()}`;
      if (typeof DS !== 'undefined') DS.reveal(main);
      /* Advertisement banner (Feature 6), hotel-detail placement. Mounted here
         because this screen renders into #hdMain dynamically; AdBanner dedupes
         impressions across re-paints, so an edited stay never inflates a count. */
      if (typeof AdBanner !== 'undefined') {
        const slot = main.querySelector('.ad-banner-slot[data-ad-placement="hotel_detail"]');
        if (slot) AdBanner.mount(slot);
      }
    }
    const sum = $('hdSummary');
    if (sum) sum.innerHTML = summaryHtml();
    const bar = $('hrActionbar');
    if (bar) { bar.innerHTML = actionbarHtml(); bar.hidden = false; }
  }

  /* Only the tab strip and its panel are re-rendered on a tab change, so the
     hero photograph is not torn down and re-developed every time. */
  function paintTabs() {
    const strip = $('hdMain') && $('hdMain').querySelector('.hr-tabs');
    const panel = $('hdMain') && $('hdMain').querySelector('.hr-panel');
    if (!strip || !panel) { paint(); return; }
    const holder = document.createElement('div');
    holder.innerHTML = tabsHtml();
    strip.replaceWith(holder.firstElementChild);
    panel.replaceWith(holder.lastElementChild);
  }

  function bind() {
    if (bound) return;
    const root = $('hdRoot');
    if (!root) return;
    bound = true;

    root.addEventListener('click', e => {
      const tab = e.target.closest('[data-hd-tab]');
      if (tab) { activeTab = tab.getAttribute('data-hd-tab'); paintTabs(); ensureReviews(); ensureExperiences(); ensureTravelTips(); return; }
      if (e.target.closest('[data-hd-review-more]')) { loadReviews(false); return; }
      if (e.target.closest('[data-hd-review-retry]')) { loadReviews(true); return; }
      const expToggle = e.target.closest('[data-hd-exp-toggle]');
      if (expToggle) { toggleExperience(expToggle.getAttribute('data-hd-exp-toggle')); return; }
      const expOpen = e.target.closest('[data-hd-exp-open]');
      if (expOpen) { openExperience(expOpen.getAttribute('data-hd-exp-open')); return; }
      if (e.target.closest('[data-hd-exp-retry]')) { loadExperiences(); return; }
      if (e.target.closest('[data-hd-tip-retry]')) { loadTravelTips(); return; }
      const galTab = e.target.closest('[data-hd-gal-tab]');
      if (galTab) { switchGalleryTab(galTab.getAttribute('data-hd-gal-tab')); return; }
      const galPick = e.target.closest('[data-hd-gal-pick]');
      if (galPick) { pickVideo(galPick.getAttribute('data-hd-gal-pick')); return; }
      if (e.target.closest('[data-hd-gal-retry]')) { loadVideos(); return; }
      if (e.target.closest('[data-hd-back]')) { if (onBack) onBack(); return; }
      if (e.target.closest('[data-hd-rooms]')) { if (onRooms) onRooms(detail, row); return; }
      /* The criteria bar is the Results screen's, so its Modify Search opens
         the same panel here. */
      if (e.target.closest('#hrModify')) {
        if (typeof HotelResults !== 'undefined' && HotelResults.modifySearch) {
          HotelResults.modifySearch();
        }
        return;
      }

    });

    /* Arrow keys move between tabs, which is what a tablist is expected to do
       and what keyboard users will try first. */
    root.addEventListener('keydown', e => {
      const tab = e.target.closest('[data-hd-tab]');
      if (!tab || !['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) return;
      const tabs = [...root.querySelectorAll('[data-hd-tab]')];
      const i = tabs.indexOf(tab);
      const next = e.key === 'ArrowRight' ? tabs[(i + 1) % tabs.length]
                 : e.key === 'ArrowLeft'  ? tabs[(i - 1 + tabs.length) % tabs.length]
                 : e.key === 'Home'       ? tabs[0] : tabs[tabs.length - 1];
      e.preventDefault();
      activeTab = next.getAttribute('data-hd-tab');
      paintTabs();
      ensureReviews();
      ensureExperiences();
      ensureTravelTips();
      const again = document.querySelector(`[data-hd-tab="${activeTab}"]`);
      if (again) again.focus();
    });

    /* The sticky bar lives outside #hdRoot. */
    const bar = $('hrActionbar');
    if (bar) bar.addEventListener('click', e => {
      if (e.target.closest('[data-hd-rooms]') && detail) { if (onRooms) onRooms(detail, row); }
    });
  }

  function skeleton() {
    /* Chrome first, so the criteria bar and the stepper are already there
       while the property loads — the page never flashes empty. */
    paintChrome();
    const main = $('hdMain');
    if (main) main.innerHTML = '<div class="hr-skeleton hr-skeleton-gal"></div>'
      + '<div class="hr-skeleton hr-skeleton-line"></div>'
      + '<div class="hr-skeleton hr-skeleton-line"></div>';
    const sum = $('hdSummary');
    if (sum) sum.innerHTML = '<div class="hr-skeleton hr-skeleton-sum"></div>';
  }

  function error(message) {
    const main = $('hdMain');
    if (main) main.innerHTML = `
      <div class="hr-error">
        <b>We couldn't load this property</b>
        <p>${esc(message || "Something went wrong at our end. Please try again in a moment.")}</p>
        <button type="button" class="hr-btn hr-btn-primary" data-hd-back>Back to Hotel Results</button>
      </div>`;
    const sum = $('hdSummary');
    if (sum) sum.innerHTML = '';
  }

  /* Re-render only the reviews panel in place (so switching tabs or typing
     elsewhere is never disturbed). */
  function paintReviewPanel() {
    const panel = document.getElementById('hdPanel-reviews');
    if (panel && activeTab === 'reviews') panel.innerHTML = reviewsPanel();
  }

  /** Fetch the approved-review summary + the next page for this hotel. `reset`
   *  starts fresh (new hotel / retry); otherwise it appends the next page.
   *  All numbers come from the server (approved only); a failure shows an error
   *  state with a retry, never a fabricated rating. */
  async function loadReviews(reset) {
    if (!detail || typeof BookingApi === 'undefined' || !BookingApi.reviews) return;
    if (reset || !reviewState) {
      reviewState = { loading: true, error: null, summary: null, items: [], offset: 0, done: false };
    }
    reviewState.loading = true;
    reviewState.error = null;
    paintReviewPanel();
    const id = Number(detail.id);
    try {
      if (!reviewState.summary) reviewState.summary = await BookingApi.reviewSummary('hotel', id);
      const page = await BookingApi.reviews('hotel', id, { limit: REVIEW_PAGE, offset: reviewState.offset });
      const rows = Array.isArray(page) ? page : [];
      reviewState.items = reviewState.items.concat(rows);
      reviewState.offset += rows.length;
      const total = reviewState.summary ? Number(reviewState.summary.count) : reviewState.items.length;
      reviewState.done = reviewState.items.length >= total || rows.length < REVIEW_PAGE;
      reviewState.loading = false;
    } catch (err) {
      reviewState.loading = false;
      reviewState.error = (typeof BookingApi !== 'undefined' && BookingApi.errorText)
        ? BookingApi.errorText(err) : 'Could not load reviews.';
    }
    paintReviewPanel();
  }

  /* Called whenever the reviews tab becomes active: load once, then leave the
     fetched state in place for the rest of the visit. */
  function ensureReviews() {
    if (activeTab !== 'reviews') return;
    if (!reviewState) loadReviews(true);
    else paintReviewPanel();
  }

  /* Re-render only the experiences panel in place. */
  function paintExpPanel() {
    const panel = document.getElementById('hdPanel-experiences');
    if (panel && activeTab === 'experiences') panel.innerHTML = experiencesPanel();
  }

  /** Fetch the demo Activities & Experiences for this hotel's destination. One
   *  request per property; a failure shows a retry, never fabricated content. */
  async function loadExperiences() {
    if (!detail || typeof BookingApi === 'undefined' || !BookingApi.hotelExperiences) return;
    if (!expState) expState = { loading: true, error: null, data: null, openId: null };
    expState.loading = true;
    expState.error = null;
    paintExpPanel();
    try {
      expState.data = await BookingApi.hotelExperiences(Number(detail.id));
    } catch (err) {
      expState.error = (typeof BookingApi !== 'undefined' && BookingApi.errorText)
        ? BookingApi.errorText(err, 'Could not load activities.') : 'Could not load activities.';
    }
    expState.loading = false;
    paintExpPanel();
  }

  /* Called whenever the experiences tab becomes active: load once. */
  function ensureExperiences() {
    if (activeTab !== 'experiences') return;
    if (!expState || (!expState.data && !expState.loading && !expState.error)) loadExperiences();
    else paintExpPanel();
  }

  /* Toggle / open an experience's inline detail, then repaint the panel. */
  function toggleExperience(id) {
    if (!expState) return;
    expState.openId = String(expState.openId) === String(id) ? null : String(id);
    paintExpPanel();
  }
  function openExperience(id) {
    if (!expState) return;
    expState.openId = String(id);
    paintExpPanel();
    const el = document.querySelector(`[data-hd-exp-card="${id}"]`);
    if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  /* ---- Travel Tips (Feature 5) ---- */
  /* Re-render only the travel-tips panel in place. */
  function paintTipPanel() {
    const panel = document.getElementById('hdPanel-tips');
    if (panel && activeTab === 'tips') panel.innerHTML = travelTipsPanel();
  }

  /** Fetch the demo Travel Tips for this hotel's destination. One request per
   *  property; a failure shows a retry, never fabricated content. */
  async function loadTravelTips() {
    if (!detail || typeof BookingApi === 'undefined' || !BookingApi.hotelTravelTips) return;
    if (!tipState) tipState = { loading: true, error: null, data: null };
    tipState.loading = true;
    tipState.error = null;
    paintTipPanel();
    try {
      tipState.data = await BookingApi.hotelTravelTips(Number(detail.id));
    } catch (err) {
      tipState.error = (typeof BookingApi !== 'undefined' && BookingApi.errorText)
        ? BookingApi.errorText(err, 'Could not load travel tips.') : 'Could not load travel tips.';
    }
    tipState.loading = false;
    paintTipPanel();
  }

  /* Called whenever the travel-tips tab becomes active: load once. */
  function ensureTravelTips() {
    if (activeTab !== 'tips') return;
    if (!tipState || (!tipState.data && !tipState.loading && !tipState.error)) loadTravelTips();
    else paintTipPanel();
  }

  /* ---- Gallery (Photos / Videos) ---- */
  function paintGallery() {
    const g = $('hdMain') && $('hdMain').querySelector('[data-hd-gallery]');
    if (!g) return;
    const holder = document.createElement('div');
    holder.innerHTML = galleryHtml();
    g.replaceWith(holder.firstElementChild);
  }

  async function loadVideos() {
    if (!detail || typeof BookingApi === 'undefined' || !BookingApi.hotelVideos) return;
    if (!galState) galState = { tab: 'videos', loading: true, error: null, loaded: false, videos: [], active: 0 };
    galState.loading = true; galState.error = null;
    paintGallery();
    try {
      const data = await BookingApi.hotelVideos(Number(detail.id));
      galState.videos = (data && data.videos) || [];
      galState.loaded = true;
    } catch (err) {
      galState.error = (typeof BookingApi !== 'undefined' && BookingApi.errorText)
        ? BookingApi.errorText(err, 'Could not load videos.') : 'Could not load videos.';
    }
    galState.loading = false;
    paintGallery();
  }

  function switchGalleryTab(tab) {
    if (!galState) galState = { tab: 'photos', loading: false, error: null, loaded: false, videos: [], active: 0 };
    galState.tab = tab;
    if (tab === 'videos' && !galState.loaded && !galState.loading) { loadVideos(); return; }
    paintGallery();
  }

  function pickVideo(n) {
    if (!galState) return;
    galState.active = Number(n) || 0;
    paintGallery();
  }

  /* ---------------------------------------------------------------------
     Entry
     --------------------------------------------------------------------- */
  /** Show the details screen for one property.
   *  `handlers.back` returns to Results, `handlers.rooms` goes on to Room
   *  Selection — both supplied by the router so this module does not need to
   *  know how navigation is done. */
  async function show(hotelRow, sharedState, handlers) {
    listenForSearchChange();
    row = hotelRow;
    shell = sharedState || {};
    onBack = handlers && handlers.back;
    onRooms = handlers && handlers.rooms;
    activeTab = 'overview';
    detail = null;
    reviewState = null;      // a fresh property re-fetches its own reviews
    expState = null;         // a fresh property re-fetches its own experiences
    galState = null;         // a fresh property re-fetches its own videos
    tipState = null;         // a fresh property re-fetches its own travel tips

    const rootEl = $('hdRoot');
    if (rootEl) rootEl.hidden = false;
    bind();
    skeleton();

    try {
      if (typeof BookingApi === 'undefined' || !BookingApi.isLive('hotel')) {
        throw new Error('The hotel catalogue is unavailable.');
      }
      detail = await BookingApi.getHotelDetail(hotelRow.id, {
        dest: shell.dest || '', checkIn: shell.checkIn || '',
        checkOut: shell.checkOut || '', rooms: shell.rooms || 1,
        adults: shell.adults || shell.guests || 2,
      });
      paint();
      window.scrollTo({ top: 0, behavior: 'auto' });
    } catch (err) {
      const msg = (typeof BookingApi !== 'undefined' && BookingApi.errorText)
        ? BookingApi.errorText(err) : '';
      error(msg);
    }
  }

  function hide() {
    const rootEl = $('hdRoot');
    if (rootEl) rootEl.hidden = true;
  }


  /* THE SEARCH BAR IS EDITABLE, so the stay can change while this screen is
     open. One listener, bound once: re-price and repaint, but only when this
     screen is the one showing — the others read the new state when they next
     paint. paintChrome() is deliberately NOT called, because it would replace
     the very input being edited. */
  let sbListening = false;
  function listenForSearchChange() {
    if (sbListening) return;
    sbListening = true;
    document.addEventListener('hr:searchchange', () => {
      const el = document.getElementById('hdRoot');
      if (!el || el.hidden || !detail) return;
      /* The whole screen: this module never had paintMain / paintSummary /
         paintActionbar, so a date edited here used to throw a ReferenceError
         and leave the old price on screen. paint() does not touch the search
         strip, so the field being edited is not replaced under the cursor. */
      paint();
    });
  }

  return {
    show, hide,
    /* Test surface for the Guest Reviews panel — the pure renderers plus a
       setter for the lazily-loaded state, so the loading / empty / error /
       populated states can be asserted without a DOM. */
    __test: {
      TABS,
      reviewsPanel, reviewsBodyHtml, reviewsEmptyHtml, reviewsErrorHtml,
      reviewsLoadingHtml, distributionHtml, reviewItemHtml,
      setReviewState: s => { reviewState = s; },
      travelTipsPanel, setTipState: s => { tipState = s; },
    },
  };
})();
