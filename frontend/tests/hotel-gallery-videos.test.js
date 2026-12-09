'use strict';
/* ===========================================================================
   Gallery Photos/Videos tabs (Demo Pack Feature 2) — hotel Details rendering.

   The Videos tab is DEMO sample footage: it must carry a visible demo marker and
   a "not actual property video" caption, use a local same-origin <video> with
   native (accessible) controls, offer thumbnails to switch clips, and show
   loading/empty/error states. The render helpers are lifted from the IIFE and
   run in a VM with a controllable ``galState``. The BookingApi wiring is checked
   structurally.

   run:  node --test frontend/tests/hotel-gallery-videos.test.js
   =========================================================================== */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');

function extractFn(src, sig) {
  const at = src.indexOf(sig);
  assert.notEqual(at, -1, `${sig} not found`);
  const open = src.indexOf('{', at);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') { depth--; if (depth === 0) return src.slice(at, i + 1); }
  }
  throw new Error(`${sig} braces unbalanced`);
}

function buildGallery() {
  const SRC = read('assets/js/hotel-details.js');
  const fns = ['function galPhotoHtml(', 'function galVideosStage(',
               'function galVideoThumbs(', 'function galleryHtml('];
  const body = fns.map(s => extractFn(SRC, s)).join('\n');
  const ctx = {
    galState: null,
    detail: { id: 1, name: 'Taj Palace' },
    HotelPhoto: { html: () => '<figure class="hp hp--gallery">photo</figure>' },
    esc: s => String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;'),
  };
  vm.createContext(ctx);
  vm.runInContext(body + '\n; this.galleryHtml = galleryHtml;', ctx);
  return ctx;
}

const VIDEOS = [
  { video_id: 1, title: 'Sample Stay Walkthrough', video_url: 'assets/videos/demo/a.webm',
    poster_url: 'assets/videos/demo/a.jpg', duration_seconds: 5, is_demo: true },
  { video_id: 2, title: 'Local Highlights', video_url: 'assets/videos/demo/b.webm',
    poster_url: 'assets/videos/demo/b.jpg', duration_seconds: 5, is_demo: true },
];

test('the gallery offers Photos and Videos tabs, Photos by default', () => {
  const ctx = buildGallery();
  const html = ctx.galleryHtml();
  assert.match(html, /data-hd-gal-tab="photos"[^>]*>Photos/, 'Photos tab');
  assert.match(html, /data-hd-gal-tab="videos"[^>]*>Videos/, 'Videos tab');
  assert.match(html, /aria-selected="true"[^>]*data-hd-gal-tab="photos"|data-hd-gal-tab="photos"[^>]*/, 'photos present');
  assert.match(html, /class="hp hp--gallery"/, 'the property photo renders in the photos stage');
});

test('the Videos tab renders a local demo <video> with a clear not-actual-footage caption', () => {
  const ctx = buildGallery();
  ctx.galState = { tab: 'videos', loading: false, error: null, loaded: true, videos: VIDEOS, active: 0 };
  const html = ctx.galleryHtml();
  assert.match(html, /hd-demo-badge/, 'a demo badge is on the stage');
  assert.match(html, /<video[^>]*controls/, 'native (accessible) controls, incl. play/pause + fullscreen');
  assert.match(html, /<source src="assets\/videos\/demo\/a\.webm" type="video\/webm">/, 'a local same-origin webm source');
  assert.match(html, /not actual property video/, 'the caption states it is not the property\'s own footage');
  assert.ok(!/https?:\/\//.test(html), 'no third-party URL is referenced');
});

test('more than one clip renders selectable thumbnails; the active one is marked', () => {
  const ctx = buildGallery();
  ctx.galState = { tab: 'videos', loading: false, error: null, loaded: true, videos: VIDEOS, active: 1 };
  const html = ctx.galleryHtml();
  assert.match(html, /data-hd-gal-pick="0"/, 'first thumbnail');
  assert.match(html, /data-hd-gal-pick="1"[^>]*class="hd-gal-thumb is-on"|class="hd-gal-thumb is-on"[^>]*data-hd-gal-pick="1"/, 'active thumb marked');
  assert.match(html, /<source src="assets\/videos\/demo\/b\.webm"/, 'the active clip is the second one');
});

test('a single clip shows no thumbnail strip', () => {
  const ctx = buildGallery();
  ctx.galState = { tab: 'videos', loading: false, error: null, loaded: true, videos: [VIDEOS[0]], active: 0 };
  assert.ok(!/hd-gal-thumbs/.test(ctx.galleryHtml()), 'no thumb strip for a single video');
});

test('videos loading, empty and error states render', () => {
  const ctx = buildGallery();
  ctx.galState = { tab: 'videos', loading: true, error: null, loaded: false, videos: [], active: 0 };
  assert.match(ctx.galleryHtml(), /Loading videos/, 'loading');
  ctx.galState = { tab: 'videos', loading: false, error: null, loaded: true, videos: [], active: 0 };
  assert.match(ctx.galleryHtml(), /No videos yet/, 'empty');
  ctx.galState = { tab: 'videos', loading: false, error: 'Could not load videos.', loaded: false, videos: [], active: 0 };
  const err = ctx.galleryHtml();
  assert.match(err, /Could not load videos/, 'error text');
  assert.match(err, /data-hd-gal-retry/, 'retry control');
});

test('BookingApi.hotelVideos targets the correct endpoint and is exported', () => {
  const SRC = read('assets/js/booking-api.js');
  assert.match(SRC, /hotelVideos\s*=\s*\(hotelId\)\s*=>\s*\n?\s*get\(`\/api\/customer\/hotels\/\$\{encodeURIComponent\(hotelId\)\}\/videos`\)/,
    'hotelVideos GETs /api/customer/hotels/{id}/videos');
  assert.match(SRC, /hotelVideos,/, 'hotelVideos is exported');
});
