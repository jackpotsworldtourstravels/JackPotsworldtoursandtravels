/* Admin — B2C Travel Insurance desk
   ============================================================================
   One section, seven screens, each its own item in the sidebar's Travel
   Insurance menu (like Visa Management): Dashboard, Enquiries (queue +
   enquiry record), Quotations, Payments, Policies, Messages, and Insurers &
   Plans. The desk can create an enquiry for a walk-in or phone customer, send
   a quotation, record a payment, upload the insurer's policy PDF and mark it
   issued, cancel, log messages, and edit the plans catalogue.
     GET   /api/admin/insurance/dashboard?days=30         Dashboard figures
     GET   /api/admin/insurance/plans · POST · PATCH /{id} Insurers & Plans

   Everything is stored on the server (backend/app/routers/insurance.py):
     GET   /api/admin/insurance/enquiries?page_size=100   the queue (newest 100)
     GET   /api/admin/insurance/counts                    KPI figures
     GET   /api/admin/insurance/enquiries/{id}            travellers, quotes, timeline
     POST  /api/admin/insurance/enquiries                 new desk enquiry
     POST  .../{id}/quotes | payment | issue | cancel | messages
     GET   .../{id}/policy-pdf                            policy PDF (uploaded, else generated summary)
   Website purchases (insurance-flow.js) arrive in the same queue, already issued.

   No insurer, payment or email/WhatsApp provider is connected yet: quotes and
   messages are recorded on the enquiry but not delivered, and the desk types
   the payment reference and policy number itself.

   Loaded after admin.js, which provides API_BASE and authHeaders() and routes
   'b2c-insurance' here (loadSection). */
(function () {
  const BASE = '/api/admin/insurance';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const inr = n => n == null || n === '' ? '—' : '₹' + Math.round(+n).toLocaleString('en-IN');
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const today = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; };
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const isoD = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const pd = s => { const [y, m, d] = String(s).slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d); };
  const fDate = d => `${String(d.getDate()).padStart(2, '0')} ${MON[d.getMonth()]} ${d.getFullYear()}`;
  const fWhen = w => {
    if (!w) return '—';
    const d = new Date(w);
    const diff = Math.round((new Date(d).setHours(0, 0, 0, 0) - today()) / 86400000);
    const t = d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
    return diff === 0 ? `Today, ${t}` : diff === -1 ? `Yesterday, ${t}` : `${fDate(d).slice(0, 6)}, ${t}`;
  };
  const range = (a, b) => { const x = pd(a), y = pd(b); return x.getMonth() === y.getMonth() && x.getFullYear() === y.getFullYear() ? `${String(x.getDate()).padStart(2, '0')}–${String(y.getDate()).padStart(2, '0')} ${MON[x.getMonth()]}` : `${String(x.getDate()).padStart(2, '0')} ${MON[x.getMonth()]} – ${String(y.getDate()).padStart(2, '0')} ${MON[y.getMonth()]}`; };
  const first = name => String(name || '').split(' ')[0];

  /* The insurers and plans the desk quotes from: [plan, medical cover in USD, indicative premium per traveller for ~5 days].
     Replaced by the active plans in Insurers & Plans (GET /plans) once they load; this list is the fallback. */
  let INSURERS = {
    'Tata AIG': { code: 'TAIG', plans: [['Travel Guard Essential', 50000, 690], ['Travel Guard Plus', 100000, 1020]] },
    'ICICI Lombard': { code: 'ICL', plans: [['Overseas Travel Plus', 100000, 742], ['Overseas Travel Max', 250000, 1290]] },
    'HDFC ERGO': { code: 'HDE', plans: [['Explorer Silver', 50000, 610], ['Explorer Gold', 100000, 934]] },
    'Bajaj Allianz': { code: 'BJA', plans: [['Travel Elite', 100000, 880], ['Travel Elite Max', 250000, 1189]] },
  };
  const DESTS = ['Thailand', 'United Arab Emirates', 'Singapore', 'Malaysia', 'Indonesia (Bali)', 'Maldives', 'Vietnam', 'Sri Lanka', 'Japan', 'Schengen countries', 'United Kingdom', 'Turkey', 'United States', 'Canada', 'Australia', 'New Zealand'];
  const STATUS = { NEW: 'New', QUOTED: 'Quoted', PAID: 'Paid', ISSUED: 'Issued', CANCELLED: 'Cancelled' };
  const STATUS_TONE = { New: 't-blue', Quoted: 't-amber', Paid: 't-green', Issued: 't-solid', Cancelled: 't-red', Expired: 't-slate' };
  const SOURCES = { website: 'Website', phone: 'Phone', whatsapp: 'WhatsApp', walk_in: 'Walk-in', email: 'Email' };
  const METHODS = { upi: 'UPI', card: 'Card', netbanking: 'Net banking', wallet: 'Wallet', bank_transfer: 'Bank transfer', cash: 'Cash', payment_link: 'Payment link' };
  const CHANNELS = { email: 'Email', whatsapp: 'WhatsApp', sms: 'SMS' };

  /* ---------- server ---------- */
  const api = (method, path, data, extra = {}) =>
    axios({ method, url: `${API_BASE}${BASE}${path}`, data, headers: authHeaders(), ...extra }).then(r => r.data);
  function apiError(err) {
    const d = err && err.response && err.response.data && err.response.data.detail;
    if (Array.isArray(d) && d.length) return String(d[0].msg || 'Check the form').replace(/^Value error, /, '');
    if (typeof d === 'string') return d;
    if (err && err.response && err.response.status === 403) return 'Your account does not have access to the insurance desk. Ask a Super Admin to grant b2c.insurance.view (read) or b2c.insurance.manage (work enquiries).';
    return 'Could not reach the server. Try again.';
  }

  /* One API row → the shape the screens use. Detail rows add travellers/quotes/activity. */
  function adapt(r) {
    const status = STATUS[r.status] || r.status;
    const paid = !!r.paid_at;
    return {
      id: r.id, ref: r.enquiry_reference, bookingRef: r.booking_reference, name: r.customer_name, phone: r.mobile_number,
      email: r.email, city: r.city || '—', dest: r.destination, start: r.start_date, end: r.end_date, pax: r.number_of_travellers,
      source: SOURCES[r.source] || r.source, status, insurer: r.insurer || '', plan: r.plan_name || '', cover: r.sum_insured || '',
      amount: r.total_premium == null ? null : +r.total_premium, received: r.created_at, assigned: r.assigned_admin_name || 'Unassigned',
      payment: paid ? { state: 'Paid', method: METHODS[r.payment_method] || r.payment_method, txn: r.payment_reference, date: r.paid_at }
        : r.status === 'QUOTED' ? { state: 'Awaiting payment', method: '', txn: '', date: r.quote_sent_at } : { state: '—' },
      policyNo: r.policy_number || '', policyDocId: r.policy_document_id || null, issuedAt: r.issued_at,
      quote: r.quote_sent_at ? { validUntil: r.quote_valid_until, sent: r.quote_sent_at } : null,
      lastMsg: r.last_message || null, msgCount: r.message_count || 0,
    };
  }
  /* The delivery lines the server wrote for the latest action (they follow it on the timeline). */
  const isDelivery = a => a.kind === 'event' && ['email', 'whatsapp', 'sms'].includes(a.channel);
  function lastDeliveries(activity) {
    const out = [];
    for (let i = activity.length - 1; i >= 0 && isDelivery(activity[i]); i--) out.unshift(activity[i].body);
    return out;
  }
  /* One short sentence for the toast: what really reached the customer. */
  function sentNote(e) {
    return (e.deliveries || []).map(b => /^Email delivered/.test(b) ? 'Email delivered to the customer.'
      : /^Email not sent/.test(b) ? `Email NOT sent${b.includes('not set up') ? ' (email is not set up on the server)' : ' (mail server error)'}.`
      : b.replace(/:.*$/, '') + ' (not connected yet).').join(' ');
  }
  function adaptDetail(r) {
    const e = adapt(r);
    const tone = a => / not sent/i.test(a.body) ? 't-red' : /^Email delivered/.test(a.body) ? 't-green'
      : a.kind === 'document' ? 't-green' : /cancel/i.test(a.body) ? 't-red'
      : /payment|issued/i.test(a.body) ? 't-green' : /quote/i.test(a.body) ? 't-amber' : 't-slate';
    return {
      ...e, note: r.customer_note, adminNotes: r.admin_notes || '', cancelReason: r.cancel_reason,
      base: r.base_premium, discount: r.discount, gst: r.gst, promo: r.promo_code,
      travellers: r.travellers.map(t => ({
        name: t.full_name, dob: t.date_of_birth ? fDate(pd(t.date_of_birth)) : '—', passport: t.passport_number || '—',
        nominee: t.nominee_name ? `${t.nominee_name}${t.nominee_relation ? ` (${t.nominee_relation})` : ''}` : '—',
        ped: t.pre_existing_condition,
      })),
      quotes: r.quotes, deliveries: lastDeliveries(r.activity),
      timeline: r.activity.filter(a => a.kind === 'event' || a.kind === 'document')
        .map(a => ({ t: a.body + (a.file_name ? `: ${a.file_name}` : ''), w: a.created_at, tone: tone(a), by: a.actor_name })),
      messages: r.activity.filter(a => a.kind === 'message_in' || a.kind === 'message_out')
        .map(a => ({ out: a.kind === 'message_out', text: a.body, w: a.created_at, ch: CHANNELS[a.channel] || a.channel || '', by: a.actor_name })),
    };
  }

  /* ---------- state ---------- */
  let wired = false;
  let host = null;
  let list = [];
  let counts = null;
  const details = new Map();
  const S = {
    /* Which menu screen is open: dashboard | enquiries | quotes | payments | policies | messages | plans. */
    days: 30, dash: null, dashErr: '', plans: null, plansErr: '', planForm: null,
    payFor: null, tab: 'dashboard', view: 'list', sel: null, filter: 'all', q: '', thread: null, errors: {}, draft: null,
    newForm: null, loading: false, loadError: '', busy: false, cancelling: false, issueFile: null, issueNo: '',
    /* b2c.insurance.view alone is read-only: every action that changes an enquiry
       or contacts the customer needs b2c.insurance.manage (the server enforces it). */
    canManage: true,
  };
  /* Actions and forms a view-only admin never sees. */
  const WRITE_ACTIONS = new Set(['new', 'quote', 'markpaid', 'topolicy', 'cancel', 'nocancel', 'remind', 'nopay', 'pickpend', 'qins', 'tpl',
    'plannew', 'planedit', 'plantoggle']);
  const WRITE_FORMS = new Set(['ainsQuote', 'ainsNew', 'ainsPay', 'ainsIssue', 'ainsCancel', 'ainsNotes', 'ainsSend', 'ainsPlan']);

  /* ---------- the Travel Insurance menu ---------- */
  const SCREENS = {
    dashboard: ['ins-dashboard', 'Insurance Dashboard', 'Where every enquiry stands, what needs attention and what is selling.'],
    enquiries: ['ins-enquiries', 'Insurance Enquiries', 'Every enquiry from the website and the desk. Open one to quote, record a payment, issue the policy or message the customer.'],
    quotes: ['ins-quotations', 'Quotations', 'The latest quotation on each enquiry, and which ones are about to expire unpaid.'],
    payments: ['ins-payments', 'Payments', 'Payments received, and quotations still waiting to be paid.'],
    policies: ['ins-policies', 'Policies', 'Issue the policy for paid enquiries, and find any policy already issued.'],
    messages: ['ins-messages', 'Messages', 'Conversations with customers by email, WhatsApp and SMS.'],
    plans: ['ins-plans', 'Insurers & Plans', 'The plans the desk quotes from and the website lists. Hide a plan to take it off the website at once.'],
  };
  /* Menu item name (after "ins-") → screen key. */
  const FROM_MENU = { dashboard: 'dashboard', enquiries: 'enquiries', quotations: 'quotes', payments: 'payments', policies: 'policies', messages: 'messages', plans: 'plans' };
  const deskOpen = () => { const sec = document.getElementById('section-b2c-insurance'); return !!(sec && sec.classList.contains('active')); };
  /* Keep the sidebar, page title and the desk heading on the screen shown, also
     when the desk moves itself (Record payment → Payments, and so on). */
  function syncChrome() {
    const [item, title, sub] = SCREENS[S.tab] || SCREENS.dashboard;
    const t = document.getElementById('insDeskTitle'); if (t) t.textContent = title;
    const st = document.getElementById('insDeskSub'); if (st) st.textContent = sub;
    const c = counts || {};
    const unread = list.filter(e => e.lastMsg && e.lastMsg.kind === 'message_in' && e.status !== 'Cancelled').length;
    [['enquiries', c.new], ['policies', c.paid], ['messages', unread]].forEach(([k, n]) => {
      const b = document.querySelector(`[data-ins-badge="${k}"]`);
      if (b) { b.hidden = !n; b.textContent = n || ''; }
    });
    if (!deskOpen()) return;
    document.querySelectorAll('.nav-item[data-section^="ins-"]').forEach(l => l.classList.toggle('active', l.dataset.section === item));
    const pt = document.getElementById('pageTitle');
    if (pt && typeof sectionTitles !== 'undefined' && sectionTitles[item]) pt.textContent = sectionTitles[item];
    try { localStorage.setItem('admin_nav_section', item); } catch (e) { /* storage off */ }
  }
  /* Open another screen of the desk, optionally with an enquiry status filter. */
  function go(tab, status) {
    S.tab = tab; S.view = 'list'; S.errors = {}; S.payFor = null; S.planForm = null;
    /* Alerts carry the server's status code (NEW), the KPI cards the label (New). */
    if (tab === 'enquiries') S.filter = STATUS[status] || status || 'all';
    if (tab === 'dashboard') loadDash();
    if (tab === 'plans') loadPlans();
    render();
    window.scrollTo({ top: 0 });
  }

  async function load() {
    S.loading = true; S.loadError = ''; render();
    try {
      const [page, c, may] = await Promise.all([api('get', '/enquiries', null, { params: { page_size: 100 } }), api('get', '/counts'),
        typeof adminCan === 'function' ? adminCan('b2c.insurance.manage').catch(() => false) : Promise.resolve(true)]);
      list = page.items.map(adapt); counts = c; S.canManage = !!may;
    } catch (err) { S.loadError = apiError(err); }
    S.loading = false; render();
    if (!S.loadError) { if (S.tab === 'dashboard') loadDash(); loadPlans(); }
  }
  async function loadDash() {
    S.dashErr = '';
    try { S.dash = await api('get', '/dashboard', null, { params: { days: S.days } }); } catch (err) { S.dashErr = apiError(err); }
    if (S.tab === 'dashboard') render();
  }
  async function loadPlans() {
    S.plansErr = '';
    try { S.plans = await api('get', '/plans'); usePlans(S.plans); } catch (err) { S.plansErr = apiError(err); }
    if (S.tab === 'plans') render();
  }
  /* The desk quotes from the active catalogue plans; the built-in list stays if there are none. */
  function usePlans(rows) {
    const out = {};
    rows.filter(p => p.is_active).forEach(p => {
      const ins = out[p.insurer] || (out[p.insurer] = { code: (INSURERS[p.insurer] && INSURERS[p.insurer].code) || p.code.split('-')[0].toUpperCase(), plans: [] });
      ins.plans.push([p.name, p.sum_insured_usd, Math.round(+p.base_price + 5 * +p.per_day_price)]);
    });
    if (Object.keys(out).length) INSURERS = out;
  }
  async function refreshCounts() { try { counts = await api('get', '/counts'); } catch (e) { /* keep the old figures */ } }
  async function openDetail(id, view = 'detail') {
    S.tab = 'enquiries'; S.view = view; S.sel = id; S.cancelling = false; S.errors = {};
    if (!details.has(id)) { render(); await fetchDetail(id); }
    render();
  }
  async function fetchDetail(id) {
    try { store(await api('get', `/enquiries/${id}`)); } catch (err) { toast(apiError(err)); }
  }
  /* Keep the queue row and the cached detail in step with what the server returned. */
  function store(r) {
    const d = adaptDetail(r);
    details.set(d.id, d);
    const i = list.findIndex(x => x.id === d.id);
    if (i >= 0) list[i] = adapt(r); else list.unshift(adapt(r));
    return d;
  }
  async function act(promise, okMsg) {
    if (S.busy) return null;
    S.busy = true; render();
    try { const r = await promise; const d = store(r); await refreshCounts(); if (okMsg) toast(typeof okMsg === 'function' ? okMsg(d) : okMsg); return d; }
    catch (err) { toast(apiError(err)); return null; }
    finally { S.busy = false; render(); }
  }

  const cur = () => details.get(S.sel) || list.find(e => e.id === S.sel);
  function toast(msg) {
    document.querySelectorAll('.ains-toast').forEach(n => n.remove());
    const t = document.createElement('div'); t.className = 'ains-toast'; t.setAttribute('role', 'status'); t.textContent = msg;
    document.body.appendChild(t); setTimeout(() => t.remove(), msg.length > 70 ? 6500 : 3600);
  }
  const badge = st => `<span class="ains-badge ${STATUS_TONE[st] || 't-slate'}">${esc(st)}</span>`;
  const wait = `<div class="ains-card ains-empty">Loading…</div>`;

  /* ---------- render ---------- */
  function render(focus) {
    if (!host) return;
    syncChrome();
    let body;
    const failed = msg => `<div class="ains-card ains-empty">${esc(msg)}<div style="margin-top:12px"><button type="button" class="ains-btn" data-a="reload">Try again</button></div></div>`;
    if (S.loading && !list.length) body = wait;
    else if (S.loadError) body = failed(S.loadError);
    else if (S.tab === 'dashboard') body = S.dashErr ? failed(S.dashErr) : vDashboard();
    else if (S.tab === 'enquiries') body = S.view === 'detail' ? vDetail() : S.view === 'quote' ? vQuote() : S.view === 'new' ? vNew() : vList();
    else if (S.tab === 'quotes') body = vQuotes();
    else if (S.tab === 'payments') body = vPayments();
    else if (S.tab === 'policies') body = vPolicies();
    else if (S.tab === 'plans') body = S.plansErr ? failed(S.plansErr) : vPlans();
    else body = vMessages();
    host.innerHTML = `<div class="ains${S.canManage ? '' : ' ains--ro'}"${S.busy ? ' aria-busy="true"' : ''}>
      ${S.canManage ? '' : '<p class="ains-ro-note" role="note">You have view-only access to Travel Insurance. Quoting, payments, issuing, cancelling, messaging and editing plans need the <code>b2c.insurance.manage</code> permission.</p>'}
      <div class="ains-bar">${S.tab === 'dashboard' ? `<label class="ains-note" style="display:flex;align-items:center;gap:8px">Period<select data-a="days" class="ains-select">${[[7, 'Last 7 days'], [30, 'Last 30 days'], [90, 'Last 90 days'], [0, 'All time']].map(([v, l]) => `<option value="${v}" ${S.days === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>` : ''}
        <span style="margin-left:auto;display:flex;gap:8px;align-items:center"><button type="button" class="ains-btn ains-btn--sm" data-a="reload" title="Reload from the server">↻ Refresh</button>
        ${S.tab === 'plans' ? '<button type="button" class="ains-btn ains-btn--primary" data-a="plannew">+ New plan</button>' : '<button type="button" class="ains-btn ains-btn--primary" data-a="new">+ New enquiry</button>'}</span></div>
      ${body}</div>`;
    if (focus) { const el = host.querySelector(focus); if (el) el.focus(); }
  }

  /* ---------- Dashboard ---------- */
  const bars = (rows, tone) => {
    const max = Math.max(1, ...rows.map(r => r.count));
    return rows.length ? `<ul class="ains-bars">${rows.map(r => `<li><span>${esc(r.name)}</span><i style="--w:${Math.max(4, Math.round(r.count / max * 100))}%;--c:${r.tone || tone}"></i><b>${r.count}${r.amount && +r.amount ? ` · ${inr(r.amount)}` : ''}</b></li>`).join('')}</ul>`
      : '<div class="ains-empty">Nothing in this period yet.</div>';
  };
  function vDashboard() {
    const d = S.dash;
    if (!d) return wait;
    const c = d.counts;
    const per = d.period_days ? `Last ${d.period_days} days` : 'All time';
    const kpis = [
      ['Enquiries', d.enquiries_in_period, per, 'var(--a-blue)', 'enquiries', ''],
      ['New, not quoted', c.new, 'Reply within 2 hours', 'var(--a-blue)', 'enquiries', 'New'],
      ['Quoted, awaiting payment', c.quoted, `${inr(d.quoted_amount)} quoted`, 'var(--a-amber)', 'quotes', ''],
      ['Paid, policy pending', c.paid, 'Issue within 24 hours', 'var(--coral)', 'policies', ''],
      ['Policies issued', d.policies_issued, per, 'var(--a-green)', 'policies', ''],
      ['Premium collected', inr(d.premium_collected), per, 'var(--a-green)', 'payments', ''],
      ['Trips starting in 7 days', d.starting_soon, 'Insured, issued policies', 'var(--text-muted)', 'policies', ''],
      ['Cancelled', c.cancelled, 'All time', 'var(--a-red)', 'enquiries', 'Cancelled'],
    ];
    const screen = { quotations: 'quotes' };
    const status = [['New', c.new, 'var(--a-blue)'], ['Quoted', c.quoted, 'var(--a-amber)'], ['Paid', c.paid, 'var(--coral)'], ['Issued', c.issued, 'var(--a-green)'], ['Cancelled', c.cancelled, 'var(--a-red)']]
      .map(([name, count, tone]) => ({ name, count, tone }));
    const recent = d.recent.map(adapt);
    return `<div class="ains-kpis ains-kpis--4">${kpis.map(([l, v, s, col, tab, f]) => `<button type="button" class="ains-kpi" style="--tone:${col}" data-a="go" data-v="${tab}" data-f="${f}"><span>${l}</span><b>${esc(v)}</b><small>${esc(s)}</small></button>`).join('')}</div>
      <div class="ains-split">
        <div class="ains-card"><div class="ains-card__head"><h3>Needs attention</h3></div>
          ${d.alerts.length ? `<ul class="ains-alerts">${d.alerts.map(a => `<li><button type="button" data-a="go" data-v="${screen[a.screen] || a.screen}" data-f="${esc(a.status || '')}"><b>${a.count}</b><span>${esc(a.text.replace(/^\d+ /, ''))}</span><em>Open →</em></button></li>`).join('')}</ul>`
            : '<div class="ains-empty">Nothing needs attention right now.</div>'}</div>
        <div class="ains-card"><div class="ains-card__head"><h3>Enquiries by status</h3><span class="ains-note">Now</span></div><div class="ains-card__body">${bars(status)}</div></div>
      </div>
      <div class="ains-grid3">
        <div class="ains-card"><div class="ains-card__head"><h3>Where enquiries come from</h3><span class="ains-note">${per}</span></div><div class="ains-card__body">${bars(d.by_source, 'var(--a-blue)')}</div></div>
        <div class="ains-card"><div class="ains-card__head"><h3>Top destinations</h3><span class="ains-note">${per}</span></div><div class="ains-card__body">${bars(d.top_destinations, 'var(--coral)')}</div></div>
        <div class="ains-card"><div class="ains-card__head"><h3>Top insurers</h3><span class="ains-note">Paid · ${per.toLowerCase()}</span></div><div class="ains-card__body">${bars(d.top_insurers, 'var(--a-green)')}</div></div>
      </div>
      <div class="ains-card"><div class="ains-card__head"><h3>Recent enquiries</h3><button type="button" class="ains-btn ains-btn--sm" data-a="go" data-v="enquiries" data-f="">View all</button></div>
        <div class="ains-scroll"><table><thead><tr><th>Enquiry</th><th>Customer</th><th>Destination</th><th>Travel dates</th><th>Source</th><th>Amount</th><th>Status</th><th>Received</th></tr></thead><tbody>
        ${recent.map(e => `<tr class="is-click" data-a="open" data-v="${e.id}" tabindex="0"><td class="ains-id">${esc(e.ref)}</td><td><b>${esc(e.name)}</b><small>${esc(e.phone)}</small></td><td>${esc(e.dest)}</td><td>${range(e.start, e.end)}</td><td>${esc(e.source)}</td><td><b>${inr(e.amount)}</b></td><td>${badge(e.status)}</td><td>${fWhen(e.received)}</td></tr>`).join('')
          || '<tr><td colspan="8"><div class="ains-empty">No insurance enquiries yet.</div></td></tr>'}
        </tbody></table></div></div>`;
  }

  /* ---------- Insurers & Plans ---------- */
  const usd = n => '$' + Number(n).toLocaleString('en-IN');
  const sw = (p, field, on, label) => `<button type="button" class="ains-switch" role="switch" aria-checked="${on}" aria-label="${esc(label)}" data-a="plantoggle" data-v="${p.id}" data-f="${field}"${S.busy || !S.canManage ? ' disabled' : ''}></button>`;
  function vPlans() {
    if (!S.plans) return wait;
    const groups = {};
    S.plans.forEach(p => { (groups[p.insurer] = groups[p.insurer] || []).push(p); });
    return `${S.planForm ? vPlanForm() : ''}
      <div class="ains-inscards">${Object.entries(groups).map(([n, ps]) => `<div class="ains-card ains-card__body"><b>${esc(n)}</b>
        <small>${ps.length} plan${ps.length === 1 ? '' : 's'} · ${ps.filter(p => p.is_active && p.on_website).length} on the website</small>
        <small>${ps.reduce((a, p) => a + p.sold, 0)} sold</small></div>`).join('')}</div>
      <div class="ains-card"><div class="ains-card__head"><h3>Plans</h3><span class="ains-note">Price per traveller: fixed part + per travel day, before the destination factor the website adds.</span></div>
        <div class="ains-scroll"><table class="ains-plans"><thead><tr><th>Plan</th><th>Insurer</th><th>Medical cover</th><th>Price per traveller</th><th>7-day trip</th><th>Sold</th><th>On website</th><th>Active</th><th></th></tr></thead><tbody>
        ${S.plans.map(p => `<tr${p.is_active ? '' : ' class="is-off"'}><td><b>${esc(p.name)}</b>${p.tag ? ` <span class="ains-badge t-amber">${esc(p.tag)}</span>` : ''}${p.student_only ? ' <span class="ains-badge t-blue">Students</span>' : ''}<small>${esc((p.perks || []).join(' · ') || p.code)}</small></td>
          <td>${esc(p.insurer)}</td><td>${usd(p.sum_insured_usd)}</td><td>${inr(p.base_price)} + ${inr(p.per_day_price)}/day</td><td><b>${inr(+p.base_price + 7 * +p.per_day_price)}</b></td><td>${p.sold}</td>
          <td>${sw(p, 'on_website', p.on_website, `Show ${p.name} on the website`)}</td><td>${sw(p, 'is_active', p.is_active, `${p.name} offered`)}</td>
          <td>${S.canManage ? `<button type="button" class="ains-btn ains-btn--sm" data-a="planedit" data-v="${p.id}">Edit</button>` : ''}</td></tr>`).join('')
          || '<tr><td colspan="9"><div class="ains-empty">No plans yet. Add the first one with + New plan.</div></td></tr>'}
        </tbody></table></div></div>
      <p class="ains-note" style="margin:0">A plan shows on the website only when it is both Active and On website. Switching a plan off never changes a quotation or policy already made.</p>`;
  }
  function vPlanForm() {
    const f = S.planForm, er = S.errors;
    const inp = (k, l, attrs = '') => `<label class="ains-in">${l}<input data-p="${k}" value="${esc(f[k])}" ${attrs} ${er[k] ? 'aria-invalid="true"' : ''}>${er[k] ? `<em>${esc(er[k])}</em>` : ''}</label>`;
    const insurers = [...new Set((S.plans || []).map(p => p.insurer))];
    return `<form class="ains-card ains-card__body" id="ainsPlan" novalidate style="display:flex;flex-direction:column;gap:14px">
      <h3 style="margin:0;font-size:17px;color:var(--text-primary)">${f.id ? `Edit ${esc(f.name)}` : 'New plan'}</h3>
      <div class="ains-form">
        ${inp('insurer', 'Insurer', 'list="ainsInsurers" placeholder="e.g. Tata AIG"')}<datalist id="ainsInsurers">${insurers.map(n => `<option value="${esc(n)}">`).join('')}</datalist>
        ${inp('name', 'Plan name', 'placeholder="e.g. Travel Guard Essential"')}
        ${f.id ? `<label class="ains-in">Code<input value="${esc(f.code)}" readonly></label>` : inp('code', 'Code (website id)', 'placeholder="e.g. tata-ess"')}
        ${inp('sum_insured_usd', 'Medical cover (US$)', 'type="number" min="1"')}${inp('base_price', 'Fixed price per traveller (₹)', 'type="number" min="0"')}${inp('per_day_price', 'Price per travel day (₹)', 'type="number" min="0"')}
        ${inp('tag', 'Ribbon (optional)', 'placeholder="e.g. RECOMMENDED"')}${inp('sort_order', 'Display order', 'type="number" min="0"')}
        <label class="ains-in">Shown to<select data-p="student_only"><option value="0" ${f.student_only ? '' : 'selected'}>Everyone</option><option value="1" ${f.student_only ? 'selected' : ''}>Students only</option></select></label>
        <label class="ains-in ains-span3">Selling points (one per line, up to 6)<textarea rows="3" data-p="perks">${esc(f.perks)}</textarea></label>
        <label class="ains-in ains-span3">More benefits (one per line, "Label: value")<textarea rows="4" data-p="benefits" ${er.benefits ? 'aria-invalid="true"' : ''}>${esc(f.benefits)}</textarea>${er.benefits ? `<em>${esc(er.benefits)}</em>` : ''}</label>
      </div>
      <div class="ains-chips" style="align-items:center"><label><input type="checkbox" data-p="is_active" ${f.is_active ? 'checked' : ''}> Active (the desk can quote it)</label><label><input type="checkbox" data-p="on_website" ${f.on_website ? 'checked' : ''}> On the website</label></div>
      ${er.form ? `<p class="ains-note" style="color:var(--a-red);margin:0" role="alert">${esc(er.form)}</p>` : ''}
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button type="submit" class="ains-btn ains-btn--primary"${S.busy ? ' disabled' : ''}>${f.id ? 'Save plan' : 'Add plan'}</button><button type="button" class="ains-btn" data-a="plancancel">Cancel</button></div>
    </form>`;
  }
  function planDraft(p) {
    return p ? { id: p.id, code: p.code, insurer: p.insurer, name: p.name, sum_insured_usd: p.sum_insured_usd, base_price: +p.base_price, per_day_price: +p.per_day_price,
      tag: p.tag || '', sort_order: p.sort_order, student_only: p.student_only, perks: (p.perks || []).join('\n'),
      benefits: Object.entries(p.benefits || {}).map(([k, v]) => `${k}: ${v}`).join('\n'), is_active: p.is_active, on_website: p.on_website }
      : { id: null, code: '', insurer: '', name: '', sum_insured_usd: 100000, base_price: 400, per_day_price: 60, tag: '', sort_order: ((S.plans || []).length + 1) * 10,
        student_only: false, perks: '', benefits: '', is_active: true, on_website: true };
  }
  async function savePlan() {
    const f = S.planForm; S.errors = {};
    if (f.insurer.trim().length < 2) S.errors.insurer = 'Enter the insurer';
    if (f.name.trim().length < 2) S.errors.name = 'Enter the plan name';
    if (!f.id && !/^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$/.test(f.code.trim().toLowerCase())) S.errors.code = 'Lower-case letters, digits and dashes, e.g. tata-ess';
    if (!(+f.sum_insured_usd > 0)) S.errors.sum_insured_usd = 'Enter the cover';
    if (!(+f.base_price >= 0) || f.base_price === '') S.errors.base_price = 'Enter 0 or more';
    if (!(+f.per_day_price >= 0) || f.per_day_price === '') S.errors.per_day_price = 'Enter 0 or more';
    const benefits = {};
    String(f.benefits).split('\n').map(l => l.trim()).filter(Boolean).forEach(l => {
      const i = l.indexOf(':'); if (i < 1) S.errors.benefits = `Write "${l}" as Label: value`; else benefits[l.slice(0, i).trim()] = l.slice(i + 1).trim();
    });
    if (Object.keys(S.errors).length) { render('#ainsPlan [aria-invalid="true"]'); return; }
    const body = { insurer: f.insurer.trim(), name: f.name.trim(), sum_insured_usd: +f.sum_insured_usd, base_price: +f.base_price, per_day_price: +f.per_day_price,
      tag: f.tag.trim() || null, sort_order: +f.sort_order || 0, student_only: !!f.student_only,
      perks: String(f.perks).split('\n').map(l => l.trim()).filter(Boolean), benefits, is_active: !!f.is_active, on_website: !!f.on_website };
    if (!f.id) body.code = f.code.trim().toLowerCase();
    if (await planCall(f.id ? api('patch', `/plans/${f.id}`, body) : api('post', '/plans', body), p => `${p.insurer} ${p.name} ${f.id ? 'saved' : 'added'}.`)) S.planForm = null;
    render();
  }
  async function planCall(promise, okMsg) {
    if (S.busy) return null;
    S.busy = true; render();
    try { const p = await promise; await loadPlans(); toast(okMsg(p)); return p; }
    catch (err) { const m = apiError(err); if (S.planForm) S.errors.form = m; toast(m); return null; }
    finally { S.busy = false; render(); }
  }

  function vList() {
    const c = counts || {};
    const order = ['all', 'New', 'Quoted', 'Paid', 'Issued', 'Cancelled'];
    const byStatus = { all: c.total ?? list.length, New: c.new, Quoted: c.quoted, Paid: c.paid, Issued: c.issued, Cancelled: c.cancelled };
    const q = S.q.toLowerCase();
    const rows = list.filter(e => (S.filter === 'all' || e.status === S.filter) && (!q || [e.ref, e.bookingRef, e.name, e.phone, e.email, e.dest, e.policyNo].join(' ').toLowerCase().includes(q)));
    return `<div class="ains-card"><div class="ains-card__head"><h3>Enquiries</h3>
        ${order.map(f => `<button type="button" class="ains-pill" data-a="filter" data-v="${f}" aria-pressed="${S.filter === f}">${f === 'all' ? 'All' : f} · ${byStatus[f] ?? 0}</button>`).join('')}
        <label><span style="position:absolute;left:-9999px">Search enquiries</span><input class="ains-search" id="ainsQ" type="search" value="${esc(S.q)}" placeholder="Search name, phone, enquiry or policy"></label></div>
        <div class="ains-scroll"><table><thead><tr><th>Enquiry</th><th>Customer</th><th>Destination</th><th>Travel dates</th><th>Pax</th><th>Source</th><th>Amount</th><th>Status</th><th>Received</th></tr></thead><tbody>
        ${rows.map(e => `<tr class="is-click" data-a="open" data-v="${e.id}" tabindex="0"><td class="ains-id">${esc(e.ref)}</td><td><b>${esc(e.name)}</b><small>${esc(e.phone)}</small></td><td>${esc(e.dest)}</td><td>${range(e.start, e.end)}</td><td>${e.pax}</td><td>${esc(e.source)}</td><td><b>${inr(e.amount)}</b></td><td>${badge(e.status)}</td><td>${fWhen(e.received)}</td></tr>`).join('')
          || `<tr><td colspan="9"><div class="ains-empty">${list.length ? 'No enquiries match. Clear the search or pick another status.' : 'No insurance enquiries yet. Website purchases and enquiries you create appear here.'}</div></td></tr>`}
        </tbody></table></div>${(c.total || 0) > list.length ? `<div class="ains-note" style="padding:10px 16px">Showing the newest ${list.length} of ${c.total}.</div>` : ''}</div>`;
  }

  function vDetail() {
    const e = details.get(S.sel);
    if (!e) return wait;
    const can = { quote: ['New', 'Quoted'].includes(e.status), pay: e.status === 'Quoted', issue: e.status === 'Paid', cancel: e.status !== 'Cancelled' };
    const dis = S.busy ? ' disabled' : '';
    return `<div class="ains-head"><button type="button" class="ains-btn ains-btn--sm" data-a="back">← All enquiries</button>
        <h3 style="margin:0;font-size:20px;color:var(--coral)">${esc(e.ref)}</h3>${badge(e.status)}
        <span class="ains-note">Received ${fWhen(e.received)} via ${esc(e.source)} · Assigned to ${esc(e.assigned)}${e.bookingRef ? ` · Booking ${esc(e.bookingRef)}` : ''}</span>
        <div class="ains-actions">
          ${can.quote ? `<button type="button" class="ains-btn ains-btn--primary" data-a="quote"${dis}>${e.quote ? 'Revise quotation' : 'Create quotation'}</button>` : ''}
          ${can.pay ? `<button type="button" class="ains-btn" data-a="markpaid"${dis}>Record payment</button>` : ''}
          ${can.issue ? `<button type="button" class="ains-btn ains-btn--primary" data-a="topolicy"${dis}>Upload policy</button>` : ''}
          ${e.status === 'Issued' ? `<button type="button" class="ains-btn" data-a="dl" data-v="${e.id}">Policy PDF</button>` : ''}
          <button type="button" class="ains-btn" data-a="chat">Message customer</button>
          ${can.cancel && !S.cancelling ? `<button type="button" class="ains-btn ains-btn--danger" data-a="cancel"${dis}>${e.status === 'Issued' ? 'Cancel policy' : 'Cancel'}</button>` : ''}
        </div></div>
      ${S.cancelling ? `<form class="ains-card ains-card__body" id="ainsCancel" style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap" novalidate>
          <label class="ains-in" style="flex:1 1 320px">Reason for cancelling ${esc(e.ref)}<input id="ainsCancelReason" placeholder="e.g. Customer postponed the trip" ${S.errors.reason ? 'aria-invalid="true"' : ''}>${S.errors.reason ? `<em>${esc(S.errors.reason)}</em>` : ''}</label>
          <button type="submit" class="ains-btn ains-btn--danger"${dis}>Confirm cancellation</button><button type="button" class="ains-btn" data-a="nocancel">Keep it</button></form>` : ''}
      ${e.status === 'Cancelled' && e.cancelReason ? `<div class="ains-card ains-card__body ains-note" style="color:var(--a-red)">Cancelled: ${esc(e.cancelReason)}</div>` : ''}
      <div class="ains-grid3">
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Customer</h4><div style="font-size:16px;font-weight:800;color:var(--text-primary);margin-bottom:6px">${esc(e.name)}</div>
          <div class="ains-kv"><span>Mobile</span><b>${esc(e.phone)}</b></div><div class="ains-kv"><span>Email</span><b>${esc(e.email)}</b></div><div class="ains-kv"><span>City</span><b>${esc(e.city)}</b></div>
          ${e.note ? `<div class="ains-note" style="margin-top:8px">“${esc(e.note)}”</div>` : ''}</div>
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Trip</h4>
          <div class="ains-kv"><span>Destination</span><b>${esc(e.dest)}</b></div><div class="ains-kv"><span>Dates</span><b>${fDate(pd(e.start))} – ${fDate(pd(e.end))}</b></div>
          <div class="ains-kv"><span>Travellers</span><b>${e.pax}</b></div><div class="ains-kv"><span>Plan</span><b>${e.insurer ? esc(e.insurer + ' · ' + e.plan) : 'Not chosen'}</b></div><div class="ains-kv"><span>Medical cover</span><b>${esc(e.cover || '—')}</b></div></div>
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Payment &amp; policy</h4>
          <div class="ains-kv"><span>Amount</span><b>${inr(e.amount)}</b></div><div class="ains-kv"><span>Payment</span><b>${esc(e.payment.state)}${e.payment.method ? ' · ' + esc(e.payment.method) : ''}</b></div>
          <div class="ains-kv"><span>Reference</span><b>${esc(e.payment.txn || '—')}</b></div><div class="ains-kv"><span>Policy no.</span><b>${esc(e.policyNo || 'Not issued yet')}</b></div>
          ${e.quote && e.quote.validUntil ? `<div class="ains-kv"><span>Quote valid until</span><b>${fDate(pd(e.quote.validUntil))}</b></div>` : ''}</div>
      </div>
      <div class="ains-split">
        <div class="ains-card"><div class="ains-card__head"><h3>Travellers</h3></div>${e.travellers.length ? `<div class="ains-scroll"><table><thead><tr><th>Name</th><th>Date of birth</th><th>Passport</th><th>Nominee</th></tr></thead><tbody>
          ${e.travellers.map(t => `<tr><td><b>${esc(t.name)}</b>${t.ped ? '<small>Pre-existing condition</small>' : ''}</td><td>${esc(t.dob)}</td><td>${esc(t.passport)}</td><td>${esc(t.nominee)}</td></tr>`).join('')}</tbody></table></div>`
          : `<div class="ains-empty">Traveller details not collected yet. Ask the customer for each traveller's name, date of birth and passport.</div>`}</div>
        <div class="ains-card ains-card__body"><h4 class="ains-h4">Activity</h4><ol class="ains-tl">${[...e.timeline].reverse().map(x => `<li><i class="${x.tone}"></i><div><b>${esc(x.t)}</b><small>${fWhen(x.w)}${x.by ? ' · ' + esc(x.by) : ''}</small></div></li>`).join('')}</ol></div>
      </div>
      <form class="ains-card ains-card__body" id="ainsNotes" style="display:flex;flex-direction:column;gap:8px"><label class="ains-in">Internal notes (never shown to the customer)<textarea rows="2" id="ainsNotesTxt">${esc(e.adminNotes)}</textarea></label><div><button type="submit" class="ains-btn ains-btn--sm"${dis}>Save notes</button></div></form>`;
  }

  function quoteCalc(d) {
    const net = Math.max(0, (+d.premium || 0) - (+d.discount || 0));
    return { gst: Math.round(net * 0.18 * 100) / 100, total: Math.round(net * 1.18 * 100) / 100 };
  }
  function vQuote() {
    const e = details.get(S.sel);
    const d = S.draft;
    if (!e || !d) return wait;
    const ins = INSURERS[d.insurer];
    const c = quoteCalc(d);
    return `<div class="ains-head"><button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${e.id}">← ${esc(e.ref)}</button><h3 style="margin:0;font-size:18px;color:var(--text-primary)">Quotation for ${esc(e.name)}</h3>
      <span class="ains-note">${esc(e.dest)} · ${range(e.start, e.end)} · ${e.pax} traveller${e.pax === 1 ? '' : 's'}</span></div>
      <div class="ains-split">
        <form class="ains-card ains-card__body" id="ainsQuote" style="flex:999 1 460px;display:flex;flex-direction:column;gap:14px" novalidate>
          <div><h4 class="ains-h4">Insurer</h4><div class="ains-chips">${Object.keys(INSURERS).map(n => `<button type="button" class="ains-pill" data-a="qins" data-v="${esc(n)}" aria-pressed="${d.insurer === n}">${esc(n)}</button>`).join('')}</div></div>
          <div class="ains-form">
            <label class="ains-in ains-span2">Plan<select data-q="plan">${ins.plans.map(([p, cov]) => `<option value="${esc(p)}" ${p === d.plan ? 'selected' : ''}>${esc(p)} · $${cov.toLocaleString('en-IN')} cover</option>`).join('')}</select></label>
            <label class="ains-in">Valid until<input type="date" data-q="validUntil" value="${d.validUntil}" min="${isoD(today())}"></label>
            <label class="ains-in">Premium, all travellers (₹)<input type="number" min="1" data-q="premium" value="${d.premium}" ${S.errors.premium ? 'aria-invalid="true"' : ''}>${S.errors.premium ? `<em>${esc(S.errors.premium)}</em>` : ''}</label>
            <label class="ains-in">Discount (₹)<input type="number" min="0" data-q="discount" value="${d.discount}" ${S.errors.discount ? 'aria-invalid="true"' : ''}>${S.errors.discount ? `<em>${esc(S.errors.discount)}</em>` : ''}</label>
            <label class="ains-in">GST 18%<input id="ainsGst" value="${inr(c.gst)}" readonly></label>
            <label class="ains-in ains-span3">Note to customer<textarea rows="3" data-q="note">${esc(d.note)}</textarea></label>
          </div>
          <div class="ains-chips" style="align-items:center"><span class="ains-h4" style="margin:0">Send by</span>
            <label><input type="checkbox" data-q="byEmail" ${d.byEmail ? 'checked' : ''}> Email</label><label><input type="checkbox" data-q="byWa" ${d.byWa ? 'checked' : ''}> WhatsApp <span class="ains-note">(not connected)</span></label><label><input type="checkbox" data-q="bySms" ${d.bySms ? 'checked' : ''}> SMS <span class="ains-note">(not connected)</span></label></div>
          ${S.errors.send ? `<p class="ains-note" style="color:var(--a-red);margin:0" role="alert">${esc(S.errors.send)}</p>` : ''}
          <div style="display:flex;gap:8px;flex-wrap:wrap"><button type="submit" class="ains-btn ains-btn--primary"${S.busy ? ' disabled' : ''}>${S.busy ? 'Sending…' : 'Send quotation'}</button><button type="button" class="ains-btn" data-a="open" data-v="${e.id}">Cancel</button></div>
        </form>
        <section class="ains-card ains-card__body" style="flex:1 1 300px;max-width:400px" aria-label="Customer preview"><h4 class="ains-h4">What the customer receives</h4>
          <div class="ains-preview" id="ainsPrev">${previewHtml(e, d)}</div></section>
      </div>`;
  }
  function previewHtml(e, d) {
    const c = quoteCalc(d);
    return `<div>Hi ${esc(first(e.name))}, here is your travel insurance quote for ${esc(e.dest)}.</div>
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
          <label class="ains-in">Destination<select data-n="dest">${DESTS.map(d => `<option ${d === f.dest ? 'selected' : ''}>${d}</option>`).join('')}</select></label>
          ${fld('start', 'Start date', `type="date" min="${isoD(today())}"`)}${fld('end', 'End date', `type="date" min="${f.start || isoD(today())}"`)}
          ${fld('pax', 'Travellers', 'type="number" min="1" max="9"')}
          <label class="ains-in">Source<select data-n="source">${[['phone', 'Phone'], ['walk_in', 'Walk-in'], ['whatsapp', 'WhatsApp'], ['email', 'Email']].map(([v, l]) => `<option value="${v}" ${v === f.source ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
          ${fld('city', 'City', 'placeholder="e.g. Hyderabad"')}
          <label class="ains-in ains-span3">Notes<textarea rows="2" data-n="notes" placeholder="Visa needs, ages, pre-existing conditions">${esc(f.notes)}</textarea></label>
        </div>
        ${er.form ? `<p class="ains-note" style="color:var(--a-red);margin:0" role="alert">${esc(er.form)}</p>` : ''}
        <div style="display:flex;gap:8px;flex-wrap:wrap"><button type="submit" class="ains-btn ains-btn--primary"${S.busy ? ' disabled' : ''}>Create enquiry</button><button type="submit" class="ains-btn" data-then="quote"${S.busy ? ' disabled' : ''}>Create and quote now</button></div>
      </form>`;
  }

  function vQuotes() {
    const rows = list.filter(e => e.quote);
    const day0 = today();
    return `<div class="ains-card"><div class="ains-card__head"><h3>Quotations</h3><span class="ains-note">Latest quote per enquiry</span></div>
      <div class="ains-scroll"><table><thead><tr><th>Enquiry</th><th>Customer</th><th>Insurer · plan</th><th>Total</th><th>Sent</th><th>Valid until</th><th>Status</th><th></th></tr></thead><tbody>
      ${rows.map(e => {
        const left = e.quote.validUntil ? Math.round((pd(e.quote.validUntil) - day0) / 86400000) : 99;
        const st = e.status === 'Quoted' ? (left < 0 ? 'Expired' : left <= 2 ? `Expires in ${left} day${left === 1 ? '' : 's'}` : 'Awaiting payment') : e.status;
        const tone = e.status === 'Quoted' ? (left < 0 ? 't-slate' : left <= 2 ? 't-red' : 't-amber') : STATUS_TONE[e.status];
        return `<tr><td class="ains-id">${esc(e.ref)}</td><td><b>${esc(e.name)}</b><small>${esc(e.phone)}</small></td><td>${esc(e.insurer)} · ${esc(e.plan)}</td><td><b>${inr(e.amount)}</b></td><td>${fWhen(e.quote.sent)}</td><td>${e.quote.validUntil ? fDate(pd(e.quote.validUntil)) : '—'}</td><td><span class="ains-badge ${tone}">${esc(st)}</span></td>
          <td>${e.status === 'Quoted' ? `<button type="button" class="ains-btn ains-btn--sm" data-a="remind" data-v="${e.id}">Send reminder</button> ` : ''}<button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${e.id}">Open</button></td></tr>`;
      }).join('') || `<tr><td colspan="8"><div class="ains-empty">No quotations yet.</div></td></tr>`}</tbody></table></div></div>`;
  }

  function vPayments() {
    const now = new Date();
    const inMonth = w => { const d = new Date(w); return d.getMonth() === now.getMonth() && d.getFullYear() === now.getFullYear(); };
    const rows = list.filter(e => e.payment.state === 'Paid').sort((a, b) => new Date(b.payment.date) - new Date(a.payment.date));
    const month = rows.filter(e => inMonth(e.payment.date));
    const pend = list.filter(e => e.status === 'Quoted');
    const payFor = list.find(x => x.id === S.payFor && x.status === 'Quoted');
    return `${payFor ? vPayForm(payFor) : ''}<div class="ains-kpis" style="grid-template-columns:repeat(3,minmax(0,1fr))">
        <div class="ains-kpi" style="--tone:var(--a-green)"><span>Collected this month</span><b>${inr(month.reduce((a, e) => a + (e.amount || 0), 0))}</b><small>${month.length} payment${month.length === 1 ? '' : 's'}</small></div>
        <div class="ains-kpi" style="--tone:var(--a-amber)"><span>Awaiting payment</span><b>${pend.length}</b><small>${inr(pend.reduce((a, e) => a + (e.amount || 0), 0))} quoted</small></div>
        <div class="ains-kpi" style="--tone:var(--text-muted)"><span>Cancelled</span><b>${counts ? counts.cancelled : 0}</b><small>Enquiries and policies</small></div></div>
      <div class="ains-card"><div class="ains-card__head"><h3>Payments</h3></div><div class="ains-scroll"><table><thead><tr><th>Reference</th><th>Enquiry</th><th>Customer</th><th>Method</th><th>Amount</th><th>Date</th><th>Status</th><th></th></tr></thead><tbody>
      ${[...pend.map(e => `<tr><td>—</td><td class="ains-id">${esc(e.ref)}</td><td>${esc(e.name)}</td><td>Quote sent</td><td><b>${inr(e.amount)}</b></td><td>${fWhen(e.quote && e.quote.sent)}</td><td><span class="ains-badge t-amber">Awaiting payment</span></td>
          <td><button type="button" class="ains-btn ains-btn--sm" data-a="remind" data-v="${e.id}">Remind</button> <button type="button" class="ains-btn ains-btn--sm" data-a="markpaid" data-v="${e.id}">Record payment</button></td></tr>`),
        ...rows.map(e => `<tr><td><b>${esc(e.payment.txn)}</b></td><td class="ains-id">${esc(e.ref)}</td><td>${esc(e.name)}</td><td>${esc(e.payment.method)}</td><td><b>${inr(e.amount)}</b></td><td>${fWhen(e.payment.date)}</td><td><span class="ains-badge ${e.status === 'Cancelled' ? 't-red' : 't-green'}">${e.status === 'Cancelled' ? 'Paid · cancelled' : 'Paid'}</span></td>
          <td><button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${e.id}">Open</button></td></tr>`)].join('')
        || `<tr><td colspan="8"><div class="ains-empty">No payments yet.</div></td></tr>`}
      </tbody></table></div></div>`;
  }

  function vPayForm(e) {
    return `<form class="ains-card ains-card__body" id="ainsPay" style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap" novalidate>
      <div class="ains-note" style="flex-basis:100%">${esc(e.ref)} · ${esc(e.name)} · ${inr(e.amount)} quoted. Record the payment the customer made.</div>
      <label class="ains-in">Method<select id="ainsPayMethod">${['upi', 'card', 'netbanking', 'bank_transfer', 'payment_link', 'cash'].map(m => `<option value="${m}">${METHODS[m]}</option>`).join('')}</select></label>
      <label class="ains-in" style="flex:1 1 220px">Transaction / UTR reference<input id="ainsPayRef" placeholder="e.g. UTR 4421 7781 0093" ${S.errors.payref ? 'aria-invalid="true"' : ''}>${S.errors.payref ? `<em>${esc(S.errors.payref)}</em>` : ''}</label>
      <button type="submit" class="ains-btn ains-btn--primary"${S.busy ? ' disabled' : ''}>Mark paid</button><button type="button" class="ains-btn" data-a="nopay">Cancel</button></form>`;
  }

  function vPolicies() {
    const pending = list.filter(e => e.status === 'Paid');
    const e = pending.find(x => x.id === S.sel) || pending[0];
    const all = list.filter(x => x.policyNo);
    const day0 = today();
    const pstat = p => p.status === 'Cancelled' ? ['Cancelled', 't-red'] : pd(p.end) < day0 ? ['Expired', 't-slate'] : pd(p.start) > day0 ? ['Upcoming', 't-blue'] : ['Active', 't-green'];
    const sug = e ? `${INSURERS[e.insurer]?.code || 'POL'}/TRV/${day0.getFullYear()}/` : '';
    return `${e && S.canManage ? `<div class="ains-card"><div class="ains-card__head"><h3>Issue policy</h3>
        ${pending.length > 1 ? `<label class="ains-note">Paid, waiting <select data-a="pickpend" style="margin-left:6px;padding:6px 8px;border-radius:8px;border:1px solid var(--border-color);background:var(--card-bg);color:var(--text-primary)">${pending.map(x => `<option value="${x.id}" ${x.id === e.id ? 'selected' : ''}>${esc(x.ref)} · ${esc(x.name)}</option>`).join('')}</select></label>` : ''}</div>
        <form class="ains-card__body" id="ainsIssue" data-id="${e.id}" style="display:flex;flex-direction:column;gap:14px" novalidate>
          <div class="ains-note">${esc(e.ref)} · ${esc(e.name)} · ${esc(e.insurer)} ${esc(e.plan)} · Paid ${inr(e.amount)} ${fWhen(e.payment.date)}. Upload the policy the insurer sent.</div>
          <div class="ains-form">
            <label class="ains-drop${S.issueFile ? ' is-done' : ''}"><b>Policy PDF</b>${S.issueFile ? esc(S.issueFile.name) + ' ✓' : 'Choose a PDF'}<input type="file" accept="application/pdf" data-doc="pdf"></label>
            <label class="ains-in ains-span2">Policy number (as printed on the PDF)<input id="ainsPolNo" value="${esc(S.issueNo || sug)}" ${S.errors.pol ? 'aria-invalid="true"' : ''}>${S.errors.pol ? `<em>${esc(S.errors.pol)}</em>` : ''}</label>
          </div>
          ${S.errors.doc ? `<p class="ains-note" style="color:var(--a-red);margin:0" role="alert">${esc(S.errors.doc)}</p>` : ''}
          <div><button type="submit" class="ains-btn ains-btn--primary"${S.busy ? ' disabled' : ''}>${S.busy ? 'Uploading…' : 'Mark issued'}</button></div>
        </form></div>` : `<div class="ains-card ains-empty">Every paid enquiry has its policy. Nothing waiting.</div>`}
      <div class="ains-card"><div class="ains-card__head"><h3>All policies</h3></div><div class="ains-scroll"><table><thead><tr><th>Policy no.</th><th>Customer</th><th>Insurer · plan</th><th>Cover</th><th>Validity</th><th>Premium</th><th>Status</th><th></th></tr></thead><tbody>
      ${all.map(p => { const [st, tn] = pstat(p); return `<tr><td><b>${esc(p.policyNo)}</b></td><td>${esc(p.name)}</td><td>${esc(p.insurer)} · ${esc(p.plan)}</td><td>${esc(p.cover || '—')}</td><td>${range(p.start, p.end)}</td><td><b>${inr(p.amount)}</b></td><td><span class="ains-badge ${tn}">${st}</span></td><td>${p.status === 'Issued' ? `<button type="button" class="ains-btn ains-btn--sm" data-a="dl" data-v="${p.id}">Download</button> ` : ''}<button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${p.id}">Open</button></td></tr>`; }).join('')
        || `<tr><td colspan="8"><div class="ains-empty">No policies issued yet.</div></td></tr>`}
      </tbody></table></div></div>`;
  }

  function vMessages() {
    const threads = list.filter(e => e.msgCount || e.id === S.thread)
      .sort((a, b) => new Date(b.lastMsg ? b.lastMsg.created_at : b.received) - new Date(a.lastMsg ? a.lastMsg.created_at : a.received));
    const row = threads.find(x => x.id === S.thread) || threads[0];
    if (!row) return `<div class="ains-card ains-empty">No conversations yet. Open an enquiry and choose Message customer.</div>`;
    if (S.thread !== row.id) { S.thread = row.id; }
    const e = details.get(row.id);
    if (!e) { fetchDetail(row.id).then(() => render()); }
    const fn = first(row.name);
    const tpl = [['Payment reminder', `Hi ${fn}, a reminder that your travel insurance quote for ${row.dest} is waiting. Pay with the link we sent to keep this price.`],
      ['Documents needed', `Hi ${fn}, please share a clear photo of each traveller's passport front page so we can issue the policy.`],
      ['Policy issued', `Hi ${fn}, your policy ${row.policyNo || ''} is issued. The PDF and emergency card are in your email.`],
      ['How to claim', 'To claim, call the insurer helpline on your emergency card first, keep every bill, and upload them when the insurer asks. We can help at every step.']];
    return `<div class="ains-inbox">
      <div class="ains-card ains-threads" role="list">${threads.map(x => { const last = x.lastMsg; return `<button type="button" class="ains-thread" role="listitem" data-a="thread" data-v="${x.id}" aria-current="${x.id === row.id}"><span style="display:flex;justify-content:space-between;gap:8px"><b>${esc(x.name)}</b><span class="ains-note">${last ? fWhen(last.created_at).replace(/^.*?, /, '') : ''}</span></span><small>${esc(x.ref)} · ${last ? (last.kind === 'message_out' ? 'You: ' : '') + esc(last.body) : 'New conversation'}</small></button>`; }).join('')}</div>
      <div class="ains-card ains-chat"><div class="ains-card__head"><h3>${esc(row.name)} <span class="ains-note" style="font-weight:500">${esc(row.ref)} · ${esc(row.dest)} · ${range(row.start, row.end)}</span></h3><button type="button" class="ains-btn ains-btn--sm" data-a="open" data-v="${row.id}">Open enquiry</button></div>
        <div class="ains-msgs" id="ainsMsgs">${!e ? '<div class="ains-note">Loading…</div>' : e.messages.length ? e.messages.map(m => `<div class="ains-msg ${m.out ? 'out' : 'in'}">${esc(m.text)}<small>${m.out ? esc(m.by || 'Desk') : esc(fn)} · ${fWhen(m.w)} · ${esc(m.ch)}</small></div>`).join('') : '<div class="ains-note">No messages yet. Pick a template or write the first one.</div>'}</div>
        <div class="ains-compose"><div class="ains-chips"><span class="ains-h4" style="margin:0;align-self:center">Templates</span>${tpl.map(([l, t]) => `<button type="button" class="ains-pill" data-a="tpl" data-v="${esc(t)}">${l}</button>`).join('')}</div>
          <form id="ainsSend" style="flex-wrap:wrap"><label style="flex:1;display:flex;min-width:200px"><span style="position:absolute;left:-9999px">Reply</span><input id="ainsReply" placeholder="Write a message…" autocomplete="off"></label>
            <label class="ains-note" style="display:flex;align-items:center;gap:6px">Via<select id="ainsCh" style="padding:8px;border-radius:8px;border:1px solid var(--border-color);background:var(--card-bg);color:var(--text-primary)"><option value="email">Email</option><option value="whatsapp">WhatsApp (not connected)</option><option value="sms">SMS (not connected)</option></select></label>
            <label class="ains-note" style="display:flex;align-items:center;gap:6px"><input type="checkbox" id="ainsIn"> Customer's reply</label>
            <button class="ains-btn ains-btn--primary"${S.busy ? ' disabled' : ''}>Log message</button></form>
          <div class="ains-note">Messages are saved on the enquiry. Sending by email, WhatsApp or SMS starts once those services are connected.</div></div></div>
    </div>`;
  }

  /* ---------- actions ---------- */
  function startQuote(e) {
    const ins = e.insurer && INSURERS[e.insurer] ? e.insurer : INSURERS['ICICI Lombard'] ? 'ICICI Lombard' : Object.keys(INSURERS)[0];
    const pl = INSURERS[ins].plans;
    const p = pl.find(x => x[0] === e.plan) || (e.dest === 'United States' || e.dest === 'Canada' ? [...pl].sort((a, b) => b[1] - a[1])[0] : pl[0]);
    const days = Math.max(1, Math.round((pd(e.end) - pd(e.start)) / 86400000) + 1);
    const last = e.quotes && e.quotes.length ? e.quotes[e.quotes.length - 1] : null;
    S.draft = {
      insurer: ins, plan: p[0],
      premium: last ? Math.round(+last.premium) : Math.round(p[2] * e.pax * Math.max(1, days / 5) * (e.dest === 'United States' ? 2.1 : 1)),
      discount: last ? Math.round(+last.discount) : 0, validUntil: isoD(addDays(today(), 7)),
      byEmail: true, byWa: e.source === 'WhatsApp', bySms: false,
      note: last && last.note ? last.note : e.dest === 'United States' ? 'For the US we recommend at least $2,50,000 medical cover because hospital costs are very high.' : e.dest === 'Schengen countries' ? 'This plan meets the Schengen visa rule of €30,000 medical cover in every member country.' : '',
    };
    S.errors = {}; S.tab = 'enquiries'; S.view = 'quote'; S.sel = e.id; render();
  }
  function remind(e) {
    const body = `Hi ${first(e.name)}, a reminder that your travel insurance quote for ${e.dest} (${inr(e.amount)}) is still waiting${e.quote && e.quote.validUntil ? ` and holds until ${fDate(pd(e.quote.validUntil))}` : ''}. Reply to this email and we will share the payment details.`;
    act(api('post', `/enquiries/${e.id}/messages`, { body, channel: 'email' }), d => `Reminder for ${e.name}: ${sentNote(d)}`);
  }
  async function download(id) {
    const e = details.get(id) || list.find(x => x.id === id);
    if (!e) return;
    /* The insurer's uploaded PDF when there is one, otherwise the policy summary the server generates. */
    try {
      const blob = await api('get', `/enquiries/${id}/policy-pdf`, null, { responseType: 'blob' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a'); a.href = url; a.download = `${(e.policyNo || e.ref).replace(/\//g, '-')}.pdf`;
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (err) { toast(apiError(err)); }
  }

  function onClick(ev) {
    const b = ev.target.closest('[data-a]'); if (!b || !host.contains(b) || b.tagName === 'SELECT') return;
    const a = b.dataset.a, v = b.dataset.v, id = v ? +v : null;
    if (!S.canManage && WRITE_ACTIONS.has(a)) return;
    const row = id ? list.find(x => x.id === id) : cur();
    if (a === 'go') go(v, b.dataset.f || '');
    else if (a === 'plannew') { S.planForm = planDraft(null); S.errors = {}; render('[data-p="insurer"]'); }
    else if (a === 'planedit') { S.planForm = planDraft((S.plans || []).find(p => p.id === id)); S.errors = {}; render('[data-p="name"]'); window.scrollTo({ top: 0 }); }
    else if (a === 'plancancel') { S.planForm = null; S.errors = {}; render(); }
    else if (a === 'plantoggle') {
      const p = (S.plans || []).find(x => x.id === id); const field = b.dataset.f;
      if (p) planCall(api('patch', `/plans/${id}`, { [field]: !p[field] }), r => field === 'on_website'
        ? `${r.name} is ${r.on_website ? 'now shown on' : 'hidden from'} the website${r.on_website && !r.is_active ? ' once it is active again' : ''}.`
        : `${r.name} is ${r.is_active ? 'active again' : 'switched off: the desk cannot quote it and the website hides it'}.`);
    }
    else if (a === 'reload') { details.clear(); load(); }
    else if (a === 'filter') { S.filter = v; render(`[data-a="filter"][data-v="${v}"]`); }
    else if (a === 'open') openDetail(id);
    else if (a === 'back') { S.view = 'list'; S.cancelling = false; render(); }
    else if (a === 'new') { S.tab = 'enquiries'; S.view = 'new'; S.errors = {}; S.newForm = { name: '', phone: '', email: '', dest: 'Thailand', start: isoD(addDays(today(), 10)), end: isoD(addDays(today(), 15)), pax: 1, source: 'phone', city: '', notes: '' }; render('[data-n="name"]'); }
    else if (a === 'quote') { const e = details.get(S.sel); if (e) startQuote(e); }
    else if (a === 'qins') { const p = INSURERS[v].plans[0]; S.draft.insurer = v; S.draft.plan = p[0]; render(); }
    else if (a === 'markpaid') { S.payFor = row ? row.id : S.sel; S.errors = {}; S.tab = 'payments'; S.view = 'list'; render('#ainsPayRef'); }
    else if (a === 'nopay') { S.payFor = null; render(); }
    else if (a === 'topolicy') { S.tab = 'policies'; S.issueFile = null; S.issueNo = ''; S.errors = {}; render(); }
    else if (a === 'chat') { S.tab = 'messages'; S.thread = S.sel; render('#ainsReply'); }
    else if (a === 'cancel') { S.cancelling = true; S.errors = {}; render('#ainsCancelReason'); }
    else if (a === 'nocancel') { S.cancelling = false; render(); }
    else if (a === 'remind' && row) remind(row);
    else if (a === 'dl') download(id);
    else if (a === 'thread') { S.thread = id; render(`[data-a="thread"][data-v="${v}"]`); }
    else if (a === 'tpl') { const i = host.querySelector('#ainsReply'); i.value = v; i.focus(); }
  }
  function onInput(ev) {
    const t = ev.target;
    if (t.id === 'ainsQ') { S.q = t.value; const pos = t.selectionStart; render('#ainsQ'); const n = host.querySelector('#ainsQ'); n.setSelectionRange(pos, pos); return; }
    if (t.dataset.q && S.draft) {
      const k = t.dataset.q; S.draft[k] = t.type === 'checkbox' ? t.checked : t.value;
      const c = quoteCalc(S.draft); const g = host.querySelector('#ainsGst'); if (g) g.value = inr(c.gst);
      const pv = host.querySelector('#ainsPrev'); if (pv) pv.innerHTML = previewHtml(details.get(S.sel), S.draft);
    }
    if (t.dataset.n && S.newForm) S.newForm[t.dataset.n] = t.value;
    if (t.dataset.p && S.planForm) S.planForm[t.dataset.p] = t.type === 'checkbox' ? t.checked : t.dataset.p === 'student_only' ? t.value === '1' : t.value;
    if (t.id === 'ainsPolNo') S.issueNo = t.value;
  }
  function onChange(ev) {
    const t = ev.target;
    if (t.dataset.a === 'days') { S.days = +t.value; S.dash = null; render(); loadDash(); return; }
    if (t.dataset.p && S.planForm) { onInput(ev); return; }
    if (t.dataset.a === 'pickpend') { S.sel = +t.value; S.errors = {}; S.issueFile = null; S.issueNo = ''; render(); return; }
    if (t.dataset.q === 'plan' && S.draft) { S.draft.plan = t.value; const pv = host.querySelector('#ainsPrev'); if (pv) pv.innerHTML = previewHtml(details.get(S.sel), S.draft); }
    if (t.dataset.doc && t.files[0]) {
      const f = t.files[0];
      S.errors = {};
      if (f.type !== 'application/pdf') S.errors.doc = 'The policy must be a PDF.';
      else S.issueFile = f;
      render();
    }
  }
  async function onSubmit(ev) {
    ev.preventDefault();
    const f = ev.target;
    if (!S.canManage && WRITE_FORMS.has(f.id)) return;
    if (f.id === 'ainsPlan') { await savePlan(); return; }
    if (f.id === 'ainsQuote') {
      const d = S.draft; S.errors = {};
      if (!(+d.premium > 0)) S.errors.premium = 'Enter the premium';
      if (+d.discount < 0 || +d.discount > +d.premium) S.errors.discount = 'Discount must be between 0 and the premium';
      if (!d.byEmail && !d.byWa && !d.bySms) S.errors.send = 'Pick at least one way to send it';
      if (Object.keys(S.errors).length) { render(); return; }
      const cover = INSURERS[d.insurer].plans.find(x => x[0] === d.plan)[1];
      const channels = [d.byEmail && 'email', d.byWa && 'whatsapp', d.bySms && 'sms'].filter(Boolean);
      const done = await act(api('post', `/enquiries/${S.sel}/quotes`, {
        insurer: d.insurer, plan_name: d.plan, sum_insured: '$' + cover.toLocaleString('en-IN'),
        premium: +d.premium, discount: +d.discount || 0, valid_until: d.validUntil || null, note: d.note || null, channels,
      }), e => `Quotation of ${inr(e.amount)} saved for ${e.name}. ${sentNote(e)}`);
      if (done) { S.view = 'detail'; S.draft = null; render(); }
    } else if (f.id === 'ainsNew') {
      const n = S.newForm; S.errors = {};
      if (n.name.trim().split(/\s+/).length < 2) S.errors.name = 'Enter first and last name';
      if (!/^\+?\d{8,15}$/.test(n.phone.replace(/[\s-]/g, ''))) S.errors.phone = 'Enter a valid mobile number';
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(n.email.trim())) S.errors.email = 'Enter a valid email';
      if (!n.start || !n.end || pd(n.end) < pd(n.start)) S.errors.end = 'End date must be on or after the start date';
      if (!(+n.pax >= 1 && +n.pax <= 9)) S.errors.pax = '1 to 9 travellers';
      if (Object.keys(S.errors).length) { render('[aria-invalid="true"]'); return; }
      const then = ev.submitter && ev.submitter.dataset.then;
      const d = await act(api('post', '/enquiries', {
        customer_name: n.name.trim(), email: n.email.trim(), mobile: n.phone.trim(), city: n.city.trim() || null,
        destination: n.dest, start_date: n.start, end_date: n.end, number_of_travellers: +n.pax, source: n.source,
        customer_note: n.notes.trim() || null,
      }), e => `${e.ref} created for ${e.name}.`);
      if (!d) return;
      S.sel = d.id;
      if (then === 'quote') startQuote(d); else { S.view = 'detail'; render(); }
    } else if (f.id === 'ainsPay') {
      const ref = host.querySelector('#ainsPayRef').value.trim(); S.errors = {};
      if (ref.length < 3) { S.errors.payref = 'Enter the transaction or UTR reference'; render('#ainsPayRef'); return; }
      const id = S.payFor;
      const d = await act(api('post', `/enquiries/${id}/payment`, { method: host.querySelector('#ainsPayMethod').value, reference: ref }),
        e => `${e.ref} marked paid. Upload the policy next.`);
      if (d) { S.payFor = null; S.sel = d.id; render(); }
    } else if (f.id === 'ainsIssue') {
      const id = +f.dataset.id;
      const no = host.querySelector('#ainsPolNo').value.trim(); S.errors = {};
      if (!S.issueFile) S.errors.doc = 'Attach the policy PDF from the insurer first.';
      if (no.length < 8) S.errors.pol = 'Enter the policy number printed on the PDF';
      if (Object.keys(S.errors).length) { render(); return; }
      const fd = new FormData(); fd.append('policy_number', no); fd.append('file', S.issueFile);
      const d = await act(api('post', `/enquiries/${id}/issue`, fd), e => `Policy ${e.policyNo} issued for ${e.name}. ${sentNote(e)}`);
      if (d) { S.issueFile = null; S.issueNo = ''; openDetail(d.id); }
    } else if (f.id === 'ainsCancel') {
      const reason = host.querySelector('#ainsCancelReason').value.trim(); S.errors = {};
      if (reason.length < 3) { S.errors.reason = 'Give a short reason'; render('#ainsCancelReason'); return; }
      const d = await act(api('post', `/enquiries/${S.sel}/cancel`, { reason }), e => `${e.ref} cancelled.`);
      if (d) { S.cancelling = false; render(); }
    } else if (f.id === 'ainsNotes') {
      await act(api('patch', `/enquiries/${S.sel}`, { admin_notes: host.querySelector('#ainsNotesTxt').value }), 'Notes saved.');
    } else if (f.id === 'ainsSend') {
      const i = host.querySelector('#ainsReply'); const txt = i.value.trim(); if (!txt) { i.focus(); return; }
      const d = await act(api('post', `/enquiries/${S.thread}/messages`, {
        body: txt, channel: host.querySelector('#ainsCh').value, direction: host.querySelector('#ainsIn').checked ? 'in' : 'out',
      }), e => host.querySelector('#ainsIn').checked ? 'Customer reply logged.' : sentNote(e) || 'Message logged.');
      if (d) { const m = host.querySelector('#ainsMsgs'); if (m) m.scrollTop = m.scrollHeight; const r = host.querySelector('#ainsReply'); if (r) r.focus(); }
    }
  }

  /* Called by admin.js for each Travel Insurance menu item with its screen
     (dashboard, enquiries, quotations, payments, policies, messages, plans). */
  window.initB2CInsurance = function (screen) {
    host = document.getElementById('insDeskBody');
    if (!host) return;
    S.tab = FROM_MENU[screen] || 'dashboard';
    S.view = 'list'; S.errors = {}; S.payFor = null; S.planForm = null; S.cancelling = false;
    if (S.tab === 'enquiries') S.filter = 'all';
    if (!wired) {
      host.addEventListener('click', onClick);
      host.addEventListener('keydown', ev => { if (ev.key === 'Enter' && ev.target.matches('tr[data-a="open"]')) onClick(ev); });
      host.addEventListener('input', onInput);
      host.addEventListener('change', onChange);
      host.addEventListener('submit', onSubmit);
      wired = true;
    }
    details.clear();
    load();
  };

  /* Opening the portal straight at #b2c-insurance runs admin.js's first
     navigation before this file has loaded, so its call to initB2CInsurance
     fails. If the section is already the active one by now, start it here. */
  const section = document.getElementById('section-b2c-insurance');
  if (section && section.classList.contains('active') && !host) {
    let last = '';
    try { last = localStorage.getItem('admin_nav_section') || ''; } catch (e) { /* storage off */ }
    window.initB2CInsurance(last.startsWith('ins-') ? last.slice(4) : 'dashboard');
  }
})();
