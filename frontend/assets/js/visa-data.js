/* Visa Service — shared sample data + the one data-access layer
   ============================================================================
   FRONTEND-ONLY PHASE. Visa is a MANUAL enquiry service: customers send their
   details, the visa desk reviews them by hand. There is no government or
   third-party visa API, and nothing here ever will call one.

   Everything the customer pages (visa.js) and the Admin Portal
   (admin-visa.js) show comes from THIS file, through `VisaService` below.
   The rest of the code never reads VISA_SAMPLE directly, so connecting a real
   backend later means replacing the bodies of the VisaService functions with
   API calls — the screens do not change.

   WHAT IS NOT TRUE YET, ON PURPOSE:
     • Nothing is saved. A submitted enquiry gets a reference number but is not
       stored anywhere, and it does not appear in the Admin Portal.
     • Admin edits (status, notes, destinations, visa types, documents) live in
       memory for the current page only and are lost on reload.
     • Durations, prices, processing times and document lists are SAMPLE values
       for interface development — not verified visa rules for any country.
   VisaService.MODE === 'sample' is the flag both sides read to say so.

   Exposes window.VisaService. No dependencies. */
(function () {
  'use strict';

  const IMG = (slug, size) => slug ? '/assets/destinations/' + slug + '-' + size + '.webp' : null;

  /* ---------------------------------------------------------------- documents
     The catalogue of document KINDS. A visa type's requirement list points at
     these codes and says whether each is mandatory there. */
  const DOCUMENTS = [
    { code: 'passport_front', name: 'Passport front page', help: 'Bio-data page, clear colour scan', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 },
    { code: 'passport_back', name: 'Passport back page', help: 'Last page with address', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 },
    { code: 'photo', name: 'Applicant photograph', help: 'Recent, white background', formats: ['jpg', 'jpeg', 'png'], maxMB: 2 },
    { code: 'ticket', name: 'Flight ticket / itinerary', help: 'Return or onward ticket', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 },
    { code: 'hotel', name: 'Hotel booking', help: 'All nights of stay', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 },
    { code: 'bank', name: 'Bank statement', help: 'Last 3–6 months, bank-stamped', formats: ['pdf'], maxMB: 10 },
    { code: 'employment', name: 'Employment proof', help: 'Salary slip or employer letter', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 },
    { code: 'cover_letter', name: 'Company cover letter', help: 'On letterhead, stating purpose of visit', formats: ['pdf'], maxMB: 5 },
    { code: 'invitation', name: 'Invitation letter', help: 'From the host company or person', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 },
    { code: 'additional', name: 'Additional supporting documents', help: 'Anything else that helps your application', formats: ['pdf', 'jpg', 'jpeg', 'png'], maxMB: 5 },
  ];

  /* ------------------------------------------------------------- destinations
     `image` uses the site's own photos where one exists (frontend/assets/
     destinations). Where none exists yet the UI draws a monogram tile and the
     admin screen flags it as "photo needed". */
  const DESTINATIONS = [
    { slug: 'singapore', name: 'Singapore', code: 'SG', region: 'Asia', image: 'singapore', trending: true, active: true, order: 1,
      tagline: 'Marina Bay, Sentosa & Gardens by the Bay',
      intro: 'A compact city-state of gardens, food and skyline. Our visa desk prepares your file and guides you end-to-end.',
      facts: { processing: '3–5 working days', passport: '6+ months recommended' } },
    { slug: 'uae', name: 'Dubai (United Arab Emirates)', short: 'Dubai (UAE)', code: 'AE', region: 'Middle East', image: 'dubai', trending: true, active: true, order: 2,
      tagline: 'Skylines, desert safaris & world-class shopping',
      intro: 'Skyline, desert and shopping capital of the UAE. Tourist visas for short breaks and longer family stays.',
      facts: { processing: '3–4 working days', passport: '6+ months recommended' } },
    { slug: 'thailand', name: 'Thailand', code: 'TH', region: 'Asia', image: 'thailand', trending: true, active: true, order: 3,
      tagline: 'Temples, island hopping & street food',
      intro: 'Bangkok temples, Phuket beaches and island hopping. Our team checks your documents before anything is submitted.',
      facts: { processing: '5–7 working days', passport: '6+ months recommended' } },
    { slug: 'indonesia', name: 'Bali (Indonesia)', short: 'Bali', code: 'ID', region: 'Asia', image: 'bali', trending: true, active: true, order: 4,
      tagline: 'Rice terraces, cliff temples & beaches',
      intro: 'Rice terraces, cliff temples and surf beaches. We help you prepare the right visa for your stay.',
      facts: { processing: '3–5 working days', passport: '6+ months recommended' } },
    { slug: 'maldives', name: 'Maldives', code: 'MV', region: 'Asia', image: 'maldives', trending: true, active: true, order: 5,
      tagline: 'Overwater villas & coral lagoons',
      intro: 'Overwater villas and coral lagoons. Our desk confirms what you need for arrival before you fly.',
      facts: { processing: '2–3 working days', passport: '6+ months recommended' } },
    { slug: 'malaysia', name: 'Malaysia', code: 'MY', region: 'Asia', image: 'malaysia', trending: true, active: true, order: 6,
      tagline: 'Kuala Lumpur, Langkawi & Penang',
      intro: 'Kuala Lumpur skylines, Langkawi beaches and Penang food streets.',
      facts: { processing: '3–5 working days', passport: '6+ months recommended' } },
    { slug: 'sri-lanka', name: 'Sri Lanka', code: 'LK', region: 'Asia', image: 'sri-lanka', trending: false, active: true, order: 7,
      tagline: 'Tea country, safaris & south-coast beaches',
      intro: 'Hill-country tea estates, wildlife safaris and south-coast beaches.',
      facts: { processing: '2–3 working days', passport: '6+ months recommended' } },
    { slug: 'uk', name: 'United Kingdom', code: 'GB', region: 'Europe', image: 'uk', trending: true, active: true, order: 8,
      tagline: 'London, the Highlands & historic cities',
      intro: 'London, the Scottish Highlands and historic university towns. Visitor visas need careful preparation — we help.',
      facts: { processing: '15–20 working days', passport: '6+ months recommended' } },
    { slug: 'france', name: 'France', code: 'FR', region: 'Europe', image: 'france', trending: false, active: true, order: 9,
      tagline: 'Paris, the Riviera & wine country',
      intro: 'Paris, the Riviera and wine country. We prepare your file and book your appointment guidance.',
      facts: { processing: '15–20 working days', passport: '6+ months recommended' } },
    { slug: 'usa', name: 'United States', code: 'US', region: 'Americas', image: 'usa', trending: false, active: true, order: 10,
      tagline: 'New York, national parks & road trips',
      intro: 'New York, national parks and coast-to-coast road trips. Our desk guides you through every step.',
      facts: { processing: 'Varies — interview based', passport: '6+ months recommended' } },
    { slug: 'australia', name: 'Australia', code: 'AU', region: 'Oceania', image: 'australia', trending: true, active: true, order: 11,
      tagline: 'Sydney, the reef & the outback',
      intro: 'Sydney Harbour, the Great Barrier Reef and the outback.',
      facts: { processing: '20–30 working days', passport: '6+ months recommended' } },
    { slug: 'saudi-arabia', name: 'Saudi Arabia', code: 'SA', region: 'Middle East', image: null, trending: false, active: false, order: 12,
      tagline: 'Tourist & pilgrimage visas',
      intro: 'Tourist and pilgrimage visas.',
      facts: { processing: '—', passport: '6+ months recommended' } },
  ];

  /* ------------------------------------------------------------- visa types
     Durations differ per destination ON PURPOSE — never assume every country
     offers every duration. `price` null means "Price on request". */
  const R = (code, mandatory) => ({ doc: code, mandatory: !!mandatory, enabled: true });
  const BASIC = [R('passport_front', 1), R('passport_back', 1), R('photo', 1)];
  const VISA_TYPES = [
    { id: 'sg-t30s', dest: 'singapore', name: '30 Days Tourist Visa', category: 'Tourist', duration: '30 Days', entry: 'Single Entry', stay: 'Up to 30 days', processing: '3–5 working days', price: 3499, tag: 'Most chosen', active: true,
      description: 'Single-entry tourist e-visa for short holidays.',
      requirements: BASIC.concat([R('bank', 1), R('ticket', 0), R('hotel', 0), R('employment', 0), R('additional', 0)]) },
    { id: 'sg-t30m', dest: 'singapore', name: '30 Days Tourist Visa', category: 'Tourist', duration: 'Up to 2 years', entry: 'Multiple Entry', stay: 'Up to 30 days per visit', processing: '5–7 working days', price: null, tag: null, active: true,
      description: 'Multiple-entry tourist visa for frequent visitors.',
      requirements: BASIC.concat([R('bank', 1), R('employment', 1), R('additional', 0)]) },
    { id: 'sg-b30', dest: 'singapore', name: 'Business Visa', category: 'Business', duration: '30 Days', entry: 'Single Entry', stay: 'Up to 30 days', processing: '5–7 working days', price: null, tag: null, active: true,
      description: 'For meetings, conferences and short business trips.',
      requirements: BASIC.concat([R('cover_letter', 1), R('invitation', 1), R('additional', 0)]) },

    { id: 'ae-t30', dest: 'uae', name: '30 Days Tourist Visa', category: 'Tourist', duration: '30 Days', entry: 'Single Entry', stay: 'Up to 30 days', processing: '3–4 working days', price: 6999, tag: 'Most chosen', active: true,
      description: 'Single-entry tourist visa for a short break.',
      requirements: BASIC.concat([R('ticket', 0), R('hotel', 0), R('additional', 0)]) },
    { id: 'ae-t60', dest: 'uae', name: '60 Days Tourist Visa', category: 'Tourist', duration: '60 Days', entry: 'Single Entry', stay: 'Up to 60 days', processing: '3–4 working days', price: 11499, tag: null, active: true,
      description: 'Longer single-entry stay for family visits.',
      requirements: BASIC.concat([R('ticket', 0), R('hotel', 0), R('additional', 0)]) },
    { id: 'ae-t90', dest: 'uae', name: '90 Days Tourist Visa', category: 'Tourist', duration: '90 Days', entry: 'Multiple Entry', stay: 'Up to 90 days', processing: '5–7 working days', price: null, tag: null, active: true,
      description: 'Multiple entries over a longer stay.',
      requirements: BASIC.concat([R('bank', 1), R('additional', 0)]) },
    { id: 'ae-y1', dest: 'uae', name: '1 Year Multiple Entry Visa', category: 'Tourist', duration: '1 Year', entry: 'Multiple Entry', stay: 'Up to 90 days per visit', processing: '7–10 working days', price: null, tag: 'Frequent visitors', active: true,
      description: 'For travellers who visit the UAE several times a year.',
      requirements: BASIC.concat([R('bank', 1), R('employment', 1), R('additional', 0)]) },

    { id: 'th-t30', dest: 'thailand', name: '30 Days Tourist Visa', category: 'Tourist', duration: '30 Days', entry: 'Single Entry', stay: 'Up to 30 days', processing: '5–7 working days', price: null, tag: null, active: true,
      description: 'Single-entry tourist visa.',
      requirements: BASIC.concat([R('bank', 1), R('ticket', 1), R('hotel', 1), R('additional', 0)]) },
    { id: 'th-t60', dest: 'thailand', name: '60 Days Tourist Visa', category: 'Tourist', duration: '60 Days', entry: 'Single Entry', stay: 'Up to 60 days', processing: '5–7 working days', price: null, tag: null, active: true,
      description: 'Longer single-entry tourist stay.',
      requirements: BASIC.concat([R('bank', 1), R('ticket', 1), R('hotel', 0), R('additional', 0)]) },

    { id: 'id-voa30', dest: 'indonesia', name: '30 Days Visa', category: 'Tourist', duration: '30 Days', entry: 'Single Entry', stay: 'Up to 30 days', processing: '3–5 working days', price: null, tag: null, active: true,
      description: 'Short tourist stay in Bali and the rest of Indonesia.',
      requirements: BASIC.concat([R('ticket', 1), R('hotel', 0), R('additional', 0)]) },
    { id: 'mv-t30', dest: 'maldives', name: '30 Days Tourist Visa', category: 'Tourist', duration: '30 Days', entry: 'Single Entry', stay: 'Up to 30 days', processing: '2–3 working days', price: null, tag: null, active: true,
      description: 'Arrival guidance and document check for a Maldives holiday.',
      requirements: BASIC.concat([R('hotel', 1), R('ticket', 1), R('additional', 0)]) },
    { id: 'my-t30', dest: 'malaysia', name: '30 Days Tourist Visa', category: 'Tourist', duration: '30 Days', entry: 'Single Entry', stay: 'Up to 30 days', processing: '3–5 working days', price: null, tag: null, active: true,
      description: 'Single-entry tourist visa.',
      requirements: BASIC.concat([R('ticket', 0), R('hotel', 0), R('additional', 0)]) },
    { id: 'my-t90', dest: 'malaysia', name: '90 Days Tourist Visa', category: 'Tourist', duration: '90 Days', entry: 'Multiple Entry', stay: 'Up to 30 days per visit', processing: '5–7 working days', price: null, tag: null, active: false,
      description: 'Multiple-entry tourist visa.',
      requirements: BASIC.concat([R('bank', 1), R('additional', 0)]) },
    { id: 'lk-eta30', dest: 'sri-lanka', name: '30 Days Tourist Visa', category: 'Tourist', duration: '30 Days', entry: 'Double Entry', stay: 'Up to 30 days', processing: '2–3 working days', price: null, tag: null, active: true,
      description: 'Short tourist stay.',
      requirements: [R('passport_front', 1), R('photo', 1), R('ticket', 0), R('additional', 0)] },
    { id: 'gb-sv6', dest: 'uk', name: 'Standard Visitor Visa', category: 'Tourist', duration: '6 Months', entry: 'Multiple Entry', stay: 'Up to 6 months', processing: '15–20 working days', price: null, tag: null, active: true,
      description: 'For tourism, family visits and short business trips.',
      requirements: BASIC.concat([R('bank', 1), R('employment', 1), R('ticket', 0), R('hotel', 0), R('additional', 0)]) },
    { id: 'gb-sv2y', dest: 'uk', name: 'Long-term Visitor Visa', category: 'Tourist', duration: '2 Years', entry: 'Multiple Entry', stay: 'Up to 6 months per visit', processing: '15–20 working days', price: null, tag: null, active: true,
      description: 'For regular visitors to the UK.',
      requirements: BASIC.concat([R('bank', 1), R('employment', 1), R('additional', 0)]) },
    { id: 'fr-sc90', dest: 'france', name: 'Short-stay Visa', category: 'Tourist', duration: '90 Days', entry: 'Multiple Entry', stay: 'Up to 90 days', processing: '15–20 working days', price: null, tag: null, active: true,
      description: 'Short-stay visa for tourism.',
      requirements: BASIC.concat([R('bank', 1), R('employment', 1), R('ticket', 1), R('hotel', 1), R('additional', 0)]) },
    { id: 'us-b1b2', dest: 'usa', name: 'Visitor Visa', category: 'Tourist', duration: 'Up to 10 Years', entry: 'Multiple Entry', stay: 'As decided at entry', processing: 'Interview based', price: null, tag: null, active: true,
      description: 'Tourism and business visits. Includes interview preparation guidance.',
      requirements: BASIC.concat([R('bank', 1), R('employment', 1), R('additional', 0)]) },
    { id: 'au-v1y', dest: 'australia', name: '1 Year Visitor Visa', category: 'Tourist', duration: '1 Year', entry: 'Multiple Entry', stay: 'Up to 3 months per visit', processing: '20–30 working days', price: null, tag: null, active: true,
      description: 'Tourism and family visits.',
      requirements: BASIC.concat([R('bank', 1), R('employment', 1), R('additional', 0)]) },
    { id: 'au-v3m', dest: 'australia', name: '3 Months Visitor Visa', category: 'Tourist', duration: '3 Months', entry: 'Single Entry', stay: 'Up to 3 months', processing: '20–30 working days', price: null, tag: null, active: true,
      description: 'A single visit for tourism.',
      requirements: BASIC.concat([R('bank', 1), R('additional', 0)]) },
  ];

  /* ----------------------------------------------------------------- statuses */
  const STATUSES = [
    { code: 'new', label: 'New', tone: 'blue', hint: 'Just submitted' },
    { code: 'under_review', label: 'Under Review', tone: 'indigo', hint: 'Visa desk is checking' },
    { code: 'documents_pending', label: 'Documents Pending', tone: 'amber', hint: 'Waiting on the customer' },
    { code: 'documents_received', label: 'Documents Received', tone: 'teal', hint: 'All files in' },
    { code: 'processing', label: 'Processing', tone: 'violet', hint: 'Submitted for processing' },
    { code: 'approved', label: 'Approved', tone: 'green', hint: 'Visa granted by the authority' },
    { code: 'rejected', label: 'Rejected', tone: 'red', hint: 'Visa refused by the authority' },
    { code: 'cancelled', label: 'Cancelled', tone: 'slate', hint: 'Customer withdrew' },
  ];

  /* --------------------------------------------------------- sample enquiries
     Realistic-looking but FICTIONAL people (example.com addresses), for the
     Admin Portal only. Never shown on the customer side. */
  function person(name, gender, dob, email, mobile, city, state, extra) {
    return Object.assign({ full_name: name, gender: gender, dob: dob, nationality: 'Indian', residence: 'India',
      birth_place: city, marital: 'Married', email: email, mobile: mobile, whatsapp: '', address: '—', city: city,
      state: state, postal: '500001', country: 'India' }, extra || {});
  }
  function enq(id, dest, type, travellers, arrive, depart, submitted, status, applicant, opts) {
    opts = opts || {};
    return {
      id: id, dest: dest, visa_type: type, travellers: travellers, arrival: arrive, departure: depart,
      submitted_at: submitted, status: status, applicant: applicant,
      passport: Object.assign({ number: 'Z' + id.slice(-7).replace(/\D/g, '').padStart(7, '4'), type: 'Ordinary', issued: '2019-01-14',
        expiry: '2029-01-13', country: 'India', previous: '' }, opts.passport || {}),
      travel: Object.assign({ purpose: 'Tourism / holiday', accommodation: '', history: '' }, opts.travel || {}),
      employment: Object.assign({ type: 'Salaried', company: '', designation: '', income: '', sponsor: '' }, opts.employment || {}),
      documents: opts.documents || [
        { doc: 'passport_front', file: 'passport_front.pdf', size: '1.2 MB', state: 'verified' },
        { doc: 'passport_back', file: 'passport_back.jpg', size: '860 KB', state: 'verified' },
        { doc: 'photo', file: 'photo.jpg', size: '410 KB', state: 'pending' },
      ],
      notes: opts.notes || [],
      history: opts.history || [{ status: 'new', by: 'Website', at: submitted, note: 'Enquiry submitted' }],
      assigned_to: opts.assigned_to || '',
    };
  }
  const ENQUIRIES = [
    enq('JPW-VISA-261204-0142', 'singapore', 'sg-t30s', 2, '2027-01-12', '2027-01-18', '2026-12-04T11:42:00', 'new',
      person('Priya Sharma', 'Female', '1992-03-14', 'priya.sharma@example.com', '+91 98480 22310', 'Hyderabad', 'Telangana'),
      { employment: { company: 'Infosys Ltd.', designation: 'Senior Analyst', income: '₹1–2 lakh' },
        travel: { accommodation: 'Marina Bay hotel (tentative)', history: 'Thailand 2024 (tourist)' } }),
    enq('JPW-VISA-261204-0141', 'thailand', 'th-t30', 3, '2026-12-27', '2027-01-03', '2026-12-04T09:15:00', 'new',
      person('Arjun Nair', 'Male', '1988-07-02', 'arjun.nair@example.com', '+91 99000 41827', 'Kochi', 'Kerala')),
    enq('JPW-VISA-261203-0139', 'uae', 'ae-t60', 4, '2026-12-20', '2027-01-04', '2026-12-03T20:05:00', 'under_review',
      person('Mohammed Irfan', 'Male', '1985-11-21', 'irfan.m@example.com', '+91 99592 41108', 'Hyderabad', 'Telangana'),
      { assigned_to: 'Rahul Sharma', history: [
        { status: 'new', by: 'Website', at: '2026-12-03T20:05:00', note: 'Enquiry submitted' },
        { status: 'under_review', by: 'Rahul Sharma', at: '2026-12-04T10:10:00', note: 'Assigned to self' }] }),
    enq('JPW-VISA-261203-0137', 'thailand', 'th-t30', 2, '2026-12-28', '2027-01-04', '2026-12-03T18:14:00', 'documents_pending',
      person('Ananya Reddy', 'Female', '1994-08-09', 'ananya.r@example.com', '+91 90003 77812', 'Hyderabad', 'Telangana',
        { birth_place: 'Vijayawada', address: 'H.No 8-2-293, Jubilee Hills', postal: '500033' }),
      { assigned_to: 'Rahul Sharma',
        employment: { company: 'Deloitte India', designation: 'Consultant', income: '₹1–2 lakh' },
        travel: { accommodation: 'Hilton Patong, Phuket', history: 'UAE 2023 · Singapore 2024' },
        documents: [
          { doc: 'passport_front', file: 'passport_front.pdf', size: '1.2 MB', state: 'verified' },
          { doc: 'passport_back', file: 'passport_back.jpg', size: '860 KB', state: 'verified' },
          { doc: 'photo', file: 'photo.png', size: '420 KB', state: 'reupload', reason: 'Please upload a photo with a plain white background.' },
          { doc: 'bank', file: 'statement_sep-nov.pdf', size: '3.4 MB', state: 'pending' }],
        notes: [{ by: 'Rahul Sharma', at: '2026-12-03T19:02:00', text: 'Photo has a coloured background — asked for re-upload. Bank statement balance looks fine.' }],
        history: [
          { status: 'new', by: 'Website', at: '2026-12-03T18:14:00', note: 'Enquiry submitted' },
          { status: 'under_review', by: 'Rahul Sharma', at: '2026-12-03T18:40:00', note: 'Assigned to self' },
          { status: 'documents_pending', by: 'Rahul Sharma', at: '2026-12-03T19:05:00', note: 'Requested: applicant photograph, hotel booking' }] }),
    enq('JPW-VISA-261202-0131', 'uk', 'gb-sv6', 1, '2027-02-15', '2027-03-01', '2026-12-02T12:30:00', 'documents_received',
      person('Karthik Rao', 'Male', '1990-01-30', 'karthik.rao@example.com', '+91 98661 30045', 'Bengaluru', 'Karnataka', { marital: 'Single' }),
      { assigned_to: 'Anita Nair', employment: { company: 'Wipro', designation: 'Project Manager', income: '₹2–3 lakh' },
        documents: [
          { doc: 'passport_front', file: 'passport_front.pdf', size: '1.1 MB', state: 'verified' },
          { doc: 'passport_back', file: 'passport_back.pdf', size: '900 KB', state: 'verified' },
          { doc: 'photo', file: 'photo.jpg', size: '380 KB', state: 'verified' },
          { doc: 'bank', file: 'bank_6m.pdf', size: '4.8 MB', state: 'verified' },
          { doc: 'employment', file: 'employer_letter.pdf', size: '610 KB', state: 'verified' }],
        history: [
          { status: 'new', by: 'Website', at: '2026-12-02T12:30:00', note: 'Enquiry submitted' },
          { status: 'under_review', by: 'Anita Nair', at: '2026-12-02T15:00:00', note: '' },
          { status: 'documents_pending', by: 'Anita Nair', at: '2026-12-02T15:20:00', note: 'Requested: bank statement' },
          { status: 'documents_received', by: 'Karthik Rao', at: '2026-12-03T16:45:00', note: 'Uploaded bank statement' }] }),
    enq('JPW-VISA-261201-0126', 'singapore', 'sg-b30', 1, '2026-12-09', '2026-12-14', '2026-12-01T10:05:00', 'processing',
      person('Sneha Kulkarni', 'Female', '1987-05-17', 'sneha.k@example.com', '+91 97010 55219', 'Pune', 'Maharashtra'),
      { assigned_to: 'Rahul Sharma', travel: { purpose: 'Business meeting' } }),
    enq('JPW-VISA-261130-0119', 'uae', 'ae-t30', 3, '2026-12-05', '2026-12-12', '2026-11-30T17:20:00', 'approved',
      person('Vikram Singh', 'Male', '1983-09-03', 'vikram.s@example.com', '+91 98490 11872', 'Delhi', 'Delhi')),
    enq('JPW-VISA-261129-0114', 'malaysia', 'my-t30', 2, '2026-12-18', '2026-12-24', '2026-11-29T13:40:00', 'approved',
      person('Fatima Begum', 'Female', '1991-12-11', 'fatima.b@example.com', '+91 94400 62301', 'Hyderabad', 'Telangana')),
    enq('JPW-VISA-261128-0108', 'australia', 'au-v1y', 2, '2027-03-10', '2027-03-28', '2026-11-28T11:00:00', 'rejected',
      person('Rohan Mehta', 'Male', '1979-04-25', 'rohan.m@example.com', '+91 99080 27716', 'Mumbai', 'Maharashtra')),
    enq('JPW-VISA-261127-0102', 'indonesia', 'id-voa30', 2, '2026-12-22', '2026-12-29', '2026-11-27T19:30:00', 'cancelled',
      person('Lakshmi Iyer', 'Female', '1995-06-19', 'lakshmi.i@example.com', '+91 98855 40920', 'Chennai', 'Tamil Nadu')),
    enq('JPW-VISA-261126-0097', 'uae', 'ae-y1', 1, '2027-01-08', '2027-01-15', '2026-11-26T09:45:00', 'processing',
      person('Sanjay Gupta', 'Male', '1980-02-08', 'sanjay.g@example.com', '+91 98670 11234', 'Ahmedabad', 'Gujarat')),
    enq('JPW-VISA-261125-0091', 'maldives', 'mv-t30', 2, '2026-12-15', '2026-12-20', '2026-11-25T14:10:00', 'approved',
      person('Neha Joshi', 'Female', '1993-10-01', 'neha.j@example.com', '+91 97770 88120', 'Jaipur', 'Rajasthan')),
    enq('JPW-VISA-261124-0085', 'france', 'fr-sc90', 2, '2027-04-02', '2027-04-16', '2026-11-24T16:00:00', 'under_review',
      person('Aditya Verma', 'Male', '1986-03-27', 'aditya.v@example.com', '+91 98110 45612', 'Lucknow', 'Uttar Pradesh')),
    enq('JPW-VISA-261123-0079', 'singapore', 'sg-t30s', 4, '2026-12-23', '2026-12-30', '2026-11-23T08:25:00', 'documents_pending',
      person('Divya Menon', 'Female', '1989-08-14', 'divya.m@example.com', '+91 95620 33410', 'Kochi', 'Kerala')),
  ];

  /* ============================================================= the service
     Every function returns a Promise, exactly as an API call would, so the
     screens are already written for async data. Reads hand back COPIES so a
     screen can never mutate the store by accident. */
  const clone = v => JSON.parse(JSON.stringify(v));
  const ok = v => Promise.resolve(clone(v));
  const store = {
    destinations: clone(DESTINATIONS), visaTypes: clone(VISA_TYPES), documents: clone(DOCUMENTS),
    enquiries: clone(ENQUIRIES),
  };
  const destBySlug = slug => store.destinations.find(d => d.slug === slug) || null;
  const typeById = id => store.visaTypes.find(t => t.id === id) || null;
  /* Local wall-clock time, same shape as the sample data ('YYYY-MM-DDTHH:MM:SS', no zone). */
  const nowIso = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 19); };

  function decorateDest(d) {
    return Object.assign({}, d, {
      short: d.short || d.name,
      imageSmall: IMG(d.image, '480'), imageLarge: IMG(d.image, '1600'),
      visaTypeCount: store.visaTypes.filter(t => t.dest === d.slug && t.active).length,
      fromPrice: store.visaTypes.filter(t => t.dest === d.slug && t.active && t.price)
        .reduce((m, t) => (m === null || t.price < m ? t.price : m), null),
    });
  }

  const VisaService = {
    MODE: 'sample',
    STATUSES: STATUSES,
    statusOf(code) { return STATUSES.find(s => s.code === code) || { code: code, label: code, tone: 'slate', hint: '' }; },
    docName(code) { const d = store.documents.find(x => x.code === code); return d ? d.name : code; },

    /* ---------- customer + admin reads ---------- */
    listDestinations(opts) {
      opts = opts || {};
      let list = store.destinations.slice();
      if (!opts.includeInactive) list = list.filter(d => d.active);
      list.sort((a, b) => a.order - b.order);
      return ok(list.map(decorateDest));
    },
    getDestination(slug) { const d = destBySlug(slug); return ok(d ? decorateDest(d) : null); },
    /** Visa types for a destination. Customer side passes nothing (active only). */
    listVisaTypes(destSlug, opts) {
      opts = opts || {};
      let list = store.visaTypes.slice();
      if (destSlug) list = list.filter(t => t.dest === destSlug);
      if (!opts.includeInactive) list = list.filter(t => t.active);
      return ok(list);
    },
    getVisaType(id) { return ok(typeById(id)); },
    listDocuments() { return ok(store.documents); },
    /** The upload slots for one visa type — enabled requirements, with the
     *  document's own name/help/format/size merged in. */
    requirementsFor(typeId) {
      const t = typeById(typeId);
      if (!t) return ok([]);
      return ok(t.requirements.filter(r => r.enabled).map(r => {
        const d = store.documents.find(x => x.code === r.doc) || { name: r.doc, help: '', formats: ['pdf'], maxMB: 5 };
        return Object.assign({}, d, { code: r.doc, mandatory: r.mandatory });
      }));
    },

    /* ---------- customer write ----------
       NOT PERSISTED. Returns a reference so the confirmation screen can be
       built, and `persisted: false` so it can say honestly that nothing was
       saved. A future backend replaces this body with POST /api/visa/enquiries. */
    submitEnquiry(payload) {
      const d = new Date();
      const ymd = String(d.getFullYear()).slice(2) + String(d.getMonth() + 1).padStart(2, '0') + String(d.getDate()).padStart(2, '0');
      const ref = 'JPW-VISA-' + ymd + '-' + String(Math.floor(1000 + Math.random() * 9000));
      return new Promise(res => setTimeout(() => res({ reference: ref, persisted: false, submitted_at: nowIso(), payload: clone(payload) }), 450));
    },

    /* ---------- admin: enquiries (in-memory) ---------- */
    listEnquiries() { return ok(store.enquiries); },
    getEnquiry(id) { return ok(store.enquiries.find(e => e.id === id) || null); },
    updateStatus(id, status, note, by) {
      const e = store.enquiries.find(x => x.id === id);
      if (!e) return Promise.reject(new Error('Enquiry not found'));
      e.status = status;
      e.history.push({ status: status, by: by || 'Admin', at: nowIso(), note: note || '' });
      return ok(e);
    },
    addNote(id, text, by) {
      const e = store.enquiries.find(x => x.id === id);
      if (!e) return Promise.reject(new Error('Enquiry not found'));
      e.notes.push({ by: by || 'Admin', at: nowIso(), text: text });
      return ok(e);
    },
    requestDocuments(id, docs, message, by) {
      const e = store.enquiries.find(x => x.id === id);
      if (!e) return Promise.reject(new Error('Enquiry not found'));
      e.status = 'documents_pending';
      e.history.push({ status: 'documents_pending', by: by || 'Admin', at: nowIso(), note: 'Requested: ' + docs.join(', ') + (message ? ' — ' + message : '') });
      return ok(e);
    },
    setDocumentState(id, docCode, state, reason) {
      const e = store.enquiries.find(x => x.id === id);
      const d = e && e.documents.find(x => x.doc === docCode);
      if (!d) return Promise.reject(new Error('Document not found'));
      d.state = state; d.reason = reason || '';
      return ok(e);
    },
    updateEnquiry(id, patch, reason, by) {
      const e = store.enquiries.find(x => x.id === id);
      if (!e) return Promise.reject(new Error('Enquiry not found'));
      ['dest', 'visa_type', 'travellers', 'arrival', 'departure', 'assigned_to'].forEach(k => { if (k in patch) e[k] = patch[k]; });
      if (patch.applicant) Object.assign(e.applicant, patch.applicant);
      if (patch.travel) Object.assign(e.travel, patch.travel);
      e.history.push({ status: e.status, by: by || 'Admin', at: nowIso(), note: 'Details edited' + (reason ? ': ' + reason : '') });
      return ok(e);
    },

    /* ---------- admin: configuration (in-memory) ---------- */
    saveDestination(d, isNew) {
      if (isNew) {
        if (destBySlug(d.slug)) return Promise.reject(new Error('A destination with this URL slug already exists.'));
        store.destinations.push(Object.assign({ order: store.destinations.length + 1, facts: {}, image: null }, d));
      } else {
        Object.assign(destBySlug(d.slug), d);
      }
      return ok(destBySlug(d.slug));
    },
    saveVisaType(t, isNew) {
      if (isNew) {
        t.id = t.dest.slice(0, 2) + '-' + Date.now().toString(36);
        if (!t.requirements) t.requirements = clone(BASIC);
        store.visaTypes.push(t);
      } else {
        Object.assign(typeById(t.id), t);
      }
      return ok(typeById(t.id));
    },
    saveRequirements(typeId, requirements) {
      const t = typeById(typeId);
      if (!t) return Promise.reject(new Error('Visa type not found'));
      t.requirements = clone(requirements);
      return ok(t);
    },
    saveDocument(doc) {
      const i = store.documents.findIndex(x => x.code === doc.code);
      if (i === -1) store.documents.push(doc); else store.documents[i] = doc;
      return ok(doc);
    },
  };

  window.VisaService = VisaService;
})();
