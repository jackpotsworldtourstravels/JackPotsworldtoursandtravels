'use strict';
/* ===========================================================================
   account-center.js - the customer Account Center, mountable on any B2C page.
   ===========================================================================
   WHY THIS IS ITS OWN FILE

   This used to live in the bottom half of app.js, which only the landing page
   loads. That is the whole reason the profile chip on every other B2C page was
   a LINK to `/?account=profile`: the Account Center was not present to
   open. Both shells said so in a comment - "building one would be a fifth copy
   of something index.html already has".

   The answer is not a fifth copy, it is one copy any page can load. So the
   implementation moved here unchanged and the pages that need it load this
   file. Leaving a booking to look at your profile - losing a half-filled
   traveller form with it - was never a design decision; it was a consequence of
   where the code happened to sit.

   HOW IT MOUNTS
   The modal markup used to be 132 lines at the bottom of index.html. It is the
   MARKUP constant below, injected into <body> on load *only when the page has
   none* - so index.html keeps using its own static copy and nothing about that
   page changes.

   WHAT IT NEEDS FROM THE HOST PAGE
   Six things, passed through configure() rather than reached for as globals,
   because two of them - the profile dropdown and the mobile nav - do not exist
   outside the landing page. Every DOM lookup for those is null-guarded here, so
   on a booking page that wiring simply does not attach.

   Also requires, and already present on every page that loads this: auth.js
   (getStoredAuth / clearStoredAuth / authHeaders), shared/formatters.js
   (escapeHtml / money / fmtDate / fmtTime), jp-icons.js, and axios.
   =========================================================================== */
const AccountCenter = (function () {

  /** Who is signed in. auth.js's getCustomerSession() asks BOTH namespaces.
   *  Asking getStoredAuth() alone only means the customer on pages that load
   *  app.js — which rebinds it — so on every other page this module read an
   *  empty `jwt_*` and concluded nobody was signed in. */
  const customerSession = () => (typeof getCustomerSession === 'function')
    ? getCustomerSession()
    : ((typeof getStoredAuth === 'function') ? getStoredAuth() : {});

  /** Bearer header for this module's ~20 requests. NOT the global
   *  authHeaders(): that reads `jwt_access` directly and is rebound to the
   *  customer namespace by app.js on index.html only, so every request from
   *  here on any other page went out with an empty token and came back 401. */
  const customerHeaders = () => ({ Authorization: `Bearer ${customerSession().access}` });

  /* ---- host-supplied dependencies ------------------------------------- */
  let API_BASE = '';
  let apiErrorText = (err, fallback) => fallback;
  let mobileNav = null;
  let openAuth = () => {};
  /* Whether a REAL openAuth was handed over. Only the landing page carries the
     sign-in modal (app.js configures this); every other page keeps the no-op
     above, and asking it to sign someone in used to do nothing at all. */
  let authConfigured = false;
  /* The account tab a signed-out click asked for (Wishlist, My Bookings…),
     opened once the modal's sign-in succeeds. Cleared if the modal is simply
     closed, so a later, unrelated sign-in does not pop it open. */
  let pendingTab = null;
  let renderAuthNav = () => {};
  /* The wishlist map is owned by app.js. Logging out has to clear it THERE
     rather than rebind a copy in here, which would leave the hearts on the
     landing page still lit. */
  let resetWishlist = () => {};

  function configure(o) {
    if (!o) return;
    if (o.API_BASE      !== undefined) API_BASE      = o.API_BASE;
    if (o.apiErrorText  !== undefined) apiErrorText  = o.apiErrorText;
    if (o.mobileNav     !== undefined) mobileNav     = o.mobileNav;
    if (o.openAuth      !== undefined) { openAuth = o.openAuth; authConfigured = true; }
    if (o.renderAuthNav !== undefined) renderAuthNav = o.renderAuthNav;
    if (o.resetWishlist !== undefined) resetWishlist = o.resetWishlist;
  }

  /* ---- the modal markup, for pages that do not already carry it -------- */
  const MARKUP = String.raw`<div class="modal-overlay" id="accountModalOverlay">
  <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="acctHeaderName">
    <button class="modal-close" id="acctModalCloseBtn" type="button" aria-label="Close">&times;</button>
    <div class="acct-header">
      <span class="acct-header-avatar" id="acctHeaderAvatar">U</span>
      <div class="acct-header-info">
        <div class="acct-header-name" id="acctHeaderName">Traveler</div>
        <div class="acct-header-email" id="acctHeaderEmail">—</div>
      </div>
    </div>
    <div class="acct-body">
      <nav class="acct-tabs" id="acctTabs">
        <div class="acct-tab" data-tab="profile"><i data-jp-icon="userRound" class="dd-icon"></i>My Profile</div>
        <div class="acct-tab" data-tab="bookings"><i data-jp-icon="receipt" class="dd-icon"></i>My Bookings</div>
        <div class="acct-tab" data-tab="wishlist"><i data-jp-icon="heart" class="dd-icon"></i>Wishlist<span class="acct-tab-count" data-wishlist-count hidden aria-hidden="true"></span></div>
        <div class="acct-tab" data-tab="recently"><i data-jp-icon="clock3" class="dd-icon"></i>Recently Viewed</div>
        <div class="acct-tab" data-tab="travellers"><i data-jp-icon="usersRound" class="dd-icon"></i>Saved Travelers</div>
        <div class="acct-tab" data-tab="notifications"><i data-jp-icon="bell" class="dd-icon"></i>Notifications</div>
        <div class="acct-tab" data-tab="support"><i data-jp-icon="circleHelp" class="dd-icon"></i>Support Center</div>
        <div class="acct-tab" data-tab="reviews"><i data-jp-icon="star" class="dd-icon"></i>Reviews</div>
        <div class="acct-tab" data-tab="rewards"><i data-jp-icon="crown" class="dd-icon"></i>Rewards</div>
        <div class="acct-tab" data-tab="settings"><i data-jp-icon="settings" class="dd-icon"></i>Settings</div>
      </nav>
      <div class="acct-panels">
        <div class="acct-panel" id="acctPanel-profile">
          <h2>My Profile</h2>
          <!-- FLOATING LABELS. Each field is input-then-label with a
               placeholder of a single space, so :placeholder-shown is what
               tells an empty field from a filled one and the label rides up
               when there is a value or focus (main.css, af-float). af-req marks
               the three fields a booking actually needs — name, email, mobile —
               and nothing is ever labelled "Optional": the rest simply carry no
               mark. Selects and the date never sit empty-looking, so they float
               from the start (af-filled). IDs are unchanged; the load and save
               code below still reads them. -->
          <form id="acctProfileForm" novalidate>
            <div class="acct-form-grid">
              <div class="acct-form-field af-float af-req">
                <input id="acctProfileName" type="text" placeholder=" " autocomplete="name" required>
                <label for="acctProfileName">Full name</label>
                <small class="af-err" id="acctProfileNameErr"></small>
              </div>
              <div class="acct-form-field af-float af-req">
                <input id="acctProfileEmail" type="email" placeholder=" " disabled>
                <label for="acctProfileEmail">Email</label>
              </div>
              <div class="acct-form-field af-float af-req">
                <input id="acctProfileMobile" type="tel" placeholder=" " autocomplete="tel" inputmode="tel">
                <label for="acctProfileMobile">Mobile number</label>
                <small class="af-err" id="acctProfileMobileErr"></small>
              </div>
              <div class="acct-form-field af-float af-filled">
                <select id="acctProfileGender">
                  <option value="">Not specified</option>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="other">Other</option>
                  <option value="prefer_not_to_say">Prefer not to say</option>
                </select>
                <label for="acctProfileGender">Gender</label>
              </div>
              <div class="acct-form-field af-float af-filled">
                <input id="acctProfileDob" type="date" placeholder=" ">
                <label for="acctProfileDob">Date of birth</label>
              </div>
              <div class="acct-form-field af-float">
                <input id="acctProfileCountry" type="text" placeholder=" " autocomplete="country-name">
                <label for="acctProfileCountry">Country</label>
              </div>
              <div class="acct-form-field af-float">
                <input id="acctProfileState" type="text" placeholder=" " autocomplete="address-level1">
                <label for="acctProfileState">State</label>
              </div>
              <div class="acct-form-field af-float">
                <input id="acctProfileCity" type="text" placeholder=" " autocomplete="address-level2">
                <label for="acctProfileCity">City</label>
              </div>
            </div>
            <div class="acct-form-field af-float" style="max-width:none;">
              <input id="acctProfileAddress" type="text" placeholder=" " autocomplete="street-address">
              <label for="acctProfileAddress">Address</label>
            </div>
            <button type="submit" class="btn btn-coral acct-save-btn" id="acctProfileSaveBtn">
              <span class="acct-save-label">Save changes</span>
              <span class="acct-save-tick" aria-hidden="true">
                <svg viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg>
              </span>
            </button>
            <div class="acct-msg" id="acctProfileMsg" role="status" aria-live="polite"></div>
          </form>
        </div>

        <div class="acct-panel" id="acctPanel-bookings">
          <h2>My Bookings</h2>
          <div id="acctBookingsList"><div class="acct-empty">Loading…</div></div>
        </div>

        <div class="acct-panel" id="acctPanel-wishlist">
          <h2>My Wishlist</h2>
          <div id="acctWishlistList"><div class="acct-empty">Loading…</div></div>
        </div>

        <div class="acct-panel" id="acctPanel-recently">
          <h2>Recently Viewed</h2>
          <div id="acctRecentlyList"><div class="acct-empty">Loading…</div></div>
        </div>

        <div class="acct-panel" id="acctPanel-travellers">
          <div class="acct-section-head">
            <h2>Saved Travelers</h2>
            <button type="button" class="btn btn-navy btn-sm" id="acctTravellerAddBtn"><i data-jp-icon="userPlus" class="btn-ic"></i>Add Traveler</button>
          </div>
          <p class="acct-sub-note">Saved travelers let you fill a booking without re-entering passport details. Only you can see them.</p>
          <form id="acctTravellerForm" class="acct-traveller-form" hidden novalidate>
            <input type="hidden" id="acctTravellerId">
            <input type="hidden" id="acctTravellerType">
            <!-- Step 1: the type comes first. The details below stay disabled until
                 one is picked, because the type decides which birth dates are valid. -->
            <fieldset class="acct-ttype">
              <legend>Who is this traveler?</legend>
              <div class="acct-ttype-opts">
                <label class="acct-ttype-opt"><input type="radio" name="acctTravellerTypeOpt" value="adult"><span class="tt-ico"><i data-jp-icon="userRound"></i></span><span class="tt-txt"><b>Adult</b><small>12 years and above</small></span></label>
                <label class="acct-ttype-opt"><input type="radio" name="acctTravellerTypeOpt" value="child"><span class="tt-ico"><i data-jp-icon="usersRound"></i></span><span class="tt-txt"><b>Child</b><small>2–11 years</small></span></label>
                <label class="acct-ttype-opt"><input type="radio" name="acctTravellerTypeOpt" value="infant"><span class="tt-ico"><i data-jp-icon="baby"></i></span><span class="tt-txt"><b>Infant</b><small>Under 2 years</small></span></label>
              </div>
              <p class="acct-ttype-hint" id="acctTravellerTypeHint" aria-live="polite"><i data-jp-icon="info"></i><span class="tt-hint-text">Choose Adult, Child or Infant to fill in the details.</span></p>
            </fieldset>
            <fieldset class="acct-tfields" id="acctTravellerFields" disabled>
            <div class="acct-form-grid">
              <div class="acct-form-field af-float af-req"><input id="acctTravellerFirst" type="text" placeholder=" " maxlength="100" required><label for="acctTravellerFirst">First name</label></div>
              <div class="acct-form-field af-float"><input id="acctTravellerMiddle" type="text" placeholder=" " maxlength="100"><label for="acctTravellerMiddle">Middle name (optional)</label></div>
              <div class="acct-form-field af-float af-req"><input id="acctTravellerLast" type="text" placeholder=" " maxlength="100" required><label for="acctTravellerLast">Last name</label></div>
              <div class="acct-form-field af-float af-filled">
                <select id="acctTravellerGender"><option value="">Not specified</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option></select>
                <label for="acctTravellerGender">Gender</label>
              </div>
              <div class="acct-form-field af-float af-filled" id="acctTravellerDobField"><input id="acctTravellerDob" type="date" placeholder=" " aria-describedby="acctTravellerDobErr"><label for="acctTravellerDob">Date of birth</label><small class="af-err" id="acctTravellerDobErr" hidden></small></div>
              <div class="acct-form-field af-float"><input id="acctTravellerNationality" type="text" placeholder=" " maxlength="100"><label for="acctTravellerNationality">Nationality</label></div>
              <div class="acct-form-field af-float"><input id="acctTravellerPassport" type="text" placeholder=" " maxlength="40" autocomplete="off"><label for="acctTravellerPassport">Passport number</label></div>
              <div class="acct-form-field af-float af-filled"><input id="acctTravellerPassportExpiry" type="date" placeholder=" "><label for="acctTravellerPassportExpiry">Passport expiry</label></div>
              <div class="acct-form-field af-float"><input id="acctTravellerMobile" type="tel" inputmode="tel" placeholder=" " maxlength="20" autocomplete="off"><label for="acctTravellerMobile">Traveler phone (optional)</label></div>
              <div class="acct-form-field af-float"><input id="acctTravellerEmail" type="email" placeholder=" " maxlength="255" autocomplete="off"><label for="acctTravellerEmail">Traveler email (optional)</label></div>
            </div>
            </fieldset>
            <div class="acct-form-actions">
              <button type="submit" class="btn btn-primary btn-sm" id="acctTravellerSaveBtn" disabled>Save Traveler</button>
              <button type="button" class="btn btn-sm" id="acctTravellerCancelBtn">Cancel</button>
            </div>
            <div class="acct-msg" id="acctTravellerMsg" role="status" aria-live="polite"></div>
          </form>
          <div id="acctTravellersList"><div class="acct-empty">Loading…</div></div>
        </div>

        <div class="acct-panel" id="acctPanel-notifications">
          <div class="acct-section-head">
            <h2>Notifications</h2>
            <button type="button" class="btn btn-navy btn-sm" id="acctMarkAllReadBtn">Mark All as Read</button>
          </div>
          <!-- Issue #21: notification preferences. Booking updates default on,
               marketing off. Saved per customer via /notification-preferences. -->
          <form id="acctNotifPrefsForm" class="acct-notif-prefs" style="margin:0 0 18px;padding:14px 16px;border:1px solid var(--line);border-radius:12px;">
            <h3 style="margin:0 0 10px;font-size:14px;">Notification preferences</h3>
            <label class="acct-pref-row" style="display:flex;align-items:center;gap:10px;margin:8px 0;"><input type="checkbox" id="prefBookingEmail"> <span>Booking updates by email</span></label>
            <label class="acct-pref-row" style="display:flex;align-items:center;gap:10px;margin:8px 0;"><input type="checkbox" id="prefBookingSms"> <span>Booking updates by SMS</span></label>
            <label class="acct-pref-row" style="display:flex;align-items:center;gap:10px;margin:8px 0;"><input type="checkbox" id="prefPromoEmail"> <span>Offers &amp; promotions by email</span></label>
            <label class="acct-pref-row" style="display:flex;align-items:center;gap:10px;margin:8px 0;"><input type="checkbox" id="prefPromoSms"> <span>Offers &amp; promotions by SMS</span></label>
            <div style="display:flex;align-items:center;gap:12px;margin-top:10px;">
              <button type="submit" class="btn btn-navy btn-sm" id="acctSavePrefsBtn">Save preferences</button>
              <span id="acctNotifPrefsMsg" class="modal-msg" role="status"></span>
            </div>
          </form>
          <div id="acctNotificationsList"><div class="acct-empty">Loading…</div></div>
          <div class="acct-notif-clearbar" id="acctNotifClearBar" style="display:none;">
            <button type="button" class="btn btn-danger btn-sm" id="acctClearAllBtn">Clear All</button>
          </div>
        </div>

        <!-- CR-9: Support Center is a live chat, not a ticket queue. The form
             that used to sit here asked for a subject, a description and a
             priority before a customer could say anything at all; the brief
             removes every one of those. LiveChat.mountInto() docks the same
             panel the floating widget uses, so there is one chat in two places
             rather than two chats. -->
        <div class="acct-panel" id="acctPanel-support">
          <div id="acctChatMount"><div class="acct-empty">Loading…</div></div>
        </div>

        <div class="acct-panel" id="acctPanel-reviews">
          <h2>My Reviews</h2>
          <div id="acctReviewsList"><div class="acct-empty">Loading…</div></div>
        </div>

        <div class="acct-panel" id="acctPanel-rewards">
          <h2>Rewards <span class="acct-demo-badge">Demo</span></h2>
          <div id="acctRewardsBody" class="acct-rewards"><div class="acct-empty">Loading…</div></div>
        </div>

        <div class="acct-panel" id="acctPanel-settings">
          <h2>Change password</h2>
          <form id="acctPasswordForm" style="margin-bottom:10px;">
            <div class="acct-form-field"><label>Current Password</label><input id="acctCurrentPassword" type="password" autocomplete="current-password" required></div>
            <div class="acct-form-field"><label>New Password</label><input id="acctNewPassword" type="password" autocomplete="new-password" required minlength="8"></div>
            <!-- The customer API takes confirm_password as a real field. Sending
                 a copy of New Password would satisfy it while letting a typo
                 through unnoticed, so the traveller types it twice. -->
            <div class="acct-form-field"><label>Confirm New Password</label><input id="acctConfirmPassword" type="password" autocomplete="new-password" required minlength="8"></div>
            <button type="submit" class="btn btn-navy">Change Password</button>
            <div class="acct-msg" id="acctPasswordMsg"></div>
          </form>
          <h2 style="margin-top:26px;">Notification preferences</h2>
          <p style="color:var(--muted); font-size:13.5px; line-height:1.6; max-width:480px;">
            You currently receive in-app notifications for bookings, payments, and support updates —
            there's nothing to configure yet since email/SMS delivery isn't wired up. This section is
            reserved for when those channels go live.
          </p>
        </div>
      </div>
    </div>
  </div>
</div>

<div class="modal-overlay" id="acctConfirmOverlay">
  <div class="modal-card">
    <button class="modal-close" id="acctConfirmCloseBtn" type="button" aria-label="Close">&times;</button>
    <div id="acctConfirmBody"></div>
  </div>
</div>`;

  function ensureMarkup() {
    if (document.getElementById('accountModalOverlay')) return;   // index.html
    const host = document.createElement('div');
    host.innerHTML = MARKUP;
    while (host.firstChild) document.body.appendChild(host.firstChild);
  }

  /* LOAD THIS FILE FROM INSIDE <body>, never <head>. Everything below binds to
     elements that live in MARKUP, so the injection has to complete before those
     lines run — which means it cannot be deferred to DOMContentLoaded. The
     throw is deliberate: a silent no-op here would surface much later as a
     scattering of null-reference errors from the handlers instead. */
  if (!document.body) {
    throw new Error('account-center.js must be loaded from inside <body>, after it opens.');
  }
  ensureMarkup();

  /* =====================================================================
     Everything below is the original app.js implementation, unchanged apart
     from the null-guards described above.
     ===================================================================== */

/* ================================================================
   ACCOUNT CENTER — replaces the old separate dashboard.html.
   Every section below is a direct port of that page's logic, now
   living inside one modal on the homepage instead of its own page.
   ================================================================ */
/* authHeaders() (equivalent to getStoredAuth().access-based version that
   used to live here) now lives in assets/js/auth.js; money/fmtDate/fmtTime
   now live in shared/formatters.js. */

/* ---------- Modal open/close + tab switching ---------- */
const acctModalOverlay = document.getElementById('accountModalOverlay');
const acctLoadedTabs = new Set();
let acctCurrentUser = null;
/* The customer id the currently-cached profile / tab bodies / wishlist belong
   to. Logout clears the caches directly; this catches the OTHER way the account
   changes — a second sign-in without a sign-out, or a sign-in in one tab while
   this one still holds the first customer in memory (Issue #10). */
let acctCacheOwner = null;

/** The signed-in customer's id, read from the session JWT's `sub` claim — an
 *  identity that (unlike the raw access token) does not change on a token
 *  refresh, so the guard below never resets on a mere refresh of the SAME
 *  customer. Returns null when signed out or the token cannot be parsed. */
function acctSessionCustomerId() {
  const { access } = customerSession();
  if (!access || typeof access !== 'string') return null;
  const part = access.split('.')[1];
  if (!part) return null;
  try {
    const json = atob(part.replace(/-/g, '+').replace(/_/g, '/'));
    const sub = JSON.parse(json).sub;
    return sub == null ? null : String(sub);
  } catch (_) { return null; }
}

/** Drop every cached view when the session now belongs to a DIFFERENT customer,
 *  so the new person never sees the previous one's profile, bookings, wishlist
 *  or notifications (Issue #10: stale profile after account switching). The
 *  next open/tab load fetches their own data fresh. */
function acctEnsureSessionOwner() {
  const who = acctSessionCustomerId();
  if (who === null) return; // signed out — the logout path owns clearing
  if (acctCacheOwner !== null && who !== acctCacheOwner) {
    acctCurrentUser = null;
    acctLoadedTabs.clear();
    // resetWishlist is only wired up on the landing page (app.js configure);
    // the Wishlist module itself is loaded on EVERY page that shows hearts, so
    // reset it directly here too — otherwise the previous customer's saved set
    // and count survive the switch on a service page.
    if (typeof resetWishlist === 'function') resetWishlist();
    if (typeof Wishlist !== 'undefined' && Wishlist.reset) Wishlist.reset();
    // The currently-mounted tab is reloaded by goToAcctTab (its cache is now
    // cleared); clear the header chip too so it repaints for the new customer.
    document.getElementById('acctHeaderName') && (document.getElementById('acctHeaderName').textContent = '');
  }
  acctCacheOwner = who;
}

/** Paint the wishlist count badge(s) on the Wishlist tab. Hidden at zero so an
 *  empty wishlist shows no "0". Driven by the `wishlist:change` event the
 *  Wishlist module fires on every add / remove / load / reset (Issue #17). */
function setWishlistCount(n) {
  const count = Number(n) || 0;
  document.querySelectorAll('[data-wishlist-count]').forEach(el => {
    el.textContent = count > 0 ? String(count) : '';
    el.hidden = count === 0;
    el.setAttribute('aria-hidden', count === 0 ? 'true' : 'false');
  });
}
document.addEventListener('wishlist:change', e => {
  setWishlistCount(e && e.detail ? e.detail.count : 0);
});

function openAccountCenter(tab) {
  const { access } = customerSession();
  if (!access) {
    /* SIGNED OUT: the Login/Create modal, then the tab that was asked for.

       Where the modal exists (the landing page) it opens in place — no
       navigation — and the tab is parked for completeCustomerSignIn() in
       app.js to open after the OTP step. Where it does not, the visitor goes
       to the landing page's modal through the documented ?signin=1 handoff,
       and `next` brings them back here with ?account=<tab>, which
       handleServicePageIntent() below opens once they are signed in. */
    const wanted = tab || 'profile';
    if (authConfigured) {
      pendingTab = wanted;
      openAuth('login');
    } else {
      const back = location.pathname + '?account=' + encodeURIComponent(wanted);
      location.href = '/?signin=1&next=' + encodeURIComponent(back);
    }
    return;
  }
  // Issue #10: before showing anything, make sure the caches belong to the
  // customer who is signed in NOW, not whoever was last time.
  acctEnsureSessionOwner();
  acctModalOverlay.classList.add('open');
  document.body.style.overflow = 'hidden';
  // Seed the badge from the module's current count (it may have loaded before
  // this modal's markup existed), then the event keeps it in sync.
  if (typeof Wishlist !== 'undefined' && Wishlist.count) setWishlistCount(Wishlist.count());
  goToAcctTab(tab || 'profile');
  if (!acctCurrentUser) loadAcctHeaderProfile();
}
function closeAccountCenter() {
  acctModalOverlay.classList.remove('open');
  document.body.style.overflow = '';
  /* Hand the chat panel back to the floating widget. It is ONE panel that was
     moved in here, not a copy — leaving it inside a hidden modal would take the
     floating launcher's own target away with it. */
  if (typeof LiveChat !== 'undefined' && LiveChat.undock) LiveChat.undock();
  const mount = document.getElementById('acctChatMount');
  if (mount) delete mount.dataset.mounted;
}
document.getElementById('acctModalCloseBtn').addEventListener('click', closeAccountCenter);
acctModalOverlay.addEventListener('click', e => { if (e.target === acctModalOverlay) closeAccountCenter(); });

function goToAcctTab(name) {
  document.querySelectorAll('.acct-tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
  /* On phones the tabs are a sideways strip: bring the open one into view. */
  const strip = document.getElementById('acctTabs');
  const on = strip && strip.querySelector('.acct-tab.active');
  if (on && strip.scrollWidth > strip.clientWidth + 1) {
    strip.scrollTo({ left: on.offsetLeft - (strip.clientWidth - on.offsetWidth) / 2, behavior: 'smooth' });
  }
  document.querySelectorAll('.acct-panel').forEach(p => p.classList.toggle('active', p.id === `acctPanel-${name}`));
  if (!acctLoadedTabs.has(name)) {
    acctLoadedTabs.add(name);
    loadAcctTab(name);
  }
}
document.querySelectorAll('.acct-tab').forEach(tab => {
  tab.addEventListener('click', () => goToAcctTab(tab.dataset.tab));
});
function loadAcctTab(name) {
  if (name === 'profile') return loadAcctProfile();
  if (name === 'bookings') return loadAcctBookings();
  if (name === 'wishlist') return loadAcctWishlist();
  if (name === 'recently') return loadAcctRecentlyViewed();
  if (name === 'travellers') return loadAcctTravellers();
  if (name === 'notifications') return loadAcctNotifications();
  if (name === 'support') return loadAcctSupportCenter();
  if (name === 'reviews') return loadAcctReviews();
  if (name === 'rewards') return loadAcctRewards();
}

/* ---------------------------------------------------------------------
   Rewards (Feature 3) — DEMO loyalty programme. Simulated points with no
   monetary value; nothing here is money, redeemable or wired to payments.
   --------------------------------------------------------------------- */
function acctRewardsPoints(n) { return Number(n || 0).toLocaleString('en-IN'); }

function renderAcctRewards(summary, history) {
  const body = document.getElementById('acctRewardsBody');
  if (!body) return;
  const progress = summary.next_tier
    ? `<div class="rw-progress">
         <div class="rw-progress-head"><span>${escapeHtml(summary.tier)}</span><span>${escapeHtml(summary.next_tier)}</span></div>
         <div class="rw-bar"><span style="width:${Math.max(2, summary.progress_pct)}%"></span></div>
         <p class="rw-progress-note">${acctRewardsPoints(summary.points_to_next)} more points to ${escapeHtml(summary.next_tier)}</p>
       </div>`
    : '<p class="rw-progress-note">You’re at our top demo tier.</p>';
  const rewards = (summary.rewards || []).map(r => `
    <li class="rw-reward ${r.can_redeem ? 'is-ready' : ''}">
      <span class="rw-reward-title">${escapeHtml(r.title)}</span>
      <span class="rw-reward-pts">${acctRewardsPoints(r.points)} pts</span>
      <span class="rw-reward-state">${r.can_redeem ? 'Available' : `${acctRewardsPoints(r.points - summary.points_balance)} more`}</span>
    </li>`).join('');
  const rows = (history.entries || []).map(e => `
    <tr>
      <td>${escapeHtml(e.description)}${e.reference ? `<span class="rw-ref">${escapeHtml(e.reference)}</span>` : ''}</td>
      <td>${fmtDate(e.created_at)}</td>
      <td class="rw-delta ${e.delta >= 0 ? 'pos' : 'neg'}">${e.delta >= 0 ? '+' : ''}${acctRewardsPoints(e.delta)}</td>
      <td>${acctRewardsPoints(e.balance_after)}</td>
    </tr>`).join('');
  body.innerHTML = `
    <p class="rw-note"><span class="acct-demo-badge">Demo</span> A demo rewards experience — points are simulated and have no monetary value. They can’t be redeemed for money and don’t affect any price, payment or refund.</p>
    <div class="rw-top">
      <div class="rw-tier">
        <i data-jp-icon="crown" class="rw-crown"></i>
        <div><span class="rw-tier-label">Your tier</span><b class="rw-tier-name">${escapeHtml(summary.tier)}</b></div>
      </div>
      <div class="rw-balance">
        <span class="rw-balance-label">Points balance</span>
        <b class="rw-balance-value">${acctRewardsPoints(summary.points_balance)}</b>
        <span class="rw-balance-sub">${acctRewardsPoints(summary.lifetime_points)} lifetime</span>
      </div>
    </div>
    ${progress}
    <h3 class="rw-h3">Rewards overview <small>preview only</small></h3>
    <ul class="rw-rewards">${rewards}</ul>
    <h3 class="rw-h3">Earn points (demo)</h3>
    <div class="rw-earn">
      <label class="rw-earn-label" for="rwEarnAmount">Simulate an eligible booking amount (₹)</label>
      <div class="rw-earn-row">
        <input id="rwEarnAmount" type="number" min="0" max="10000000" step="500" value="12000" inputmode="numeric">
        <button type="button" class="btn btn-primary btn-sm" id="rwEarnBtn">Earn demo points</button>
      </div>
      <p class="rw-earn-note">Earns ${summary.earn_per_100} demo points per ₹100 — a simulation, no booking or payment is made.</p>
    </div>
    <h3 class="rw-h3">Points history</h3>
    <div class="acct-table-wrap"><table class="acct-table rw-table">
      <thead><tr><th>Activity</th><th>Date</th><th>Points</th><th>Balance</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="4" class="acct-empty">No activity yet.</td></tr>'}</tbody>
    </table></div>`;
  if (window.JPIcon && JPIcon.mount) JPIcon.mount(body);
  const btn = document.getElementById('rwEarnBtn');
  if (btn) btn.addEventListener('click', acctRewardsEarn);
}

async function acctRewardsEarn() {
  const input = document.getElementById('rwEarnAmount');
  const btn = document.getElementById('rwEarnBtn');
  const amount = Math.max(0, Math.min(10000000, Number(input && input.value) || 0));
  if (btn) { btn.disabled = true; btn.textContent = 'Earning…'; }
  try {
    await axios.post(`${API_BASE}/api/customer/loyalty/simulate-earn`,
      { amount_inr: amount, reference: null }, { headers: customerHeaders() });
    await loadAcctRewards();   // re-render with the new balance + history
  } catch {
    if (btn) { btn.disabled = false; btn.textContent = 'Earn demo points'; }
  }
}

async function loadAcctRewards() {
  const body = document.getElementById('acctRewardsBody');
  if (body && window.DS && DS.skeleton) DS.skeleton(body, 'row', 3);
  try {
    const [sum, hist] = await Promise.all([
      axios.get(`${API_BASE}/api/customer/loyalty`, { headers: customerHeaders() }),
      axios.get(`${API_BASE}/api/customer/loyalty/history`, { headers: customerHeaders() }),
    ]);
    renderAcctRewards(sum.data, hist.data);
  } catch (err) {
    if (body) body.innerHTML = '<div class="acct-empty">Could not load your rewards. Please try again.</div>';
  }
}

/* Every dropdown item (desktop + mobile) and profile-chip toggle */
document.querySelectorAll('[data-acct-tab]').forEach(link => {
  link.addEventListener('click', e => {
    e.preventDefault();
    document.getElementById('profileDropdown')?.classList.remove('open');
    document.getElementById('profileChipBtn')?.classList.remove('open');
    mobileNav?.classList.remove('open');
    openAccountCenter(link.dataset.acctTab);
  });
});
const profileChipBtn = document.getElementById('profileChipBtn');
const profileDropdown = document.getElementById('profileDropdown');
/* Absent on the booking pages, which carry their own header. */
if (profileChipBtn && profileDropdown) {
  profileChipBtn.addEventListener('click', e => {
    e.stopPropagation();
    const open = profileDropdown.classList.toggle('open');
    profileChipBtn.classList.toggle('open', open);
  });
  document.addEventListener('click', () => {
    profileDropdown.classList.remove('open');
    profileChipBtn.classList.remove('open');
  });
}

function doAccountLogout() {
  const { access } = customerSession();
  axios.post(`${API_BASE}/api/customer/auth/logout`, {}, { headers: { Authorization: `Bearer ${access}` } }).catch(() => {});
  /* BOTH namespaces: clearStoredAuth is rebound to the customer one by app.js,
     but only on index.html — elsewhere it cleared an empty `jwt_*` and left the
     real session in place, so Logout appeared to do nothing. */
  if (typeof clearCustomerAuth === 'function') clearCustomerAuth();
  clearStoredAuth();
  acctCurrentUser = null;
  acctCacheOwner = null;
  acctLoadedTabs.clear();
  resetWishlist();
  // Same reason as the account-switch guard: reset the Wishlist module directly
  // so the hearts and count clear on logout even on a service page, where
  // resetWishlist() is the no-op default (configure runs only on the landing page).
  if (typeof Wishlist !== 'undefined' && Wishlist.reset) Wishlist.reset();
  /* Issue #10 chat teardown: the customer's support conversation, unread badge
     and live socket must not cross into the next account on this browser.
     LiveChat.reset() drops the socket and forgets the thread; it deliberately
     leaves the ChatOutbox (persisted per conversation_id) untouched, so unsent
     drafts neither break nor leak across accounts. */
  if (typeof LiveChat !== 'undefined' && LiveChat.reset) LiveChat.reset();
  closeAccountCenter();
  renderAuthNav();
}
document.getElementById('profileLogoutBtn')?.addEventListener('click', doAccountLogout);
/* #mobileLogoutLink was the drawer's own Logout. The drawer no longer carries
   account controls — profile-menu.js's dropdown is the one place to sign out,
   at every width — so there is nothing left to bind. */

/* ---------- Profile (header + editable form) ---------- */
/* The customer record names two of these differently from the old platform
   `users` row this form was written against: `dob` is `date_of_birth`, and the
   single `address` line is `address_line1`. Reading the old names returned
   undefined and quietly blanked both fields on every load. */
async function loadAcctHeaderProfile() {
  try {
    const { data } = await axios.get(`${API_BASE}/api/customer/auth/me`, { headers: customerHeaders() });
    acctCurrentUser = data;
    /* Issue #6: a passwordless (OTP-only) account or a guest has no password to
       change, so there is nothing for the Change Password form to do. Hide the
       Settings tab (which is only that form today) and never leave its panel
       active. The form is shown again automatically for a password account. */
    const showPw = !!data.has_password;
    const pwTab = document.querySelector('#acctTabs .acct-tab[data-tab="settings"]');
    const pwPanel = document.getElementById('acctPanel-settings');
    if (pwTab) pwTab.style.display = showPw ? '' : 'none';
    if (!showPw && pwPanel && pwPanel.classList.contains('active')) {
      pwPanel.classList.remove('active');
      if (typeof goToAcctTab === 'function') goToAcctTab('profile');
    }
    const initials = data.full_name.trim().split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase() || 'U';
    document.getElementById('acctHeaderAvatar').textContent = initials;
    document.getElementById('acctHeaderName').textContent = data.full_name;
    /* A GUEST HAS NO ADDRESS TO SHOW, and the line under the name is where the
       account type belongs instead. The server sends `email: null` for a guest
       rather than the placeholder its row carries, so this is the only place
       that has to know what to put there. */
    document.getElementById('acctHeaderEmail').textContent =
      data.is_guest ? 'Account type: Guest' : (data.email || '');
    document.getElementById('acctHeaderEmail').classList.toggle('is-guest', !!data.is_guest);
    /* Signing in is what a guest does instead of signing out, and the panel
       says so once, at the top, rather than on every tab. */
    const modal = document.getElementById('acctHeaderEmail').closest('.modal-card');
    if (modal) modal.classList.toggle('acct-guest', !!data.is_guest);
  } catch (err) { /* header just won't populate this cycle */ }
}
async function loadAcctProfile() {
  /* SKELETON WHILE THE ONE /me CALL IS IN FLIGHT. The form's fields shimmer
     rather than showing empty boxes that then fill — the same "content is
     arriving" signal the rest of the site uses. Removed in `finally`, so a
     failed load reveals the (blank) form to try again rather than shimmering
     forever. */
  const form = document.getElementById('acctProfileForm');
  if (form) form.classList.add('is-skeleton');
  try {
    const { data } = await axios.get(`${API_BASE}/api/customer/auth/me`, { headers: customerHeaders() });
    acctCurrentUser = data;
    document.getElementById('acctProfileName').value = data.full_name || '';
    /* A guest has no email; the field is disabled either way, so an empty one
       simply reads as "Email" with nothing under it rather than a placeholder. */
    document.getElementById('acctProfileEmail').value = data.email || '';
    document.getElementById('acctProfileMobile').value = data.mobile || '';
    document.getElementById('acctProfileGender').value = data.gender || '';
    document.getElementById('acctProfileDob').value = data.date_of_birth || '';
    document.getElementById('acctProfileCountry').value = data.country || '';
    document.getElementById('acctProfileState').value = data.state || '';
    document.getElementById('acctProfileCity').value = data.city || '';
    document.getElementById('acctProfileAddress').value = data.address_line1 || '';
  } catch (err) { /* fields stay blank */ }
  finally { if (form) form.classList.remove('is-skeleton'); }
}

/* ---------- Profile form: inline validation ----------
   The three fields a booking needs are name, email and mobile. Email is the
   login identifier and disabled, so it is never in question; the two that the
   traveller can edit are checked here before the PATCH goes out. A guest is
   exempt from the mobile rule — an anonymous session has no number and no way
   to be reached at one, and blocking their save would trap them on a screen
   they cannot complete. */
function acctFieldError(id, message) {
  const input = document.getElementById(id);
  const field = input && input.closest('.acct-form-field');
  const err = field && field.querySelector('.af-err');
  if (field) field.classList.toggle('af-invalid', !!message);
  if (err) err.textContent = message || '';
  return !message;
}
function validateAcctProfile() {
  let firstBad = null;
  const name = document.getElementById('acctProfileName').value.trim();
  if (!acctFieldError('acctProfileName', name ? '' : 'Please enter your full name.') && !firstBad) {
    firstBad = 'acctProfileName';
  }
  const mobile = document.getElementById('acctProfileMobile').value.trim();
  const isGuest = !!(acctCurrentUser && acctCurrentUser.is_guest);
  let mobileMsg = '';
  if (!isGuest && !mobile) mobileMsg = 'Please enter a mobile number.';
  /* A light format check — 7 to 15 digits, the ITU range — so an obvious typo
     is caught here rather than by the server. Spaces, +, - and () are allowed
     and ignored. Empty is handled above, so a blank guest field never fails. */
  else if (mobile && (mobile.replace(/[^\d]/g, '').length < 7 || mobile.replace(/[^\d]/g, '').length > 15)) {
    mobileMsg = 'Please enter a valid mobile number.';
  }
  if (!acctFieldError('acctProfileMobile', mobileMsg) && !firstBad) firstBad = 'acctProfileMobile';
  if (firstBad) document.getElementById(firstBad).focus();
  return !firstBad;
}
/* Clear a field's error the moment the traveller starts fixing it. */
['acctProfileName', 'acctProfileMobile'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('input', () => acctFieldError(id, ''));
});
document.getElementById('acctProfileForm').addEventListener('submit', async e => {
  e.preventDefault();
  const msg = document.getElementById('acctProfileMsg');
  const btn = document.getElementById('acctProfileSaveBtn');
  /* Client-side gate first: a required field that is empty never reaches the
     server, and the traveller is shown exactly which one and why. */
  if (!validateAcctProfile()) {
    msg.textContent = '';
    msg.className = 'acct-msg';
    return;
  }
  btn.classList.add('is-saving');
  btn.disabled = true;
  try {
    /* PATCH, not PUT: every field on CustomerProfileUpdateRequest is optional
       and only what is sent gets written, so the columns this form has no
       input for (address_line2, postal_code, profile_photo) are left alone
       rather than being nulled on every save.

       The email is deliberately absent — it is the login identifier, and no
       endpoint changes it. The field is `disabled` in the markup. */
    /* MOBILE IS NEVER SENT AS null. The `customers.mobile` column is NOT NULL,
       so `mobile: value || null` — the old shape — turned an empty box into a
       500 the moment anyone (a guest editing only their name, say) saved without
       one. It is a mandatory field, validated non-empty for real accounts above;
       here it is simply OMITTED when blank, so PATCH leaves whatever the row
       already holds rather than trying to null a column that cannot be null.
       The other fields are genuinely nullable and keep the `|| null` clear. */
    const payload = {
      full_name: document.getElementById('acctProfileName').value.trim(),
      gender: document.getElementById('acctProfileGender').value || null,
      date_of_birth: document.getElementById('acctProfileDob').value || null,
      country: document.getElementById('acctProfileCountry').value.trim() || null,
      state: document.getElementById('acctProfileState').value.trim() || null,
      city: document.getElementById('acctProfileCity').value.trim() || null,
      address_line1: document.getElementById('acctProfileAddress').value.trim() || null,
    };
    const mobileVal = document.getElementById('acctProfileMobile').value.trim();
    if (mobileVal) payload.mobile = mobileVal;
    const { data } = await axios.patch(`${API_BASE}/api/customer/profile`, payload,
      { headers: customerHeaders() });
    setStoredAuth(getStoredAuth().access, getStoredAuth().refresh, data.full_name, 'customer', data.id);
    renderAuthNav();
    loadAcctHeaderProfile();
    msg.textContent = 'Profile updated.';
    msg.className = 'acct-msg success is-in';
    /* SUCCESS ANIMATION. The button flips to a drawn checkmark for a beat, then
       settles back to its label — a confirmation the save landed without a
       toast or a jump. The class drives a CSS keyframe (main.css); under
       reduced motion the global switch flattens it to an instant swap. */
    btn.classList.remove('is-saving');
    btn.classList.add('is-saved');
    setTimeout(() => btn.classList.remove('is-saved'), 1600);
  } catch (err) {
    msg.textContent = apiErrorText(err, 'Failed to update profile.');
    msg.className = 'acct-msg error is-in';
    btn.classList.remove('is-saving');
  } finally {
    btn.disabled = false;
  }
});
document.getElementById('acctPasswordForm').addEventListener('submit', async e => {
  e.preventDefault();
  const msg = document.getElementById('acctPasswordMsg');
  const next = document.getElementById('acctNewPassword').value;
  const confirm = document.getElementById('acctConfirmPassword').value;
  if (next !== confirm) {
    msg.textContent = 'Both new passwords must match.';
    msg.className = 'acct-msg error';
    document.getElementById('acctConfirmPassword').focus();
    return;
  }
  try {
    await axios.post(`${API_BASE}/api/customer/auth/change-password`, {
      current_password: document.getElementById('acctCurrentPassword').value,
      new_password: next,
      confirm_password: confirm,
    }, { headers: customerHeaders() });
    msg.textContent = 'Password changed successfully.';
    msg.className = 'acct-msg success';
    e.target.reset();
  } catch (err) {
    msg.textContent = apiErrorText(err, 'Failed to change password.');
    msg.className = 'acct-msg error';
  }
});

/* ---------- Bookings (list, cancel, confirmation/timeline) ----------
   Reads the real `GET /api/customer/bookings` (migration 0053) — every field
   below (booking_ref, product_type, airline, origin_city, total_amount,
   passengers[], payments[]) is what that response actually carries. Only
   flight bookings exist server-side today (hotels/cruises/packages are still
   the client-side demo in booking-store.js — see BookingApi.isLive); this
   renders whatever `product_type`s the endpoint returns, so it needs no
   further change once the others are real too. */
/* The product mark on a booking row. These were four more blocks of raw path
   data -- a fourth plane, a third hotel and a second ship, all drawn slightly
   differently from the ones in the nav directly above them. Names now, so a
   flight booking in this list and Flights in the header are the same plane. */
const TYPE_ICONS = {
  flight: 'plane', hotel: 'bedDouble', cruise: 'ship', package: 'palmtree',
};
let allBookingsCache = [];

/* My Trips: everything the customer has booked, flight and hotel together.
   Two tables, two endpoints (see migration 0055's isolation reasoning), one
   list here — a hotel row is aliased onto the field names the flight-shaped
   rendering below already reads (`travel_date`, `passengers`) so bookingTitle/
   bookingRoute/showAcctConfirmation/the row and card renderers below need a
   handful of `product_type === 'hotel'` branches, not a second copy of each. */
async function fetchAllCustomerBookings() {
  const [flightsRes, hotelsRes, packagesRes] = await Promise.allSettled([
    axios.get(`${API_BASE}/api/customer/bookings`, { headers: customerHeaders() }),
    axios.get(`${API_BASE}/api/customer/hotel-bookings`, { headers: customerHeaders() }),
    axios.get(`${API_BASE}/api/customer/package-bookings`, { headers: customerHeaders() }),
  ]);
  if (flightsRes.status === 'rejected' && hotelsRes.status === 'rejected' && packagesRes.status === 'rejected') {
    throw flightsRes.reason;
  }
  const flights = flightsRes.status === 'fulfilled' ? flightsRes.value.data : [];
  const hotels = hotelsRes.status === 'fulfilled' ? hotelsRes.value.data : [];
  const packages = packagesRes.status === 'fulfilled' ? packagesRes.value.data : [];
  const merged = [
    ...flights,
    ...hotels.map(h => ({ ...h, travel_date: h.check_in_date, passengers: h.guests || [] })),
    ...packages.map(p => ({ ...p, travel_date: p.departure_date, passengers: p.travellers || [] })),
  ];
  merged.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  return merged;
}

function bookingTitle(b) {
  if (b.product_type === 'flight') return `${b.airline || 'Flight'} ${b.flight_number || ''}`.trim();
  if (b.product_type === 'hotel') return b.hotel_name || `Hotel — ${b.booking_ref}`;
  if (b.product_type === 'package') return b.package_name || `Package — ${b.booking_ref}`;
  return `${b.product_type} — ${b.booking_ref}`;
}
function bookingRoute(b) {
  if (b.product_type === 'hotel') return b.hotel_location || '';
  if (b.product_type === 'package') return b.package_days ? `${b.package_days} day${b.package_days === 1 ? '' : 's'}` : '';
  if (!b.origin_city && !b.destination_city) return '';
  return `${b.origin_city || b.origin_code || ''} → ${b.destination_city || b.destination_code || ''}`;
}
function renderTimeline(booking) {
  if (booking.status === 'cancelled') {
    return `<div class="timeline">
      <div class="tl-step done"><span class="tl-dot"></span><span class="tl-label">Booked</span></div>
      <div class="tl-line done"></div>
      <div class="tl-step cancelled-step"><span class="tl-dot"></span><span class="tl-label">Cancelled</span></div>
    </div>`;
  }
  const isPastTravel = booking.travel_date && new Date(booking.travel_date) < new Date();
  const confirmedDone = booking.status === 'confirmed' || booking.status === 'completed';
  const completedDone = booking.status === 'completed' || (confirmedDone && isPastTravel);
  const steps = [{ label: 'Booked', done: true }, { label: 'Confirmed', done: confirmedDone }, { label: 'Completed', done: completedDone }];
  return `<div class="timeline">${steps.map((s, i) => `
    ${i > 0 ? `<div class="tl-line ${steps[i - 1].done ? 'done' : ''}"></div>` : ''}
    <div class="tl-step ${s.done ? 'done' : ''}"><span class="tl-dot"></span><span class="tl-label">${s.label}</span></div>
  `).join('')}</div>`;
}
function closeAcctTicket() { document.getElementById('acctConfirmOverlay').classList.remove('open'); }
document.getElementById('acctConfirmCloseBtn').addEventListener('click', closeAcctTicket);

/* VIEW TICKET = THE TICKET DOCUMENT THE BOOKING FLOW ALREADY PRODUCES.
   booking-ticket.js renders the one ticket (Download / Print / Email on the
   confirmation screen use it), and booking-store.js owns the translation from a
   server booking to the shape it reads. Profile -> Bookings reuses both rather
   than keeping a second ticket layout. Pages that do not already carry those
   scripts (the landing page, for one) load them on demand.

   Ownership needs no extra check here: the booking is looked up by reference in
   the list the customer API returned for THIS session, so a reference that is
   not theirs is simply not found. */
const ACCT_TICKET_SCRIPTS = ['assets/js/booking-store.js', 'assets/js/booking-ticket.js'];
let acctTicketScriptsPromise = null;
function ensureAcctTicketScripts() {
  if (typeof BookingStore !== 'undefined' && typeof BookingTicket !== 'undefined') return Promise.resolve(true);
  if (!acctTicketScriptsPromise) {
    const load = src => new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = src; el.onload = resolve; el.onerror = reject;
      document.head.appendChild(el);
    });
    acctTicketScriptsPromise = (async () => {
      if (typeof BookingStore === 'undefined') await load(ACCT_TICKET_SCRIPTS[0]);
      if (typeof BookingTicket === 'undefined') await load(ACCT_TICKET_SCRIPTS[1]);
      return true;
    })().catch(() => { acctTicketScriptsPromise = null; return false; });
  }
  return acctTicketScriptsPromise;
}

async function viewAcctTicket(bookingRef, action = 'view') {
  const booking = allBookingsCache.find(b => b.booking_ref === bookingRef);
  if (!booking) return;
  const ready = await ensureAcctTicketScripts();
  if (!ready || typeof BookingStore === 'undefined' || typeof BookingStore.fromApi !== 'function') {
    /* Only reached when the two ticket scripts could not load. Logged, because
       a silent fallback to the old compact panel is exactly how a stale or
       blocked script goes unnoticed. */
    console.warn('E-ticket scripts unavailable; showing the basic booking panel instead.');
    return showAcctConfirmation(bookingRef);
  }
  const convert = booking.product_type === 'hotel' ? BookingStore.fromHotelApi
    : booking.product_type === 'package' ? BookingStore.fromPackageApi : BookingStore.fromApi;
  BookingTicket.handle(action, convert(booking));
}

async function showAcctConfirmation(bookingRef) {
  const booking = allBookingsCache.find(b => b.booking_ref === bookingRef);
  if (!booking) return;
  const payment = (booking.payments || [])[booking.payments.length - 1];
  const reference = booking.booking_ref;
  const isFlight = booking.product_type === 'flight';
  const isHotel = booking.product_type === 'hotel';
  const isPackage = booking.product_type === 'package';
  const contact = (booking.passengers || []).find(p => p.is_contact) || (booking.passengers || [])[0];

  const itemTitle = isFlight
    ? `${booking.airline || ''} · ${booking.cabin_class || ''}`
    : bookingTitle(booking);
  const sourceDestRow = isFlight ? `
        <div class="confirm-row"><span>From</span><span>${escapeHtml(booking.origin_city || booking.origin_code || '—')}</span></div>
        <div class="confirm-row"><span>To</span><span>${escapeHtml(booking.destination_city || booking.destination_code || '—')}</span></div>`
    : isHotel ? `
        <div class="confirm-row"><span>Property</span><span>${escapeHtml(booking.hotel_name || '—')}</span></div>
        <div class="confirm-row"><span>Location</span><span>${escapeHtml(booking.hotel_location || '—')}</span></div>` : '';
  const timeRow = isFlight
    ? `<div class="confirm-row"><span>Time</span><span>${escapeHtml(booking.departure_time || '—')} – ${escapeHtml(booking.arrival_time || '—')}</span></div>` : '';
  const seatRow = isFlight
    ? `<div class="confirm-row"><span>Seat Number</span><span>Assigned at check-in</span></div>` : '';
  const stayRow = isHotel ? `
        <div class="confirm-row"><span>Room</span><span>${escapeHtml(booking.room_name || '—')}</span></div>
        <div class="confirm-row"><span>Check-in</span><span>${fmtDate(booking.check_in_date)}</span></div>
        <div class="confirm-row"><span>Check-out</span><span>${fmtDate(booking.check_out_date)}</span></div>
        <div class="confirm-row"><span>Nights</span><span>${escapeHtml(booking.nights ?? '—')}</span></div>` : '';
  const tripRow = isPackage ? `
        <div class="confirm-row"><span>Destination</span><span>${escapeHtml(booking.package_name || '—')}</span></div>
        <div class="confirm-row"><span>Duration</span><span>${escapeHtml(booking.package_days ? booking.package_days + ' days' : '—')}</span></div>
        <div class="confirm-row"><span>Departure date</span><span>${fmtDate(booking.departure_date)}</span></div>` : '';

  const qrUrl = `https://api.qrserver.com/v1/create-qr-code/?size=140x140&data=${encodeURIComponent(reference)}`;

  document.getElementById('acctConfirmBody').innerHTML = `
    <div class="ticket-head">
      <img src="assets/images/jackpots-logo-full.png" alt="JackPots World Tours & Travels">
      <div>
        <div class="th-name">${escapeHtml(itemTitle)}</div>
      </div>
    </div>
    ${renderTimeline(booking)}
    <div class="confirm-row"><span>Booking Reference</span><span>${escapeHtml(reference)}</span></div>
    ${booking.pnr ? `<div class="confirm-row"><span>PNR</span><span>${escapeHtml(booking.pnr)}</span></div>` : ''}
    <div class="confirm-row"><span>${isHotel ? 'Guest Name' : isPackage ? 'Traveller Name' : 'Passenger Name'}</span><span>${escapeHtml(contact ? `${contact.first_name} ${contact.last_name}` : (acctCurrentUser?.full_name || '—'))}</span></div>
    <div class="confirm-row"><span>Type</span><span style="text-transform:capitalize">${booking.product_type}</span></div>
    ${sourceDestRow}
    ${!isHotel && !isPackage ? `<div class="confirm-row"><span>Date</span><span>${fmtDate(booking.travel_date)}</span></div>` : ''}
    ${timeRow}
    ${seatRow}
    ${stayRow}
    ${tripRow}
    <div class="confirm-row"><span>${isHotel ? 'Guests' : isPackage ? 'Travellers' : 'Passengers'}</span><span>${(booking.passengers || []).length || 1}</span></div>
    <div class="confirm-row"><span>Booking Status</span><span style="text-transform:capitalize">${booking.status}</span></div>
    ${payment ? `<div class="confirm-row"><span>Payment Status</span><span style="text-transform:capitalize">${payment.status}</span></div>` : ''}
    <div class="confirm-row"><span>Total Amount</span><span>${money(booking.total_amount)}</span></div>
    <div class="confirm-row"><span>Booked On</span><span>${fmtDate(booking.created_at)}</span></div>
    ${payment ? `
      <div class="confirm-row"><span>Payment Method</span><span style="text-transform:capitalize">${payment.method}</span></div>
      ${payment.provider_reference ? `<div class="confirm-row"><span>Transaction Ref</span><span>${escapeHtml(payment.provider_reference)}</span></div>` : ''}
    ` : ''}
    <div class="ticket-qr">
      <img src="${qrUrl}" alt="Booking QR code" width="140" height="140">
      <div class="tq-ref">${reference}</div>
    </div>
    <div class="ticket-support">Need help with this booking? Call +91 12345 67890 or email info@jackpotsworldtours.com</div>
    <div class="ticket-actions">
      <button type="button" class="btn btn-coral btn-sm" id="ticketDownloadBtn">Download PDF</button>
      <button type="button" class="btn btn-navy btn-sm" id="ticketPrintBtn">Print Ticket</button>
      <button type="button" class="btn btn-navy btn-sm" id="ticketShareBtn">Share Ticket</button>
      <button type="button" class="btn btn-ghost btn-sm" id="ticketCloseBtn">Close</button>
    </div>
  `;
  document.getElementById('acctConfirmOverlay').classList.add('open');

  document.getElementById('ticketDownloadBtn').addEventListener('click', () => window.print());
  document.getElementById('ticketPrintBtn').addEventListener('click', () => window.print());
  document.getElementById('ticketCloseBtn').addEventListener('click', closeAcctTicket);
  document.getElementById('ticketShareBtn').addEventListener('click', async () => {
    const shareText = `My ${booking.product_type} booking with JackPots World Tours & Travels — Ref ${reference}`;
    if (navigator.share) {
      try { await navigator.share({ title: 'JackPots World Tours & Travels — Booking Ticket', text: shareText }); }
      catch (err) { /* user cancelled the native share sheet */ }
      return;
    }
    const withTimeout = (promise, ms) => Promise.race([
      promise, new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), ms)),
    ]);
    try {
      await withTimeout(navigator.clipboard.writeText(shareText), 2000);
      alert('Ticket details copied to clipboard.');
    } catch (err) {
      prompt('Copy your ticket details:', shareText);
    }
  });
}

/* WHICH LISTED BOOKINGS CAN STILL BE PAID.
   Kept in step with GATEWAY_API in booking-products.js and MB_GATEWAY_API in
   my-bookings.js: a product belongs here only once it has both a checkout and
   a reconcile endpoint on the server. Cruises have neither, which is why they
   are absent rather than forgotten.

   Status is compared lowercase because this panel renders the server's own
   value; BookingStore's Title-Cased copy is a different shape on a different
   screen, and assuming one here would silently offer nothing. */
const ACCT_PAYABLE_TYPES = ['flight', 'hotel', 'package'];
const acctPayable = b => {
  if (ACCT_PAYABLE_TYPES.indexOf(b.product_type) === -1) return false;
  if (b.status !== 'pending') return false;
  if (typeof BookingPay === 'undefined') return true;
  // Refunded money is not re-payable, and a hold that has run out is over.
  if (BookingPay.isRefunded(b.payments)) return false;
  if (BookingPay.windowClosed(b.created_at)) return false;
  return true;
};

/** What to show instead of a Pay button, when there is a reason. */
const acctUnpayableNote = b => {
  if (ACCT_PAYABLE_TYPES.indexOf(b.product_type) === -1) return '';
  if (b.status !== 'pending' || typeof BookingPay === 'undefined') return '';
  if (BookingPay.isRefunded(b.payments)) return 'Refunded';
  if (BookingPay.windowClosed(b.created_at)) return 'Payment window closed';
  return '';
};

function bookingRowHtml(b) {
  const route = bookingRoute(b);
  return `
    <div class="acct-row">
      <div class="ar-icon">${typeof JPIcon !== 'undefined' ? JPIcon.html(TYPE_ICONS[b.product_type] || TYPE_ICONS.package, { className: 'icon jpi-field' }) : ''}</div>
      <div class="ar-main">
        <div class="ar-title">${escapeHtml(bookingTitle(b))}</div>
        <div class="ar-sub">${route ? escapeHtml(route) + ' · ' : ''}Booked ${fmtDate(b.created_at)} ${b.travel_date ? '· Travel ' + fmtDate(b.travel_date) : ''}</div>
      </div>
      <span class="badge ${b.status}">${escapeHtml(b.status)}</span>
      <div class="ar-amount">${money(b.total_amount)}</div>
      ${acctPayable(b)
        ? `<button type="button" class="btn btn-coral btn-sm" data-pay-id="${b.booking_ref}">Pay now</button>`
        : (acctUnpayableNote(b) ? `<span class="badge">${escapeHtml(acctUnpayableNote(b))}</span>` : '')}
      <button type="button" class="btn btn-navy btn-sm" data-confirm-id="${b.booking_ref}">View Ticket</button>
      ${b.status !== 'cancelled' ? `<button type="button" class="btn btn-danger btn-sm" data-cancel-id="${b.booking_ref}">Cancel</button>` : ''}
    </div>`;
}
async function cancelBookingById(bookingRef, onSuccess) {
  if (!confirm('Cancel this booking?')) return;
  /* JPH###### is a hotel booking, JPP###### a package booking (each its own
     table/sequence — see migrations 0055/0056); everything else is flight. */
  const path = /^JPH/.test(bookingRef) ? 'hotel-bookings'
    : /^JPP/.test(bookingRef) ? 'package-bookings' : 'bookings';
  try {
    await axios.post(`${API_BASE}/api/customer/${path}/${bookingRef}/cancel`, {}, { headers: customerHeaders() });
    if (typeof onSuccess === 'function') await onSuccess();
  } catch (err) { alert(apiErrorText(err, 'Failed to cancel booking.')); }
}
function wireBookingRowActions(container) {
  /* PAY WHERE THE TRAVELLER ALREADY IS.

     This used to navigate to my-bookings.html, which meant a traveller who
     pressed Pay in a light modal landed on a dark full page mid-payment. The
     jolt is not cosmetic: changing everything on screen at the moment somebody
     is about to part with money is exactly when they stop trusting the page.

     BookingPay draws its own overlay and runs the same sequence my-bookings.html
     runs -- one implementation, two mount points -- so paying here costs a
     second copy of nothing. */
  container.querySelectorAll('[data-pay-id]').forEach(btn => btn.addEventListener('click', () => {
    const ref = btn.dataset.payId;
    const b = (allBookingsCache || []).find(x => x.booking_ref === ref) || {};
    if (typeof BookingPay === 'undefined') {
      window.location.href = '/my-bookings?pay=' + encodeURIComponent(ref);
      return;
    }
    BookingPay.open({
      ref: ref,
      kind: b.product_type,
      title: bookingTitle(b),
      onUnavailable: (msg) => {
        if (typeof showToast === 'function') showToast(msg, true);
        else alert(msg);
      },
      onDone: async () => { await loadAcctBookings(); },
    });
  }));
  container.querySelectorAll('[data-confirm-id]').forEach(btn => btn.addEventListener('click', () => viewAcctTicket(btn.dataset.confirmId)));
  container.querySelectorAll('[data-cancel-id]').forEach(btn => {
    btn.addEventListener('click', () => cancelBookingById(btn.dataset.cancelId, async () => {
      await loadAcctBookings();
      loadUpcomingJourney();
    }));
  });
}
async function loadAcctBookings() {
  const container = document.getElementById('acctBookingsList');
  // A shaped skeleton while the request is genuinely in flight, instead of the
  // word "Loading" — the design system's own row skeleton, overwritten the
  // moment the rows (or the empty state) arrive. No faked progress.
  if (container && window.DS && DS.skeleton) DS.skeleton(container, 'row', 3);
  try {
    const data = await fetchAllCustomerBookings();
    allBookingsCache = data;
    if (!data.length) {
      container.innerHTML = '<div class="acct-empty">No bookings yet — go find your next trip!</div>';
      return;
    }
    container.innerHTML = data.map(b => bookingRowHtml(b)).join('');
    wireBookingRowActions(container);
    ensureAcctTicketScripts();   // warm, so View Ticket opens inside the click
  } catch (err) {
    container.innerHTML = '<div class="acct-empty">Failed to load bookings.</div>';
  }
}

/* ---------- Homepage: Your Upcoming Journey ---------- */
let upcomingCountdownTimer = null;

function upcomingCardHtml(entry) {
  const { booking, when } = entry;
  const isFlight = booking.product_type === 'flight';
  const isHotel = booking.product_type === 'hotel';
  const isPackage = booking.product_type === 'package';
  const fromTo = isFlight
    ? `<span>${escapeHtml(booking.origin_city || booking.origin_code || '')} &rarr; ${escapeHtml(booking.destination_city || booking.destination_code || '')}</span>`
    : isHotel ? `<span>${escapeHtml(booking.hotel_location || '')}</span>`
    : isPackage ? `<span>${escapeHtml(booking.package_days ? booking.package_days + ' days' : '')}</span>` : '';
  const timeSpan = isFlight ? `<span>Time: <b>${escapeHtml(booking.departure_time || '—')}</b></span>` : '';
  const seatSpan = isFlight ? `<span>Seat: <b>Assigned at check-in</b></span>` : '';
  const dateLabel = isHotel ? 'Check-in' : isPackage ? 'Departure' : 'Date';
  const stayMeta = isHotel ? `<span>Check-out: <b>${fmtDate(booking.check_out_date)}</b></span><span>Room: <b>${escapeHtml(booking.room_name || '—')}</b></span>` : '';
  return `
    <div class="upcoming-card" data-upcoming-id="${booking.booking_ref}" data-upcoming-when="${when.toISOString()}">
      <div class="upcoming-main">
        <div class="upcoming-title">${escapeHtml(bookingTitle(booking))}</div>
        <div class="upcoming-sub">${escapeHtml(booking.booking_ref)}${booking.pnr ? ' · PNR ' + escapeHtml(booking.pnr) : ''} · <span class="badge ${booking.status}">${escapeHtml(booking.status)}</span></div>
        <div class="upcoming-meta">
          ${fromTo}
          <span>${dateLabel}: <b>${fmtDate(booking.travel_date)}</b></span>
          ${timeSpan}
          ${stayMeta}
          <span>${isHotel ? 'Guests' : isPackage ? 'Travellers' : 'Passengers'}: <b>${(booking.passengers || []).length || 1}</b></span>
          ${seatSpan}
        </div>
      </div>
      <div class="upcoming-countdown" data-countdown></div>
      <div class="upcoming-actions">
        <button type="button" class="btn btn-coral btn-sm" data-upcoming-view="${booking.booking_ref}">View Ticket</button>
        <button type="button" class="btn btn-navy btn-sm" data-upcoming-download="${booking.booking_ref}">Download Ticket</button>
        <button type="button" class="btn btn-ghost btn-sm" data-upcoming-account>View Booking</button>
        <button type="button" class="btn btn-danger btn-sm" data-upcoming-cancel="${booking.booking_ref}">Cancel Booking</button>
      </div>
    </div>`;
}

function tickUpcomingCountdowns() {
  const now = Date.now();
  const cards = document.querySelectorAll('#upcomingJourneyList .upcoming-card');
  cards.forEach(card => {
    const when = new Date(card.dataset.upcomingWhen).getTime();
    const diff = when - now;
    if (diff <= 0) {
      card.remove();
      return;
    }
    const days = Math.floor(diff / 86400000);
    const hours = Math.floor((diff % 86400000) / 3600000);
    const minutes = Math.floor((diff % 3600000) / 60000);
    const box = card.querySelector('[data-countdown]');
    box.innerHTML = `
      <div class="cd-box"><div class="cd-num">${days}</div><div class="cd-label">Days</div></div>
      <div class="cd-box"><div class="cd-num">${String(hours).padStart(2, '0')}</div><div class="cd-label">Hours</div></div>
      <div class="cd-box"><div class="cd-num">${String(minutes).padStart(2, '0')}</div><div class="cd-label">Minutes</div></div>`;
  });
  if (!document.querySelectorAll('#upcomingJourneyList .upcoming-card').length) {
    document.getElementById('upcomingJourneySection')?.classList.remove('open');
    clearInterval(upcomingCountdownTimer);
  }
}

function wireUpcomingJourneyActions() {
  document.querySelectorAll('[data-upcoming-view]').forEach(btn => {
    btn.addEventListener('click', () => viewAcctTicket(btn.dataset.upcomingView));
  });
  document.querySelectorAll('[data-upcoming-download]').forEach(btn => {
    btn.addEventListener('click', () => viewAcctTicket(btn.dataset.upcomingDownload, 'download'));
  });
  document.querySelectorAll('[data-upcoming-account]').forEach(btn => {
    btn.addEventListener('click', () => openAccountCenter('bookings'));
  });
  document.querySelectorAll('[data-upcoming-cancel]').forEach(btn => {
    btn.addEventListener('click', () => cancelBookingById(btn.dataset.upcomingCancel, loadUpcomingJourney));
  });
}

async function loadUpcomingJourney() {
  const section = document.getElementById('upcomingJourneySection');
  const list = document.getElementById('upcomingJourneyList');
  /* Only the landing page carries the Upcoming Journey strip. The other seven
     pages load this file for the header and the Account Center, so the markup
     it renders into simply is not there — that is expected, not a failure, and
     it must leave without touching a null. Before this guard every service
     page threw an uncaught TypeError on load, which stopped the rest of this
     module's start-up from running. */
  if (!section || !list) return;
  const { access } = customerSession();
  if (!access) { section.classList.remove('open'); clearInterval(upcomingCountdownTimer); return; }
  try {
    const data = await fetchAllCustomerBookings();
    allBookingsCache = data;
    const now = new Date();
    const candidates = data.filter(b => b.status !== 'cancelled' && b.status !== 'completed' && b.travel_date);
    const resolved = candidates.map(b => {
      let when = new Date(`${b.travel_date}T00:00:00`);
      if (b.product_type === 'flight' && b.departure_time) {
        const clock = new Date(b.departure_time);
        if (!isNaN(clock)) when.setHours(clock.getHours(), clock.getMinutes(), clock.getSeconds(), 0);
      }
      return { booking: b, when };
    });
    const upcoming = resolved.filter(r => r.when.getTime() > now.getTime()).sort((a, b) => a.when - b.when);
    clearInterval(upcomingCountdownTimer);
    if (!upcoming.length) {
      list.innerHTML = '';
      section.classList.remove('open');
      return;
    }
    list.innerHTML = upcoming.map(upcomingCardHtml).join('');
    wireUpcomingJourneyActions();
    tickUpcomingCountdowns();
    upcomingCountdownTimer = setInterval(tickUpcomingCountdowns, 1000);
    section.classList.add('open');
  } catch (err) {
    section.classList.remove('open');
  }
}

/* Payment History was removed from the Account Center at the owner's request
   (11 Dec 2026); payments stay visible on each booking in My Bookings. */

/* ---------- Wishlist ---------- */
const ACCT_WISHLIST_ENDPOINTS = { flight: 'flights', hotel: 'customer/hotels', cruise: 'cruises', package: 'customer/packages' };
async function fetchWishlistWithCatalog() {
  const { data } = await axios.get(`${API_BASE}/api/customer/wishlist`, { headers: customerHeaders() });
  const catalogs = {};
  /* Enrich each saved item with its live catalogue row, so the account list can
     show a real name and price. Hotels and packages have a PUBLIC REST catalogue
     — /api/customer/hotels and /api/customer/packages, the very lists the results
     grids read (HotelSearchResult / PackageSearchResult). Flight and cruise have
     no such catalogue (demo, browsed client-side), so those fetches 404 and the
     item falls through to the "no longer available" label. Caught PER TYPE, so a
     missing catalogue never turns a working wishlist into "Failed to load".

     The catalogue id arrives as a STRING (customer_hotel_id / customer_package_id,
     both stringified integers) while a wishlist item_id is an INTEGER — so the map
     is keyed by String(id) and looked up by String(item_id) in loadAcctWishlist.
     Without that, 42 and "42" never meet and every row reads as gone. */
  await Promise.all([...new Set(data.map(w => w.item_type))].map(async t => {
    try {
      const { data: items } = await axios.get(`${API_BASE}/api/${ACCT_WISHLIST_ENDPOINTS[t]}`);
      catalogs[t] = new Map(items.map(i => [String(i.id), i]));
    } catch (err) {
      catalogs[t] = new Map();
    }
  }));
  return { data, catalogs };
}
function wishlistLabel(type, item) {
  if (!item) return `${type} #? (no longer available)`;
  if (type === 'flight') return `${item.airline} ${item.from_airport}→${item.to_airport}`;
  if (type === 'hotel') return item.name;
  if (type === 'cruise') return item.name;
  return item.name;   // package — PackageSearchResult.name
}
function wishlistPrice(type, item) { return item ? money(type === 'hotel' ? item.pricePerNight : item.priceFrom) : '—'; }
/* The detail-page URL for a saved item, or null when none applies. Packages and
   hotels have real, deep-linkable detail screens — /package-details/{id} and
   /hotels?hotel={id} (the hotels page loads the full catalogue on cold load, so
   route() finds the property and opens its details). Flights and cruises are
   demo / browsed client-side and have no detail page, so they stay plain text.
   Only ever called with a resolved catalogue `item`, so a deleted or no-longer-
   available row (item == null) never produces a link: the title stays plain and
   the Remove action is unaffected. Absolute paths so resolution never depends on
   the account page's own URL shape. */
function wishlistHref(type, item, itemId) {
  if (!item || itemId == null) return null;
  if (type === 'package') return `/package-details/${encodeURIComponent(itemId)}`;
  if (type === 'hotel') return `/hotels?hotel=${encodeURIComponent(itemId)}`;
  return null;   // flight, cruise — no deep-linkable detail page
}
/* The saved note and its inline editor for one wishlist row. A PURE function of
   the row (`w.note` is the server's value, already NULL for "no note") so it can
   be unit-tested in isolation; loadAcctWishlist wires the buttons after render.
   The textarea is capped at the same 500 chars the API enforces, and saving it
   blank clears the note (the server normalises blank → NULL). */
function wishlistNoteHtml(w) {
  const note = (w.note || '').trim();
  const safe = escapeHtml(note);
  return `
    <div class="ar-note-wrap" data-note-row="${w.id}">
      <div class="ar-note-view">
        ${note ? `<p class="ar-note" style="margin:.25rem 0 0;color:var(--muted,#555);font-style:italic;">${safe}</p>` : ''}
        <button type="button" class="btn btn-sm" data-edit-note="${w.id}" aria-label="${note ? 'Edit your note for this saved item' : 'Add a note to this saved item'}">${note ? 'Edit note' : 'Add a note'}</button>
      </div>
      <div class="ar-note-edit" hidden>
        <label class="ar-note-label" for="acctNote-${w.id}" style="display:block;font-size:.85rem;margin:.35rem 0 .2rem;">Your note</label>
        <textarea id="acctNote-${w.id}" class="ar-note-input" maxlength="500" rows="2" placeholder="e.g. great rooftop pool — check the May rate" style="width:100%;box-sizing:border-box;">${safe}</textarea>
        <div class="ar-note-actions" style="display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.35rem;">
          <button type="button" class="btn btn-primary btn-sm" data-save-note="${w.id}">Save note</button>
          <button type="button" class="btn btn-sm" data-cancel-note="${w.id}">Cancel</button>
        </div>
      </div>
    </div>`;
}
async function saveWishlistNote(id, note) {
  /* Owner-scoped on the server; a foreign/unknown id answers 404. Blank note
     clears it. The whole list reloads after, so the view reflects the DB. */
  await axios.patch(`${API_BASE}/api/customer/wishlist/${id}`, { note }, { headers: customerHeaders() });
}
/* Compare saved items of one kind, side by side, from the catalogue data the
   wishlist already fetched — no new request. Only attributes at least one item
   actually has are shown (a blank row would be noise, and inventing a value
   would be a lie). Pure function of the enriched items; `money`/`escapeHtml`
   are the shared helpers. Needs two or more items or there is nothing to
   compare. */
const WISHLIST_COMPARE_SPECS = {
  hotel: [
    ['Price / night', h => (h.pricePerNight != null ? money(h.pricePerNight) : null)],
    ['Star rating', h => (h.stars ? '★'.repeat(h.stars) : null)],
    ['Guest rating', h => (h.guest_rating != null ? h.guest_rating + ' / 5' : null)],
    ['Location', h => (h.location || null)],
    ['Free cancellation', h => (h.free_cancellation === true ? 'Yes' : (h.free_cancellation === false ? 'No' : null))],
    ['Meal plans', h => (h.meal_plans && h.meal_plans.length ? h.meal_plans.join(', ') : null)],
  ],
  package: [
    ['Price from', p => (p.priceFrom != null ? money(p.priceFrom) : null)],
    ['Destination', p => (p.destination || null)],
    ['Nights', p => (p.nights != null ? p.nights + ' nights' : null)],
    ['Trip type', p => (p.trip_type || null)],
    ['Hotel standard', p => (p.hotel_category != null ? p.hotel_category + '-star' : null)],
    ['Rating', p => (p.rating != null && p.rating_source ? p.rating + ' / 5 (' + p.rating_source + ')' : null)],
    ['Top inclusions', p => (p.inclusions && p.inclusions.length ? p.inclusions.slice(0, 3).join(', ') : null)],
  ],
};
function compareTableHtml(items, type) {
  const spec = WISHLIST_COMPARE_SPECS[type];
  if (!spec || !Array.isArray(items) || items.length < 2) return '';
  const head = '<tr><th></th>' + items.map(i => `<th>${escapeHtml(i.name || '')}</th>`).join('') + '</tr>';
  const rows = [];
  for (const [label, get] of spec) {
    const vals = items.map(get);
    if (!vals.some(v => v != null && v !== '')) continue;   // an attribute nobody has is left out
    rows.push('<tr><th scope="row">' + escapeHtml(label) + '</th>'
      + vals.map(v => `<td>${v == null || v === '' ? '—' : escapeHtml(String(v))}</td>`).join('') + '</tr>');
  }
  return `<div class="acct-compare-wrap" style="overflow-x:auto;margin-top:.5rem;"><table class="acct-table acct-compare-table">${head}${rows.join('')}</table></div>`;
}
/* Offer a Compare button per kind that has two or more saved, enriched items. */
function appendWishlistCompare(container, data, catalogs) {
  const groups = { hotel: [], package: [] };
  (data || []).forEach(w => {
    const item = catalogs[w.item_type] && catalogs[w.item_type].get(String(w.item_id));
    if (item && (w.item_type === 'hotel' || w.item_type === 'package')) groups[w.item_type].push(item);
  });
  const offers = ['hotel', 'package'].filter(t => groups[t].length >= 2);
  if (!offers.length) return;
  const bar = document.createElement('div');
  bar.className = 'acct-compare-bar';
  bar.style.cssText = 'display:flex;gap:.5rem;flex-wrap:wrap;margin:.75rem 0;';
  bar.innerHTML = offers.map(t =>
    `<button type="button" class="btn btn-sm" data-compare="${t}">Compare ${groups[t].length} ${t}s</button>`).join('')
    + '<div class="acct-compare-out" style="width:100%;"></div>';
  container.appendChild(bar);
  const out = bar.querySelector('.acct-compare-out');
  bar.querySelectorAll('[data-compare]').forEach(btn => btn.addEventListener('click', () => {
    out.innerHTML = compareTableHtml(groups[btn.dataset.compare], btn.dataset.compare);
  }));
}
async function loadAcctWishlist() {
  const container = document.getElementById('acctWishlistList');
  if (container && window.DS && DS.skeleton) DS.skeleton(container, 'row', 3);
  try {
    const { data, catalogs } = await fetchWishlistWithCatalog();
    if (!data.length) {
      container.innerHTML = '<div class="acct-empty">Your wishlist is empty.</div>';
      return;
    }
    container.innerHTML = data.map(w => {
      const item = catalogs[w.item_type]?.get(String(w.item_id));
      return `
        <div class="acct-row">
          <div class="ar-icon">${typeof JPIcon !== 'undefined' ? JPIcon.html(TYPE_ICONS[w.item_type] || TYPE_ICONS.package, { className: 'icon jpi-field' }) : ''}</div>
          <div class="ar-main">
            ${(() => {
              const label = escapeHtml(wishlistLabel(w.item_type, item));
              const href = wishlistHref(w.item_type, item, w.item_id);
              return href
                ? `<div class="ar-title" style="text-transform:none;"><a class="ar-title-link" href="${href}">${label}</a></div>`
                : `<div class="ar-title" style="text-transform:none;">${label}</div>`;
            })()}
            <div class="ar-sub" style="text-transform:capitalize;">${w.item_type} · ${wishlistPrice(w.item_type, item)} · Saved ${fmtDate(w.created_at)}</div>
            ${wishlistNoteHtml(w)}
          </div>
          <button type="button" class="btn btn-danger btn-sm" data-remove-wishlist="${w.id}">Remove</button>
        </div>`;
    }).join('');
    const noteWrap = id => container.querySelector(`[data-note-row="${id}"]`);
    const toggleNote = (id, editing) => {
      const wrap = noteWrap(id);
      if (!wrap) return;
      wrap.querySelector('.ar-note-view').hidden = editing;
      wrap.querySelector('.ar-note-edit').hidden = !editing;
      if (editing) wrap.querySelector('textarea').focus();
    };
    container.querySelectorAll('[data-edit-note]').forEach(btn =>
      btn.addEventListener('click', () => toggleNote(btn.dataset.editNote, true)));
    container.querySelectorAll('[data-cancel-note]').forEach(btn =>
      btn.addEventListener('click', () => { loadAcctWishlist(); }));
    container.querySelectorAll('[data-save-note]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const id = btn.dataset.saveNote;
        const wrap = noteWrap(id);
        if (!wrap) return;
        const note = wrap.querySelector('textarea').value;
        btn.disabled = true;
        try { await saveWishlistNote(id, note); loadAcctWishlist(); }
        catch (err) { btn.disabled = false; alert('Failed to save note.'); }
      });
    });
    container.querySelectorAll('[data-remove-wishlist]').forEach(btn => {
      btn.addEventListener('click', async () => {
        try {
          await axios.delete(`${API_BASE}/api/customer/wishlist/${btn.dataset.removeWishlist}`, { headers: customerHeaders() });
          loadAcctWishlist();
        } catch (err) { alert('Failed to remove item.'); }
      });
    });
    appendWishlistCompare(container, data, catalogs);
  } catch (err) {
    container.innerHTML = '<div class="acct-empty">Failed to load wishlist.</div>';
  }
}

/* ---------- Recently viewed ---------- */
/* One row for a recently-viewed hotel or package. Pure function of the item the
   server returns (/api/customer/recently-viewed), so it is unit-testable; the
   loader below just maps over the list. The "View again" link deep-links back
   to the item — a hotel on the hotels page by ?hotel=, a package by its page. */
function recentlyViewedRowHtml(it) {
  const href = it.type === 'hotel'
    ? `/hotels?hotel=${encodeURIComponent(it.id)}`
    : `/package/${encodeURIComponent(it.id)}`;
  const sub = `${it.type}${it.location ? ' · ' + escapeHtml(it.location) : ''}`
    + (it.price != null ? ' · ' + money(it.price) : '');
  return `
    <div class="acct-row">
      <div class="ar-icon">${typeof JPIcon !== 'undefined' ? JPIcon.html(TYPE_ICONS[it.type] || TYPE_ICONS.package, { className: 'icon jpi-field' }) : ''}</div>
      <div class="ar-main">
        <div class="ar-title" style="text-transform:none;">${escapeHtml(it.name)}</div>
        <div class="ar-sub" style="text-transform:capitalize;">${sub}</div>
      </div>
      <a class="btn btn-sm" href="${href}">View again</a>
    </div>`;
}
async function loadAcctRecentlyViewed() {
  const container = document.getElementById('acctRecentlyList');
  if (!container) return;
  if (window.DS && DS.skeleton) DS.skeleton(container, 'row', 3);
  try {
    const { data } = await axios.get(`${API_BASE}/api/customer/recently-viewed`, { headers: customerHeaders() });
    const items = (data && data.items) || [];
    if (!items.length) {
      container.innerHTML = '<div class="acct-empty">Nothing viewed yet — browse hotels and tour packages and they’ll appear here.</div>';
      return;
    }
    container.innerHTML = items.map(recentlyViewedRowHtml).join('');
  } catch (err) {
    container.innerHTML = '<div class="acct-empty">Couldn’t load recently viewed items. Please try again.</div>';
  }
}

/* ---------- Saved travellers ---------- */
/* Show only the last few characters of a passport number. The rest is PII that
   never needs to be on screen to recognise which document this is. Pure. */
function maskPassport(num) {
  const s = String(num || '').trim();
  if (!s) return '';
  return s.length <= 4 ? s : '•••• ' + s.slice(-4);
}
/* One saved-traveller row. Pure function of the API object, so unit-testable;
   the passport is always shown masked. */
function travellerRowHtml(t) {
  const name = [t.first_name, t.middle_name, t.last_name].filter(Boolean).join(' ');
  const bits = [];
  if (t.traveller_type) bits.push(t.traveller_type);
  /* 'YYYY-MM-DD' read as a local date, so no timezone moves the birthday. */
  const born = /^(\d{4})-(\d{2})-(\d{2})$/.exec(t.date_of_birth || '');
  if (t.date_of_birth) bits.push('Born ' + (born
    ? new Date(+born[1], +born[2] - 1, +born[3]).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
    : t.date_of_birth));
  if (t.nationality) bits.push(t.nationality);
  if (t.passport_number) bits.push('Passport ' + maskPassport(t.passport_number));
  return `
    <div class="acct-row" data-traveller-row="${t.customer_traveller_id}">
      <div class="ar-icon">${typeof JPIcon !== 'undefined' ? JPIcon.html({ child: 'usersRound', infant: 'baby' }[t.traveller_type] || 'userRound', { className: 'icon jpi-field' }) : ''}</div>
      <div class="ar-main">
        <div class="ar-title" style="text-transform:none;">${escapeHtml(name || 'Traveler')}</div>
        <div class="ar-sub" style="text-transform:capitalize;">${bits.map(escapeHtml).join(' · ')}</div>
      </div>
      <div class="ar-note-actions" style="display:flex;gap:.4rem;">
        <button type="button" class="btn btn-sm" data-traveller-edit="${t.customer_traveller_id}">Edit</button>
        <button type="button" class="btn btn-danger btn-sm" data-traveller-del="${t.customer_traveller_id}">Delete</button>
      </div>
    </div>`;
}
let acctTravellersCache = [];
function openTravellerForm(t) {
  const form = document.getElementById('acctTravellerForm');
  if (!form) return;
  const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v || ''; };
  set('acctTravellerId', t ? t.customer_traveller_id : '');
  set('acctTravellerFirst', t && t.first_name);
  set('acctTravellerMiddle', t && t.middle_name);
  set('acctTravellerLast', t && t.last_name);
  set('acctTravellerGender', t && t.gender);
  set('acctTravellerDob', t && t.date_of_birth);
  set('acctTravellerNationality', t && t.nationality);
  set('acctTravellerPassport', t && t.passport_number);
  set('acctTravellerPassportExpiry', t && t.passport_expiry);
  set('acctTravellerMobile', t && t.mobile);
  set('acctTravellerEmail', t && t.email);
  /* A new traveler starts with no type: step 1 is choosing one. An edit keeps
     the saved type, so its details open ready to change. */
  set('acctTravellerType', t ? (t.traveller_type || 'adult') : '');
  const msg = document.getElementById('acctTravellerMsg'); if (msg) msg.textContent = '';
  form.hidden = false;
  syncTravellerTypeUi();
  showTravellerDobError('');
  if (t) document.getElementById('acctTravellerFirst')?.focus();
  else document.querySelector?.('#acctTravellerForm input[name="acctTravellerTypeOpt"]')?.focus();
}
/* ---- Traveler type: the age bands the passenger picker already shows ---- */
const TRAVELLER_TYPE_BANDS = {
  adult:  { label: 'Adult',  note: '12 years and above', minAge: 12, maxAge: Infinity },
  child:  { label: 'Child',  note: '2–11 years',         minAge: 2,  maxAge: 11 },
  infant: { label: 'Infant', note: 'Under 2 years',      minAge: 0,  maxAge: 1 },
};
/* 'YYYY-MM-DD' as a local calendar date (not UTC midnight), or null. Pure. */
function parseIsoDate(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || '').trim());
  if (!m) return null;
  const d = new Date(+m[1], +m[2] - 1, +m[3]);
  return d.getMonth() === +m[2] - 1 ? d : null;
}
/* Whole years between two dates, counting a birthday only once it has come. Pure. */
function ageInYears(dob, on) {
  let age = on.getFullYear() - dob.getFullYear();
  const md = (on.getMonth() - dob.getMonth()) || (on.getDate() - dob.getDate());
  if (md < 0) age--;
  return age;
}
function travellerTypeForAge(age) {
  return Object.keys(TRAVELLER_TYPE_BANDS).find(k => age >= TRAVELLER_TYPE_BANDS[k].minAge && age <= TRAVELLER_TYPE_BANDS[k].maxAge) || null;
}
/* What is wrong with this birth date for this traveler type, or '' when it
   fits. Age is counted on `today`: a saved traveler is checked against their
   age now; each booking still checks it against its own travel date. Pure. */
function travellerDobProblem(type, dobStr, today) {
  const band = TRAVELLER_TYPE_BANDS[type];
  if (!band) return '';
  if (!String(dobStr || '').trim()) {
    return type === 'adult' ? '' : `Enter the date of birth. It is needed for ${type === 'infant' ? 'an infant' : 'a child'}.`;
  }
  const dob = parseIsoDate(dobStr);
  if (!dob) return 'Enter a valid date of birth.';
  const now = today || new Date();
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (dob > day) return 'Date of birth cannot be in the future.';
  const age = ageInYears(dob, day);
  if (age >= band.minAge && age <= band.maxAge) return '';
  const fits = TRAVELLER_TYPE_BANDS[travellerTypeForAge(age)];
  if (!fits) return 'Enter a valid date of birth.';
  return `This date of birth is for ${fits.label === 'Adult' ? 'an adult' : fits.label === 'Infant' ? 'an infant' : 'a child'} (${fits.note}). `
    + `Choose ${fits.label} above, or check the date.`;
}
/* The date picker's own limits for a type, so the calendar opens on dates that fit. Pure. */
function travellerDobRange(type, today) {
  const band = TRAVELLER_TYPE_BANDS[type];
  if (!band) return { min: '', max: '' };
  const now = today || new Date();
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const yearsAgo = (n, plusDay) => { const d = new Date(now.getFullYear() - n, now.getMonth(), now.getDate()); if (plusDay) d.setDate(d.getDate() + 1); return d; };
  return {
    min: band.maxAge === Infinity ? '1900-01-01' : iso(yearsAgo(band.maxAge + 1, true)),
    max: iso(yearsAgo(band.minAge, false)),
  };
}
/* Reflect the chosen type onto the step-1 cards and unlock the details once
   there is one. The hidden #acctTravellerType holds the value. */
function syncTravellerTypeUi() {
  const type = (document.getElementById('acctTravellerType')?.value || '').trim();
  document.querySelectorAll?.('#acctTravellerForm input[name="acctTravellerTypeOpt"]').forEach(r => { r.checked = r.value === type; });
  const fields = document.getElementById('acctTravellerFields');
  if (fields) fields.disabled = !type;
  const save = document.getElementById('acctTravellerSaveBtn');
  if (save) save.disabled = !type;
  /* The hint line stays put (hiding it made the form jump under the pointer);
     once a type is chosen it states the age range the birth date must fit. */
  const hint = document.getElementById('acctTravellerTypeHint');
  const hintText = hint && hint.querySelector ? hint.querySelector('.tt-hint-text') : null;
  if (hintText) {
    const band = TRAVELLER_TYPE_BANDS[type];
    hintText.textContent = band
      ? `${band.label}: ${band.note.charAt(0).toLowerCase() + band.note.slice(1)}. The date of birth must fit this.`
      : 'Choose Adult, Child or Infant to fill in the details.';
  }
  const dob = document.getElementById('acctTravellerDob');
  if (dob && dob.setAttribute) {
    const r = travellerDobRange(type);
    if (r.min) dob.setAttribute('min', r.min); else dob.removeAttribute('min');
    if (r.max) dob.setAttribute('max', r.max); else dob.removeAttribute('max');
  }
  const field = document.getElementById('acctTravellerDobField');
  if (field && field.classList) field.classList.toggle('af-req', type === 'child' || type === 'infant');
}
function showTravellerDobError(text) {
  const err = document.getElementById('acctTravellerDobErr');
  const field = document.getElementById('acctTravellerDobField');
  if (err) { err.textContent = text; err.hidden = !text; }
  if (field && field.classList) field.classList.toggle('af-invalid', !!text);
}
/* Check the birth date as soon as it is entered, and again when the type changes. */
function checkTravellerDob() {
  const type = (document.getElementById('acctTravellerType')?.value || '').trim();
  const dob = document.getElementById('acctTravellerDob')?.value || '';
  const problem = dob ? travellerDobProblem(type, dob) : '';
  showTravellerDobError(problem);
  return !problem;
}
function closeTravellerForm() {
  const form = document.getElementById('acctTravellerForm');
  if (form) form.hidden = true;
}
function readTravellerForm() {
  const val = id => { const el = document.getElementById(id); return el ? (el.value || '').trim() : ''; };
  return {
    traveller_type: val('acctTravellerType') || 'adult',
    first_name: val('acctTravellerFirst'),
    /* Blank means "none": on an edit the form was filled from the saved record, so
       an emptied box is the customer clearing it on purpose (PATCH null clears). */
    middle_name: val('acctTravellerMiddle') || null,
    last_name: val('acctTravellerLast'),
    gender: val('acctTravellerGender') || null,
    date_of_birth: val('acctTravellerDob') || null,
    nationality: val('acctTravellerNationality') || null,
    passport_number: val('acctTravellerPassport') || null,
    passport_expiry: val('acctTravellerPassportExpiry') || null,
    /* The traveller's OWN phone / email -- not a booking contact. */
    mobile: val('acctTravellerMobile') || null,
    email: val('acctTravellerEmail') || null,
  };
}
/* Create (POST) when there is no id, update (PATCH) when editing one. The server
   is the owner-check: a foreign/unknown id 404s, so this cannot touch another
   customer's traveller. */
async function saveTraveller(payload, id) {
  const base = `${API_BASE}/api/customer/travellers`;
  return id
    ? axios.patch(`${base}/${id}`, payload, { headers: customerHeaders() })
    : axios.post(base, payload, { headers: customerHeaders() });
}
async function loadAcctTravellers() {
  const container = document.getElementById('acctTravellersList');
  if (!container) return;
  closeTravellerForm();
  if (window.DS && DS.skeleton) DS.skeleton(container, 'row', 2);
  try {
    const { data } = await axios.get(`${API_BASE}/api/customer/travellers`, { headers: customerHeaders() });
    acctTravellersCache = Array.isArray(data) ? data : [];
    container.innerHTML = acctTravellersCache.length
      ? acctTravellersCache.map(travellerRowHtml).join('')
      : '<div class="acct-empty">No saved travelers yet. Add one to speed up your next booking.</div>';
    container.querySelectorAll('[data-traveller-edit]').forEach(btn => btn.addEventListener('click', () => {
      const t = acctTravellersCache.find(x => String(x.customer_traveller_id) === btn.dataset.travellerEdit);
      if (t) openTravellerForm(t);
    }));
    container.querySelectorAll('[data-traveller-del]').forEach(btn => btn.addEventListener('click', async () => {
      if (!confirm('Remove this saved traveler? Bookings already made are not affected.')) return;
      try {
        await axios.delete(`${API_BASE}/api/customer/travellers/${btn.dataset.travellerDel}`, { headers: customerHeaders() });
        loadAcctTravellers();
      } catch (err) { alert('Could not remove the traveler.'); }
    }));
  } catch (err) {
    container.innerHTML = '<div class="acct-empty">Couldn’t load saved travelers. Please try again.</div>';
  }
}
document.getElementById('acctTravellerAddBtn')?.addEventListener('click', () => openTravellerForm(null));
document.getElementById('acctTravellerCancelBtn')?.addEventListener('click', closeTravellerForm);
document.querySelectorAll('#acctTravellerForm input[name="acctTravellerTypeOpt"]').forEach(r => r.addEventListener('change', () => {
  if (!r.checked) return;
  const hidden = document.getElementById('acctTravellerType');
  if (hidden) hidden.value = r.value;
  syncTravellerTypeUi();
  checkTravellerDob();
}));
document.getElementById('acctTravellerDob')?.addEventListener('change', checkTravellerDob);
document.getElementById('acctTravellerDob')?.addEventListener('blur', checkTravellerDob);
document.getElementById('acctTravellerForm')?.addEventListener('submit', async (e) => {
  e.preventDefault();
  const msg = document.getElementById('acctTravellerMsg');
  const type = (document.getElementById('acctTravellerType')?.value || '').trim();
  if (!type) {
    if (msg) msg.textContent = 'Choose Adult, Child or Infant first.';
    return;
  }
  const payload = readTravellerForm();
  if (!payload.first_name || !payload.last_name) {
    if (msg) msg.textContent = 'First and last name are required.';
    return;
  }
  const dobProblem = travellerDobProblem(type, payload.date_of_birth || '');
  if (dobProblem) {
    showTravellerDobError(dobProblem);
    document.getElementById('acctTravellerDob')?.focus();
    if (msg) msg.textContent = '';
    return;
  }
  const id = (document.getElementById('acctTravellerId')?.value || '').trim();
  const btn = document.getElementById('acctTravellerSaveBtn');
  if (btn) btn.disabled = true;
  try {
    await saveTraveller(payload, id);
    loadAcctTravellers();
  } catch (err) {
    if (msg) msg.textContent = 'Could not save the traveler. Please check the details and try again.';
  } finally { if (btn) btn.disabled = false; }
});

/* ---------- Notifications ---------- */
/* Issue #21 — notification preferences (loaded with the Notifications tab). */
async function loadAcctNotifPrefs() {
  try {
    const { data } = await axios.get(`${API_BASE}/api/customer/notification-preferences`, { headers: customerHeaders() });
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.checked = !!v; };
    set('prefBookingEmail', data.booking_email);
    set('prefBookingSms', data.booking_sms);
    set('prefPromoEmail', data.promotions_email);
    set('prefPromoSms', data.promotions_sms);
  } catch (err) { /* leave the checkboxes at their rendered state */ }
}
function bindAcctNotifPrefsForm() {
  const form = document.getElementById('acctNotifPrefsForm');
  if (!form || form.dataset.bound) return;
  form.dataset.bound = '1';
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const msg = document.getElementById('acctNotifPrefsMsg');
    const body = {
      booking_email: document.getElementById('prefBookingEmail').checked,
      booking_sms: document.getElementById('prefBookingSms').checked,
      promotions_email: document.getElementById('prefPromoEmail').checked,
      promotions_sms: document.getElementById('prefPromoSms').checked,
    };
    try {
      await axios.put(`${API_BASE}/api/customer/notification-preferences`, body, { headers: customerHeaders() });
      if (msg) { msg.textContent = 'Preferences saved.'; msg.style.color = 'var(--emerald)'; }
    } catch (err) {
      if (msg) { msg.textContent = apiErrorText ? apiErrorText(err, 'Could not save preferences.') : 'Could not save preferences.'; msg.style.color = 'var(--coral-dark)'; }
    }
  });
}

async function loadAcctNotifications() {
  bindAcctNotifPrefsForm();
  loadAcctNotifPrefs();
  const container = document.getElementById('acctNotificationsList');
  const clearBar = document.getElementById('acctNotifClearBar');
  if (container && window.DS && DS.skeleton) DS.skeleton(container, 'row', 3);
  try {
    const { data } = await axios.get(`${API_BASE}/api/customer/notifications`, { headers: customerHeaders() });
    if (!data.length) {
      container.innerHTML = `
        <div class="acct-empty acct-empty-notif">
          <!-- Was an emoji bell, which rendered as a different picture on every
               OS and in full colour on most. jp-icons draws it in the current
               text colour, so it matches the empty state around it. -->
          <div class="aei">${typeof JPIcon !== 'undefined' ? JPIcon.html('bell') : ''}</div>
          <div class="aet">No notifications yet</div>
          <div class="aes">We'll notify you when something important happens.</div>
        </div>`;
      /* Sized by .aei's own font-size (1.25em of 38px), so no jpi-* class here
         — jpi-xl would have made it 95px. Armed explicitly because this renders
         long after jp-icons.js mounted. */
      if (typeof JPIcon !== 'undefined') JPIcon.mount(container);
      clearBar.style.display = 'none';
      return;
    }
    container.innerHTML = data.map(n => `
      <div class="acct-notif-item ${n.is_read ? '' : 'unread'}">
        <div class="nt">${escapeHtml(n.title)}</div>
        <div class="nm">${escapeHtml(n.message)}</div>
        <div class="ndate">${fmtDate(n.created_at)}</div>
        ${!n.is_read ? `<div class="acct-notif-actions"><button type="button" class="btn btn-ghost btn-sm" data-mark-read="${n.id}">Mark as Read</button></div>` : ''}
      </div>
    `).join('');
    clearBar.style.display = data.some(n => n.is_read) ? 'flex' : 'none';
    container.querySelectorAll('[data-mark-read]').forEach(btn => {
      btn.addEventListener('click', async () => {
        try {
          await axios.patch(`${API_BASE}/api/customer/notifications/${btn.dataset.markRead}/read`, {}, { headers: customerHeaders() });
          loadAcctNotifications();
        } catch (err) { alert('Failed to mark as read.'); }
      });
    });
  } catch (err) {
    container.innerHTML = '<div class="acct-empty">Failed to load notifications.</div>';
    clearBar.style.display = 'none';
  }
}

document.getElementById('acctMarkAllReadBtn').addEventListener('click', async () => {
  try {
    await axios.patch(`${API_BASE}/api/customer/notifications/read-all`, {}, { headers: customerHeaders() });
    loadAcctNotifications();
  } catch (err) { alert('Failed to mark all as read.'); }
});

document.getElementById('acctClearAllBtn').addEventListener('click', async () => {
  if (!confirm('Are you sure you want to clear all notifications?')) return;
  try {
    await axios.delete(`${API_BASE}/api/customer/notifications/read`, { headers: customerHeaders() });
    loadAcctNotifications();
  } catch (err) { alert('Failed to clear notifications.'); }
});

/* ---------- Reviews ---------- */
/* Was '★'.repeat(n) + '☆'.repeat(5-n) — two different glyphs whose shapes
   and widths came from whatever font the OS had, and which some platforms drew
   as full-colour emoji. jp-icons draws one star and dims the rest. */
function starString(rating) {
  return (typeof JPIcon !== 'undefined') ? JPIcon.stars(rating)
    : '★'.repeat(rating) + '☆'.repeat(5 - rating);
}
async function loadAcctReviews() {
  const container = document.getElementById('acctReviewsList');
  if (container && window.DS && DS.skeleton) DS.skeleton(container, 'row', 3);
  try {
    const { data } = await axios.get(`${API_BASE}/api/customer/reviews/mine`, { headers: customerHeaders() });
    if (!data.length) {
      container.innerHTML = "<div class=\"acct-empty\">You haven't written any reviews yet.</div>";
      return;
    }
    container.innerHTML = data.map(r => `
      <div class="acct-row" data-review-row="${r.id}">
        <div class="ar-main">
          <div class="ar-title">${escapeHtml(r.item_type)} #${r.item_id}</div>
          <div class="ar-sub" style="color:var(--gold-dark); letter-spacing:1px;">${starString(r.rating)}</div>
          ${r.comment ? `<div class="ar-sub">${escapeHtml(r.comment)}</div>` : ''}
          <div class="ar-sub">${fmtDate(r.created_at)}</div>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" data-edit-review="${r.id}" data-rating="${r.rating}" data-comment="${escapeHtml(r.comment || '')}">Edit</button>
        <button type="button" class="btn btn-danger btn-sm" data-delete-review="${r.id}">Delete</button>
      </div>
    `).join('');
    container.querySelectorAll('[data-edit-review]').forEach(btn => {
      btn.addEventListener('click', () => openAcctReviewEdit(btn.dataset.editReview, Number(btn.dataset.rating), btn.dataset.comment));
    });
    container.querySelectorAll('[data-delete-review]').forEach(btn => {
      btn.addEventListener('click', async () => {
        if (!confirm('Delete this review?')) return;
        try {
          await axios.delete(`${API_BASE}/api/customer/reviews/${btn.dataset.deleteReview}`, { headers: customerHeaders() });
          loadAcctReviews();
        } catch (err) { alert('Failed to delete review.'); }
      });
    });
  } catch (err) {
    container.innerHTML = '<div class="acct-empty">Failed to load reviews.</div>';
  }
}
function openAcctReviewEdit(reviewId, rating, comment) {
  const row = document.querySelector(`[data-review-row="${reviewId}"]`);
  let selected = rating;
  row.innerHTML = `
    <div class="ar-main" style="width:100%;">
      <div class="acct-star-input" id="acctEditStars-${reviewId}">
        ${[1, 2, 3, 4, 5].map(n => `<span data-star="${n}" class="${n <= rating ? 'active' : ''}">`
          + (typeof JPIcon !== 'undefined' ? JPIcon.html('star', { size: 'sm' }) : '★')
          + `</span>`).join('')}
      </div>
      <input type="text" id="acctEditComment-${reviewId}" value="${escapeHtml(comment)}" style="width:100%; padding:10px 12px; border-radius:10px; border:1.5px solid var(--line); font-size:13.5px; margin-bottom:10px;">
      <div style="display:flex; gap:8px;">
        <button type="button" class="btn btn-coral btn-sm" id="acctSaveReview-${reviewId}">Save</button>
        <button type="button" class="btn btn-ghost btn-sm" id="acctCancelReview-${reviewId}">Cancel</button>
      </div>
    </div>
  `;
  row.querySelectorAll(`#acctEditStars-${reviewId} span`).forEach(s => {
    s.addEventListener('click', () => {
      selected = Number(s.dataset.star);
      row.querySelectorAll(`#acctEditStars-${reviewId} span`).forEach(x => x.classList.toggle('active', Number(x.dataset.star) <= selected));
    });
  });
  document.getElementById(`acctCancelReview-${reviewId}`).addEventListener('click', loadAcctReviews);
  document.getElementById(`acctSaveReview-${reviewId}`).addEventListener('click', async () => {
    try {
      await axios.put(`${API_BASE}/api/customer/reviews/${reviewId}`, { rating: selected, comment: document.getElementById(`acctEditComment-${reviewId}`).value }, { headers: customerHeaders() });
      loadAcctReviews();
    } catch (err) { alert('Failed to update review.'); }
  });
}

/* ---------- Support Center (CR-9 live chat) ---------- */
/* The ticket loader and the ticket form handler that stood here are gone. Both
   called the customer ticket endpoints, which 0065 retires along with their
   tables.

   The chat is mounted ONCE and left mounted: re-mounting on every tab visit
   would discard the loaded thread and re-fetch it, so returning to the tab
   would flash a skeleton over a conversation the reader had already scrolled. */
function loadAcctSupportCenter() {
  const mount = document.getElementById('acctChatMount');
  if (!mount) return;
  if (typeof LiveChat === 'undefined') {
    mount.innerHTML = '<div class="acct-empty">Chat is unavailable right now.</div>';
    return;
  }
  if (mount.dataset.mounted) return;

  /* MARKED MOUNTED ONLY IF IT ACTUALLY MOUNTED.
     This used to set the flag on the line BEFORE the call, so a mountInto()
     that returned null — which it does whenever the customer's token is not
     readable yet — left the container permanently flagged as done. Support
     Center then showed a blank panel and nothing would retry it: only a page
     reload, by which time the token is definitely there, ever fixed it. That
     is precisely the "blank until refresh" this is named for. */
  const mounted = LiveChat.mountInto(mount);
  if (mounted) {
    mount.dataset.mounted = '1';
    delete mount.dataset.mountAttempts;
    return;
  }

  /* A few short retries, because the only realistic cause is a race with the
     session being written — not an unbounded loop, because if the customer
     genuinely is not signed in it will never succeed and a spinner forever is
     a worse answer than a sentence. */
  const attempts = Number(mount.dataset.mountAttempts || 0) + 1;
  mount.dataset.mountAttempts = String(attempts);
  if (attempts <= 8) {
    mount.innerHTML = '<div class="acct-empty">Loading your conversation…</div>';
    setTimeout(loadAcctSupportCenter, 250);
    return;
  }
  mount.innerHTML = '<div class="acct-empty">'
    + 'Please sign in again to load your conversation.</div>';
}

loadUpcomingJourney();

/* ---------------------------------------------------------------------------
   ARRIVING FROM A SERVICE PAGE.

   flights.html and friends carry the header but not the sign-in modal or the
   Account Center — duplicating a password -> OTP flow onto six more pages would
   be six more things to keep correct. They link back here with an intent
   instead.

   ?signin=1        open the customer login modal
   ?account=<tab>   open the Account Center on that tab

   NOT `#login`: handleOperationsSignInHandoff() above claims that hash and
   forwards it to partner-login.html, so a traveller sent there would land on
   the MERCHANT sign-in.

   Runs last so every function and const it touches is already initialised, and
   the parameter is stripped afterwards — a bookmarked or refreshed URL should
   not keep reopening a dialog the visitor has closed.

   AND IT WAITS FOR THE PAGE'S OTHER SCRIPTS. This file loads BEFORE app.js,
   and openAuth is app.js's, handed over by AccountCenter.configure() at the
   bottom of that file. Run at load, this saw the no-op placeholder: it
   stripped `signin=1` and opened nothing, so every "Login" link on the
   service pages landed on the home page with no dialog. DOMContentLoaded
   fires after every classic script in the page has run.
   --------------------------------------------------------------------------- */
function handleServicePageIntent() {
  const params = new URLSearchParams(location.search);
  const signin = params.get('signin');
  const account = params.get('account');
  if (!signin && !account) return;

  const { access } = customerSession();
  /* ?account= while signed out is still a request to reach the account, so it
     opens the door rather than doing nothing. */
  if (account && access) openAccountCenter(account);
  /* ?signin=signup (register.html, 8 Dec 2026) opens the dialog straight on
     "Create your account": an unknown email on the first step only says it
     found no account, so someone who came to sign up should not have to fail
     a sign-in first. Every other value opens the email step, as before. */
  else openAuth(signin === 'signup' && !access ? 'signup' : 'login');

  params.delete('signin');
  params.delete('account');
  const qs = params.toString();
  history.replaceState(null, '', location.pathname + (qs ? `?${qs}` : '') + location.hash);
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', handleServicePageIntent, { once: true });
} else {
  handleServicePageIntent();
}


  return {
    configure,
    /* THE shared sign-out. profile-menu.js's dropdown checks for this before its
       token-only fallback; exposing it is what makes the dropdown run the full
       doAccountLogout teardown (tokens, cached profile, account tabs, wishlist
       map + module, and chat) instead of leaving them behind (Issue #10). */
    logout: doAccountLogout,
    open: openAccountCenter,
    close: closeAccountCenter,
    /** The tab a signed-out click parked, once — then forgotten. */
    takePendingTab() { const t = pendingTab; pendingTab = null; return t; },
    clearPendingTab() { pendingTab = null; },
    loadUpcomingJourney,
    starString,
  };
})();
