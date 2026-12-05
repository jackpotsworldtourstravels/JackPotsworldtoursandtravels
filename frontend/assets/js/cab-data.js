/* Cab Booking — shared demo data store (window.CabStore)
   ============================================================================
   FRONTEND-ONLY PHASE. There is no cab backend, no supplier API, no maps API
   and no payment gateway behind this file. Everything the customer page
   (cabs.js) and the Admin Portal (admin-cab.js) show is held here, in the
   browser's localStorage, so the two portals stay consistent:

     - a booking made on /cabs appears in Admin › Cab Management › Bookings;
     - a driver/vehicle the admin assigns appears in the customer's booking;
     - status, cancellation and refund changes show on both sides.

   LIMITATION (by design for this phase): localStorage belongs to ONE browser
   and ONE website origin (scheme + host + port). A booking made in Chrome is
   not visible in Edge, on another device, or on http://127.0.0.1:8000 if it
   was made on http://localhost:8000. Replacing the `db` functions below with
   API calls is the backend-integration step; the shapes are the contract.

   SAMPLE DATA is seeded once and merged by id: loading the seed NEVER
   overwrites or deletes a booking the customer created, and never resets an
   edit the admin made to a seeded record.

   PRICING: a booking stores a snapshot of its fare at the moment it is made.
   Admin pricing changes affect new searches only. */
(function () {
  'use strict';

  const NS = 'jpw.cabs.';
  const SEED_VERSION = 1;
  const KEYS = {
    seed: NS + 'seed', bookings: NS + 'bookings', drivers: NS + 'drivers', vehicles: NS + 'vehicles',
    suppliers: NS + 'suppliers', pricing: NS + 'pricing', seq: NS + 'seq',
  };

  /* ------------------------------------------------------------------ storage */
  const mem = {};
  function read(key, fallback) {
    try { const raw = localStorage.getItem(key); return raw == null ? fallback : JSON.parse(raw); }
    catch (e) { return key in mem ? mem[key] : fallback; }
  }
  function write(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { mem[key] = value; }
    emit();
  }
  const listeners = [];
  function emit() { listeners.forEach(fn => { try { fn(); } catch (e) { /* listener error */ } }); }
  /* Another tab (the Admin Portal, say) changed the data: tell this page. */
  window.addEventListener('storage', e => { if (e.key && e.key.indexOf(NS) === 0) emit(); });

  const clone = o => JSON.parse(JSON.stringify(o));
  const pad = n => String(n).padStart(2, '0');
  const nowIso = () => new Date().toISOString();
  const uid = p => p + '-' + Math.random().toString(36).slice(2, 8);
  const round5 = n => Math.max(5, Math.round(n / 5) * 5);
  /* 'YYYY-MM-DDTHH:mm' in local time, the shape <input type=date/time> give. */
  function localStamp(d) {
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }
  function parseLocal(s) {
    if (!s) return null;
    const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(s);
    if (!m) return new Date(s);
    return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0));
  }

  /* ---------------------------------------------------------------- reference */
  /* Telangana and Andhra Pradesh pick-up/drop points. lat/lng are approximate;
     distance is a straight-line estimate scaled to road distance (see
     distance()), standing in for a maps API until the backend phase. */
  const LOCATIONS = [
    ['hyd-city', 'Hyderabad (City Centre)', 'Hyderabad, Telangana', 'city', 17.3850, 78.4867],
    ['hyd-rgia', 'Rajiv Gandhi International Airport (HYD)', 'Shamshabad, Hyderabad', 'airport', 17.2403, 78.4294],
    ['hyd-secbad', 'Secunderabad Railway Station', 'Secunderabad, Hyderabad', 'station', 17.4337, 78.5016],
    ['hyd-nampally', 'Hyderabad Deccan (Nampally) Station', 'Nampally, Hyderabad', 'station', 17.3924, 78.4675],
    ['hyd-hitec', 'HITEC City', 'Madhapur, Hyderabad', 'area', 17.4474, 78.3762],
    ['hyd-gachi', 'Gachibowli', 'Hyderabad, Telangana', 'area', 17.4401, 78.3489],
    ['hyd-banjara', 'Banjara Hills', 'Hyderabad, Telangana', 'area', 17.4156, 78.4347],
    ['hyd-jubilee', 'Jubilee Hills', 'Hyderabad, Telangana', 'area', 17.4325, 78.4071],
    ['hyd-kukat', 'Kukatpally', 'Hyderabad, Telangana', 'area', 17.4948, 78.3996],
    ['hyd-ameer', 'Ameerpet', 'Hyderabad, Telangana', 'area', 17.4375, 78.4482],
    ['hyd-charminar', 'Charminar', 'Old City, Hyderabad', 'landmark', 17.3616, 78.4747],
    ['hyd-lbnagar', 'LB Nagar', 'Hyderabad, Telangana', 'area', 17.3457, 78.5522],
    ['hyd-ramoji', 'Ramoji Film City', 'Abdullapurmet, Telangana', 'landmark', 17.2543, 78.6808],
    ['tg-warangal', 'Warangal', 'Telangana', 'city', 17.9689, 79.5941],
    ['tg-karimnagar', 'Karimnagar', 'Telangana', 'city', 18.4386, 79.1288],
    ['tg-nizamabad', 'Nizamabad', 'Telangana', 'city', 18.6725, 78.0941],
    ['tg-khammam', 'Khammam', 'Telangana', 'city', 17.2473, 80.1514],
    ['tg-nalgonda', 'Nalgonda', 'Telangana', 'city', 17.0575, 79.2671],
    ['tg-mahbub', 'Mahabubnagar', 'Telangana', 'city', 16.7488, 77.9855],
    ['tg-adilabad', 'Adilabad', 'Telangana', 'city', 19.6641, 78.5320],
    ['tg-siddipet', 'Siddipet', 'Telangana', 'city', 18.1018, 78.8520],
    ['tg-yadadri', 'Yadagirigutta (Yadadri Temple)', 'Yadadri Bhuvanagiri, Telangana', 'landmark', 17.5850, 78.9450],
    ['tg-bhadra', 'Bhadrachalam', 'Bhadradri Kothagudem, Telangana', 'landmark', 17.6688, 80.8936],
    ['tg-basar', 'Basar (Gnana Saraswati Temple)', 'Nirmal, Telangana', 'landmark', 18.8810, 77.9530],
    ['ap-vijayawada', 'Vijayawada', 'Andhra Pradesh', 'city', 16.5062, 80.6480],
    ['ap-vga', 'Vijayawada Airport (VGA)', 'Gannavaram, Andhra Pradesh', 'airport', 16.5304, 80.7968],
    ['ap-amaravati', 'Amaravati', 'Guntur district, Andhra Pradesh', 'city', 16.5131, 80.5165],
    ['ap-guntur', 'Guntur', 'Andhra Pradesh', 'city', 16.3067, 80.4365],
    ['ap-vizag', 'Visakhapatnam', 'Andhra Pradesh', 'city', 17.6868, 83.2185],
    ['ap-vtz', 'Visakhapatnam Airport (VTZ)', 'Visakhapatnam, Andhra Pradesh', 'airport', 17.7212, 83.2245],
    ['ap-araku', 'Araku Valley', 'Alluri Sitharama Raju, Andhra Pradesh', 'landmark', 18.3273, 82.8775],
    ['ap-tirupati', 'Tirupati', 'Andhra Pradesh', 'city', 13.6288, 79.4192],
    ['ap-tir', 'Tirupati Airport (TIR)', 'Renigunta, Andhra Pradesh', 'airport', 13.6325, 79.5433],
    ['ap-tirumala', 'Tirumala (Sri Venkateswara Temple)', 'Tirupati, Andhra Pradesh', 'landmark', 13.6833, 79.3474],
    ['ap-kalahasti', 'Srikalahasti', 'Tirupati district, Andhra Pradesh', 'landmark', 13.7490, 79.6984],
    ['ap-srisailam', 'Srisailam', 'Nandyal, Andhra Pradesh', 'landmark', 16.0730, 78.8680],
    ['ap-nellore', 'Nellore', 'Andhra Pradesh', 'city', 14.4426, 79.9865],
    ['ap-kurnool', 'Kurnool', 'Andhra Pradesh', 'city', 15.8281, 78.0373],
    ['ap-rajahmundry', 'Rajahmundry', 'East Godavari, Andhra Pradesh', 'city', 17.0005, 81.8040],
    ['ap-rja', 'Rajahmundry Airport (RJA)', 'Madhurapudi, Andhra Pradesh', 'airport', 17.1104, 81.8182],
    ['ap-kakinada', 'Kakinada', 'Andhra Pradesh', 'city', 16.9891, 82.2475],
    ['ap-anantapur', 'Anantapur', 'Andhra Pradesh', 'city', 14.6819, 77.6006],
    ['ap-puttaparthi', 'Puttaparthi', 'Sri Sathya Sai, Andhra Pradesh', 'landmark', 14.1652, 77.8117],
  ].map(r => ({ id: r[0], name: r[1], sub: r[2], kind: r[3], lat: r[4], lng: r[5] }));
  const LOC_BY_ID = Object.fromEntries(LOCATIONS.map(l => [l.id, l]));

  const POPULAR_ROUTES = [
    ['hyd-city', 'tg-warangal'], ['hyd-city', 'ap-vijayawada'], ['hyd-city', 'ap-srisailam'],
    ['ap-vizag', 'ap-araku'], ['ap-tir', 'ap-tirumala'], ['hyd-city', 'tg-yadadri'],
    ['ap-vijayawada', 'ap-vizag'], ['hyd-rgia', 'hyd-hitec'],
  ];

  const CATEGORIES = [
    { id: 'hatchback', label: 'Hatchback', blurb: 'Budget rides for up to 4' },
    { id: 'sedan', label: 'Sedan', blurb: 'Comfort with boot space' },
    { id: 'suv', label: 'SUV', blurb: 'Families and groups, 6–7 seats' },
    { id: 'premium', label: 'Premium', blurb: 'Luxury cars, top-rated chauffeurs' },
  ];
  const CAT_BY_ID = Object.fromEntries(CATEGORIES.map(c => [c.id, c]));

  /* The cars a customer chooses between. `mult` scales the category's
     base + per-km rate for that model; `body`/`color` draw its illustration. */
  const MODELS = [
    { id: 'wagonr', name: 'Maruti Suzuki WagonR', category: 'hatchback', seats: 4, luggage: 1, ac: false, fuel: 'CNG', exact: false, rating: 4.1, mult: 0.85, body: 'hatch', color: '#8C99A8' },
    { id: 'swift', name: 'Maruti Suzuki Swift', category: 'hatchback', seats: 4, luggage: 2, ac: true, fuel: 'Petrol', exact: false, rating: 4.3, mult: 1.0, body: 'hatch', color: '#C0392B' },
    { id: 'tiago', name: 'Tata Tiago', category: 'hatchback', seats: 4, luggage: 2, ac: true, fuel: 'CNG', exact: true, rating: 4.2, mult: 0.96, body: 'hatch', color: '#2E86C1' },
    { id: 'aura', name: 'Hyundai Aura', category: 'sedan', seats: 4, luggage: 2, ac: false, fuel: 'CNG', exact: false, rating: 4.0, mult: 0.88, body: 'sedan', color: '#7F8C8D' },
    { id: 'dzire', name: 'Maruti Suzuki Swift Dzire', category: 'sedan', seats: 4, luggage: 3, ac: true, fuel: 'CNG', exact: false, rating: 4.4, mult: 1.0, body: 'sedan', color: '#ECF0F1' },
    { id: 'etios', name: 'Toyota Etios', category: 'sedan', seats: 4, luggage: 3, ac: true, fuel: 'Diesel', exact: true, rating: 4.5, mult: 1.04, body: 'sedan', color: '#5D6D7E' },
    { id: 'ertiga', name: 'Maruti Suzuki Ertiga', category: 'suv', seats: 6, luggage: 2, ac: true, fuel: 'CNG', exact: false, rating: 4.3, mult: 0.92, body: 'muv', color: '#A93226' },
    { id: 'innova', name: 'Toyota Innova', category: 'suv', seats: 7, luggage: 3, ac: true, fuel: 'Diesel', exact: false, rating: 4.5, mult: 1.0, body: 'suv', color: '#D5D8DC' },
    { id: 'crysta', name: 'Toyota Innova Crysta', category: 'suv', seats: 7, luggage: 4, ac: true, fuel: 'Diesel', exact: true, rating: 4.7, mult: 1.15, body: 'suv', color: '#1B2631' },
    { id: 'hycross', name: 'Toyota Innova Hycross', category: 'premium', seats: 7, luggage: 4, ac: true, fuel: 'Hybrid', exact: true, rating: 4.8, mult: 0.9, body: 'suv', color: '#F4F6F7' },
    { id: 'camry', name: 'Toyota Camry Hybrid', category: 'premium', seats: 4, luggage: 3, ac: true, fuel: 'Hybrid', exact: true, rating: 4.8, mult: 1.0, body: 'sedan', color: '#212F3D' },
    { id: 'eclass', name: 'Mercedes-Benz E-Class', category: 'premium', seats: 4, luggage: 3, ac: true, fuel: 'Diesel', exact: true, rating: 4.9, mult: 1.45, body: 'lux', color: '#0B0F17' },
  ];
  const MODEL_BY_ID = Object.fromEntries(MODELS.map(m => [m.id, m]));

  const TRIP_TYPES = [
    { id: 'oneway', label: 'One Way', short: 'One way' },
    { id: 'round', label: 'Round Trip', short: 'Round trip' },
    { id: 'rental', label: 'Local Rental', short: 'Hourly rental' },
    { id: 'airport', label: 'Airport Transfer', short: 'Airport transfer' },
  ];
  const TRIP_BY_ID = Object.fromEntries(TRIP_TYPES.map(t => [t.id, t]));
  const RENTAL_PACKAGES = [
    { id: '4h40', hours: 4, km: 40, label: '4 hrs · 40 km' },
    { id: '8h80', hours: 8, km: 80, label: '8 hrs · 80 km' },
    { id: '12h120', hours: 12, km: 120, label: '12 hrs · 120 km' },
  ];

  const STATUSES = [
    { code: 'pending', label: 'Pending', cust: 'Payment pending', tone: 'amber' },
    { code: 'confirmed', label: 'Confirmed', cust: 'Confirmed', tone: 'blue' },
    { code: 'driver_assigned', label: 'Driver Assigned', cust: 'Driver assigned', tone: 'indigo' },
    { code: 'on_trip', label: 'On Trip', cust: 'On trip', tone: 'teal' },
    { code: 'completed', label: 'Completed', cust: 'Completed', tone: 'green' },
    { code: 'cancelled', label: 'Cancelled', cust: 'Cancelled', tone: 'red' },
    { code: 'no_show', label: 'No Show', cust: 'No show', tone: 'slate' },
  ];
  const STATUS_BY = Object.fromEntries(STATUSES.map(s => [s.code, s]));
  /* The happy-path order the customer's timeline draws. */
  const TIMELINE = ['pending', 'confirmed', 'driver_assigned', 'on_trip', 'completed'];

  const PAYMENT_STATUSES = {
    pending: 'Awaiting payment', demo_paid: 'Demo Paid', failed: 'Payment failed (demo)',
    cancelled: 'Payment cancelled (demo)', refunded: 'Refunded (demo)',
  };
  const REFUND_STATUSES = [
    { code: 'not_applicable', label: 'Not applicable' },
    { code: 'initiated', label: 'Refund initiated' },
    { code: 'processing', label: 'Refund processing' },
    { code: 'refunded', label: 'Refunded (demo)' },
    { code: 'rejected', label: 'Refund rejected' },
  ];
  const REFUND_BY = Object.fromEntries(REFUND_STATUSES.map(r => [r.code, r]));

  const COUPONS = [
    { code: 'CAB100', type: 'flat', value: 100, min: 800, trips: null, desc: '₹100 off on any cab above ₹800' },
    { code: 'FIRSTCAB', type: 'pct', value: 10, max: 300, min: 0, trips: null, desc: '10% off your first ride, up to ₹300' },
    { code: 'JPWOUTSTATION', type: 'pct', value: 12, max: 600, min: 2500, trips: ['oneway', 'round'], desc: '12% off outstation trips above ₹2,500, up to ₹600' },
    { code: 'AIRPORT75', type: 'flat', value: 75, min: 0, trips: ['airport'], desc: '₹75 off airport transfers' },
  ];

  const DEFAULT_PRICING = {
    categories: {
      hatchback: { baseFare: 250, perKm: 11, driverAllowance: 300, nightCharge: 200, tollPer100Km: 150 },
      sedan: { baseFare: 300, perKm: 13, driverAllowance: 350, nightCharge: 250, tollPer100Km: 150 },
      suv: { baseFare: 400, perKm: 17, driverAllowance: 400, nightCharge: 300, tollPer100Km: 175 },
      premium: { baseFare: 800, perKm: 28, driverAllowance: 500, nightCharge: 400, tollPer100Km: 200 },
    },
    airportFee: 150,          // airport entry / parking, airport transfers only
    minKmPerDay: 250,         // round trips bill at least this many km a day
    gstPct: 5,
    nightStart: 22, nightEnd: 6,
    cancellation: { freeHours: 6, partialPct: 25, noRefundHours: 2 },
    updatedAt: null, updatedBy: null,
  };

  /* ------------------------------------------------------------ geography */
  function distance(fromId, toId) {
    const a = LOC_BY_ID[fromId], b = LOC_BY_ID[toId];
    if (!a || !b || a === b) return { km: 0, mins: 0 };
    const R = 6371, rad = x => x * Math.PI / 180;
    const dLat = rad(b.lat - a.lat), dLng = rad(b.lng - a.lng);
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2;
    const crow = 2 * R * Math.asin(Math.sqrt(h));
    /* Roads wind more over short urban hops than on highways. Hills (Araku,
       Srisailam, Tirumala) wind more still. */
    const hilly = ['ap-araku', 'ap-srisailam', 'ap-tirumala'].some(id => id === fromId || id === toId);
    const factor = (crow < 60 ? 1.35 : 1.2) + (hilly ? 0.25 : 0);
    const km = round5(crow * factor);
    const speed = km <= 40 ? 32 : (hilly ? 40 : 55);
    const mins = Math.round((km / speed) * 60 + (km <= 40 ? 10 : 20));
    return { km, mins };
  }
  function fmtDuration(mins) {
    if (!mins) return '—';
    const h = Math.floor(mins / 60), m = mins % 60;
    return (h ? h + ' h ' : '') + (m ? m + ' m' : (h ? '' : '0 m')).trim();
  }
  function searchLocations(q, opts) {
    const s = String(q || '').trim().toLowerCase();
    let list = LOCATIONS;
    if (opts && opts.kind) list = list.filter(l => l.kind === opts.kind);
    if (!s) return list.slice(0, opts && opts.limit || 8);
    return list.map(l => {
      const n = l.name.toLowerCase(), sub = l.sub.toLowerCase();
      const score = n.startsWith(s) ? 0 : n.indexOf(s) !== -1 ? 1 : sub.indexOf(s) !== -1 ? 2 : 9;
      return [score, l];
    }).filter(x => x[0] < 9).sort((x, y) => x[0] - y[0]).map(x => x[1]).slice(0, opts && opts.limit || 8);
  }

  /* -------------------------------------------------------------- pricing */
  function getPricing() {
    const p = read(KEYS.pricing, null);
    if (!p) return clone(DEFAULT_PRICING);
    /* Fill in any field a newer version added, without touching saved ones. */
    const out = Object.assign(clone(DEFAULT_PRICING), p);
    out.categories = Object.assign(clone(DEFAULT_PRICING.categories), p.categories || {});
    out.cancellation = Object.assign(clone(DEFAULT_PRICING.cancellation), p.cancellation || {});
    return out;
  }
  function savePricing(p, by) {
    const next = Object.assign(getPricing(), clone(p), { updatedAt: nowIso(), updatedBy: by || 'Admin' });
    write(KEYS.pricing, next);
    return next;
  }
  function isNight(stamp, pricing) {
    const d = parseLocal(stamp); if (!d) return false;
    const h = d.getHours();
    return h >= pricing.nightStart || h < pricing.nightEnd;
  }
  function tripDays(c) {
    if (c.tripType !== 'round' || !c.returnDate) return 1;
    const a = parseLocal(String(c.pickupAt).slice(0, 10)), b = parseLocal(c.returnDate);
    return Math.max(1, Math.round((b - a) / 86400000) + 1);
  }

  /* Price one model for one search. Returns the full breakdown that is
     snapshotted onto a booking. */
  function priceFor(model, c, pricing) {
    const P = pricing || getPricing();
    const cat = P.categories[model.category];
    const pkg = c.tripType === 'rental' ? (RENTAL_PACKAGES.find(r => r.id === c.rentalPkg) || RENTAL_PACKAGES[1]) : null;
    const dist = pkg ? { km: pkg.km, mins: pkg.hours * 60 } : distance(c.pickup, c.drop);
    const days = tripDays(c);
    let billableKm = dist.km, driverAllowance = 0, tollCharge = 0, airportFee = 0;
    if (c.tripType === 'oneway') {
      driverAllowance = dist.km > 80 ? cat.driverAllowance : 0;
      tollCharge = Math.round((dist.km / 100) * cat.tollPer100Km);
    } else if (c.tripType === 'round') {
      billableKm = Math.max(dist.km * 2, P.minKmPerDay * days);
      driverAllowance = cat.driverAllowance * days;
      tollCharge = Math.round((dist.km * 2 / 100) * cat.tollPer100Km);
    } else if (c.tripType === 'rental') {
      driverAllowance = pkg.hours >= 8 ? cat.driverAllowance : 0;
    } else if (c.tripType === 'airport') {
      airportFee = P.airportFee;
      tollCharge = dist.km > 30 ? Math.round((dist.km / 100) * cat.tollPer100Km) : 0;
    }
    const baseFare = Math.round(cat.baseFare * model.mult);
    const perKm = Math.round(cat.perKm * model.mult * 10) / 10;
    const kmCharge = Math.round(perKm * billableKm);
    const nightCharge = isNight(c.pickupAt, P) ? cat.nightCharge : 0;
    const subtotal = baseFare + kmCharge + driverAllowance + nightCharge + tollCharge + airportFee;
    const gst = Math.round(subtotal * P.gstPct / 100);
    return {
      distanceKm: dist.km, durationMin: dist.mins, billableKm, days, perKm, baseFare, kmCharge,
      driverAllowance, nightCharge, tollCharge, airportFee, subtotal, gstPct: P.gstPct, gst,
      discount: 0, couponCode: null, total: subtotal + gst,
      extraKmRate: Math.ceil(perKm), extraHourRate: Math.round(cat.perKm * model.mult) * 10,
      rentalPkg: pkg ? pkg.id : null,
    };
  }

  function inclusions(model, c, fare) {
    const P = getPricing();
    const inc = [], exc = [];
    if (c.tripType === 'rental') {
      const pkg = RENTAL_PACKAGES.find(r => r.id === fare.rentalPkg) || RENTAL_PACKAGES[1];
      inc.push(pkg.hours + ' hours and ' + pkg.km + ' km of usage', 'Fuel charges');
      if (fare.driverAllowance) inc.push('Driver allowance');
      exc.push('Extra km at ₹' + fare.extraKmRate + '/km', 'Extra hour at ₹' + fare.extraHourRate + '/hr', 'Tolls, parking and state permits');
    } else {
      inc.push(fare.billableKm + ' km' + (c.tripType === 'round' ? ' (minimum ' + P.minKmPerDay + ' km/day)' : ''), 'Fuel charges');
      if (fare.driverAllowance) inc.push('Driver allowance');
      if (fare.tollCharge) inc.push('Tolls and state tax (estimated)');
      if (fare.airportFee) inc.push('Airport entry and parking');
      if (fare.nightCharge) inc.push('Night charges (pickup 10 PM – 6 AM)');
      exc.push('Extra km beyond ' + fare.billableKm + ' km at ₹' + fare.extraKmRate + '/km');
      if (!fare.tollCharge) exc.push('Tolls and state tax, if any');
      exc.push('Parking at the destination', 'Waiting beyond 45 minutes at ₹100 per 30 min');
    }
    inc.push('GST (' + fare.gstPct + '%)');
    if (!model.ac) exc.push('Air conditioning (this is a Non-AC car)');
    return { inc, exc };
  }

  /* Every car that fits the party, priced with the CURRENT pricing. */
  function quote(c) {
    const P = getPricing();
    const pax = Math.max(1, +c.passengers || 1);
    return MODELS.filter(m => m.seats >= pax).map(m => {
      const fare = priceFor(m, c, P);
      return { model: clone(m), fare, ...inclusions(m, c, fare) };
    });
  }

  function couponFor(code, fare, tripType) {
    const c = COUPONS.find(x => x.code === String(code || '').trim().toUpperCase());
    if (!c) return { ok: false, msg: 'That coupon code is not valid.' };
    const base = fare.subtotal + fare.gst;
    if (c.trips && c.trips.indexOf(tripType) === -1) return { ok: false, msg: c.code + ' applies only to ' + c.trips.map(t => TRIP_BY_ID[t].label).join(' / ') + ' bookings.' };
    if (base < (c.min || 0)) return { ok: false, msg: c.code + ' needs a fare of at least ₹' + c.min.toLocaleString('en-IN') + '.' };
    let discount = c.type === 'flat' ? c.value : Math.round(base * c.value / 100);
    if (c.max) discount = Math.min(discount, c.max);
    discount = Math.min(discount, base - 1);
    return { ok: true, discount, coupon: c, msg: c.code + ' applied — you save ₹' + discount.toLocaleString('en-IN') + '.' };
  }
  function withCoupon(fare, code, tripType) {
    const f = clone(fare);
    f.discount = 0; f.couponCode = null; f.total = f.subtotal + f.gst;
    if (!code) return { fare: f, result: null };
    const r = couponFor(code, fare, tripType);
    if (r.ok) { f.discount = r.discount; f.couponCode = r.coupon.code; f.total = f.subtotal + f.gst - r.discount; }
    return { fare: f, result: r };
  }

  /* ---------------------------------------------- cancellation and refunds */
  function hoursToPickup(b) { return (parseLocal(b.pickupAt) - Date.now()) / 3600000; }
  function refundPolicy(b) {
    const C = (b.policy || getPricing().cancellation);
    const paid = b.paymentStatus === 'demo_paid' ? b.fare.total : 0;
    const hrs = hoursToPickup(b);
    let pct, rule;
    if (hrs >= C.freeHours) { pct = 0; rule = 'Free cancellation (more than ' + C.freeHours + ' hours before pickup)'; }
    else if (hrs >= C.noRefundHours) { pct = C.partialPct; rule = C.partialPct + '% charge (' + C.noRefundHours + '–' + C.freeHours + ' hours before pickup)'; }
    else { pct = 100; rule = 'No refund (less than ' + C.noRefundHours + ' hours before pickup)'; }
    const charge = Math.round(paid * pct / 100);
    return { paid, charge, refund: paid - charge, pct, rule };
  }
  function canCustomerCancel(b) {
    return ['pending', 'confirmed', 'driver_assigned'].indexOf(b.status) !== -1;
  }

  /* ------------------------------------------------------- seed (samples) */
  const SUPPLIERS_SEED = [
    { id: 'sup-own', name: 'JackpotsWorld Own Fleet', contact: 'Fleet Desk', phone: '+91 91778 47799', email: 'fleet@jackpotsworldtours.com', city: 'Hyderabad', gstin: '36AAACJ1234K1Z5', commissionPct: 0, status: 'active', since: '2025-04-01' },
    { id: 'sup-deccan', name: 'Deccan Wheels Travels', contact: 'K. Srinivas', phone: '+91 98480 22145', email: 'ops@deccanwheels.example', city: 'Hyderabad', gstin: '36ABCFD4521M1Z2', commissionPct: 12, status: 'active', since: '2025-08-12' },
    { id: 'sup-coastal', name: 'Coastal Cabs Pvt Ltd', contact: 'P. Lakshmi', phone: '+91 99890 66120', email: 'bookings@coastalcabs.example', city: 'Visakhapatnam', gstin: '37AADCC7781P1Z9', commissionPct: 10, status: 'active', since: '2025-11-03' },
    { id: 'sup-balaji', name: 'Sri Balaji Tours & Travels', contact: 'M. Venkata Ramana', phone: '+91 94403 51876', email: 'srbalaji.tt@example.com', city: 'Tirupati', gstin: '37AAJFS3390Q1Z1', commissionPct: 11, status: 'active', since: '2026-02-20' },
    { id: 'sup-godavari', name: 'Godavari Cab Services', contact: 'Ch. Ravi Teja', phone: '+91 93910 44782', email: 'godavaricabs@example.com', city: 'Rajahmundry', gstin: '37AAHFG6612L1Z4', commissionPct: 10, status: 'inactive', since: '2025-06-15' },
  ];
  const VEHICLES_SEED = [
    ['veh-01', 'dzire', 'TS 09 EA 4521', 'sup-own', 'available'],
    ['veh-02', 'etios', 'TS 07 UB 1188', 'sup-own', 'available'],
    ['veh-03', 'crysta', 'TS 08 FK 7020', 'sup-own', 'available'],
    ['veh-04', 'swift', 'TS 10 EZ 3317', 'sup-deccan', 'available'],
    ['veh-05', 'ertiga', 'TS 12 UD 9054', 'sup-deccan', 'available'],
    ['veh-06', 'innova', 'TS 09 UC 6612', 'sup-deccan', 'available'],
    ['veh-07', 'camry', 'TS 09 FM 0007', 'sup-own', 'available'],
    ['veh-08', 'tiago', 'AP 39 TD 7742', 'sup-coastal', 'available'],
    ['veh-09', 'dzire', 'AP 31 TC 5568', 'sup-coastal', 'available'],
    ['veh-10', 'innova', 'AP 03 TE 2290', 'sup-balaji', 'available'],
    ['veh-11', 'hycross', 'AP 39 UK 1101', 'sup-coastal', 'maintenance'],
    ['veh-12', 'wagonr', 'AP 05 TB 8843', 'sup-godavari', 'inactive'],
    ['veh-13', 'eclass', 'TS 09 GE 9999', 'sup-own', 'available'],
    ['veh-14', 'aura', 'TS 13 UA 4410', 'sup-deccan', 'available'],
  ].map(r => {
    const m = MODEL_BY_ID[r[1]];
    return { id: r[0], modelId: m.id, model: m.name, regNo: r[2], category: m.category, seats: m.seats, luggage: m.luggage, ac: m.ac, fuel: m.fuel, supplierId: r[3], availability: r[4], year: 2021 + (parseInt(r[0].slice(-2), 10) % 5) };
  });
  const DRIVERS_SEED = [
    ['drv-01', 'Ramesh Goud', '+91 98490 31125', 'TS0920180041127', 9, 'Telugu, Hindi, English', 'veh-01', 'sup-own', 'available', 4.8, 412],
    ['drv-02', 'Srinivas Rao Kandula', '+91 99486 20771', 'TS0720160022891', 12, 'Telugu, Hindi', 'veh-02', 'sup-own', 'available', 4.7, 655],
    ['drv-03', 'Mahesh Yadav', '+91 90009 45512', 'TS0820190078214', 7, 'Telugu, Hindi, English', 'veh-03', 'sup-own', 'available', 4.9, 298],
    ['drv-04', 'Venkatesh Naidu', '+91 97010 66843', 'TS1020150013375', 14, 'Telugu, Tamil', 'veh-04', 'sup-deccan', 'available', 4.6, 803],
    ['drv-05', 'Ravi Kumar Reddy', '+91 95500 18832', 'TS1220170055609', 10, 'Telugu, Hindi', 'veh-05', 'sup-deccan', 'off_duty', 4.5, 377],
    ['drv-06', 'Mohammed Saleem', '+91 98855 70204', 'TS0920140009923', 16, 'Urdu, Telugu, Hindi, English', 'veh-06', 'sup-deccan', 'available', 4.8, 1120],
    ['drv-07', 'Prasad Varma', '+91 94415 32690', 'AP3920180031578', 8, 'Telugu, English', 'veh-08', 'sup-coastal', 'available', 4.6, 264],
    ['drv-08', 'Suresh Babu Gorle', '+91 70135 49981', 'AP3120160047722', 11, 'Telugu, Odia', 'veh-09', 'sup-coastal', 'available', 4.4, 521],
    ['drv-09', 'Naresh Chary', '+91 88860 12457', 'AP0320190066130', 6, 'Telugu, Tamil, Hindi', 'veh-10', 'sup-balaji', 'available', 4.7, 189],
    ['drv-10', 'Kiran Teja', '+91 63000 77215', 'TS0920200081446', 5, 'Telugu, Hindi, English', 'veh-07', 'sup-own', 'available', 4.9, 143],
    ['drv-11', 'Anil Kumar Bandi', '+91 91000 23688', 'TS1320170034412', 9, 'Telugu, Hindi', 'veh-14', 'sup-deccan', 'available', 4.3, 356],
  ].map(r => ({ id: r[0], name: r[1], phone: r[2], licenceNo: r[3], experienceYears: r[4], languages: r[5], vehicleId: r[6], supplierId: r[7], availability: r[8], rating: r[9], baseTrips: r[10], email: '' }));

  /* Sample bookings, dated relative to the moment they are first seeded so
     "upcoming" ones are in the future whenever the demo is opened. */
  function sampleBookings() {
    const P = clone(DEFAULT_PRICING);
    const day = (offset, hh, mm) => { const d = new Date(); d.setDate(d.getDate() + offset); d.setHours(hh, mm || 0, 0, 0); return d; };
    const people = [
      ['Lakshmi Prasanna', '+91 98661 20345', 'lakshmi.p@example.com'],
      ['Arjun Reddy', '+91 99595 11872', 'arjun.reddy@example.com'],
      ['Fatima Begum', '+91 90300 45128', 'fatima.b@example.com'],
      ['Sai Krishna Varma', '+91 97042 66391', 'saikrishna.v@example.com'],
      ['Divya Sree', '+91 86880 31094', 'divya.sree@example.com'],
      ['Rahul Sharma', '+91 98100 22764', 'rahul.sharma@example.com'],
      ['Padmavathi Rao', '+91 94900 57713', 'padma.rao@example.com'],
      ['Imran Khan', '+91 91211 88402', 'imran.k@example.com'],
      ['Harika Chowdary', '+91 73861 90455', 'harika.c@example.com'],
      ['Vamsi Krishna', '+91 99853 40127', 'vamsi.k@example.com'],
    ];
    const DEMO_ME = ['Demo Customer', '+91 90000 00000', 'demo.customer@example.com'];
    /* [n, mine, person, tripType, pickup, drop, dayOffset, hour, model, pax, status, driver, vehicle, extras] */
    const rows = [
      [1, true, DEMO_ME, 'oneway', 'hyd-city', 'tg-warangal', 3, 7, 'dzire', 3, 'driver_assigned', 'drv-01', 'veh-01'],
      [2, true, DEMO_ME, 'airport', 'hyd-rgia', 'hyd-gachi', -12, 23, 'innova', 5, 'completed', 'drv-06', 'veh-06'],
      [3, true, DEMO_ME, 'round', 'ap-vizag', 'ap-araku', -30, 6, 'ertiga', 4, 'cancelled', null, null, { ret: 1 }],
      [4, false, people[0], 'oneway', 'hyd-city', 'ap-vijayawada', 1, 6, 'etios', 2, 'confirmed', null, null],
      [5, false, people[1], 'airport', 'hyd-banjara', 'hyd-rgia', 0, 21, 'swift', 1, 'driver_assigned', 'drv-04', 'veh-04'],
      [6, false, people[2], 'rental', 'hyd-charminar', null, 2, 10, 'dzire', 4, 'pending', null, null, { pkg: '8h80', pay: 'failed' }],
      [7, false, people[3], 'round', 'hyd-city', 'ap-srisailam', 5, 5, 'crysta', 6, 'confirmed', null, null, { ret: 2 }],
      [8, false, people[4], 'airport', 'ap-tir', 'ap-tirumala', 4, 9, 'innova', 6, 'driver_assigned', 'drv-09', 'veh-10'],
      [9, false, people[5], 'oneway', 'ap-vizag', 'ap-vijayawada', -2, 8, 'dzire', 2, 'completed', 'drv-08', 'veh-09'],
      [10, false, people[6], 'rental', 'ap-vizag', null, -5, 9, 'tiago', 2, 'completed', 'drv-07', 'veh-08', { pkg: '4h40' }],
      [11, false, people[7], 'oneway', 'hyd-hitec', 'tg-karimnagar', -1, 15, 'innova', 7, 'completed', 'drv-06', 'veh-06'],
      [12, false, people[8], 'airport', 'hyd-rgia', 'hyd-kukat', 0, 9, 'camry', 2, 'on_trip', 'drv-10', 'veh-07'],
      [13, false, people[9], 'oneway', 'hyd-city', 'tg-yadadri', -8, 6, 'swift', 3, 'cancelled', null, null],
      [14, false, people[0], 'round', 'ap-vijayawada', 'ap-amaravati', 7, 10, 'dzire', 3, 'pending', null, null, { pay: 'pending' }],
      [15, false, people[2], 'airport', 'ap-vtz', 'ap-vizag', -3, 19, 'dzire', 2, 'no_show', 'drv-08', 'veh-09'],
      [16, false, people[5], 'oneway', 'hyd-secbad', 'tg-nizamabad', 6, 6, 'ertiga', 5, 'confirmed', null, null],
      [17, false, people[3], 'rental', 'hyd-jubilee', null, 1, 11, 'eclass', 2, 'confirmed', null, null, { pkg: '4h40' }],
      [18, false, people[7], 'oneway', 'ap-tirupati', 'ap-nellore', -15, 7, 'etios', 3, 'completed', 'drv-09', 'veh-10'],
      [19, false, people[4], 'airport', 'hyd-lbnagar', 'hyd-rgia', 9, 4, 'dzire', 2, 'confirmed', null, null],
      [20, false, people[9], 'round', 'hyd-city', 'tg-bhadra', -20, 5, 'innova', 6, 'completed', 'drv-02', 'veh-02'],
    ];
    return rows.map(r => {
      const [n, mine, person, tripType, pickup, drop, off, hh, modelId, pax, status, drv, veh, ex] = r;
      const x = ex || {};
      const at = day(off, hh);
      /* Booked a few days before pickup, but never in the future. */
      const created = new Date(Math.min(at.getTime() - (2 + (n % 5)) * 86400000, Date.now() - (n + 1) * 3 * 3600000));
      const crit = { tripType, pickup, drop, pickupAt: localStamp(at), passengers: pax, rentalPkg: x.pkg || null,
        returnDate: x.ret ? localStamp(day(off + x.ret, 0)).slice(0, 10) : null };
      const model = MODEL_BY_ID[modelId];
      const fare = priceFor(model, crit, P);
      const ref = 'JPW-CAB-' + String(created.getFullYear()).slice(2) + pad(created.getMonth() + 1) + pad(created.getDate()) + '-' + String(1000 + n * 37);
      const payStatus = x.pay || (status === 'pending' ? 'pending' : 'demo_paid');
      const vehRec = veh ? VEHICLES_SEED.find(v => v.id === veh) : null;
      const hist = [{ at: created.toISOString(), status: 'pending', by: 'Customer', note: 'Booking created on the website' }];
      if (payStatus === 'demo_paid') hist.push({ at: new Date(created.getTime() + 120000).toISOString(), status: 'confirmed', by: 'System', note: 'Demo payment successful' });
      if (payStatus === 'failed') hist.push({ at: new Date(created.getTime() + 120000).toISOString(), status: 'pending', by: 'System', note: 'Demo payment failed' });
      if (['driver_assigned', 'on_trip', 'completed', 'no_show'].indexOf(status) !== -1 && drv) hist.push({ at: new Date(Math.min(created.getTime() + 86400000, Date.now() - 1800000)).toISOString(), status: 'driver_assigned', by: 'Admin', note: 'Driver and vehicle assigned' });
      if (status === 'on_trip' || status === 'completed') hist.push({ at: new Date(at.getTime() + 300000).toISOString(), status: 'on_trip', by: 'Admin', note: 'Trip started' });
      if (status === 'completed') hist.push({ at: new Date(at.getTime() + fare.durationMin * 60000).toISOString(), status: 'completed', by: 'Admin', note: 'Trip completed' });
      if (status === 'no_show') hist.push({ at: new Date(at.getTime() + 3600000).toISOString(), status: 'no_show', by: 'Admin', note: 'Customer did not arrive at the pickup point' });
      let cancellation = null, refundStatus = 'not_applicable';
      if (status === 'cancelled') {
        const refund = Math.round(fare.total);
        cancellation = { by: mine ? 'Customer' : 'Admin', reason: mine ? 'Change of travel plans' : 'Customer requested cancellation by phone', at: new Date(created.getTime() + 86400000).toISOString(), charge: 0, refundAmount: refund, rule: 'Free cancellation' };
        refundStatus = 'refunded';
        hist.push({ at: cancellation.at, status: 'cancelled', by: cancellation.by, note: cancellation.reason + ' · refund ₹' + refund.toLocaleString('en-IN') + ' initiated' });
        hist.push({ at: new Date(created.getTime() + 3 * 86400000).toISOString(), status: 'cancelled', by: 'Admin', note: 'Refund marked Refunded (demo)' });
      }
      return {
        id: 'bk-s' + n, ref, source: 'sample', mine, createdAt: created.toISOString(), updatedAt: created.toISOString(),
        tripType, pickup: locSnap(pickup), drop: drop ? locSnap(drop) : null, pickupAt: crit.pickupAt, returnDate: crit.returnDate,
        rentalPkg: crit.rentalPkg, passengers: pax, vehicle: modelSnap(model),
        customer: { name: person[0], phone: person[1], email: person[2] },
        pickupAddress: LOC_BY_ID[pickup].name + ', ' + LOC_BY_ID[pickup].sub, notes: '',
        fare, policy: clone(P.cancellation), status, paymentStatus: status === 'cancelled' ? 'refunded' : payStatus,
        paymentMethod: payStatus === 'demo_paid' || status === 'cancelled' ? ['UPI', 'Card', 'Net Banking'][n % 3] : null,
        paidAt: payStatus === 'demo_paid' || status === 'cancelled' ? new Date(created.getTime() + 120000).toISOString() : null,
        txnId: payStatus === 'demo_paid' || status === 'cancelled' ? 'DEMO-TXN-' + (840000 + n * 113) : null,
        driverId: drv || null, vehicleId: vehRec ? vehRec.id : null, supplierId: vehRec ? vehRec.supplierId : null,
        cancellation, refundStatus, history: hist,
      };
    });
  }
  function locSnap(id) { const l = LOC_BY_ID[id]; return l ? { id: l.id, name: l.name, sub: l.sub, kind: l.kind } : null; }
  function modelSnap(m) { return { modelId: m.id, name: m.name, category: m.category, seats: m.seats, luggage: m.luggage, ac: m.ac, fuel: m.fuel, body: m.body, color: m.color }; }

  /* Merge the seed by id. Existing records (customer bookings, admin edits)
     are never replaced; only missing sample records are added. */
  function seed() {
    if (read(KEYS.seed, 0) >= SEED_VERSION) return;
    const mergeById = (key, rows) => {
      const have = read(key, []);
      const ids = new Set(have.map(x => x.id));
      const next = have.concat(rows.filter(r => !ids.has(r.id)));
      try { localStorage.setItem(key, JSON.stringify(next)); } catch (e) { mem[key] = next; }
    };
    mergeById(KEYS.suppliers, clone(SUPPLIERS_SEED));
    mergeById(KEYS.vehicles, clone(VEHICLES_SEED));
    mergeById(KEYS.drivers, clone(DRIVERS_SEED));
    mergeById(KEYS.bookings, sampleBookings());
    try { localStorage.setItem(KEYS.seed, JSON.stringify(SEED_VERSION)); } catch (e) { mem[KEYS.seed] = SEED_VERSION; }
  }
  /* Admin "Reset sample data": restores seeded drivers, vehicles, suppliers,
     pricing and sample bookings. Customer-created bookings are kept. */
  function resetSamples() {
    const keep = read(KEYS.bookings, []).filter(b => b.source !== 'sample');
    try {
      localStorage.setItem(KEYS.bookings, JSON.stringify(keep));
      [KEYS.suppliers, KEYS.vehicles, KEYS.drivers, KEYS.pricing, KEYS.seed].forEach(k => localStorage.removeItem(k));
    } catch (e) { /* storage off */ }
    seed();
    emit();
  }

  /* --------------------------------------------------------------- bookings */
  const listBookings = () => read(KEYS.bookings, []).slice().sort((a, b) => (b.createdAt < a.createdAt ? -1 : 1));
  const getBooking = ref => read(KEYS.bookings, []).find(b => b.ref === ref || b.id === ref) || null;
  function saveBooking(b) {
    const all = read(KEYS.bookings, []);
    const i = all.findIndex(x => x.id === b.id);
    b.updatedAt = nowIso();
    if (i === -1) all.push(b); else all[i] = b;
    write(KEYS.bookings, all);
    return b;
  }
  function newRef() {
    const d = new Date();
    const stem = 'JPW-CAB-' + String(d.getFullYear()).slice(2) + pad(d.getMonth() + 1) + pad(d.getDate()) + '-';
    const taken = new Set(read(KEYS.bookings, []).map(b => b.ref));
    /* The stored seq is the LAST number used, so the next booking takes the one
       after it (it was stored one ahead, which skipped every other number). */
    let n = read(KEYS.seq, 0), ref;
    do { n++; ref = stem + String(4000 + (n % 6000)).padStart(4, '0'); } while (taken.has(ref));
    try { localStorage.setItem(KEYS.seq, JSON.stringify(n)); } catch (e) { /* storage off */ }
    return ref;
  }
  /* A customer booking starts Pending with payment pending. */
  function createBooking(d) {
    const model = MODEL_BY_ID[d.modelId];
    const b = {
      id: uid('bk'), ref: newRef(), source: 'customer', mine: true, createdAt: nowIso(), updatedAt: nowIso(),
      tripType: d.tripType, pickup: locSnap(d.pickup), drop: d.drop ? locSnap(d.drop) : null,
      pickupAt: d.pickupAt, returnDate: d.returnDate || null, rentalPkg: d.rentalPkg || null, passengers: +d.passengers,
      vehicle: modelSnap(model), customer: clone(d.customer), pickupAddress: d.pickupAddress || '', notes: d.notes || '',
      fare: clone(d.fare), policy: clone(getPricing().cancellation),
      status: 'pending', paymentStatus: 'pending', paymentMethod: null, paidAt: null, txnId: null,
      driverId: null, vehicleId: null, supplierId: null, cancellation: null, refundStatus: 'not_applicable',
      history: [{ at: nowIso(), status: 'pending', by: 'Customer', note: 'Booking created on the website' }],
    };
    return saveBooking(b);
  }
  function addHistory(b, status, by, note) { b.history = (b.history || []).concat([{ at: nowIso(), status, by, note }]); }

  function recordPayment(ref, outcome, method) {
    const b = getBooking(ref); if (!b) return null;
    if (b.status === 'cancelled') return b;
    if (outcome === 'success') {
      b.paymentStatus = 'demo_paid'; b.paymentMethod = method; b.paidAt = nowIso();
      b.txnId = 'DEMO-TXN-' + Date.now().toString().slice(-8);
      b.status = 'confirmed';
      addHistory(b, 'confirmed', 'System', 'Demo payment successful via ' + method + ' · ' + b.txnId);
    } else if (outcome === 'failed') {
      b.paymentStatus = 'failed'; b.paymentMethod = method;
      addHistory(b, 'pending', 'System', 'Demo payment failed via ' + method);
    } else {
      b.paymentStatus = 'cancelled';
      addHistory(b, 'pending', 'Customer', 'Demo payment cancelled by the customer');
    }
    return saveBooking(b);
  }

  function setStatus(ref, status, by, note) {
    const b = getBooking(ref); if (!b || !STATUS_BY[status]) return null;
    const prev = b.status;
    b.status = status;
    addHistory(b, status, by || 'Admin', note || ('Status changed from ' + STATUS_BY[prev].label + ' to ' + STATUS_BY[status].label));
    /* Keep the driver's availability in step with the trip. */
    if (b.driverId) {
      const drivers = read(KEYS.drivers, []);
      const d = drivers.find(x => x.id === b.driverId);
      if (d) {
        if (status === 'on_trip') d.availability = 'on_trip';
        if ((['completed', 'cancelled', 'no_show'].indexOf(status) !== -1 || prev === 'on_trip') && status !== 'on_trip' && d.availability === 'on_trip') d.availability = 'available';
        try { localStorage.setItem(KEYS.drivers, JSON.stringify(drivers)); } catch (e) { mem[KEYS.drivers] = drivers; }
      }
    }
    return saveBooking(b);
  }

  function assign(ref, driverId, vehicleId, by) {
    const b = getBooking(ref); if (!b) return null;
    const d = getDriver(driverId), v = getVehicle(vehicleId);
    if (!d || !v) return null;
    const changed = b.driverId && (b.driverId !== driverId || b.vehicleId !== vehicleId);
    b.driverId = d.id; b.vehicleId = v.id; b.supplierId = v.supplierId;
    const note = (changed ? 'Driver/vehicle reassigned: ' : 'Assigned ') + d.name + ' · ' + v.model + ' (' + v.regNo + ')';
    if (['pending', 'confirmed'].indexOf(b.status) !== -1) {
      b.status = 'driver_assigned';
    }
    addHistory(b, b.status, by || 'Admin', note);
    return saveBooking(b);
  }

  /* by: 'Customer' or the admin's name. refundAmount may be overridden by an admin. */
  function cancelBooking(ref, opts) {
    const b = getBooking(ref); if (!b || b.status === 'cancelled') return b;
    const o = opts || {};
    const pol = refundPolicy(b);
    const refund = o.refundAmount != null ? Math.max(0, Math.min(+o.refundAmount, pol.paid)) : pol.refund;
    b.cancellation = { by: o.by || 'Customer', reason: o.reason || 'Not specified', at: nowIso(), charge: pol.paid - refund, refundAmount: refund, rule: pol.rule };
    b.refundStatus = pol.paid > 0 ? (refund > 0 ? 'initiated' : 'rejected') : 'not_applicable';
    const wasPaid = b.paymentStatus === 'demo_paid';
    if (!wasPaid && b.paymentStatus === 'pending') b.paymentStatus = 'cancelled';
    const prevDriver = b.driverId;
    b.status = 'cancelled';
    addHistory(b, 'cancelled', b.cancellation.by, 'Cancelled: ' + b.cancellation.reason
      + (wasPaid ? ' · refund ₹' + refund.toLocaleString('en-IN') + (refund > 0 ? ' initiated' : ' (no refund under policy)') : ' · no payment was taken'));
    if (prevDriver) {
      const drivers = read(KEYS.drivers, []);
      const d = drivers.find(x => x.id === prevDriver);
      if (d && d.availability === 'on_trip') { d.availability = 'available'; try { localStorage.setItem(KEYS.drivers, JSON.stringify(drivers)); } catch (e) { /* off */ } }
    }
    return saveBooking(b);
  }

  function setRefundStatus(ref, code, by, note) {
    const b = getBooking(ref); if (!b || !REFUND_BY[code]) return null;
    b.refundStatus = code;
    if (code === 'refunded') b.paymentStatus = 'refunded';
    addHistory(b, b.status, by || 'Admin', 'Refund status: ' + REFUND_BY[code].label + (note ? ' — ' + note : ''));
    return saveBooking(b);
  }
  function addNote(ref, note, by) {
    const b = getBooking(ref); if (!b) return null;
    addHistory(b, b.status, by || 'Admin', 'Note: ' + note);
    return saveBooking(b);
  }

  /* ------------------------------------------- drivers / vehicles / suppliers */
  const listDrivers = () => read(KEYS.drivers, []);
  const getDriver = id => listDrivers().find(d => d.id === id) || null;
  const listVehicles = () => read(KEYS.vehicles, []);
  const getVehicle = id => listVehicles().find(v => v.id === id) || null;
  const listSuppliers = () => read(KEYS.suppliers, []);
  const getSupplier = id => listSuppliers().find(s => s.id === id) || null;
  function upsert(key, prefix, rec) {
    const all = read(key, []);
    const r = clone(rec);
    if (!r.id) { r.id = uid(prefix); r.createdAt = nowIso(); all.push(r); }
    else { const i = all.findIndex(x => x.id === r.id); if (i === -1) all.push(r); else all[i] = Object.assign(all[i], r); }
    write(key, all);
    return r;
  }
  const saveDriver = r => upsert(KEYS.drivers, 'drv', r);
  const saveSupplier = r => upsert(KEYS.suppliers, 'sup', r);
  function saveVehicle(r) {
    const m = MODEL_BY_ID[r.modelId];
    if (m && !r.model) r.model = m.name;
    return upsert(KEYS.vehicles, 'veh', r);
  }
  /* Completed trips = the driver's history before this system + trips completed here. */
  function driverTrips(id) {
    const d = getDriver(id);
    const here = listBookings().filter(b => b.driverId === id && b.status === 'completed').length;
    return (d ? (+d.baseTrips || 0) : 0) + here;
  }

  /* ------------------------------------------------------------ public API */
  seed();
  window.CabStore = {
    LOCATIONS, POPULAR_ROUTES, CATEGORIES, MODELS, TRIP_TYPES, RENTAL_PACKAGES, STATUSES, TIMELINE,
    PAYMENT_STATUSES, REFUND_STATUSES, COUPONS, DEFAULT_PRICING,
    location: id => LOC_BY_ID[id] || null, model: id => MODEL_BY_ID[id] || null,
    category: id => CAT_BY_ID[id] || { id, label: id }, tripType: id => TRIP_BY_ID[id] || { id, label: id, short: id },
    status: code => STATUS_BY[code] || { code, label: code, cust: code, tone: 'slate' },
    refundLabel: code => (REFUND_BY[code] || { label: code }).label,
    paymentLabel: code => PAYMENT_STATUSES[code] || code,
    searchLocations, distance, fmtDuration, parseLocal, localStamp, tripDays,
    getPricing, savePricing, quote, priceFor, inclusions, couponFor, withCoupon,
    refundPolicy, canCustomerCancel, hoursToPickup,
    listBookings, getBooking, createBooking, recordPayment, setStatus, assign, cancelBooking, setRefundStatus, addNote,
    listDrivers, getDriver, saveDriver, driverTrips, listVehicles, getVehicle, saveVehicle, listSuppliers, getSupplier, saveSupplier,
    resetSamples,
    onChange(fn) { listeners.push(fn); return () => { const i = listeners.indexOf(fn); if (i !== -1) listeners.splice(i, 1); }; },
  };
})();
