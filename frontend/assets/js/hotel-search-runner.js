'use strict';
/* ===========================================================================
   hotel-search-runner.js — the async hygiene of a live search, in one place.
   ===========================================================================
   A search box that talks to a server has four failure modes that have nothing
   to do with hotels, and every one of them is a real bug a user hits:

     * STALE RESPONSES — you type "goa", then "goan beach"; the first request is
       slower and lands last, repainting the newer results with the older ones.
     * REQUEST STORMS — every keystroke or every map pan fires a request.
     * DUPLICATE REQUESTS — the same query (an unchanged map viewport) is sent
       again for no new answer.
     * PAGINATION DRIFT — "load more" appends a page that belongs to a query the
       user has already moved on from.

   This runner owns exactly those concerns and nothing else: it does not know
   what a hotel is, how to build a query, or how to paint a card. The caller
   hands it a built ``params`` + a dedupe ``key`` and callbacks; the runner
   decides whether to fire, debounces, tags each request with a sequence number,
   and drops any response whose tag is no longer current. That separation is what
   makes it unit-testable with a fake clock and controlled promises — see
   ``frontend/tests/hotel-search-runner.test.js``.

   It is dependency-injected (``setTimeout``/``clearTimeout`` and the fetch are
   passed in) so a test needs no browser, no network and no real timers.
   =========================================================================== */
(function (global) {

  /**
   * @param {object} opts
   *   fetchPage(params) -> Promise<rows[]>   the actual request
   *   apply(rows, info)                       commit a landed, non-stale response
   *                                           info = {append, params, key}
   *   onLoading(info)                         a request has started (info.append)
   *   onError(info)                           a non-stale request failed
   *   debounceMs                              default 320; 0 = fire synchronously-ish
   *   setTimeout / clearTimeout               injectable timers (tests pass fakes)
   */
  function createSearchRunner(opts) {
    opts = opts || {};
    const debounceMs = opts.debounceMs == null ? 320 : opts.debounceMs;
    const fetchPage = opts.fetchPage;
    const apply = opts.apply || function () {};
    const onError = opts.onError || function () {};
    const onLoading = opts.onLoading || function () {};
    const setTimer = opts.setTimeout || (typeof global !== 'undefined' ? global.setTimeout : setTimeout);
    const clearTimer = opts.clearTimeout || (typeof global !== 'undefined' ? global.clearTimeout : clearTimeout);

    let seq = 0;          // monotonic request tag
    let timer = null;
    let lastKey = null;   // the key of the last request we actually sent

    function fire(req) {
      // Dedupe: an identical, non-appending, non-forced query is not re-sent.
      if (!req.append && !req.force && req.key === lastKey) return;
      const my = ++seq;
      lastKey = req.key;
      onLoading({ append: !!req.append, params: req.params, key: req.key });
      // Promise.resolve().then keeps the fetch async even if fetchPage is sync.
      Promise.resolve().then(function () { return fetchPage(req.params); }).then(function (rows) {
        if (my !== seq) return;   // a newer request has superseded this one
        apply(Array.isArray(rows) ? rows : [], { append: !!req.append, params: req.params, key: req.key });
      }).catch(function (err) {
        if (my !== seq) return;
        onError({ append: !!req.append, params: req.params, key: req.key, error: err });
      });
    }

    return {
      /** Schedule a search. req: {params, key, append, immediate, force}. */
      run: function (req) {
        req = req || {};
        clearTimer(timer);
        if (req.immediate) fire(req);
        else timer = setTimer(function () { fire(req); }, debounceMs);
      },
      /** Forget the last key, so the next identical query is sent again (used
       *  when the result set was changed by something other than this runner). */
      reset: function () { lastKey = null; },
      /** Drop any pending debounced request and invalidate in-flight ones. */
      cancel: function () { clearTimer(timer); seq++; },
      /** Inspection, for tests. */
      _state: function () { return { seq: seq, lastKey: lastKey }; },
    };
  }

  global.HotelSearchRunner = { create: createSearchRunner };
  if (typeof module !== 'undefined' && module.exports) module.exports = global.HotelSearchRunner;

})(typeof window !== 'undefined' ? window : globalThis);
