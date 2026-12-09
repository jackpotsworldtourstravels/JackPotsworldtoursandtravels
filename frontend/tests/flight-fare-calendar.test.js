/* Phase 4 — fare-calendar render (pure, data -> HTML).

   Feeds the render functions a MOCKED supplier response and checks:
     - supported:false renders the gated message, not a calendar;
     - the cheapest date (as the server flagged it) is badged;
     - unavailable dates show an honest label and NEVER a fabricated price;
     - the comparison lists only priced dates, maps baggage honestly
       ("Not provided" when the supplier gave none) and sorts by fare / fastest;
     - mocked data is labelled as test data.

   run:  node frontend/tests/flight-fare-calendar.test.js
*/
const FFC = require('../assets/js/flight-fare-calendar.js');

const failures = [];
const check = (c, m) => { if (!c) failures.push(m); };

const mock = {
  supported: true, provider: 'duffel', currency: 'INR', center_date: '2099-01-13',
  partial: true, cheapest_date: '2099-01-11',
  dates: [
    { date: '2099-01-10', weekday: 'Sat', status: 'ok', available: true, is_cheapest: false,
      lowest: { price: 5200, currency: 'INR', airline: 'IndiGo', departure: '05:55', arrival: '07:40',
        duration_minutes: 105, duration_label: '1h 45m', stops: 0, baggage: { cabin: 7, checkIn: 15 }, offer_reference: 'r1' } },
    { date: '2099-01-11', weekday: 'Sun', status: 'ok', available: true, is_cheapest: true,
      lowest: { price: 4200, currency: 'INR', airline: 'Air India', departure: '05:30', arrival: '07:30',
        duration_minutes: 120, duration_label: '2h', stops: 0, baggage: { cabin: null, checkIn: null }, offer_reference: 'r2' } },
    { date: '2099-01-12', weekday: 'Mon', status: 'no_flights', available: false, is_cheapest: false, lowest: null },
    { date: '2099-01-13', weekday: 'Tue', status: 'timeout', available: false, is_cheapest: false, lowest: null },
  ],
};

/* gated */
{
  const h = FFC.render({ supported: false, provider: 'demo', message: 'Flexible-date pricing will be available when live flight fares are connected.' });
  check(/ffc-gated/.test(h), 'supported:false renders the gated panel');
  check(/live flight fares are connected/.test(h), 'gated panel shows the honest message');
  check(/demo/.test(h), 'gated panel names the active supplier');
  check(!/ffc-strip/.test(h), 'gated panel renders no date strip');
}

/* calendar */
{
  const h = FFC.render(mock, { selectedDate: '2099-01-10', sortId: 'fare' });
  check(/ffc-strip/.test(h), 'supported:true renders the date strip');
  // cheapest badge on the 11th only
  check(/is-cheapest/.test(h) && /Cheapest/.test(h), 'the cheapest date is badged');
  check((h.match(/ffc-badge/g) || []).length === 1, 'exactly one cheapest badge');
  // selected ring on the 10th
  check(/is-selected/.test(h) && /aria-current="date"/.test(h), 'the selected date is marked');
  // unavailable dates honest, no fabricated price
  check(/No flights/.test(h), 'a no-flights date says so');
  check(/is-unavail/.test(h), 'unavailable dates are styled as such');
  check(!/₹0\b/.test(h) && !/INR 0\b/.test(h), 'no unavailable date shows a fabricated zero price');
  check(!/NaN/.test(h), 'no NaN leaks into the render');
  // comparison: only priced rows (2), honest baggage + stops
  const rows = (h.match(/<tr data-ffc-date=/g) || []).length;
  check(rows === 2, 'comparison lists only the two priced dates');
  check(/Not provided/.test(h), 'a date whose supplier gave no baggage shows "Not provided"');
  check(/Non-stop/.test(h), 'a zero-stop fare shows "Non-stop"');
  check(/partial/i.test(h) || /could not be priced/.test(h), 'a partial result is disclosed');
}

/* sorting the comparison */
{
  const byFare = FFC.renderComparison(mock.dates.filter(e => e.available), 'fare');
  const byFast = FFC.renderComparison(mock.dates.filter(e => e.available), 'fastest');
  // fare: 4200 (11th) before 5200 (10th)
  check(byFare.indexOf('2099-01-11') < byFare.indexOf('2099-01-10'), 'fare sort puts the cheaper date first');
  // fastest: 105m (10th) before 120m (11th)
  check(byFast.indexOf('2099-01-10') < byFast.indexOf('2099-01-11'), 'fastest sort puts the shorter flight first');
}

/* mocked label */
{
  const h = FFC.render(mock, { mocked: true, dataLabel: 'TEST DATA — mocked supplier' });
  check(/TEST DATA/.test(h) && /is-mock/.test(h), 'mocked data is clearly labelled as test data');
}

if (failures.length) {
  console.error('FAIL - flight-fare-calendar.test.js');
  failures.forEach(f => console.error('  - ' + f));
  process.exit(1);
}
console.log('PASS - flight-fare-calendar.test.js (gated + calendar render: cheapest, honest unavailable, comparison, sorting, mock label)');
