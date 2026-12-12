"""Role-based access control for the three-role B2B platform.

Single source of truth for "who may do what". Every protected endpoint
declares a permission code and this module decides, rather than each router
re-deriving rules from ``user.role`` — which is how the two surfaces drift
apart and a merchant ends up seeing another merchant's data.

Three portal roles, plus a merchant's own internal staff roles:

* ``super_admin`` — manages Admins. Explicitly cannot raise tickets.
* ``admin``       — manages Merchants, approves tickets, handles payments.
* ``merchant_admin`` / ``merchant_user`` — raise and track their own requests.

A user's effective permissions are the union of:

1. the defaults for their :class:`UserRole`,
2. the defaults for their :class:`MerchantRole`, when they have one, and
3. any explicit codes in ``users.permissions`` (the JSONB array that
   replaced the ``permissions``/``role_permissions`` tables).

On the merchant side that union has a floor: ``_MERCHANT_READ`` is held by every
merchant account, and a :class:`MerchantRole` only ever adds *action* codes on
top. The Merchant Portal is one interface for the whole company — a sub-role
changes which buttons work, never which screens exist. See the block comment
above ``_MERCHANT_READ``.

``super_admin`` short-circuits to "everything in its own role set" — note
that this is *not* a wildcard: the spec deliberately denies super admins
ticket creation, and :func:`has_permission` honours that.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, status

from app.models_v2 import MerchantRole, User, UserRole


# ---------------------------------------------------------------------------
# Permission codes
# ---------------------------------------------------------------------------
class P:
    """Permission codes, grouped by module."""

    # Super Admin — administrator lifecycle
    ADMIN_CREATE = "admin.create"
    ADMIN_EDIT = "admin.edit"
    ADMIN_SUSPEND = "admin.suspend"
    ADMIN_DELETE = "admin.delete"
    ADMIN_RESET_PASSWORD = "admin.reset_password"
    ADMIN_VIEW = "admin.view"

    # Merchant lifecycle (Admin)
    MERCHANT_CREATE = "merchant.create"
    # RETIRED: "merchant.approve". A merchant is active the moment an Admin
    # saves it, so there is nothing left to approve and no endpoint that asks
    # for this code. Migration 0078 strips it from the permission arrays of
    # the admins who were granted it.
    MERCHANT_EDIT = "merchant.edit"
    MERCHANT_SUSPEND = "merchant.suspend"
    MERCHANT_DELETE = "merchant.delete"
    MERCHANT_VIEW = "merchant.view"

    # Merchant's own staff (Merchant)
    MERCHANT_USER_CREATE = "merchant_user.create"
    MERCHANT_USER_MANAGE = "merchant_user.manage"
    MERCHANT_USER_DELETE = "merchant_user.delete"

    # Tickets / bookings
    TICKET_ENQUIRY = "ticket.enquiry"
    TICKET_REQUEST = "ticket.request"
    TICKET_VIEW = "ticket.view"
    TICKET_APPROVE = "ticket.approve"
    TICKET_REJECT = "ticket.reject"
    TICKET_ISSUE = "ticket.issue"

    # Raising an enquiry or a booking FOR a merchant, from the Admin portal.
    #
    # WHY THIS IS NOT ``TICKET_ENQUIRY`` / ``TICKET_REQUEST``. Those two mean
    # "raise one as yourself", and every holder of them has a merchant_id to
    # raise it under. An admin has none, so granting them would not work even
    # if it were wanted — enquiry_service refuses an actor without a merchant.
    #
    # This code means something different: "raise one ON BEHALF OF a named
    # merchant". It is useless without that name, and the service demands one,
    # so an admin holding it cannot accidentally file a record against nobody
    # or against themselves. That is the whole reason it is its own code rather
    # than a relaxation of the two above.
    TICKET_MANUAL = "ticket.manual"

    # Manager sign-off on a submitted Booking Request (CR-2).
    #
    # WHY THESE ARE NOT ``TICKET_APPROVE`` / ``TICKET_REJECT``
    # Those two are the Admin's codes for the catalog-led approval queue, and
    # the whole point of the Manager step is that the desk which answered the
    # enquiry cannot also sign off the booking. Reusing the Admin's codes would
    # have handed every Admin the Manager's job on day one; giving the Manager
    # the Admin's codes would have handed it the catalog queue as well.
    BOOKING_MANAGER_APPROVE = "booking.manager_approve"
    BOOKING_MANAGER_RETURN = "booking.manager_return"

    # The merchant's own sign-off on a Booking Request its staff raised (CR-3).
    #
    # WHY THESE ARE NOT THE TWO CODES ABOVE
    # Those are held only by platform staff, and
    # ``manager_service._assert_approver_surface`` refuses a merchant actor
    # holding them outright. Reusing them would let a merchant reach the
    # platform queue and decide *other* merchants' bookings — the scoping is
    # what makes these a different permission, not the verb.
    BOOKING_MERCHANT_APPROVE = "booking.merchant_approve"
    BOOKING_MERCHANT_RETURN = "booking.merchant_return"

    # Service requests (date change, cancellation, refund, ancillaries)
    SERVICE_REQUEST_CREATE = "servicerequest.create"
    SERVICE_REQUEST_MANAGE = "servicerequest.manage"
    #: A MERCHANT-SIDE code, not one of ours. It is the merchant's own manager
    #: signing off what their staff raised, before the request reaches our desk
    #: at all — see services/manager_approval.py. Deliberately absent from
    #: _ADMIN below: an admin approving on the merchant's behalf would collapse
    #: the two approvals this stage exists to keep apart.
    SERVICE_REQUEST_APPROVE = "servicerequest.approve"

    # Payments
    PAYMENT_PAY = "payment.pay"
    PAYMENT_VERIFY = "payment.verify"
    PAYMENT_MANAGE = "payment.manage"
    PAYMENT_VIEW = "payment.view"

    # Providers — the external suppliers the desk buys tickets FROM (0039).
    #
    # WHY THESE ARE NOT THE MERCHANT CODES
    # A merchant is a customer that signs in and owes money; a provider is a
    # supplier that does neither. Reusing ``merchant.view`` / ``merchant.edit``
    # would hand every merchant-facing role the supplier list, and would make
    # "who may see our purchase costs" inseparable from "who may see our
    # customers". Two codes, held only by Admin.
    PROVIDER_VIEW = "provider.view"
    PROVIDER_MANAGE = "provider.manage"

    # Reports
    REPORT_VIEW = "report.view"
    REPORT_EXPORT = "report.export"

    # Support / chat
    CHAT_CREATE = "chat.create"
    CHAT_VIEW = "chat.view"
    CHAT_MANAGE = "chat.manage"
    SUPPORT_MANAGE = "support.manage"

    # Documents
    DOCUMENT_UPLOAD = "document.upload"
    DOCUMENT_VERIFY = "document.verify"

    # B2C — direct customers (models_customer.py), not merchants. Admin-only,
    # the same footing as PAYMENT_VERIFY on the B2C payments desk: reading a
    # member of the public's own data is operations work, not something a
    # merchant-side role or the Super Admin's account-administration remit
    # extends to.
    CUSTOMER_VIEW = "customer.view"

    # B2C Catalogue Management (Phase 5) — hotels, tour packages and
    # destinations the customer site sells from. One code for read AND write,
    # Admin only: what the public site offers and at what price is a
    # merchandising decision, not something a merchant-side role or the Super
    # Admin's account-administration remit extends to. Same one-code-per-desk
    # shape as CUSTOMER_VIEW above.
    CATALOG_MANAGE = "catalog.manage"

    # Gaming Tour enquiries (Admin ops). Gaming Tour Packages are quoted by hand,
    # so the Admin works their enquiries from a queue. A DEDICATED code — not a
    # bare authenticated-admin check — so queue access is a granular, auditable
    # grant held by Admin alone. The feature itself stays disabled/fail-closed
    # behind ``settings.gaming_enabled`` (the router's 404 gate); this only
    # decides WHO may work the queue when it is enabled.
    GAMING_ENQUIRY_MANAGE = "gaming.enquiry.manage"

    # Tour Package enquiries (Admin ops, Phase 2 Bug 3). A tour package with no
    # scheduled departures is quoted by hand, so the "Enquire about dates" form
    # feeds an Admin queue — the same model as the Gaming Tour desk above, and a
    # DEDICATED code for the same reason: queue access is a granular, auditable
    # grant, not a bare authenticated-admin check. Unlike gaming there is no
    # feature flag gating the queue; the enquiries exist as soon as the public
    # form is live.
    TOUR_PACKAGE_ENQUIRY_MANAGE = "tour_package.enquiry.manage"

    # Cross-cutting
    PROFILE_MANAGE = "profile.manage"
    NOTIFICATION_VIEW = "notification.view"
    NOTIFICATION_SEND = "notification.send"
    SYSTEM_ACTIVITY_VIEW = "system.activity.view"
    AUDIT_VIEW = "audit.view"

    # Refund lifecycle (Phase 4) — codes only; role assignment is a separate
    # commit so the two concerns can be reviewed and rolled back independently.
    REFUND_VIEW = "refund.view"
    REFUND_EXECUTE = "refund.execute"
    REFUND_AUTHORIZE = "refund.authorize"
    REFUND_RECONCILE = "refund.reconcile"

    # -----------------------------------------------------------------------
    # B2C administrative scopes (Stage 1B) — the ``b2c.*`` namespace.
    #
    # These are the ONLY codes the B2C-admin endpoints check, and they are
    # enforced through ``require_scope`` (below), which consults EXPLICIT
    # per-user grants via ``User.has_permission`` — never the role-default
    # matrix. That is the whole point: a B2B administrator (role ``admin``)
    # does NOT implicitly gain B2C access the way it would if these codes were
    # added to ``_ADMIN``. A super admin still holds everything (its
    # has_permission short-circuits True); every other operator needs the code
    # written into ``users.permissions``. Deliberately absent from every entry
    # in ROLE_PERMISSIONS below.
    B2C_CUSTOMERS_VIEW = "b2c.customers.view"      # customer records, bookings, reviews, activity, communication
    B2C_CATALOGUE_MANAGE = "b2c.catalogue.manage"  # hotels / packages / destinations the B2C site sells
    B2C_PAYMENTS_VERIFY = "b2c.payments.verify"    # B2C payment reconciliation / verification desk
    B2C_REFUNDS_VIEW = "b2c.refunds.view"
    B2C_REFUNDS_EXECUTE = "b2c.refunds.execute"
    B2C_REFUNDS_AUTHORIZE = "b2c.refunds.authorize"
    B2C_REFUNDS_RECONCILE = "b2c.refunds.reconcile"
    B2C_REPORTS_VIEW = "b2c.reports.view"
    B2C_REPORTS_EXPORT = "b2c.reports.export"
    B2C_CHAT_MANAGE = "b2c.chat.manage"            # B2C live-chat / support console
    B2C_AUDIT_VIEW = "b2c.audit.view"              # read the B2C administrative audit trail (Stage 2)
    B2C_CUSTOMERS_MANAGE = "b2c.customers.manage"  # block/unblock + initiate password reset (Stage 3)
    B2C_COMMUNICATION_SEND = "b2c.communication.send"  # admin -> customer messages (Stage 3)
    # Phase 13 (owner D2/C1): downloading any B2C report file. Every B2C report
    # carries customer names and email addresses, so a file export is a
    # sensitive customer-data export, separate from merely viewing a report.
    B2C_CUSTOMERS_EXPORT = "b2c.customers.export"
    # Phase 6 reviews (audit follow-up): moderating a review — approving/rejecting
    # it and posting the public admin reply — is a WRITE that changes what the
    # storefront shows, not a read. It had shared b2c.customers.view with the
    # review list/detail/analytics reads, so a view-only operator could approve
    # reviews and publish admin replies. This separates the write. Read endpoints
    # keep b2c.customers.view; only the moderation PATCH requires this code.
    # Deliberately absent from every role default like the rest of b2c.*; granted
    # only explicitly in users.permissions (or held implicitly by a super admin).
    B2C_REVIEWS_MODERATE = "b2c.reviews.moderate"

    # Offers & Coupons (B2C Admin): creating/editing discount codes — airline-
    # and route-targeted, usage-capped — and toggling what the public Offers page
    # advertises. A WRITE to what the storefront sells on, so its own scope.
    B2C_COUPONS_MANAGE = "b2c.coupons.manage"
    # Suppliers & Pricing (B2C Admin): the per-service markup on supplier base
    # prices and the festival/seasonal discounts. This DIRECTLY moves the prices
    # the public site displays and charges, so it is the most sensitive B2C write.
    B2C_PRICING_MANAGE = "b2c.pricing.manage"
    # Service Management (B2C Admin, Phase 1): the customer-facing service registry.
    # VIEW reads the registry; MANAGE enables/disables services, sets nav + home
    # visibility and order, toggles maintenance mode, and edits provider/integration
    # status. A WRITE that decides which services the storefront offers and whether
    # their search/booking endpoints accept requests — distinct from pricing, so
    # its own scope. Absent from every role default like the rest of b2c.*.
    B2C_SERVICES_VIEW = "b2c.services.view"
    B2C_SERVICES_MANAGE = "b2c.services.manage"
    # Visa Management (B2C Admin): the manual visa enquiry desk. VIEW reads the
    # enquiry queue (which holds passport numbers and passport scans) and the
    # visa catalogue; MANAGE changes enquiry status, notes, document checks and
    # requests (which email the customer), and edits the destinations / visa
    # types / document requirements the public /visa page shows. Nothing under
    # either scope approves a visa — "approved" records the authority's decision.
    B2C_VISA_VIEW = "b2c.visa.view"
    B2C_VISA_MANAGE = "b2c.visa.manage"
    # Travel Insurance desk (B2C Admin), the same two-step shape as Visa. VIEW
    # reads enquiries (traveller passports and nominees), quotes, the timeline
    # and policy PDFs; MANAGE creates enquiries, sends quotations, records
    # payments, uploads and issues policies, cancels and messages customers
    # (each of which can email the customer).
    B2C_INSURANCE_VIEW = "b2c.insurance.view"
    B2C_INSURANCE_MANAGE = "b2c.insurance.manage"
    # Cab Booking desk (B2C Admin, Cab Stage 3). VIEW reads cab bookings (rider
    # contact details and pickup addresses), the fleet, suppliers and the cab
    # rate card; MANAGE assigns drivers/vehicles, moves a trip through its
    # statuses, cancels on the customer's behalf (which opens a refund on the
    # shared desk -- the refund itself still needs refund.execute/authorize) and
    # edits drivers, vehicles and suppliers. Editing cab PRICES additionally
    # needs b2c.pricing.manage (owner decision D1). Absent from every role default.
    B2C_CABS_VIEW = "b2c.cabs.view"
    B2C_CABS_MANAGE = "b2c.cabs.manage"

    # Flight Products (B2C Admin, Phase 5): the additional flight products —
    # Price Lock / Internal Price Hold, Price Drop Protection, Zero Cancellation,
    # Special Fares, Fare Alerts. VIEW reads each product's config + capability;
    # MANAGE enables/disables a product and edits its fee/duration/coverage rules.
    # A WRITE that decides which products the storefront offers and at what price,
    # distinct from pricing/services, so its own scope. Any MONEY a product pays
    # out still rides the existing b2c.refunds.* maker-checker; this scope never
    # authorises a payout. Absent from every role default like the rest of b2c.*.
    B2C_FLIGHT_PRODUCTS_VIEW = "b2c.flight_products.view"
    B2C_FLIGHT_PRODUCTS_MANAGE = "b2c.flight_products.manage"

    # Advertisement Banners (B2C Admin, Demo Enhancement Pack Feature 6): the
    # promotional banners the storefront shows on the homepage, hotels listing
    # and hotel detail. VIEW reads the banner list, a preview and the aggregate
    # impression/click counts; MANAGE creates/edits/deletes drafts and drives the
    # lifecycle (publish / pause / schedule / expire) and display priority. A
    # WRITE that decides what promotion the public site shows and when, distinct
    # from pricing/services/coupons, so its own scope. It never authorises money:
    # banners are marketing only and carry no bank/card or payment offers. Absent
    # from every role default like the rest of b2c.*.
    B2C_ADVERTISEMENTS_VIEW = "b2c.advertisements.view"
    B2C_ADVERTISEMENTS_MANAGE = "b2c.advertisements.manage"


# Every B2C scope, for provisioning a B2C administrator and for tests. A user
# granted this whole set has full B2C-admin access and NO B2B access unless B2B
# codes are also granted. NOT wired into any role default on purpose.
B2C_SCOPES: frozenset[str] = frozenset({
    P.B2C_CUSTOMERS_VIEW, P.B2C_CATALOGUE_MANAGE, P.B2C_PAYMENTS_VERIFY,
    P.B2C_REFUNDS_VIEW, P.B2C_REFUNDS_EXECUTE, P.B2C_REFUNDS_AUTHORIZE,
    P.B2C_REFUNDS_RECONCILE, P.B2C_REPORTS_VIEW, P.B2C_REPORTS_EXPORT,
    P.B2C_CHAT_MANAGE, P.B2C_AUDIT_VIEW,
    P.B2C_CUSTOMERS_MANAGE, P.B2C_COMMUNICATION_SEND,
    P.B2C_CUSTOMERS_EXPORT, P.B2C_REVIEWS_MODERATE,
    P.B2C_COUPONS_MANAGE, P.B2C_PRICING_MANAGE,
    P.B2C_SERVICES_VIEW, P.B2C_SERVICES_MANAGE,
    P.B2C_VISA_VIEW, P.B2C_VISA_MANAGE,
    P.B2C_INSURANCE_VIEW, P.B2C_INSURANCE_MANAGE,
    P.B2C_FLIGHT_PRODUCTS_VIEW, P.B2C_FLIGHT_PRODUCTS_MANAGE,
    P.B2C_ADVERTISEMENTS_VIEW, P.B2C_ADVERTISEMENTS_MANAGE,
    P.B2C_CABS_VIEW, P.B2C_CABS_MANAGE,
})

# Desk scopes that do NOT, on their own, admit a user to the shared cancellation
# and refund desk (``require_b2c_access``). That gate pairs domain membership with
# the role-default refund.execute capability, so ANY admitting scope makes an
# ``admin``-role user a refund maker. A cab dispatcher or viewer must not become
# one merely by being given the cab desk: a cab-desk operator who also refunds
# needs a refund-desk scope (e.g. b2c.refunds.view) granted explicitly. Scopes
# that already admitted users before the cab desk existed are deliberately NOT
# listed here, so nobody's existing access changes.
B2C_SCOPES_WITHOUT_REFUND_DESK: frozenset[str] = frozenset({P.B2C_CABS_VIEW, P.B2C_CABS_MANAGE})


def has_b2c_scope(user, code: str) -> bool:
    """The ``require_scope`` rule as a plain predicate: an ACTIVE caller is
    assumed (the auth dependency already refused any other), a super admin holds
    every scope, everyone else needs ``code`` written explicitly on their row.
    Role defaults are never consulted. Used where the decision is made inside a
    handler or on a WebSocket frame rather than by a route dependency."""
    if getattr(user, "role", None) is UserRole.SUPER_ADMIN:
        return True
    return code in set(getattr(user, "permissions", None) or [])


# ---------------------------------------------------------------------------
# The matrix
# ---------------------------------------------------------------------------
# Mirrors the permission table in the spec. Where the spec says a role must
# NOT have something (Super Admin raising tickets, Admin creating admins),
# the code is simply absent — there is no override that grants it.
_SUPER_ADMIN: frozenset[str] = frozenset({
    P.ADMIN_CREATE, P.ADMIN_EDIT, P.ADMIN_SUSPEND, P.ADMIN_DELETE,
    P.ADMIN_RESET_PASSWORD, P.ADMIN_VIEW,
    P.MERCHANT_VIEW,               # visibility only — creation belongs to Admin
    P.REPORT_VIEW, P.REPORT_EXPORT,
    P.CHAT_VIEW,                   # "View" in the spec's Chat Support row
    P.PROFILE_MANAGE,
    P.NOTIFICATION_VIEW,
    P.SYSTEM_ACTIVITY_VIEW, P.AUDIT_VIEW,
    P.REFUND_VIEW,
})

_ADMIN: frozenset[str] = frozenset({
    P.MERCHANT_CREATE, P.MERCHANT_EDIT,
    P.MERCHANT_SUSPEND, P.MERCHANT_DELETE, P.MERCHANT_VIEW,
    # Full lifecycle of a merchant's staff logins from the Admin portal: list,
    # create (POST /api/admin/merchants/{id}/users), and reset password. The
    # separate MERCHANT_USER_CREATE below stays a merchant-only code — it is
    # what lets a merchant add staff to its OWN company via /api/merchant/team,
    # and admins reach the same service through the merchant-scoped path above
    # rather than by holding it.
    P.MERCHANT_USER_MANAGE, P.MERCHANT_USER_DELETE,
    P.TICKET_VIEW, P.TICKET_APPROVE, P.TICKET_REJECT, P.TICKET_ISSUE,
    # Manual Booking (Admin portal). Held by Admin because raising an enquiry
    # for a merchant that telephoned it in is desk work, not account
    # administration.
    P.TICKET_MANUAL,
    # Provider Management is an Admin module. Deliberately not granted to the
    # Super Admin (which holds merchant.view for visibility): what a supplier
    # costs is operations' business, and the Super Admin's role here is account
    # administration rather than procurement.
    P.PROVIDER_VIEW, P.PROVIDER_MANAGE,
    P.SERVICE_REQUEST_MANAGE,
    P.PAYMENT_MANAGE, P.PAYMENT_VERIFY, P.PAYMENT_VIEW,
    P.REPORT_VIEW, P.REPORT_EXPORT,
    P.CHAT_MANAGE, P.CHAT_VIEW, P.SUPPORT_MANAGE,
    P.DOCUMENT_VERIFY,
    P.PROFILE_MANAGE,
    P.NOTIFICATION_VIEW, P.NOTIFICATION_SEND,
    P.SYSTEM_ACTIVITY_VIEW, P.AUDIT_VIEW,
    P.CUSTOMER_VIEW,
    P.CATALOG_MANAGE,
    P.GAMING_ENQUIRY_MANAGE,
    P.TOUR_PACKAGE_ENQUIRY_MANAGE,
    P.REFUND_VIEW, P.REFUND_EXECUTE, P.REFUND_RECONCILE,
})

# The Manager (CR-2) exists to do exactly one thing: read a submitted Booking
# Request in full and either send it to the operations desk or send it back to
# the merchant. Everything it needs to *see* comes through its own endpoints,
# which scope by ``is_platform_staff``, so it holds no ``ticket.view`` — that
# code is what opens the Admin's booking screens, the operations queue and the
# internal-notes API, none of which are the Manager's business.
#
# Notably absent, and deliberately: ticket.approve / ticket.reject (the Admin's
# catalog queue), ticket.issue (the operations desk), every payment code (this
# workflow has no payment step), and merchant/admin lifecycle codes.
_MANAGER: frozenset[str] = frozenset({
    P.BOOKING_MANAGER_APPROVE, P.BOOKING_MANAGER_RETURN,
    P.PROFILE_MANAGE,
    P.NOTIFICATION_VIEW,
})

# ---------------------------------------------------------------------------
# The merchant read floor
# ---------------------------------------------------------------------------
# THE MERCHANT PORTAL IS ONE INTERFACE. Every merchant staff login sees the same
# screens, the same cards and the same charts; what differs between a Manager and
# a Data Operator is what they may *do* on them. These are therefore the codes
# that open a screen, and every merchant account holds all of them.
#
# WHY THIS IS A SET AND NOT SIX LINES REPEATED PER ROLE
# It used to be per-role, and the roles drifted — which is not a tidiness
# complaint, it is where the portal split in two:
#
#   * `report.view` was missing from Operator / Data Operator, so
#     /api/analytics/bookings 403'd for them. The Dashboard catches that to
#     `null` and renders "your booking history could not be loaded" instead of
#     the charts, with six of its eight KPI tiles showing "—". Two roles, two
#     visibly different dashboards, from one branch of one permission.
#   * `payment.view` was missing from the same two, taking Wallet, Payment
#     Management and the wallet balance tile with it.
#   * `chat.view` was held by NO merchant sub-role at all — only by
#     ``merchant_admin`` — so the Support Center 403'd for every Manager,
#     Supervisor, Operator and Finance user in the product.
#
# Reading is scoped, not open: ``assert_same_merchant`` still confines every one
# of these to the caller's own company, and every ``require()`` on every endpoint
# is untouched. What changed is which codes a role holds, not who checks them.
_MERCHANT_READ: frozenset[str] = frozenset({
    P.TICKET_VIEW,          # bookings, enquiries, history, service requests
    P.PAYMENT_VIEW,         # wallet balance, Payment Management, finance position
    P.REPORT_VIEW,          # the Dashboard's analytics AND the Reports screen
    P.CHAT_VIEW,            # Support Center threads
    P.NOTIFICATION_VIEW,
    P.PROFILE_MANAGE,
})

_MERCHANT_ADMIN: frozenset[str] = _MERCHANT_READ | frozenset({
    P.MERCHANT_USER_CREATE, P.MERCHANT_USER_MANAGE,
    P.TICKET_ENQUIRY, P.TICKET_REQUEST,
    # Raise, and — as the account the company was onboarded with — sign off
    # what the rest of the company raises.
    P.SERVICE_REQUEST_CREATE, P.SERVICE_REQUEST_APPROVE,
    # CR-3 — approves its own merchant's booking requests. Held here as well as
    # by MerchantRole.MANAGER on purpose: every merchant has a Merchant Admin by
    # construction, but not every merchant has a manager sub-role, and a single
    # manager being away must not stop the merchant submitting work.
    P.BOOKING_MERCHANT_APPROVE, P.BOOKING_MERCHANT_RETURN,
    P.PAYMENT_PAY,
    P.REPORT_EXPORT,
    P.CHAT_CREATE,
    P.DOCUMENT_UPLOAD,
})

# Every merchant staff login carries ``role == merchant_user``, so this is the
# floor the whole company stands on and the sub-role below only ever adds
# actions. A user with no sub-role can therefore open the portal and read their
# own company's account — and can change nothing until a sub-role says so.
_MERCHANT_USER: frozenset[str] = _MERCHANT_READ

ROLE_PERMISSIONS: dict[UserRole, frozenset[str]] = {
    UserRole.SUPER_ADMIN: _SUPER_ADMIN,
    UserRole.ADMIN: _ADMIN,
    UserRole.MANAGER: _MANAGER,
    UserRole.MERCHANT_ADMIN: _MERCHANT_ADMIN,
    UserRole.MERCHANT_USER: _MERCHANT_USER,
    UserRole.CUSTOMER: frozenset(),   # retail customers are out of scope
}


# Merchant sub-roles refine what a merchant_user may DO inside their company.
#
# THESE ARE ACTION CODES ONLY. Everything needed to *open* a screen is in
# ``_MERCHANT_READ`` above and is already held by every merchant account, so a
# sub-role can no longer take a page away from someone — only a button. That is
# the invariant that keeps the portal one interface, and it only holds while
# these sets stay free of ``*_VIEW`` codes. Adding ``P.REPORT_VIEW`` to one role
# here would not grant anything (it is in the floor), but it would re-open the
# door to someone later removing it from another and splitting the UI again.
#
# Operator and Data Operator are the SAME ROLE, by the business's decision
# (2026-07-31). They used to differ by ``ticket.request``: a Data Operator could
# ask the desk about a sector but not turn the answer into a booking. In
# practice the two names described one job, and the split only surfaced as a
# 403 at the end of a filled-in booking form.
#
# Bound to one frozenset rather than copied, so the two cannot drift apart
# again — that drift is the whole bug. Both enum members are kept: they are
# stored in ``users.merchant_role`` on live rows and named in migration 0025,
# so removing either means a data migration, not an edit here.
_MERCHANT_OPERATOR: frozenset[str] = frozenset({
    P.TICKET_ENQUIRY, P.TICKET_REQUEST,
    P.SERVICE_REQUEST_CREATE,
    P.CHAT_CREATE, P.DOCUMENT_UPLOAD,
})

MERCHANT_ROLE_PERMISSIONS: dict[MerchantRole, frozenset[str]] = {
    MerchantRole.MANAGER: frozenset({
        P.MERCHANT_USER_CREATE, P.MERCHANT_USER_MANAGE,
        P.TICKET_ENQUIRY, P.TICKET_REQUEST,
        # The sign-off stage in front of ours — the manager is the only
        # merchant sub-role that holds it.
        P.SERVICE_REQUEST_CREATE, P.SERVICE_REQUEST_APPROVE,
        P.PAYMENT_PAY,
        P.REPORT_EXPORT,
        P.CHAT_CREATE, P.DOCUMENT_UPLOAD,
        # CR-3 — this sub-role is the approver for its own merchant.
        P.BOOKING_MERCHANT_APPROVE, P.BOOKING_MERCHANT_RETURN,
    }),
    MerchantRole.SUPERVISOR: frozenset({
        P.TICKET_ENQUIRY, P.TICKET_REQUEST,
        P.SERVICE_REQUEST_CREATE,
        P.REPORT_EXPORT,
        P.CHAT_CREATE, P.DOCUMENT_UPLOAD,
    }),
    MerchantRole.OPERATOR: _MERCHANT_OPERATOR,
    # Finance settles money and reads the books; it does not raise travel. It
    # still SEES every screen — including the ones it cannot act on — because
    # that is what makes this one portal.
    MerchantRole.FINANCE: frozenset({
        P.PAYMENT_PAY,
        P.REPORT_EXPORT,
        P.CHAT_CREATE,
    }),
    MerchantRole.DATA_OPERATOR: _MERCHANT_OPERATOR,
}


#: Every permission code that exists, derived from the ``P`` class rather
#: than hand-maintained — adding a new ``P.X = "..."`` picks it up for free.
ALL_PERMISSION_CODES: tuple[str, ...] = tuple(
    sorted(v for k, v in vars(P).items() if not k.startswith("_"))
)


def role_permission_matrix() -> dict[str, list[str]]:
    """The full role -> permission table, for Super Admin's read-only view.

    Role assignments in this system are fixed by design — the spec
    deliberately denies Super Admin ticket creation and Admin merchant-user
    creation, and that separation is the point, not a gap to fill with a
    role editor. This is visibility into the fixed matrix, not a way to
    rewrite it.
    """
    return {
        "roles": {role.value: sorted(codes) for role, codes in ROLE_PERMISSIONS.items()},
        "merchant_roles": {
            role.value: sorted(codes) for role, codes in MERCHANT_ROLE_PERMISSIONS.items()
        },
    }


def effective_permissions(user: User) -> frozenset[str]:
    """Every permission code this user holds."""
    codes = set(ROLE_PERMISSIONS.get(user.role, frozenset()))
    if user.merchant_role is not None:
        codes |= MERCHANT_ROLE_PERMISSIONS.get(user.merchant_role, frozenset())
    # Explicit per-user grants stored on the row.
    codes |= {c for c in (user.permissions or []) if isinstance(c, str)}
    return frozenset(codes)


def has_permission(user: User, code: str) -> bool:
    return code in effective_permissions(user)


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------
def require(*codes: str, require_all: bool = False):
    """Dependency factory enforcing one or more permission codes.

    ``require(P.TICKET_APPROVE)`` — caller must hold that code.
    ``require(P.A, P.B)`` — caller must hold *either* (default).
    ``require(P.A, P.B, require_all=True)`` — caller must hold both.
    """
    # Imported here to avoid a circular import: deps imports models, rbac is
    # imported by deps' consumers.
    from app.auth.deps import get_current_user

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        held = effective_permissions(current_user)
        ok = held.issuperset(codes) if require_all else bool(held.intersection(codes))
        if not ok:
            joiner = " + " if require_all else " or "
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing required permission: " + joiner.join(sorted(codes)),
            )
        return current_user

    return _dependency


def require_scope(*codes: str, require_all: bool = False):
    """Dependency factory for a B2C (``b2c.*``) scope, enforced on the backend.

    DIFFERENT FROM :func:`require` IN ONE DECISIVE WAY. ``require`` consults
    :func:`effective_permissions`, which folds in the role-default matrix — so
    a ``role == admin`` user passes any code in ``_ADMIN`` without it ever being
    written to their row. ``require_scope`` instead uses ``User.has_permission``,
    which grants a code only to a super admin (short-circuit) or to a user who
    holds it EXPLICITLY in ``users.permissions``. That is exactly what keeps a
    B2B-only administrator out of the B2C desks: the ``b2c.*`` codes live in no
    role default, so nothing but an explicit grant (or super admin) satisfies
    this check.

    ``require_scope(P.A)`` — caller must hold A.
    ``require_scope(P.A, P.B)`` — caller must hold A or B (default).
    ``require_scope(P.A, P.B, require_all=True)`` — caller must hold both.

    Returns the authenticated user, so endpoints can record the actor.
    """
    from app.auth.deps import get_current_user

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        # Mirrors User.has_permission WITHOUT calling the method, so any object
        # with .role and .permissions (real User or a test stub) is handled:
        # a super admin holds everything; everyone else needs the code written
        # explicitly on their row. Role defaults are never consulted.
        is_super = getattr(current_user, "role", None) is UserRole.SUPER_ADMIN
        held = set(current_user.permissions or [])
        has = lambda c: is_super or c in held  # noqa: E731
        ok = all(map(has, codes)) if require_all else any(map(has, codes))
        if not ok:
            joiner = " + " if require_all else " or "
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing required scope: " + joiner.join(sorted(codes)),
            )
        return current_user

    return _dependency


def require_b2c_access():
    """Domain gate: the caller is allowed in the B2C environment AT ALL.

    Holds for a super admin or any user explicitly granted some ``b2c.*`` scope
    other than those in ``B2C_SCOPES_WITHOUT_REFUND_DESK`` (the cab desk scopes).
    It carries NO capability of its own — pair it with a capability check
    (``require(P.REFUND_EXECUTE)`` etc.) when one already exists. That pairing is
    what lets the refund/cancellation module gain B2B/B2C isolation WITHOUT
    disturbing the capability semantics its maker-checker workflow depends on:

      * capability (view / execute / authorize / reconcile) stays on ``require``
        (role-default matrix + explicit grants), so super-admin-is-view-only and
        "authorize is held by no role" are both preserved exactly;
      * domain membership is added here, and a role-default B2B administrator —
        who holds no ``b2c.*`` scope — is refused at the door.
    """
    from app.auth.deps import get_current_user

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        is_super = getattr(current_user, "role", None) is UserRole.SUPER_ADMIN
        held = set(current_user.permissions or [])
        if not (is_super or (held & (B2C_SCOPES - B2C_SCOPES_WITHOUT_REFUND_DESK))):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="B2C environment access required",
            )
        return current_user

    return _dependency


def require_role(*roles: UserRole):
    """Dependency factory enforcing a portal-level role.

    Prefer :func:`require` — permissions survive a role rename, role checks
    do not. Use this only where the spec talks about the role itself, such as
    "the Super Admin portal".
    """
    from app.auth.deps import get_current_user

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This portal is not available for your account",
            )
        return current_user

    return _dependency


def assert_same_merchant(user: User, merchant_id: int | None) -> None:
    """Guard cross-merchant data access.

    Platform staff see everything. A merchant user may only ever touch rows
    belonging to their own company — enforced server-side here, not merely
    hidden in the UI.
    """
    if user.is_platform_staff:
        return
    if merchant_id is None or user.merchant_id != merchant_id:
        # 404 rather than 403: don't confirm that another merchant's record exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
