'use strict';
/* Super Admin Portal — Admin Management.
   Create / Edit / Suspend / Activate / Reset Password / Delete, against
   /api/super-admin/admins (app/routers/super_admin.py).

   Destructive actions use confirmDialog() (components/confirm-dialog.js)
   rather than the native confirm(): it's the same .modal-overlay markup the
   rest of the portal uses, and unlike a native dialog it stays operable
   under automation, so these paths can actually be walked in a browser
   test instead of only via the API. */

let saAdminsPage = 1;
let saAdminsSearch = '';
let saAdminsRole = '';
/* Cached by id so Edit can prefill from the row already on screen rather
   than re-fetching a single admin the list just returned. */
const saAdminsById = new Map();

/* This screen owns every staff account the Super Admin creates. Manager joined
   the list with CR-2; it approves submitted booking requests and is
   deliberately NOT an Admin, so the desk that answers a ticket enquiry cannot
   also sign off the booking that came out of it. */
const SA_STAFF_ROLES = {
  admin: {
    label: 'Admin',
    badge: 'role-admin',
    hint: 'Manages merchants, answers ticket enquiries, handles payments and issues tickets. Signs in at /admin/.',
  },
  manager: {
    label: 'Manager',
    badge: 'role-manager',
    hint: 'Reviews submitted booking requests and approves them for ticketing, or returns them to the merchant. Cannot answer enquiries, take payments or issue tickets. Signs in at /manager/.',
  },
};

function saRoleBadge(role) {
  const meta = SA_STAFF_ROLES[role];
  if (!meta) return saEscapeHtml(role || '—');
  return `<span class="badge ${meta.badge}">${saEscapeHtml(meta.label)}</span>`;
}

function saAdminRow(a) {
  const isActive = a.status === 'active';
  return `
    <tr>
      <td class="jp-truncate" title="${saEscapeHtml(a.full_name)}"><strong>${saEscapeHtml(a.full_name)}</strong></td>
      <td class="jp-truncate" title="${saEscapeHtml(a.email)}">${saEscapeHtml(a.email)}</td>
      <td>${saRoleBadge(a.role)}</td>
      <td>${saStatusBadge(a.status)}</td>
      <td>${a.last_login ? fmtDateTime(a.last_login) : 'Never'}</td>
      <td>${saFmtDate(a.created_at)}</td>
      <td>
          <button class="btn btn-ghost btn-sm" data-sa-edit="${a.id}">Edit</button>
          ${a.role === 'admin' ? `<button class="btn btn-ghost btn-sm" data-sa-b2c="${a.id}">B2C Access</button>` : ''}
          <button class="btn ${isActive ? 'btn-danger' : 'btn-navy'} btn-sm"
                  data-sa-status="${a.id}" data-next="${isActive ? 'suspended' : 'active'}">
            ${isActive ? 'Suspend' : 'Activate'}
          </button>
          <button class="btn btn-ghost btn-sm" data-sa-reset="${a.id}">Reset Password</button>
          <button class="btn btn-danger btn-sm" data-sa-delete="${a.id}">Delete</button>
      </td>
    </tr>`;
}

async function loadSaAdmins(page = saAdminsPage) {
  saAdminsPage = page;
  const tbody = document.querySelector('#saAdminsTable tbody');
  saTableError(tbody, 7, 'Loading…');
  try {
    const { data } = await axios.get(`${API_BASE}/api/super-admin/admins`, {
      params: {
        page, page_size: SA_PAGE_SIZE,
        search: saAdminsSearch || undefined,
        role: saAdminsRole || undefined,
      },
      headers: saAuthHeaders(),
    });
    saAdminsById.clear();
    data.items.forEach(a => saAdminsById.set(String(a.id), a));

    tbody.innerHTML = data.items.map(saAdminRow).join('')
      || `<tr><td colspan="7" class="empty-state">${saAdminsSearch || saAdminsRole
            ? 'No staff accounts match that filter.'
            : 'No staff accounts yet — click “+ Add Admin” to create one.'}</td></tr>`;

    saRenderPagination('saAdminsPagination', data.page, data.total_pages, data.total, loadSaAdmins);
    saWireAdminRowActions(tbody);
  } catch (err) {
    saTableError(tbody, 7, saErrorText(err, 'Failed to load staff accounts.'));
  }
}

/* Any mutation changes the Dashboard's admin counts and the permission
   screen's admin picker, so drop them from the loaded set to force a
   refresh next time they're opened. */
function saInvalidateAdminDependentSections() {
  saLoadedSections.delete('dashboard');
  saLoadedSections.delete('roles');
}

function saWireAdminRowActions(tbody) {
  tbody.querySelectorAll('[data-sa-edit]').forEach(btn => {
    btn.addEventListener('click', () => saOpenEditAdmin(btn.dataset.saEdit));
  });

  tbody.querySelectorAll('[data-sa-b2c]').forEach(btn => {
    btn.addEventListener('click', () => saOpenB2cAccess(btn.dataset.saB2c));
  });

  tbody.querySelectorAll('[data-sa-status]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.saStatus;
      const next = btn.dataset.next;
      const admin = saAdminsById.get(id);
      const suspending = next === 'suspended';
      const ok = await confirmDialog({
        title: suspending ? 'Suspend this administrator?' : 'Reactivate this administrator?',
        message: suspending
          ? `${admin?.full_name || 'This admin'} will be signed out immediately and every outstanding token revoked.`
          : `${admin?.full_name || 'This admin'} will be able to sign in again.`,
        confirmText: suspending ? 'Suspend' : 'Activate',
        danger: suspending,
      });
      if (!ok) return;
      try {
        await axios.patch(`${API_BASE}/api/super-admin/admins/${id}/status`, { status: next },
                          { headers: saAuthHeaders() });
        showToast(suspending ? 'Administrator suspended.' : 'Administrator reactivated.');
        saInvalidateAdminDependentSections();
        loadSaAdmins();
      } catch (err) {
        showToast(saErrorText(err, 'Failed to update the administrator.'), true);
      }
    });
  });

  tbody.querySelectorAll('[data-sa-reset]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.saReset;
      const admin = saAdminsById.get(id);
      const ok = await confirmDialog({
        title: 'Reset this password?',
        message: `A new password will be issued for ${admin?.email || 'this admin'} and their existing sessions revoked. It is shown once.`,
        confirmText: 'Reset Password',
        danger: true,
      });
      if (!ok) return;
      try {
        const { data } = await axios.post(`${API_BASE}/api/super-admin/admins/${id}/reset-password`, {},
                                          { headers: saAuthHeaders() });
        saShowCredentials('Password Reset', data);
        loadSaAdmins();
      } catch (err) {
        showToast(saErrorText(err, 'Failed to reset the password.'), true);
      }
    });
  });

  tbody.querySelectorAll('[data-sa-delete]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.saDelete;
      const admin = saAdminsById.get(id);
      const ok = await confirmDialog({
        title: 'Delete this administrator?',
        message: `${admin?.full_name || 'This admin'} will be removed permanently. An admin who has handled requests cannot be deleted — suspend them instead.`,
        confirmText: 'Delete',
        danger: true,
      });
      if (!ok) return;
      try {
        await axios.delete(`${API_BASE}/api/super-admin/admins/${id}`, { headers: saAuthHeaders() });
        showToast('Administrator deleted.');
        saInvalidateAdminDependentSections();
        loadSaAdmins();
      } catch (err) {
        showToast(saErrorText(err, 'Failed to delete the administrator.'), true);
      }
    });
  });
}

/* ---------- Search (debounced) + role filter ---------- */
let saAdminSearchTimer;
document.getElementById('saAdminSearch')?.addEventListener('input', e => {
  clearTimeout(saAdminSearchTimer);
  saAdminSearchTimer = setTimeout(() => {
    saAdminsSearch = e.target.value.trim();
    loadSaAdmins(1);
  }, 300);
});
document.getElementById('saAdminRoleFilter')?.addEventListener('change', e => {
  saAdminsRole = e.target.value;
  loadSaAdmins(1);
});

/* One place that keeps a role <select> and its explanation in step, so the
   Super Admin reads what the role actually grants before creating it rather
   than after. */
function saWireRoleHint(selectId, hintId) {
  const select = document.getElementById(selectId);
  const hint = document.getElementById(hintId);
  if (!select || !hint) return;
  const apply = () => { hint.textContent = SA_STAFF_ROLES[select.value]?.hint || ''; };
  select.addEventListener('change', apply);
  apply();
}
saWireRoleHint('saAddRole', 'saAddRoleHint');
saWireRoleHint('saEditRole', 'saEditRoleHint');

/* ---------- Credentials-shown-once modal ---------- */
const saCredentialsModalOverlay = document.getElementById('saCredentialsModalOverlay');
function saShowCredentials(title, payload) {
  document.getElementById('saCredentialsTitle').textContent = title;
  document.getElementById('saCredentialsEmail').textContent = payload.account.email;
  document.getElementById('saCredentialsPassword').textContent = payload.temporary_password;
  saCredentialsModalOverlay.classList.add('open');
}
document.getElementById('saCredentialsCloseBtn')?.addEventListener('click', () => {
  saCredentialsModalOverlay.classList.remove('open');
  /* Clear the plaintext out of the DOM once it's been acknowledged. */
  document.getElementById('saCredentialsPassword').textContent = '—';
});

/* ---------- Add Admin ---------- */
const saAddAdminModalOverlay = document.getElementById('saAddAdminModalOverlay');
document.getElementById('saAddAdminBtn')?.addEventListener('click', () => {
  document.getElementById('saAddAdminForm').reset();
  document.getElementById('saAddAdminMsg').textContent = '';
  document.getElementById('saAddAdminMsg').className = 'msg';
  saAddAdminModalOverlay.classList.add('open');
});
document.getElementById('saAddAdminCancelBtn')?.addEventListener('click',
  () => saAddAdminModalOverlay.classList.remove('open'));

document.getElementById('saAddAdminForm')?.addEventListener('submit', async e => {
  e.preventDefault();
  const f = e.target.elements;
  const msg = document.getElementById('saAddAdminMsg');
  const fail = text => { msg.className = 'msg error'; msg.textContent = text; };

  if (!f.full_name.value.trim()) return fail('Full Name is required.');
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.value.trim())) return fail('A valid email address is required.');
  /* Blank is meaningful here — the backend generates a strong password and
     returns it once (CreateAdminRequest.password is optional). */
  if (f.password.value && f.password.value.length < 8) return fail('A password, if given, must be at least 8 characters.');

  const role = f.role.value;
  try {
    const { data } = await axios.post(`${API_BASE}/api/super-admin/admins`, {
      full_name: f.full_name.value.trim(),
      email: f.email.value.trim(),
      phone: f.phone.value.trim() || null,
      password: f.password.value || null,
      role,
    }, { headers: saAuthHeaders() });
    saAddAdminModalOverlay.classList.remove('open');
    saShowCredentials(`${SA_STAFF_ROLES[role]?.label || 'Account'} Created`, data);
    saInvalidateAdminDependentSections();
    loadSaAdmins(1);
  } catch (err) {
    fail(saErrorText(err, 'Failed to create the account.'));
  }
});

/* ---------- Edit Admin ---------- */
const saEditAdminModalOverlay = document.getElementById('saEditAdminModalOverlay');
function saOpenEditAdmin(id) {
  const admin = saAdminsById.get(String(id));
  if (!admin) return;
  const f = document.getElementById('saEditAdminForm').elements;
  f.admin_id.value = admin.id;
  f.full_name.value = admin.full_name;
  f.email.value = admin.email;
  f.phone.value = admin.phone || '';
  f.role.value = admin.role in SA_STAFF_ROLES ? admin.role : 'admin';
  f.role.dispatchEvent(new Event('change'));   // refresh the hint under it
  const msg = document.getElementById('saEditAdminMsg');
  msg.textContent = '';
  msg.className = 'msg';
  saEditAdminModalOverlay.classList.add('open');
}
document.getElementById('saEditAdminCancelBtn')?.addEventListener('click',
  () => saEditAdminModalOverlay.classList.remove('open'));

document.getElementById('saEditAdminForm')?.addEventListener('submit', async e => {
  e.preventDefault();
  const f = e.target.elements;
  const msg = document.getElementById('saEditAdminMsg');
  const fail = text => { msg.className = 'msg error'; msg.textContent = text; };

  if (!f.full_name.value.trim()) return fail('Full Name is required.');
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.value.trim())) return fail('A valid email address is required.');

  const current = saAdminsById.get(String(f.admin_id.value));
  const roleChanged = current && current.role !== f.role.value;

  /* A role change rewrites what this person may do and signs them out, so it is
     confirmed separately from an ordinary detail edit rather than slipping
     through on a Save. */
  if (roleChanged) {
    const to = SA_STAFF_ROLES[f.role.value]?.label || f.role.value;
    const ok = await confirmDialog({
      title: `Change this account to ${to}?`,
      message: `${current.full_name} will be signed out immediately and their permissions replaced with the ${to} set. `
             + 'A Manager still reviewing a booking request cannot be changed until those are decided.',
      confirmText: `Change to ${to}`,
      danger: true,
    });
    if (!ok) return;
  }

  try {
    await axios.put(`${API_BASE}/api/super-admin/admins/${f.admin_id.value}`, {
      full_name: f.full_name.value.trim(),
      email: f.email.value.trim(),
      phone: f.phone.value.trim() || null,
      /* Sent only when it actually changed: an unchanged role is `null`, which
         the API reads as "leave it alone". */
      role: roleChanged ? f.role.value : null,
    }, { headers: saAuthHeaders() });
    saEditAdminModalOverlay.classList.remove('open');
    showToast(roleChanged ? 'Account updated and role changed.' : 'Account updated.');
    saInvalidateAdminDependentSections();
    loadSaAdmins();
  } catch (err) {
    fail(saErrorText(err, 'Failed to update the account.'));
  }
});

/* ---------- B2C Access (grant / revoke b2c.* scopes) ----------
   Closes the provisioning gap from the Super Admin audit. b2c.* scopes are
   never role defaults (rbac.py: B2C_SCOPES is "NOT wired into any role
   default"), so a B2C administrator is an Admin who holds these explicitly.
   GET /admins/{id}/permissions reads them; PUT replaces the WHOLE extra-grant
   set, so any non-b2c extra grant the admin already had is preserved and sent
   back alongside the b2c picks. */
const SA_B2C_SCOPES = [
  ['b2c.customers.view',     'View customers (profiles, bookings, payments, reviews)'],
  ['b2c.customers.manage',   'Manage customers (block / unblock / password reset / booking status)'],
  ['b2c.customers.export',   'Export customer data'],
  ['b2c.catalogue.manage',   'Manage B2C catalogue (hotels, packages, destinations)'],
  ['b2c.coupons.manage',     'Manage Offers & Coupons'],
  ['b2c.pricing.manage',     'Manage Suppliers & Pricing (markup + festival discounts)'],
  ['b2c.visa.view',          'Visa desk — view enquiries, passport details and documents'],
  ['b2c.visa.manage',        'Visa desk — work enquiries (status, requests, customer emails) and edit the visa catalogue'],
  ['b2c.insurance.view',     'Travel Insurance desk — view enquiries, traveller passports, quotes and policy PDFs'],
  ['b2c.insurance.manage',   'Travel Insurance desk — quote, record payments, issue and cancel policies, email customers'],
  ['b2c.cabs.view',          'Cab desk — view cab bookings, drivers, vehicles, suppliers and the rate card'],
  ['b2c.cabs.manage',        'Cab desk — assign drivers, change trip status, cancel bookings, edit the fleet (pricing writes also need Suppliers & Pricing)'],
  ['b2c.payments.verify',    'Verify B2C payments / reconciliation'],
  ['b2c.reports.view',       'View B2C reports and the B2C dashboard'],
  ['b2c.reports.export',     'Export B2C reports'],
  ['b2c.chat.manage',        'Live chat — agent console'],
  ['b2c.communication.send', 'Send customer communications'],
  ['b2c.reviews.moderate',   'Moderate reviews (approve / reject / reply)'],
  ['b2c.audit.view',         'View the B2C administrative audit trail'],
  ['b2c.refunds.view',       'Cancellations & Refunds — view'],
  ['b2c.refunds.execute',    'Refunds — execute through the provider'],
  ['b2c.refunds.authorize',  'Refunds — authorize (maker-checker)'],
  ['b2c.refunds.reconcile',  'Refunds — reconcile'],
];
const SA_B2C_CODES = SA_B2C_SCOPES.map(s => s[0]);

const saB2cAccessModalOverlay = document.getElementById('saB2cAccessModalOverlay');
/* The admin's existing NON-b2c extra grants, kept so a Save never drops them. */
let saB2cNonScopeExtras = [];
let saB2cAccessAdminId = null;

async function saOpenB2cAccess(id) {
  saB2cAccessAdminId = id;
  const admin = saAdminsById.get(String(id));
  document.getElementById('saB2cAccessWho').textContent =
    admin ? `${admin.full_name} — ${admin.email}` : `Admin #${id}`;
  const msg = document.getElementById('saB2cAccessMsg');
  msg.textContent = ''; msg.className = 'msg';
  const list = document.getElementById('saB2cAccessList');
  list.innerHTML = '<div class="empty-state">Loading…</div>';
  saB2cAccessModalOverlay.classList.add('open');
  try {
    const { data } = await axios.get(`${API_BASE}/api/super-admin/admins/${id}/permissions`,
                                     { headers: saAuthHeaders() });
    const granted = new Set(data.extra_grants || []);
    saB2cNonScopeExtras = (data.extra_grants || []).filter(c => !SA_B2C_CODES.includes(c));
    list.innerHTML = SA_B2C_SCOPES.map(([code, label]) => `
      <label style="display:flex; gap:10px; align-items:flex-start; padding:7px 2px; cursor:pointer;">
        <input type="checkbox" value="${saEscapeHtml(code)}" ${granted.has(code) ? 'checked' : ''} style="margin-top:3px;">
        <span><strong style="font-size:13px;">${saEscapeHtml(label)}</strong>
          <span style="display:block; color:var(--text-muted); font-size:11.5px;">${saEscapeHtml(code)}</span></span>
      </label>`).join('');
  } catch (err) {
    list.innerHTML = `<div class="empty-state">${saEscapeHtml(saErrorText(err, "Failed to load this admin's access."))}</div>`;
  }
}

document.getElementById('saB2cAccessCancelBtn')?.addEventListener('click',
  () => saB2cAccessModalOverlay.classList.remove('open'));

document.getElementById('saB2cAccessSaveBtn')?.addEventListener('click', async () => {
  if (saB2cAccessAdminId == null) return;
  const msg = document.getElementById('saB2cAccessMsg');
  const checked = Array.from(
    document.querySelectorAll('#saB2cAccessList input[type=checkbox]:checked')
  ).map(cb => cb.value);
  /* PUT replaces the whole extra-grant set — send the preserved non-b2c extras
     plus the b2c picks so nothing else is lost. */
  const extra_grants = saB2cNonScopeExtras.concat(checked);
  const btn = document.getElementById('saB2cAccessSaveBtn');
  btn.disabled = true;
  try {
    await axios.put(`${API_BASE}/api/super-admin/admins/${saB2cAccessAdminId}/permissions`,
                    { extra_grants }, { headers: saAuthHeaders() });
    saB2cAccessModalOverlay.classList.remove('open');
    showToast('B2C access updated.');
  } catch (err) {
    msg.className = 'msg error';
    msg.textContent = saErrorText(err, 'Failed to update B2C access.');
  } finally {
    btn.disabled = false;
  }
});
