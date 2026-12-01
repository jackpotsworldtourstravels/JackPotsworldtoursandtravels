'use strict';
/* ===========================================================================
   Advertisement Banners (Demo Pack Feature 6) — customer render.

   AdBanner.__test.bannerHtml is a pure renderer, so it is asserted directly. It
   must: show the headline/description/CTA, carry the DEMO marker when the banner
   is demo content, use a <picture> with a mobile source and a desktop fallback,
   link the whole banner to the destination URL with the id for click tracking,
   and carry an image onerror fallback. HTML in the content is escaped.

   run:  node --test frontend/tests/ad-banner-customer.test.js
   =========================================================================== */
const test = require('node:test');
const assert = require('node:assert');

const AdBanner = require('../assets/js/hotel-ad-banner.js');
const bannerHtml = AdBanner.__test.bannerHtml;

const BANNER = {
  banner_id: 7, headline: 'Green-season getaways',
  description: 'Explore beachside stays.', cta_text: 'Explore',
  desktop_image_url: '/assets/destinations/goa-1600.webp',
  mobile_image_url: '/assets/destinations/goa-480.webp',
  target_url: '/hotels.html', placement: 'homepage', is_demo: true,
};

test('renders headline, description and CTA', () => {
  const html = bannerHtml(BANNER);
  assert.match(html, /Green-season getaways/, 'headline');
  assert.match(html, /Explore beachside stays\./, 'description');
  assert.match(html, /adb-cta/, 'a CTA element');
  assert.match(html, /Explore/, 'CTA text');
});

test('is a link to the destination and carries the id for click tracking', () => {
  const html = bannerHtml(BANNER);
  assert.match(html, /href="\/hotels\.html"/, 'links to target_url');
  assert.match(html, /data-adb-link/, 'marked as a trackable link');
  assert.match(html, /data-adb-id="7"/, 'carries the banner id');
});

test('uses a <picture> with a mobile source and a desktop fallback image', () => {
  const html = bannerHtml(BANNER);
  assert.match(html, /<picture/, 'a <picture> element');
  assert.match(html, /<source[^>]+max-width: 640px[^>]+goa-480\.webp/, 'mobile source');
  assert.match(html, /<img[^>]+goa-1600\.webp/, 'desktop fallback image');
  assert.match(html, /onerror=/, 'an image onerror fallback');
});

test('marks demo content, and omits the badge when not demo', () => {
  assert.match(bannerHtml(BANNER), /adb-demo/, 'demo badge present');
  const live = bannerHtml(Object.assign({}, BANNER, { is_demo: false }));
  assert.ok(!/adb-demo/.test(live), 'no demo badge when is_demo is false');
});

test('falls back to the desktop image when no mobile image is set', () => {
  const html = bannerHtml(Object.assign({}, BANNER, { mobile_image_url: null }));
  assert.match(html, /<source[^>]+goa-1600\.webp/, 'mobile source falls back to the desktop image');
});

test('omits the CTA and description when absent', () => {
  const html = bannerHtml(Object.assign({}, BANNER, { cta_text: null, description: null }));
  assert.ok(!/adb-cta/.test(html), 'no CTA element');
  assert.ok(!/adb-desc/.test(html), 'no description element');
});

test('escapes HTML in the content', () => {
  const html = bannerHtml(Object.assign({}, BANNER, { headline: '<img src=x onerror=alert(1)>' }));
  assert.ok(!/<img src=x onerror=alert\(1\)>/.test(html), 'raw script-y markup is not emitted');
  assert.match(html, /&lt;img src=x/, 'it is escaped');
});
