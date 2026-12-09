/* Phase 4 — Flexible-date fare calendar (live-supplier gated).

   Renders the lowest fare per nearby date from the backend
   `/api/customer/flights/fare-calendar` response. Two honest states:

     - supported:false  -> the gated message, verbatim from the server. Demo mode
                           shows this; nothing is dressed up as a real calendar.
     - supported:true   -> a date strip (weekday, date, lowest fare), the cheapest
                           date badged, the selected date ringed, unavailable dates
                           shown as "No flights" / "Unavailable" (never ₹0), plus a
                           date-wise comparison that sorts by fare or by duration.

   The render functions are PURE (data -> HTML) so a test can feed them a mocked
   supplier response. `mount()` does the fetch, the paging and the wiring.

   Nothing here invents a fare: an unavailable date carries no price, and the
   label states whether the fares are the live supplier's or mocked test data.
*/
const FlightFareCalendar = (function () {
  'use strict';

  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  const money = (n, cur) =>
    (cur ? esc(cur) + ' ' : '₹') + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });

  const fmtDay = iso => {
    const [y, m, d] = String(iso).split('-').map(Number);
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    return d && m ? `${d} ${months[m - 1]}` : String(iso);
  };

  const GATED_FALLBACK = 'Flexible-date pricing will be available when live flight fares are connected.';

  /* ---- gated state (demo / unconfigured supplier) ---- */
  function renderGated(state) {
    state = state || {};
    const provider = esc(state.provider || 'demo');
    return `<div class="ffc ffc-gated" role="status">
      <div class="ffc-gated-ic" aria-hidden="true">📅</div>
      <p class="ffc-gated-msg">${esc(state.message || GATED_FALLBACK)}</p>
      <p class="ffc-gated-sub">Active supplier: <b>${provider}</b>. The fare calendar turns on by
        itself once a supplier that returns date-wise fares is connected.</p>
    </div>`;
  }

  /* ---- transient states ---- */
  const renderLoading = () =>
    `<div class="ffc ffc-state" role="status"><span class="ffc-spin" aria-hidden="true"></span>Checking nearby dates…</div>`;
  const renderError = msg =>
    `<div class="ffc ffc-state ffc-error" role="alert">${esc(msg || 'Could not load nearby-date prices. Please try again.')}</div>`;
  const renderEmpty = () =>
    `<div class="ffc ffc-state">No nearby dates to compare for this search.</div>`;

  /* ---- a single day tile ---- */
  function dayTile(e, selectedDate) {
    const unavailLabel = {
      no_flights: 'No flights', timeout: 'Timed out', error: 'Unavailable',
    }[e.status] || 'Unavailable';
    const price = (e.available && e.lowest)
      ? money(e.lowest.price, e.lowest.currency)
      : unavailLabel;
    const cls = ['ffc-day',
      e.is_cheapest ? 'is-cheapest' : '',
      e.date === selectedDate ? 'is-selected' : '',
      !e.available ? 'is-unavail' : ''].filter(Boolean).join(' ');
    return `<button type="button" class="${cls}" data-ffc-date="${esc(e.date)}"
        ${e.available ? '' : 'disabled aria-disabled="true"'}
        ${e.date === selectedDate ? 'aria-current="date"' : ''}>
      <span class="ffc-dow">${esc(e.weekday || '')}</span>
      <span class="ffc-date">${esc(fmtDay(e.date))}</span>
      <span class="ffc-price">${price}</span>
      ${e.is_cheapest ? '<span class="ffc-badge">Cheapest</span>' : ''}
    </button>`;
  }

  /* ---- date-wise comparison (sortable) ---- */
  const COMPARE_SORTS = {
    fare: (a, b) => a.lowest.price - b.lowest.price,
    fastest: (a, b) => (a.lowest.duration_minutes || Infinity) - (b.lowest.duration_minutes || Infinity),
  };

  function renderComparison(rows, sortId) {
    if (!rows.length) return '';
    const sort = COMPARE_SORTS[sortId] || COMPARE_SORTS.fare;
    const sorted = rows.slice().sort(sort);
    const bag = b => {
      const c = b && b.cabin, k = b && b.checkIn;
      if (c == null && k == null) return 'Not provided';
      return `${c == null ? '—' : c + ' cabin'} / ${k == null ? '—' : k + ' check-in'}`;
    };
    const body = sorted.map(e => `<tr data-ffc-date="${esc(e.date)}" tabindex="0">
      <td>${esc(fmtDay(e.date))} <span class="ffc-dow-inline">${esc(e.weekday || '')}</span></td>
      <td class="ffc-num"><b>${money(e.lowest.price, e.lowest.currency)}</b></td>
      <td>${esc(e.lowest.airline || '—')}</td>
      <td class="ffc-num">${esc(e.lowest.departure || '—')}</td>
      <td class="ffc-num">${esc(e.lowest.arrival || '—')}</td>
      <td class="ffc-num">${esc(e.lowest.duration_label || (e.lowest.duration_minutes != null ? e.lowest.duration_minutes + 'm' : '—'))}</td>
      <td class="ffc-num">${e.lowest.stops === 0 ? 'Non-stop' : (e.lowest.stops != null ? e.lowest.stops + ' stop' + (e.lowest.stops > 1 ? 's' : '') : '—')}</td>
      <td>${bag(e.lowest.baggage)}</td>
    </tr>`).join('');
    return `<div class="ffc-compare">
      <div class="ffc-compare-head">
        <span>Compare nearby dates</span>
        <span class="ffc-sortbtns" role="group" aria-label="Sort comparison">
          <button type="button" data-ffc-sort="fare" class="${sortId !== 'fastest' ? 'is-on' : ''}">Lowest fare</button>
          <button type="button" data-ffc-sort="fastest" class="${sortId === 'fastest' ? 'is-on' : ''}">Fastest</button>
        </span>
      </div>
      <table class="ffc-table"><thead><tr>
        <th>Date</th><th>Lowest fare</th><th>Airline</th><th>Dep</th><th>Arr</th><th>Duration</th><th>Stops</th><th>Baggage</th>
      </tr></thead><tbody>${body}</tbody></table>
    </div>`;
  }

  /* ---- the supported calendar ---- */
  function renderCalendar(state, opts) {
    opts = opts || {};
    if (!state.dates || !state.dates.length) return renderEmpty();
    const label = opts.dataLabel ||
      (state.provider ? `Live fares · ${esc(state.provider)}` : 'Live supplier fares');
    const strip = state.dates.map(e => dayTile(e, opts.selectedDate)).join('');
    const priced = state.dates.filter(e => e.available && e.lowest);
    const partial = state.partial
      ? `<p class="ffc-note">Some dates could not be priced right now and are shown as unavailable — no estimated price is shown for them.</p>`
      : '';
    return `<div class="ffc" data-ffc-root>
      <div class="ffc-head">
        <h3 class="ffc-title">Nearby-date fares</h3>
        <span class="ffc-src ${opts.mocked ? 'is-mock' : ''}">${label}</span>
      </div>
      <div class="ffc-strip-wrap">
        <button type="button" class="ffc-nav" data-ffc-nav="prev" aria-label="Earlier dates">‹</button>
        <div class="ffc-strip" role="group" aria-label="Lowest fare by date">${strip}</div>
        <button type="button" class="ffc-nav" data-ffc-nav="next" aria-label="Later dates">›</button>
      </div>
      ${partial}
      ${renderComparison(priced, opts.sortId)}
    </div>`;
  }

  /* ---- dispatcher (pure) ---- */
  function render(state, opts) {
    if (!state) return renderEmpty();
    if (state.supported === false) return renderGated(state);
    return renderCalendar(state, opts);
  }

  /* ---- mount: fetch + render + wire ---- */
  function apiBase() { return (typeof API_BASE === 'string') ? API_BASE : ''; }

  async function fetchCalendar(params) {
    const qs = new URLSearchParams(params).toString();
    const res = await fetch(`${apiBase()}/api/customer/flights/fare-calendar?${qs}`, {
      headers: { Accept: 'application/json' },
    });
    if (!res.ok) { const e = new Error('fare-calendar ' + res.status); e.status = res.status; throw e; }
    return res.json();
  }

  function mount(container, params, opts) {
    opts = opts || {};
    const host = (typeof container === 'string') ? document.querySelector(container) : container;
    if (!host) return;
    const ui = { selectedDate: params && params.date, sortId: 'fare', center: params && params.date };

    /* STALE-RESPONSE GUARD. Each mount bumps the host's generation; a load that
       finishes after a newer mount (route or passengers changed) sees a higher
       generation and refuses to paint, so an old supplier response can never
       overwrite a newer search's calendar. */
    const myGen = (host.__ffcGen = (host.__ffcGen || 0) + 1);
    const alive = () => host.__ffcGen === myGen;

    const paint = state => {
      if (!alive()) return;
      host.innerHTML = render(state, { selectedDate: ui.selectedDate, sortId: ui.sortId, mocked: opts.mocked });
    };

    const load = async centerDate => {
      if (!alive()) return;
      host.innerHTML = renderLoading();
      try {
        const state = await fetchCalendar(Object.assign({}, params, { date: centerDate }));
        if (!alive()) return;
        ui.lastState = state;
        paint(state);
      } catch (err) {
        if (!alive()) return;
        host.innerHTML = renderError(err && err.status === 503
          ? 'Flight search is temporarily unavailable.' : null);
      }
    };

    /* One click listener per host: a re-mount replaces the previous handler
       rather than stacking another, so clicks are never handled twice. */
    const onClick = e => {
      const sortBtn = e.target.closest('[data-ffc-sort]');
      if (sortBtn && ui.lastState) { ui.sortId = sortBtn.getAttribute('data-ffc-sort'); return paint(ui.lastState); }
      const nav = e.target.closest('[data-ffc-nav]');
      if (nav && ui.center) {
        const shift = (nav.getAttribute('data-ffc-nav') === 'next' ? 1 : -1) * (((params && params.span) || 3) * 2 + 1);
        ui.center = addDays(ui.center, shift);
        return load(ui.center);
      }
      const day = e.target.closest('[data-ffc-date]');
      if (day && !day.disabled) {
        ui.selectedDate = day.getAttribute('data-ffc-date');
        if (ui.lastState) paint(ui.lastState);
        if (typeof opts.onSelectDate === 'function') opts.onSelectDate(ui.selectedDate);
      }
    };
    if (host.__ffcClick) host.removeEventListener('click', host.__ffcClick);
    host.__ffcClick = onClick;
    host.addEventListener('click', onClick);

    load(ui.center);
    return { reload: load };
  }

  function addDays(iso, n) {
    const d = new Date(iso + 'T00:00:00');
    d.setDate(d.getDate() + n);
    return d.toISOString().slice(0, 10);
  }

  return { render, renderGated, renderCalendar, renderComparison, mount, GATED_FALLBACK, _fmtDay: fmtDay };
})();

if (typeof module !== 'undefined' && module.exports) module.exports = FlightFareCalendar;
if (typeof window !== 'undefined') window.FlightFareCalendar = FlightFareCalendar;
