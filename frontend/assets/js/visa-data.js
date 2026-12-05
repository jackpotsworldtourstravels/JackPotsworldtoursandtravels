/* Visa Service — the one data-access layer (customer pages + Admin Portal)
   ============================================================================
   Visa is a MANUAL enquiry service: customers send their details and
   documents, the visa desk reviews them by hand. There is no government or
   third-party visa API, and nothing here ever calls one.

   Everything the customer pages (visa.js) and the Admin Portal
   (admin-visa.js) show comes through `VisaService` below, backed by the API in
   backend/app/routers/visa.py:
     public  /api/visa/catalogue · /api/visa/enquiries · /api/visa/track(/upload)
     admin   /api/admin/visa/...   (b2c.visa.view to read, b2c.visa.manage to change)

   Enquiries, their files and every admin change are stored in the database.
   Catalogue values (durations, fees, processing times, document lists) are
   INDICATIVE content the visa desk maintains in the Admin Portal.

   Exposes window.VisaService. No dependencies (uses fetch). */
(function () {
  'use strict';

  /* Same rule as app.js/admin.js: same-origin, except the static file-server
     ports used in local dev, which talk to the backend on 8000. */
  const API_BASE = (['localhost', '127.0.0.1'].includes(location.hostname)
    && ['5500', '5501', '8420'].includes(location.port)) ? 'http://127.0.0.1:8000' : '';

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

  /* ------------------------------------------------------------ transport */
  let adminMode = false;
  const adminHeaders = () => (adminMode && typeof authHeaders === 'function' ? authHeaders() : {});

  function errorText(body, status) {
    const d = body && body.detail;
    if (typeof d === 'string') return d;
    if (Array.isArray(d) && d.length) return d.map(x => String(x.msg || x).replace(/^Value error, /, '')).join(' ');
    if (status === 401) return 'Your session has expired. Please sign in again.';
    if (status === 403) return 'You do not have permission for this.';
    if (status === 413) return 'That file is too large.';
    if (status === 429) return 'Too many attempts. Please wait a minute and try again.';
    return 'Something went wrong (' + status + '). Please try again.';
  }

  async function call(method, path, body, opts) {
    opts = opts || {};
    const headers = Object.assign({}, adminHeaders());
    let payload;
    if (body instanceof FormData) payload = body;
    else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
    const res = await fetch(API_BASE + path, { method: method, headers: headers, body: payload, credentials: 'same-origin' });
    if (opts.blob && res.ok) return res.blob();
    let data = null;
    try { data = await res.json(); } catch (e) { /* empty or non-JSON body */ }
    if (!res.ok) { const err = new Error(errorText(data, res.status)); err.status = res.status; throw err; }
    return data;
  }
  const enc = encodeURIComponent;

  /* ------------------------------------------------------------ catalogue
     Fetched once per page and shared by every read; admin writes refresh it. */
  let catalogue = null;
  const loadCatalogue = () => {
    if (!catalogue) {
      catalogue = call('GET', adminMode ? '/api/admin/visa/catalogue' : '/api/visa/catalogue')
        .catch(err => { catalogue = null; throw err; });
    }
    return catalogue;
  };
  const refreshCatalogue = () => { catalogue = null; return loadCatalogue(); };
  let docNames = {};
  const remember = cat => { cat.documents.forEach(d => { docNames[d.code] = d.name; }); return cat; };
  const clone = v => JSON.parse(JSON.stringify(v));

  const VisaService = {
    MODE: 'api',
    STATUSES: STATUSES,
    statusOf(code) { return STATUSES.find(s => s.code === code) || { code: code, label: code, tone: 'slate', hint: '' }; },
    docName(code) { return docNames[code] || code; },
    /** The Admin Portal calls this once: admin endpoints, hidden catalogue rows included. */
    useAdmin() { adminMode = true; catalogue = null; },

    /* ---------- catalogue reads (customer + admin) ---------- */
    async listDestinations(opts) {
      const cat = remember(await loadCatalogue());
      let list = cat.destinations.slice();
      if (!(opts && opts.includeInactive)) list = list.filter(d => d.active);
      return clone(list.sort((a, b) => a.order - b.order));
    },
    async getDestination(slug) {
      const cat = remember(await loadCatalogue());
      const d = cat.destinations.find(x => x.slug === slug);
      return d ? clone(d) : null;
    },
    async listVisaTypes(destSlug, opts) {
      const cat = remember(await loadCatalogue());
      let list = cat.types.slice();
      if (destSlug) list = list.filter(t => t.dest === destSlug);
      if (!(opts && opts.includeInactive)) list = list.filter(t => t.active);
      return clone(list);
    },
    async getVisaType(id) {
      const cat = await loadCatalogue();
      const t = cat.types.find(x => x.id === id);
      return t ? clone(t) : null;
    },
    async listDocuments() { return clone(remember(await loadCatalogue()).documents); },
    /** The upload slots for one visa type: enabled requirements merged with the document kind. */
    async requirementsFor(typeId) {
      const cat = remember(await loadCatalogue());
      const t = cat.types.find(x => x.id === typeId);
      if (!t) return [];
      return t.requirements.filter(r => r.enabled !== false).map(r => {
        const d = cat.documents.find(x => x.code === r.doc) || { name: r.doc, help: '', formats: ['pdf'], maxMB: 5 };
        return Object.assign({}, d, { code: r.doc, mandatory: !!r.mandatory });
      });
    },

    /* ---------- customer ---------- */
    /** payload = the form's JSON; files = { docCode: File }. Stored with the files. */
    async submitEnquiry(payload, files) {
      const fd = new FormData();
      fd.append('payload', JSON.stringify(payload));
      Object.keys(files || {}).forEach(code => { fd.append('file_docs', code); fd.append('files', files[code], files[code].name); });
      const res = await call('POST', '/api/visa/enquiries', fd);
      return Object.assign({}, res, { payload: clone(payload) });
    },
    trackEnquiry(reference, email) { return call('POST', '/api/visa/track', { reference: reference, email: email }); },
    uploadRequested(reference, email, docCode, file) {
      const fd = new FormData();
      fd.append('reference', reference); fd.append('email', email); fd.append('doc', docCode); fd.append('file', file, file.name);
      return call('POST', '/api/visa/track/upload', fd);
    },

    /** "Talk to an expert": country = catalogue slug or 'other'. */
    requestCallback(country, fullName, mobile) {
      return call('POST', '/api/visa/callbacks', { country: country, full_name: fullName, mobile: mobile });
    },

    /* ---------- admin: Visa Support (call-back requests) ---------- */
    listCallbacks() { return call('GET', '/api/admin/visa/callbacks'); },
    getCallback(ref) { return call('GET', '/api/admin/visa/callbacks/' + enc(ref)); },
    /** patch = { status?, note?, assign?: true, admin_id? } */
    updateCallback(ref, patch) { return call('PATCH', '/api/admin/visa/callbacks/' + enc(ref), patch); },

    /* ---------- admin: enquiries ---------- */
    listEnquiries() { return call('GET', '/api/admin/visa/enquiries'); },
    getEnquiry(ref) { return call('GET', '/api/admin/visa/enquiries/' + enc(ref)).catch(e => { if (e.status === 404) return null; throw e; }); },
    listStaff() { return call('GET', '/api/admin/visa/staff'); },
    updateStatus(ref, status, note, notify) {
      return call('POST', '/api/admin/visa/enquiries/' + enc(ref) + '/status', { status: status, note: note || '', notify: !!notify });
    },
    addNote(ref, text) { return call('POST', '/api/admin/visa/enquiries/' + enc(ref) + '/notes', { text: text }); },
    requestDocuments(ref, codes, message, notify) {
      return call('POST', '/api/admin/visa/enquiries/' + enc(ref) + '/request-documents', { docs: codes, message: message || '', notify: notify !== false });
    },
    setDocumentState(ref, code, state, reason, notify) {
      return call('POST', '/api/admin/visa/enquiries/' + enc(ref) + '/documents/' + enc(code) + '/state',
        { state: state, reason: reason || '', notify: notify !== false });
    },
    documentFile(ref, code) { return call('GET', '/api/admin/visa/enquiries/' + enc(ref) + '/documents/' + enc(code) + '/file', undefined, { blob: true }); },
    assign(ref, adminId) { return call('POST', '/api/admin/visa/enquiries/' + enc(ref) + '/assign', { admin_id: adminId || null }); },
    updateEnquiry(ref, patch, reason) {
      return call('PATCH', '/api/admin/visa/enquiries/' + enc(ref), {
        visa_type: patch.visa_type, travellers: patch.travellers, arrival: patch.arrival, departure: patch.departure,
        full_name: patch.applicant.full_name, email: patch.applicant.email, mobile: patch.applicant.mobile,
        purpose: (patch.travel && patch.travel.purpose) || '', reason: reason,
      });
    },

    /* ---------- admin: catalogue ---------- */
    async saveDestination(d, isNew) {
      const out = isNew ? await call('POST', '/api/admin/visa/destinations', d)
        : await call('PATCH', '/api/admin/visa/destinations/' + enc(d.slug), (() => { const p = Object.assign({}, d); delete p.slug; return p; })());
      await refreshCatalogue(); return out;
    },
    async uploadDestinationPhoto(slug, file) {
      const fd = new FormData(); fd.append('file', file, file.name);
      const out = await call('POST', '/api/admin/visa/destinations/' + enc(slug) + '/photo', fd);
      await refreshCatalogue(); return out;
    },
    async removeDestinationPhoto(slug) {
      const out = await call('DELETE', '/api/admin/visa/destinations/' + enc(slug) + '/photo');
      await refreshCatalogue(); return out;
    },
    async saveVisaType(t, isNew) {
      let out;
      if (isNew) out = await call('POST', '/api/admin/visa/types', t);
      else {
        const p = Object.assign({}, t); delete p.id; delete p.dest;
        if ('price' in p && p.price == null) { delete p.price; p.clear_price = true; }
        out = await call('PATCH', '/api/admin/visa/types/' + enc(t.id), p);
      }
      await refreshCatalogue(); return out;
    },
    async saveRequirements(typeId, requirements) {
      const out = await call('PUT', '/api/admin/visa/types/' + enc(typeId) + '/requirements', { requirements: requirements });
      await refreshCatalogue(); return out;
    },
    async saveDocument(doc, isNew) {
      const body = { name: doc.name, help: doc.help, formats: doc.formats, maxMB: doc.maxMB };
      const out = isNew ? await call('POST', '/api/admin/visa/document-kinds', body)
        : await call('PUT', '/api/admin/visa/document-kinds/' + enc(doc.code), body);
      await refreshCatalogue(); return out;
    },
  };

  window.VisaService = VisaService;
})();
