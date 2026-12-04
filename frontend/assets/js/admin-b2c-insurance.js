/* Admin — B2C Travel Insurance desk
   ============================================================================
   One section, five tabs: Enquiries (KPIs + queue + enquiry record),
   Quotations, Payments, Policies and Messages. The desk can create an enquiry
   for a walk-in or phone customer, send a quotation with a payment link,
   record a payment, upload the insurer's documents and mark the policy issued,
   cancel, and reply to the customer.

   DEMO DATA. No insurer, payment or messaging API is connected yet, so the
   queue is seeded from INS_SEED below and every action changes this page's
   memory only (a reload starts again). Bookings a customer completes on
   /insurance on the same browser are read from localStorage
   (`jp_ins_demo_bookings_v1`, written by insurance-flow.js) and appear at the
   top as Website enquiries, so the two halves can be demonstrated together.
   Replace insLoad() and the action handlers with API calls when the backend
   exists; the rendering needs no change.

   Loaded after admin.js, which routes 'b2c-insurance' here (loadSection). */
(function () {
  const STORE_KEY = 'jp_ins_demo_bookings_v1';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const inr = n => n == null ? '—' : '₹' + Math.round(n).toLocaleString('en-IN');
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const day0 = new Date(); day0.setHours(0, 0, 0, 0);
  const D = (off, h = 10, m = 0) => { const d = new Date(day0); d.setDate(d.getDate() + off); d.setHours(h, m); return d; };
  const isoD = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const pd = s => { const [y, m, d] = String(s).split('-').map(Number); return new Date(y, m - 1, d); };
  const fDate = d => `${String(d.getDate()).padStart(2, '0')} ${MON[d.getMonth()]} ${d.getFullYear()}`;
  const fWhen = d => {
    const diff = Math.round((new Date(d).setHours(0, 0, 0, 0) - day0) / 86400000);
    const t = new Date(d).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
    return diff === 0 ? `Today, ${t}` : diff === -1 ? `Yesterday, ${t}` : `${fDate(new Date(d)).slice(0, 6)}, ${t}`;
  };
  const range = (a, b) => { const x = pd(a), y = pd(b); return x.getMonth() === y.getMonth() ? `${String(x.getDate()).padStart(2, '0')}–${String(y.getDate()).padStart(2, '0')} ${MON[x.getMonth()]}` : `${String(x.getDate()).padStart(2, '0')} ${MON[x.getMonth()]} – ${String(y.getDate()).padStart(2, '0')} ${MON[y.getMonth()]}`; };
  const rnd = n => String(Math.floor(Math.random() * 10 ** n)).padStart(n, '0');

  const INSURERS = {
    'Tata AIG': { code: 'TATA', plans: [['Travel Guard Essential', 50000, 690], ['Travel Guard Plus', 100000, 1020]] },
    'ICICI Lombard': { code: 'ICICI', plans: [['Overseas Travel Plus', 100000, 742], ['Overseas Travel Max', 250000, 1290]] },
    'HDFC ERGO': { code: 'HDFC', plans: [['Explorer Silver', 50000, 610], ['Explorer Gold', 100000, 934]] },
    'Bajaj Allianz': { code: 'BAJAJ', plans: [['Travel Elite', 100000, 880], ['Travel Elite Max', 250000, 1189]] },
  };
  const STATUS_TONE = { New: 't-blue', Quoted: 't-amber', Paid: 't-green', Issued: 't-solid', Cancelled: 't-red', Expired: 't-slate' };
  const AGENT = 'Sneha Menon';

  /* ---------- seed ---------- */
  function E(o) {
    const pax = o.trav.length;
    return {
      payment: { state: '—' }, policyNo: '', docs: {}, messages: [], quote: null, city: 'Hyderabad', cover: '', ...o, pax,
      email: o.email || o.name.toLowerCase().replace(/\s+/g, '.') + '@example.com',
      travellers: o.trav.map(([n, dob, pp, nom]) => ({ name: n, dob, passport: pp, nominee: nom })),
    };
  }
  const INS_SEED = () => [
    E({ id: 'INS-0042', name: 'Rajesh Kumar', phone: '+91 98480 22671', dest: 'Thailand', start: isoD(D(7)), end: isoD(D(11)), source: 'Website', status: 'Paid',
      insurer: 'ICICI Lombard', plan: 'Overseas Travel Plus', cover: '$1,00,000', amount: 1515, received: D(0, 10, 32),
      trav: [['Rajesh Kumar', '14/03/1988', 'N4829137', 'Priya Kumar (Spouse)'], ['Priya Kumar', '22/07/1990', 'P7731840', 'Rajesh Kumar (Spouse)']],
      payment: { state: 'Paid', method: 'UPI', txn: 'TXN-HD7731920', date: D(0, 10, 35) },
      timeline: [['Enquiry submitted on website', D(0, 10, 32), 't-slate'], ['Customer chose Overseas Travel Plus', D(0, 10, 33), 't-slate'], ['Payment of ₹1,515 received via UPI', D(0, 10, 35), 't-green']],
      messages: [[false, 'Paid just now. When will I get the policy?', D(0, 10, 40)]] }),
    E({ id: 'INS-0041', name: 'Anita Sharma', phone: '+91 99001 45732', dest: 'Schengen countries', start: isoD(D(18)), end: isoD(D(31)), source: 'WhatsApp', status: 'Quoted',
      insurer: 'HDFC ERGO', plan: 'Explorer Gold', cover: '$1,00,000', amount: 2698, received: D(-1, 14, 15),
      trav: [['Anita Sharma', '03/11/1993', 'R2207461', 'Kamal Sharma (Parent)']],
      payment: { state: 'Link sent', method: 'Payment link', txn: 'LINK-0041', date: D(-1, 14, 40) },
      quote: { insurer: 'HDFC ERGO', plan: 'Explorer Gold', premium: 2486, discount: 200, validUntil: isoD(D(6)), sent: D(-1, 14, 40) },
      timeline: [['Enquiry received on WhatsApp', D(-1, 14, 15), 't-slate'], ['Quotation ₹2,698 sent by ' + AGENT, D(-1, 14, 40), 't-amber']],
      messages: [[false, 'Hi, I am visiting 5 Schengen countries. Do I need a separate policy for each?', D(-1, 14, 15)], [true, 'One Schengen-compliant policy covers all of them. HDFC ERGO Explorer Gold meets the €30,000 visa rule.', D(-1, 14, 22)], [false, 'Great. Can you send the quote again? I lost the email.', D(-1, 14, 25)], [true, 'Sent again with the payment link. It is valid for a week.', D(-1, 14, 40)]] }),
    E({ id: 'INS-0040', name: 'Vikram Patel', phone: '+91 98250 61188', dest: 'United States', start: isoD(D(16)), end: isoD(D(32)), source: 'Phone', status: 'New',
      insurer: '', plan: 'Not chosen', amount: null, received: D(-1, 11, 2), city: 'Ahmedabad',
      trav: [['Vikram Patel', '09/01/1979', 'M5521093', 'Hetal Patel (Spouse)']],
      timeline: [['Phone enquiry logged by ' + AGENT, D(-1, 11, 2), 't-slate']],
      messages: [[false, 'Is $1,00,000 enough for the US? I have a visa interview next week.', D(-1, 11, 10)]] }),
    E({ id: 'INS-0039', name: 'Meera Nair', phone: '+91 94470 32901', dest: 'Singapore', start: isoD(D(6)), end: isoD(D(10)), source: 'Website', status: 'Issued',
      insurer: 'Tata AIG', plan: 'Travel Guard Essential', cover: '$50,000', amount: 1742, received: D(-2, 18, 48), city: 'Kochi',
      trav: [['Meera Nair', '17/05/1985', 'K8823014', 'Arun Nair (Spouse)'], ['Arun Nair', '02/02/1983', 'K8823015', 'Meera Nair (Spouse)'], ['Diya Nair', '11/09/2014', 'T4401287', 'Meera Nair (Parent)']],
      payment: { state: 'Paid', method: 'Net banking', txn: 'TXN-HD7729810', date: D(-2, 18, 55) }, policyNo: 'TATA/TRV/2026/0047761', docs: { pdf: 'TATA-TRV-2026-0047761.pdf', card: 'Emergency-card-0047761.pdf' },
      timeline: [['Enquiry submitted on website', D(-2, 18, 48), 't-slate'], ['Payment of ₹1,742 received', D(-2, 18, 55), 't-green'], ['Policy TATA/TRV/2026/0047761 issued and emailed', D(-1, 9, 20), 't-green']],
      messages: [[true, 'Your policy and emergency card are attached. Have a lovely trip!', D(-1, 9, 21)], [false, 'Thanks, received the PDF.', D(-1, 9, 40)]] }),
    E({ id: 'INS-0038', name: 'Arjun Reddy', phone: '+91 90000 77412', dest: 'United Arab Emirates', start: isoD(D(-5)), end: isoD(D(-3)), source: 'Walk-in', status: 'Cancelled',
      insurer: 'Tata AIG', plan: 'Travel Guard Essential', cover: '$50,000', amount: 612, received: D(-6, 16, 20),
      trav: [['Arjun Reddy', '25/12/1991', 'S3390217', 'Lakshmi Reddy (Parent)']],
      payment: { state: 'Refunded', method: 'UPI', txn: 'TXN-HD7728402', date: D(-6, 16, 31) },
      timeline: [['Walk-in enquiry logged', D(-6, 16, 20), 't-slate'], ['Payment of ₹612 received', D(-6, 16, 31), 't-green'], ['Trip cancelled by customer, ₹362 refunded', D(-5, 11, 5), 't-red']] }),
    E({ id: 'INS-0037', name: 'Deepika Joshi', phone: '+91 97690 11823', dest: 'Maldives', start: isoD(D(21)), end: isoD(D(26)), source: 'Website', status: 'Paid',
      insurer: 'ICICI Lombard', plan: 'Overseas Travel Plus', cover: '$1,00,000', amount: 1996, received: D(-6, 9, 15), city: 'Mumbai',
      trav: [['Deepika Joshi', '30/06/1995', 'V1187320', 'Rohan Joshi (Spouse)'], ['Rohan Joshi', '12/04/1994', 'V1187321', 'Deepika Joshi (Spouse)']],
      payment: { state: 'Paid', method: 'Credit card', txn: 'TXN-HD7731544', date: D(-6, 9, 20) },
      timeline: [['Enquiry submitted on website', D(-6, 9, 15), 't-slate'], ['Payment of ₹1,996 received by card', D(-6, 9, 20), 't-green'], ['Waiting for policy document from ICICI Lombard', D(-6, 9, 21), 't-amber']] }),
    E({ id: 'INS-0036', name: 'Suresh Menon', phone: '+91 98950 40217', dest: 'Australia', start: isoD(D(39)), end: isoD(D(49)), source: 'Phone', status: 'Quoted',
      insurer: 'Bajaj Allianz', plan: 'Travel Elite Max', cover: '$2,50,000', amount: 4310, received: D(-7, 15, 40), city: 'Chennai',
      trav: [['Suresh Menon', '19/08/1962', 'L6672014', 'Geetha Menon (Spouse)'], ['Geetha Menon', '04/03/1966', 'L6672015', 'Suresh Menon (Spouse)']],
      payment: { state: 'Link sent', method: 'Payment link', txn: 'LINK-0036', date: D(-7, 16, 0) },
      quote: { insurer: 'Bajaj Allianz', plan: 'Travel Elite Max', premium: 3653, discount: 0, validUntil: isoD(D(1)), sent: D(-7, 16, 0) },
      timeline: [['Phone enquiry logged by ' + AGENT, D(-7, 15, 40), 't-slate'], ['Quotation ₹4,310 sent', D(-7, 16, 0), 't-amber'], ['Payment reminder sent automatically', D(-1, 10, 0), 't-amber']] }),
    E({ id: 'INS-0035', name: 'Farhan Qureshi', phone: '+91 98110 52364', dest: 'United Kingdom', start: isoD(D(14)), end: isoD(D(27)), source: 'Email', status: 'New',
      insurer: '', plan: 'Not chosen', amount: null, received: D(-7, 12, 5), city: 'Delhi',
      trav: [['Farhan Qureshi', '21/10/1980', 'P9012475', 'Sana Qureshi (Spouse)'], ['Sana Qureshi', '08/02/1984', 'P9012476', 'Farhan Qureshi (Spouse)'], ['Imran Qureshi', '15/06/1956', 'J2210983', 'Farhan Qureshi (Child)'], ['Nasreen Qureshi', '01/01/1959', 'J2210984', 'Farhan Qureshi (Child)']],
      timeline: [['Email enquiry received', D(-7, 12, 5), 't-slate']],
      messages: [[false, 'We are 4 people, 2 of us are seniors. Please suggest a plan.', D(-7, 12, 5)]] }),
  ];
  const OLD_POLICIES = [
    { no: 'HDFC/TRV/2026/0044389', name: 'Kavya Iyer', plan: 'HDFC ERGO · Explorer Gold', cover: '€50,000', start: isoD(D(-32)), end: isoD(D(-18)), premium: 2340 },
    { no: 'BAJAJ/TRV/2026/0043018', name: 'Rohit Malhotra', plan: 'Bajaj Allianz · Travel Elite Max', cover: '$2,50,000', start: isoD(D(-45)), end: isoD(D(-31)), premium: 3880 },
  ];

  /* Bookings made on /insurance in this browser, newest first. */
  function fromWebsite() {
    let list = [];
    try { list = JSON.parse(localStorage.getItem(STORE_KEY) || '[]'); } catch (e) { list = []; }
    return list.map((b, i) => {
      const at = new Date(b.createdAt);
      return {
        id: b.id, name: b.travellers[0]?.name || 'Website customer', phone: b.contact.mobile, email: b.contact.email, city: b.contact.city,
        dest: b.dest, start: b.start, end: b.end, source: 'Website', status: 'Issued', insurer: b.insurer, plan: b.plan, cover: b.cover, amount: b.total,
        received: at, pax: b.pax, travellers: b.travellers.map(t => ({ name: t.name, dob: t.dob ? t.dob.split('-').reverse().join('/') : '', passport: t.passport, nominee: `${t.nominee} (${t.relation})` })),
        payment: { state: 'Paid', method: b.method, txn: b.txn, date: at }, policyNo: b.policyNo, docs: { pdf: b.policyNo.replace(/\//g, '-') + '.pdf', card: 'Emergency-card.pdf' }, quote: null,
        timeline: [['Bought on website: ' + b.plan, at, 't-slate'], [`Payment of ${inr(b.total)} received via ${b.method}`, at, 't-green'], [`Policy ${b.policyNo} issued and emailed`, at, 't-green']],
        messages: [], live: true, _k: i,
      };
    });
  }

  /* ---------- state ---------- */
  let wired = false;
  let host = null;
  let list = [];
  const S = { tab: 'enquiries', view: 'list', sel: '', filter: 'all', q: '', thread: '', errors: {}, draft: null, newForm: null };

  /* First visit builds the queue; later visits keep the desk's changes and only
     add website bookings made since. */
  function insLoad() {
    const web = fromWebsite().map(e => ({ ...e, timeline: e.timeline.map(([t, w, tone]) => ({ t, w, tone })) }));
    if (list.length) { const have = new Set(list.map(e => e.id)); list = [...web.filter(e => !have.has(e.id)), ...list]; return; }
    const seed = INS_SEED().map(e => ({ ...e, timeline: e.timeline.map(([t, w, tone]) => ({ t, w, tone })), messages: e.messages.map(([out, text, w]) => ({ out, text, w, ch: out ? 'Email + WhatsApp' : e.source === 'WhatsApp' ? 'WhatsApp' : 'Email' })) }));
    list = [...web, ...seed];
  }
  const cur = () => list.find(e => e.id === S.sel) || list[0];
  const log = (e, t, tone = 't-slate') => e.timeline.push({ t, w: new Date(), tone });
  function toast(msg) {
    document.querySelectorAll('.ains-toast').forEach(n => n.remove());
    const t = document.createElement('div'); t.className = 'ains-toast'; t.setAttribute('role', 'status'); t.textContent = msg;
    document.body.appendChild(t); setTimeout(() => t.remove(), 3600);
  }
  const badge = st => `<span class="ains-badge ${STATUS_TONE[st] || 't-slate'}">${esc(st)}</span>`;

  /* ---------- render ---------- */
  function render(focus) {
    const counts = { New: 0, Quoted: 0, Paid: 0 };
    list.forEach(e => { if (counts[e.status] != null) counts[e.status]++; });
    const unread = list.filter(e => e.messages.length && !e.messages[e.messages.length - 1].out).length;
    const tabs = [['enquiries', 'Enquiries', counts.New], ['quotes', 'Quotations', counts.Quoted], ['payments', 'Payments', 0], ['policies', 'Policies', counts.Paid], ['messages', 'Messages', unread]];
    let body = '';
    if (S.tab === 'enquiries') body = S.view === 'detail' ? vDetail() : S.view === 'quote' ? vQuote() : S.view === 'new' ? vNew() : vList();
    else if (S.tab === 'quotes') body = vQuotes();
    else if (S.tab === 'payments') body = vPayments();
    else if (S.tab === 'policies') body = vPolicies();
    else body = vMessages();
    host.innerHTML = `<div class="ains">
      <div class="ains-tabs" role="tablist" aria-label="Insurance desk">${tabs.map(([k, l, n]) => `<button type="button" role="tab" class="ains-tab" data-a="tab" data-v="${k}" aria-selected="${S.tab === k}">${l}${n ? `<b>${n}</b>` : ''}</button>`).join('')}
        <span style="margin-left:auto;display:flex;gap:8px;align-items:center"><span class="ains-note">Demo data</span><button type="button" class="ains-btn ains-btn--primary" data-a="new">+ New enquiry</button></span></div>
      ${body}</div>`;
    if (focus) { const el = host.querySelector(focus); if (el) el.focus(); }
  }

  function vList() {
    const n = s => list.filter(e => e.status === s).length;
    const premium = list.filter(e => e.status === 'Issued' || e.status === 'Paid').reduce((a, e) => a + (e.amount || 0), 0);
    const kpis = [['New enquiries', n('New'), 'Reply within 2 hours', 'var(--a-blue)'], ['Quotes awaiting payment', n('Quoted'), inr(list.filter(e => e.status === 'Quoted').reduce((a, e) => a + e.amount, 0)) + ' open', 'var(--a-amber)'],
      ['Paid, policy pending', n('Paid'), 'Issue within 24 hours', 'var(--coral)'], ['Policies issued', 44 + n('Issued'), inr(178000 + premium) + ' premium this month', 'var(--a-green)'], ['Conversion rate', '68%', 'Enquiry to policy, 30 days', 'var(--text-muted)']];
    const order = ['all', 'New', 'Quoted', 'Paid', 'Issued', 'Cancelled'];
    const q = S.q.toLowerCase();
    const rows = list.filter(e => (S.filter === 'all' || e.status === S.filter) && (!q || [e.id, e.name, e.phone, e.dest, e.policyNo].join(' ').toLowerCase().includes(q)));
    return `<div class="ains-kpis">${kpis.map(([l, v, s, c]) => `<div class="ains-kpi" style="--tone:${c}"><span>${l}</span><b>${v}</b><small>${esc(s)}</small></div>`).join('')}</div>
      <div class="ains-card"><div class="ains-card__head"><h3>Enquiries</h3>
        ${order.map(f => `<button type="button" class="ains-pill" data-a="filter" data-v="${f}" aria-pressed="${S.filter === f}">${f === 'all' ? 'All' : f} · ${f === 'all' ? list.length : n(f)}</button>`).join('')}
        <label><span style="position:absolute;left:-9999px">Search enquiries</span><input class="ains-search" id="ainsQ" type="search" value="${esc(S.q)}" placeholder="Search name, phone, enquiry or policy"></label></div>
        <div class="ains-scroll"><table><thead><tr><th>Enquiry</th><th>Customer</th><th>Destination</th><th>Travel dates</th><th>Pax</th><th>Source</th><th>Amount</th><th>Status</th><th>Received</th></tr></thead><tbody>
        ${rows.map(e => `<tr class="is-click" data-a="open" data-v="${esc(e.id)}" tabindex="0"><td class="ains-id">${esc(e.id)}</td><td><b>${esc(e.name)}</b><small>${esc(e.phone)}</small></td><td>${esc(e.dest)}</td><td>${range(e.start, e.end)}</td><td>${e.pax}</td><td>${esc(e.source)}</td><td><b>${inr(e.amount)}</b></td><td>${badge(e.status)}</td><td>${fWhen(e.received)}</td></tr>`).join('')
          || `<tr><td colspan="9"><div class="ains-empty">No enquiries match. Clear the search or pick another status.</div></td></tr>`}
        </tbody></table></div></div>`;
  }

  function vDetail() {
    const e = cur();
    const can = { quote: ['New', 'Quoted'].includes(e.status), pay: e.status === 'Quoted', issue: e.status === 'Paid', cancel: !['Cancelled', 'Issued'].includes(e.status) };
    return `<div class="ains-head"><button type="button" class="ains-btn ains-btn--sm" data-a="back">← All enquiries</button>
        <h3 style="margin:0;font-size:20px;color:var(--coral)">${esc(e.id)}</h3>${badge(e.status)}
        <span class="ains-note">Received ${fWhen(e.received)} via ${esc(e.source)} · Assigned to ${AGENT}</span>
        <div class="ains-actions">
          ${can.quote ? `<button type="button" class="ains-btn ains-btn--primary" data-a="quote">${e.quote ? 'Revise quotation' : 'Create quotation'}</button>` : ''}
          ${can.pay ? `<button type="button" class="ains-btn" data-a="markpaid">Record payment</button>` : ''}
          ${can.issue ? `<button type="button" class="ains-btn ains-btn--primary" data-a="topolicy">Upload policy</button>` : ''}
          <button type="button" class="ains-btn" data-a="chat">Message customer</button>
          ${can.cancel ? `<button type="button" class="ains-btn ains-btn--danger" data-a="cancel">Cancel</button>` : ''}
        </div></div>
      <div class="ains-grid3">
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Customer</h4><div style="font-size:16px;font-weight:800;color:var(--text-primary);margin-bottom:6px">${esc(e.name)}</div>
          <div class="ains-kv"><span>Mobile</span><b>${esc(e.phone)}</b></div><div class="ains-kv"><span>Email</span><b>${esc(e.email)}</b></div><div class="ains-kv"><span>City</span><b>${esc(e.city)}</b></div></div>
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Trip</h4>
          <div class="ains-kv"><span>Destination</span><b>${esc(e.dest)}</b></div><div class="ains-kv"><span>Dates</span><b>${fDate(pd(e.start))} – ${fDate(pd(e.end))}</b></div>
          <div class="ains-kv"><span>Travellers</span><b>${e.pax}</b></div><div class="ains-kv"><span>Plan</span><b>${e.insurer ? esc(e.insurer + ' · ' + e.plan) : 'Not chosen'}</b></div><div class="ains-kv"><span>Medical cover</span><b>${esc(e.cover || '—')}</b></div></div>
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Payment &amp; policy</h4>
          <div class="ains-kv"><span>Amount</span><b>${inr(e.amount)}</b></div><div class="ains-kv"><span>Payment</span><b>${esc(e.payment.state)}${e.payment.method && e.payment.state !== 'Link sent' ? ' · ' + esc(e.payment.method) : ''}</b></div>
          <div class="ains-kv"><span>Reference</span><b>${esc(e.payment.txn || '—')}</b></div><div class="ains-kv"><span>Policy no.</span><b>${esc(e.policyNo || 'Not issued yet')}</b></div>
          ${e.quote ? `<div class="ains-kv"><span>Quote valid until</span><b>${fDate(pd(e.quote.validUntil))}</b></div>` : ''}</div>
      </div>
      <div class="ains-split">
        <div class="ains-card"><div class="ains-card__head"><h3>Travellers</h3></div><div class="ains-scroll"><table><thead><tr><th>Name</th><th>Date of birth</th><th>Passport</th><th>Nominee</th></tr></thead><tbody>
          ${e.travellers.map(t => `<tr><td><b>${esc(t.name)}</b></td><td>${esc(t.dob)}</td><td>${esc(t.passport)}</td><td>${esc(t.nominee)}</td></tr>`).join('')}</tbody></table></div></div>
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Activity</h4><ol class="ains-tl">${[...e.timeline].reverse().map(x => `<li><i class="${x.tone}"></i><div><b>${esc(x.t)}</b><small>${fWhen(x.w)}</small></div></li>`).join('')}</ol></div>
      </div>`;
  }

  function quoteCalc(d) {
    const net = Math.max(0, (+d.premium || 0) - (+d.discount || 0));
    return { gst: Math.round(net * 0.18), total: Math.round(net * 1.18) };
  }
  function vQuote() {
    const e = cur();
    const d = S.draft;
    const ins = INSURERS[d.insurer];
    const c = quoteCalc(d);
    return `<div class="ains-head"><button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${esc(e.id)}">← ${esc(e.id)}</button><h3 style="margin:0;font-size:18px;color:var(--text-primary)">Quotation for ${esc(e.name)}</h3>
      <span class="ains-note">${esc(e.dest)} · ${range(e.start, e.end)} · ${e.pax} traveller${e.pax === 1 ? '' : 's'}</span></div>
      <div class="ains-split">
        <form class="ains-card ains-card__body" id="ainsQuote" style="flex:999 1 460px;display:flex;flex-direction:column;gap:14px" novalidate>
          <div><h4 class="ains-h4">Insurer</h4><div class="ains-chips">${Object.keys(INSURERS).map(n => `<button type="button" class="ains-pill" data-a="qins" data-v="${esc(n)}" aria-pressed="${d.insurer === n}">${esc(n)}</button>`).join('')}</div></div>
          <div class="ains-form">
            <label class="ains-in ains-span2">Plan<select data-q="plan">${ins.plans.map(([p, cov]) => `<option value="${esc(p)}" ${p === d.plan ? 'selected' : ''}>${esc(p)} · $${cov.toLocaleString('en-IN')} cover</option>`).join('')}</select></label>
            <label class="ains-in">Valid until<input type="date" data-q="validUntil" value="${d.validUntil}" min="${isoD(day0)}"></label>
            <label class="ains-in">Premium, all travellers (₹)<input type="number" min="1" data-q="premium" value="${d.premium}" ${S.errors.premium ? 'aria-invalid="true"' : ''}>${S.errors.premium ? `<em>${esc(S.errors.premium)}</em>` : ''}</label>
            <label class="ains-in">Discount (₹)<input type="number" min="0" data-q="discount" value="${d.discount}"></label>
            <label class="ains-in">GST 18%<input id="ainsGst" value="${inr(c.gst)}" readonly></label>
            <label class="ains-in ains-span3">Note to customer<textarea rows="3" data-q="note">${esc(d.note)}</textarea></label>
          </div>
          <div class="ains-chips" style="align-items:center"><span class="ains-h4" style="margin:0">Send by</span>
            <label><input type="checkbox" data-q="byEmail" ${d.byEmail ? 'checked' : ''}> Email</label><label><input type="checkbox" data-q="byWa" ${d.byWa ? 'checked' : ''}> WhatsApp</label><label><input type="checkbox" data-q="bySms" ${d.bySms ? 'checked' : ''}> SMS</label></div>
          ${S.errors.send ? `<p class="ains-note" style="color:var(--a-red);margin:0" role="alert">${esc(S.errors.send)}</p>` : ''}
          <div style="display:flex;gap:8px;flex-wrap:wrap"><button type="submit" class="ains-btn ains-btn--primary">Send quotation with payment link</button><button type="button" class="ains-btn" data-a="qdraft">Save draft</button></div>
        </form>
        <section class="ains-card ains-card__body" style="flex:1 1 300px;max-width:400px" aria-label="Customer preview"><h4 class="ains-h4">What the customer receives</h4>
          <div class="ains-preview" id="ainsPrev">${previewHtml(e, d)}</div></section>
      </div>`;
  }
  function previewHtml(e, d) {
    const c = quoteCalc(d);
    return `<div>Hi ${esc(e.name.split(' ')[0])}, here is your travel insurance quote for ${esc(e.dest)}.</div>
      <div><span class="ains-note">${esc(d.insurer)}</span><div style="font-weight:800;font-size:15px">${esc(d.plan)}</div></div>
      <div class="ains-kv"><span>Premium</span><b>${inr(+d.premium || 0)}</b></div>${+d.discount ? `<div class="ains-kv"><span>Discount</span><b>− ${inr(+d.discount)}</b></div>` : ''}
      <div class="ains-kv"><span>GST</span><b>${inr(c.gst)}</b></div><div class="ains-kv" style="font-size:15px;border-top:1px solid var(--border-color);padding-top:6px"><span style="color:var(--text-primary);font-weight:800">Total</span><b>${inr(c.total)}</b></div>
      ${d.note ? `<div>${esc(d.note)}</div>` : ''}<div class="ains-preview__pay">Pay ${inr(c.total)} securely</div>
      <div class="ains-note">Valid until ${d.validUntil ? fDate(pd(d.validUntil)) : '—'}. Reply to this message with any questions.</div>`;
  }

  function vNew() {
    const f = S.newForm, er = S.errors;
    const fld = (k, l, attrs = '') => `<label class="ains-in">${l}<input data-n="${k}" value="${esc(f[k])}" ${attrs} ${er[k] ? 'aria-invalid="true"' : ''}>${er[k] ? `<em>${esc(er[k])}</em>` : ''}</label>`;
    return `<div class="ains-head"><button type="button" class="ains-btn ains-btn--sm" data-a="back">← All enquiries</button><h3 style="margin:0;font-size:18px;color:var(--text-primary)">New enquiry</h3><span class="ains-note">For a phone, walk-in, email or WhatsApp customer</span></div>
      <form class="ains-card ains-card__body" id="ainsNew" novalidate style="display:flex;flex-direction:column;gap:14px">
        <div class="ains-form">
          ${fld('name', 'Customer name', 'placeholder="Full name"')}${fld('phone', 'Mobile', 'type="tel" placeholder="+91 98480 22671"')}${fld('email', 'Email', 'type="email" placeholder="name@example.com"')}
          <label class="ains-in">Destination<select data-n="dest">${['Thailand', 'United Arab Emirates', 'Singapore', 'Maldives', 'Schengen countries', 'United Kingdom', 'United States', 'Canada', 'Australia', 'Japan'].map(d => `<option ${d === f.dest ? 'selected' : ''}>${d}</option>`).join('')}</select></label>
          ${fld('start', 'Start date', `type="date" min="${isoD(day0)}"`)}${fld('end', 'End date', `type="date" min="${f.start || isoD(day0)}"`)}
          ${fld('pax', 'Travellers', 'type="number" min="1" max="9"')}
          <label class="ains-in">Source<select data-n="source">${['Phone', 'Walk-in', 'WhatsApp', 'Email'].map(d => `<option ${d === f.source ? 'selected' : ''}>${d}</option>`).join('')}</select></label>
          ${fld('city', 'City', 'placeholder="e.g. Hyderabad"')}
          <label class="ains-in ains-span3">Notes<textarea rows="2" data-n="notes" placeholder="Visa needs, ages, pre-existing conditions">${esc(f.notes)}</textarea></label>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap"><button type="submit" class="ains-btn ains-btn--primary">Create enquiry</button><button type="submit" class="ains-btn" data-then="quote">Create and quote now</button></div>
      </form>`;
  }

  function vQuotes() {
    const rows = list.filter(e => e.quote);
    return `<div class="ains-card"><div class="ains-card__head"><h3>Quotations</h3><span class="ains-note">Reminders go automatically 48 hours before a quote expires</span></div>
      <div class="ains-scroll"><table><thead><tr><th>Enquiry</th><th>Customer</th><th>Insurer · plan</th><th>Total</th><th>Sent</th><th>Valid until</th><th>Status</th><th></th></tr></thead><tbody>
      ${rows.map(e => {
        const left = Math.round((pd(e.quote.validUntil) - day0) / 86400000);
        const st = e.status === 'Quoted' ? (left < 0 ? 'Expired' : left <= 2 ? `Expires in ${left} day${left === 1 ? '' : 's'}` : 'Awaiting payment') : e.status;
        const tone = e.status === 'Quoted' ? (left < 0 ? 't-slate' : left <= 2 ? 't-red' : 't-amber') : STATUS_TONE[e.status];
        return `<tr><td class="ains-id">${esc(e.id)}</td><td><b>${esc(e.name)}</b><small>${esc(e.phone)}</small></td><td>${esc(e.quote.insurer)} · ${esc(e.quote.plan)}</td><td><b>${inr(quoteCalc(e.quote).total)}</b></td><td>${fWhen(e.quote.sent)}</td><td>${fDate(pd(e.quote.validUntil))}</td><td><span class="ains-badge ${tone}">${esc(st)}</span></td>
          <td>${e.status === 'Quoted' ? `<button type="button" class="ains-btn ains-btn--sm" data-a="remind" data-v="${esc(e.id)}">Send reminder</button> ` : ''}<button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${esc(e.id)}">Open</button></td></tr>`;
      }).join('') || `<tr><td colspan="8"><div class="ains-empty">No quotations yet.</div></td></tr>`}</tbody></table></div></div>`;
  }

  function vPayments() {
    const rows = list.filter(e => e.payment.txn).sort((a, b) => new Date(b.payment.date) - new Date(a.payment.date));
    const paid = rows.filter(e => e.payment.state === 'Paid');
    const pend = rows.filter(e => e.payment.state === 'Link sent');
    const tone = { Paid: 't-green', 'Link sent': 't-amber', Refunded: 't-slate' };
    return `<div class="ains-kpis" style="grid-template-columns:repeat(3,minmax(0,1fr))">
        <div class="ains-kpi" style="--tone:var(--a-green)"><span>Collected this month</span><b>${inr(166200 + paid.reduce((a, e) => a + e.amount, 0))}</b><small>${41 + paid.length} payments</small></div>
        <div class="ains-kpi" style="--tone:var(--a-amber)"><span>Payment links pending</span><b>${pend.length}</b><small>${inr(pend.reduce((a, e) => a + e.amount, 0))} open</small></div>
        <div class="ains-kpi" style="--tone:var(--text-muted)"><span>Refunded this month</span><b>₹362</b><small>1 cancellation</small></div></div>
      <div class="ains-card"><div class="ains-card__head"><h3>Payments</h3></div><div class="ains-scroll"><table><thead><tr><th>Reference</th><th>Enquiry</th><th>Customer</th><th>Method</th><th>Amount</th><th>Date</th><th>Status</th><th></th></tr></thead><tbody>
      ${rows.map(e => `<tr><td><b>${esc(e.payment.txn)}</b></td><td class="ains-id">${esc(e.id)}</td><td>${esc(e.name)}</td><td>${esc(e.payment.method)}</td><td><b>${inr(e.amount)}</b></td><td>${fWhen(e.payment.date)}</td><td><span class="ains-badge ${tone[e.payment.state] || 't-slate'}">${esc(e.payment.state)}</span></td>
        <td>${e.payment.state === 'Link sent' ? `<button type="button" class="ains-btn ains-btn--sm" data-a="remind" data-v="${esc(e.id)}">Remind</button> <button type="button" class="ains-btn ains-btn--sm" data-a="markpaid" data-v="${esc(e.id)}">Mark paid</button>` : `<button type="button" class="ains-btn ains-btn--sm" data-a="receipt" data-v="${esc(e.id)}">Receipt</button>`}</td></tr>`).join('')}
      </tbody></table></div></div>`;
  }

  function vPolicies() {
    const pending = list.filter(e => e.status === 'Paid');
    const e = pending.find(x => x.id === S.sel) || pending[0];
    const issued = list.filter(x => x.policyNo).map(x => ({ no: x.policyNo, name: x.name, plan: `${x.insurer} · ${x.plan}`, cover: x.cover, start: x.start, end: x.end, premium: x.amount, id: x.id }));
    const all = [...issued, ...OLD_POLICIES];
    const pstat = p => pd(p.end) < day0 ? ['Expired', 't-slate'] : pd(p.start) > day0 ? ['Upcoming', 't-blue'] : ['Active', 't-green'];
    return `${e ? `<div class="ains-card"><div class="ains-card__head"><h3>Issue policy</h3>
        ${pending.length > 1 ? `<label class="ains-note">Paid, waiting <select data-a="pickpend" style="margin-left:6px;padding:6px 8px;border-radius:8px;border:1px solid var(--border-color);background:var(--card-bg);color:var(--text-primary)">${pending.map(x => `<option value="${esc(x.id)}" ${x.id === e.id ? 'selected' : ''}>${esc(x.id)} · ${esc(x.name)}</option>`).join('')}</select></label>` : ''}</div>
        <form class="ains-card__body" id="ainsIssue" style="display:flex;flex-direction:column;gap:14px" novalidate>
          <div class="ains-note">${esc(e.id)} · ${esc(e.name)} · ${esc(e.insurer)} ${esc(e.plan)} · Paid ${inr(e.amount)} ${fWhen(e.payment.date)}. Upload the documents the insurer sent.</div>
          <div class="ains-form">
            <label class="ains-drop${e.docs.pdf ? ' is-done' : ''}"><b>Policy PDF</b>${e.docs.pdf ? esc(e.docs.pdf) + ' ✓' : 'Choose a PDF'}<input type="file" accept="application/pdf" data-doc="pdf"></label>
            <label class="ains-drop${e.docs.card ? ' is-done' : ''}"><b>Emergency card</b>${e.docs.card ? esc(e.docs.card) + ' ✓' : 'Choose a PDF or image'}<input type="file" accept="application/pdf,image/*" data-doc="card"></label>
            <label class="ains-in">Policy number<input id="ainsPolNo" value="${esc(e.draftPolicy || `${INSURERS[e.insurer]?.code || 'POL'}/TRV/${day0.getFullYear()}/00${rnd(5)}`)}" ${S.errors.pol ? 'aria-invalid="true"' : ''}>${S.errors.pol ? `<em>${esc(S.errors.pol)}</em>` : ''}</label>
          </div>
          ${S.errors.doc ? `<p class="ains-note" style="color:var(--a-red);margin:0" role="alert">${esc(S.errors.doc)}</p>` : ''}
          <div><button type="submit" class="ains-btn ains-btn--primary">Mark issued &amp; send to customer</button></div>
        </form></div>` : `<div class="ains-card ains-empty">Every paid enquiry has its policy. Nothing waiting.</div>`}
      <div class="ains-card"><div class="ains-card__head"><h3>All policies</h3></div><div class="ains-scroll"><table><thead><tr><th>Policy no.</th><th>Customer</th><th>Insurer · plan</th><th>Cover</th><th>Validity</th><th>Premium</th><th>Status</th><th></th></tr></thead><tbody>
      ${all.map(p => { const [st, tn] = pstat(p); return `<tr><td><b>${esc(p.no)}</b></td><td>${esc(p.name)}</td><td>${esc(p.plan)}</td><td>${esc(p.cover)}</td><td>${range(p.start, p.end)}</td><td><b>${inr(p.premium)}</b></td><td><span class="ains-badge ${tn}">${st}</span></td><td><button type="button" class="ains-btn ains-btn--sm" data-a="dl" data-v="${esc(p.no)}">Download</button></td></tr>`; }).join('')}
      </tbody></table></div></div>`;
  }

  function vMessages() {
    const threads = list.filter(e => e.messages.length).sort((a, b) => new Date(b.messages.at(-1).w) - new Date(a.messages.at(-1).w));
    const e = threads.find(x => x.id === S.thread) || threads[0];
    if (!e) return `<div class="ains-card ains-empty">No conversations yet.</div>`;
    S.thread = e.id;
    const tpl = [['Payment reminder', `Hi ${e.name.split(' ')[0]}, a reminder that your travel insurance quote for ${e.dest} is waiting. Pay with the link we sent to keep this price.`],
      ['Documents needed', `Hi ${e.name.split(' ')[0]}, please share a clear photo of each traveller's passport front page so we can issue the policy.`],
      ['Policy issued', `Hi ${e.name.split(' ')[0]}, your policy ${e.policyNo || ''} is issued. The PDF and emergency card are in your email.`],
      ['How to claim', 'To claim, call the insurer helpline on your emergency card first, keep every bill, and upload them when the insurer asks. We can help at every step.']];
    return `<div class="ains-inbox">
      <div class="ains-card ains-threads" role="list">${threads.map(x => { const last = x.messages.at(-1); return `<button type="button" class="ains-thread" role="listitem" data-a="thread" data-v="${esc(x.id)}" aria-current="${x.id === e.id}"><span style="display:flex;justify-content:space-between;gap:8px"><b>${esc(x.name)}</b><span class="ains-note">${fWhen(last.w).replace(/^.*?, /, '')}</span></span><small>${esc(x.id)} · ${last.out ? 'You: ' : ''}${esc(last.text)}</small></button>`; }).join('')}</div>
      <div class="ains-card ains-chat"><div class="ains-card__head"><h3>${esc(e.name)} <span class="ains-note" style="font-weight:500">${esc(e.id)} · ${esc(e.dest)} · ${range(e.start, e.end)}</span></h3><button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${esc(e.id)}">Open enquiry</button></div>
        <div class="ains-msgs" id="ainsMsgs">${e.messages.map(m => `<div class="ains-msg ${m.out ? 'out' : 'in'}">${esc(m.text)}<small>${m.out ? AGENT : esc(e.name.split(' ')[0])} · ${fWhen(m.w)} · ${esc(m.ch)}</small></div>`).join('')}</div>
        <div class="ains-compose"><div class="ains-chips"><span class="ains-h4" style="margin:0;align-self:center">Templates</span>${tpl.map(([l, t]) => `<button type="button" class="ains-pill" data-a="tpl" data-v="${esc(t)}">${l}</button>`).join('')}</div>
          <form id="ainsSend"><label style="flex:1;display:flex"><span style="position:absolute;left:-9999px">Reply</span><input id="ainsReply" placeholder="Write a reply…" autocomplete="off"></label><button class="ains-btn ains-btn--primary">Send</button></form></div></div>
    </div>`;
  }

  /* ---------- actions ---------- */
  function startQuote(e) {
    const ins = e.quote?.insurer || e.insurer || 'ICICI Lombard';
    const p = INSURERS[ins].plans.find(x => x[0] === (e.quote?.plan || e.plan)) || INSURERS[ins].plans[e.dest === 'United States' || e.dest === 'Canada' ? 1 : 0];
    const days = Math.max(1, Math.round((pd(e.end) - pd(e.start)) / 86400000) + 1);
    S.draft = e.quote ? { ...e.quote, byEmail: true, byWa: true, bySms: false, note: e.quote.note || '' } : {
      insurer: ins, plan: p[0], premium: Math.round(p[2] * e.pax * Math.max(1, days / 5) * (e.dest === 'United States' ? 2.1 : 1)), discount: 0,
      validUntil: isoD(D(7)), byEmail: true, byWa: e.source === 'WhatsApp', bySms: false,
      note: e.dest === 'United States' ? 'For the US we recommend at least $2,50,000 medical cover because hospital costs are very high.' : e.dest === 'Schengen countries' ? 'This plan meets the Schengen visa rule of €30,000 medical cover in every member country.' : '',
    };
    S.errors = {}; S.tab = 'enquiries'; S.view = 'quote'; S.sel = e.id; render();
  }
  function markPaid(e) {
    e.status = 'Paid'; e.payment = { state: 'Paid', method: e.payment.method === 'Payment link' ? 'UPI' : (e.payment.method || 'UPI'), txn: `TXN-HD${rnd(7)}`, date: new Date() };
    log(e, `Payment of ${inr(e.amount)} recorded by ${AGENT}`, 't-green'); toast(`${e.id} marked paid. Upload the policy next.`);
  }

  function onClick(ev) {
    const b = ev.target.closest('[data-a]'); if (!b || !host.contains(b) || b.tagName === 'SELECT') return;
    const a = b.dataset.a, v = b.dataset.v;
    const e = v ? list.find(x => x.id === v) : cur();
    if (a === 'tab') { S.tab = v; S.view = 'list'; S.errors = {}; render(`[data-a="tab"][data-v="${v}"]`); }
    else if (a === 'filter') { S.filter = v; render(`[data-a="filter"][data-v="${v}"]`); }
    else if (a === 'open') { S.tab = 'enquiries'; S.view = 'detail'; S.sel = v; render(); }
    else if (a === 'back') { S.view = 'list'; render(); }
    else if (a === 'new') { S.tab = 'enquiries'; S.view = 'new'; S.errors = {}; S.newForm = { name: '', phone: '', email: '', dest: 'Thailand', start: isoD(D(10)), end: isoD(D(15)), pax: 1, source: 'Phone', city: '', notes: '' }; render('[data-n="name"]'); }
    else if (a === 'quote') startQuote(cur());
    else if (a === 'qins') { const p = INSURERS[v].plans[0]; S.draft.insurer = v; S.draft.plan = p[0]; render(); }
    else if (a === 'qdraft') { const e2 = cur(); log(e2, 'Quotation draft saved'); S.view = 'detail'; render(); toast('Draft saved. It has not been sent.'); }
    else if (a === 'markpaid') { markPaid(e); render(); }
    else if (a === 'topolicy') { S.tab = 'policies'; S.sel = cur().id; S.errors = {}; render(); }
    else if (a === 'chat') { S.tab = 'messages'; S.thread = cur().id; if (!cur().messages.length) cur().messages.push({ out: true, text: `Hi ${cur().name.split(' ')[0]}, this is ${AGENT} from JackPots about your travel insurance enquiry ${cur().id}.`, w: new Date(), ch: 'WhatsApp' }); render('#ainsReply'); }
    else if (a === 'cancel') {
      const c = cur();
      if (!b.dataset.sure) { b.dataset.sure = '1'; b.textContent = 'Click again to cancel'; return; }
      c.status = 'Cancelled'; if (c.payment.state === 'Paid') c.payment.state = 'Refunded';
      log(c, `Enquiry cancelled by ${AGENT}${c.payment.state === 'Refunded' ? '; refund started' : ''}`, 't-red'); render(); toast(`${c.id} cancelled.`);
    }
    else if (a === 'remind') { log(e, 'Payment reminder sent by ' + AGENT, 't-amber'); e.messages.push({ out: true, text: `Hi ${e.name.split(' ')[0]}, a reminder that your quote is waiting. Pay with the link we sent to keep this price.`, w: new Date(), ch: 'Email + WhatsApp' }); toast(`Reminder sent to ${e.name}.`); render(); }
    else if (a === 'receipt') toast(`Receipt for ${e.payment.txn} emailed to ${e.email}.`);
    else if (a === 'dl') toast(`${v}: the PDF downloads once insurer documents are stored on the server.`);
    else if (a === 'thread') { S.thread = v; render(`[data-a="thread"][data-v="${v}"]`); }
    else if (a === 'tpl') { const i = host.querySelector('#ainsReply'); i.value = v; i.focus(); }
  }
  function onInput(ev) {
    const t = ev.target;
    if (t.id === 'ainsQ') { S.q = t.value; const pos = t.selectionStart; render('#ainsQ'); const n = host.querySelector('#ainsQ'); n.setSelectionRange(pos, pos); return; }
    if (t.dataset.q && S.draft) {
      const k = t.dataset.q; S.draft[k] = t.type === 'checkbox' ? t.checked : t.value;
      const c = quoteCalc(S.draft); const g = host.querySelector('#ainsGst'); if (g) g.value = inr(c.gst);
      const pv = host.querySelector('#ainsPrev'); if (pv) pv.innerHTML = previewHtml(cur(), S.draft);
    }
    if (t.dataset.n && S.newForm) S.newForm[t.dataset.n] = t.value;
    if (t.id === 'ainsPolNo') { const e = list.find(x => x.status === 'Paid' && (x.id === S.sel)) || list.find(x => x.status === 'Paid'); if (e) e.draftPolicy = t.value; }
  }
  function onChange(ev) {
    const t = ev.target;
    if (t.dataset.a === 'pickpend') { S.sel = t.value; S.errors = {}; render(); return; }
    if (t.dataset.q === 'plan' && S.draft) { const p = INSURERS[S.draft.insurer].plans.find(x => x[0] === t.value); S.draft.plan = t.value; const pv = host.querySelector('#ainsPrev'); if (pv) pv.innerHTML = previewHtml(cur(), S.draft); void p; }
    if (t.dataset.doc) {
      const pend = list.filter(x => x.status === 'Paid'); const e = pend.find(x => x.id === S.sel) || pend[0];
      if (e && t.files[0]) { e.docs[t.dataset.doc] = t.files[0].name; S.errors = {}; render(); }
    }
  }
  function onSubmit(ev) {
    ev.preventDefault();
    const f = ev.target;
    if (f.id === 'ainsQuote') {
      const d = S.draft; S.errors = {};
      if (!(+d.premium > 0)) S.errors.premium = 'Enter the premium';
      if (!d.byEmail && !d.byWa && !d.bySms) S.errors.send = 'Pick at least one way to send it';
      if (Object.keys(S.errors).length) { render(); return; }
      const e = cur(); const c = quoteCalc(d);
      e.quote = { insurer: d.insurer, plan: d.plan, premium: +d.premium, discount: +d.discount || 0, validUntil: d.validUntil, sent: new Date(), note: d.note };
      e.insurer = d.insurer; e.plan = d.plan; e.cover = '$' + INSURERS[d.insurer].plans.find(x => x[0] === d.plan)[1].toLocaleString('en-IN'); e.amount = c.total; e.status = 'Quoted';
      e.payment = { state: 'Link sent', method: 'Payment link', txn: `LINK-${e.id.slice(4)}`, date: new Date() };
      const via = [d.byEmail && 'email', d.byWa && 'WhatsApp', d.bySms && 'SMS'].filter(Boolean).join(' and ');
      log(e, `Quotation ${inr(c.total)} sent by ${via}`, 't-amber');
      e.messages.push({ out: true, text: `Your quote: ${d.insurer} ${d.plan}, ${inr(c.total)} including GST. Pay with the link, valid until ${fDate(pd(d.validUntil))}.`, w: new Date(), ch: via });
      S.view = 'detail'; render(); toast(`Quotation sent to ${e.name} by ${via}.`);
    } else if (f.id === 'ainsNew') {
      const n = S.newForm; S.errors = {};
      if (n.name.trim().split(/\s+/).length < 2) S.errors.name = 'Enter first and last name';
      if (!/^(\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}$/.test(n.phone.trim())) S.errors.phone = 'Enter a 10-digit mobile number';
      if (n.email && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(n.email.trim())) S.errors.email = 'Enter a valid email or leave it blank';
      if (!n.start || !n.end || pd(n.end) < pd(n.start)) S.errors.end = 'End date must be on or after the start date';
      if (!(+n.pax >= 1 && +n.pax <= 9)) S.errors.pax = '1 to 9 travellers';
      if (Object.keys(S.errors).length) { render('[aria-invalid="true"]'); return; }
      const max = Math.max(42, ...list.filter(x => /^INS-\d+$/.test(x.id)).map(x => +x.id.slice(4)));
      const e = { id: `INS-${String(max + 1).padStart(4, '0')}`, name: n.name.trim(), phone: n.phone.trim(), email: n.email.trim() || '—', city: n.city.trim() || '—', dest: n.dest, start: n.start, end: n.end, pax: +n.pax,
        source: n.source, status: 'New', insurer: '', plan: 'Not chosen', cover: '', amount: null, received: new Date(), payment: { state: '—' }, policyNo: '', docs: {}, quote: null,
        travellers: Array.from({ length: +n.pax }, (_, i) => ({ name: i === 0 ? n.name.trim() : `Traveller ${i + 1} (details pending)`, dob: '—', passport: '—', nominee: '—' })),
        timeline: [{ t: `${n.source} enquiry logged by ${AGENT}${n.notes ? ': ' + n.notes : ''}`, w: new Date(), tone: 't-slate' }], messages: [] };
      list.unshift(e); S.sel = e.id;
      if (ev.submitter && ev.submitter.dataset.then === 'quote') startQuote(e);
      else { S.view = 'detail'; render(); toast(`${e.id} created for ${e.name}.`); }
    } else if (f.id === 'ainsIssue') {
      const pend = list.filter(x => x.status === 'Paid'); const e = pend.find(x => x.id === S.sel) || pend[0];
      const no = host.querySelector('#ainsPolNo').value.trim(); S.errors = {};
      if (!e.docs.pdf) S.errors.doc = 'Attach the policy PDF from the insurer first.';
      if (no.length < 8) S.errors.pol = 'Enter the policy number on the PDF';
      if (Object.keys(S.errors).length) { render(); return; }
      e.policyNo = no; e.status = 'Issued';
      log(e, `Policy ${no} issued; PDF and emergency card emailed to ${e.email}`, 't-green');
      e.messages.push({ out: true, text: `Your policy ${no} is issued. The PDF and emergency card are in your email. Have a safe trip!`, w: new Date(), ch: 'Email + WhatsApp' });
      S.tab = 'enquiries'; S.view = 'detail'; S.sel = e.id; S.errors = {}; render(); toast(`Policy issued. ${e.name} has the documents.`);
    } else if (f.id === 'ainsSend') {
      const i = host.querySelector('#ainsReply'); const txt = i.value.trim(); if (!txt) { i.focus(); return; }
      const e = list.find(x => x.id === S.thread); e.messages.push({ out: true, text: txt, w: new Date(), ch: e.source === 'WhatsApp' ? 'WhatsApp' : 'Email' });
      render('#ainsReply'); const m = host.querySelector('#ainsMsgs'); if (m) m.scrollTop = m.scrollHeight;
    }
  }

  window.initB2CInsurance = function () {
    host = document.getElementById('insDeskBody');
    if (!host) return;
    insLoad();
    if (!list.find(e => e.id === S.sel)) S.sel = list[0]?.id || '';
    if (!wired) {
      host.addEventListener('click', onClick);
      host.addEventListener('keydown', ev => { if (ev.key === 'Enter' && ev.target.matches('tr[data-a="open"]')) onClick(ev); });
      host.addEventListener('input', onInput);
      host.addEventListener('change', onChange);
      host.addEventListener('submit', onSubmit);
      wired = true;
    }
    render();
  };
})();
