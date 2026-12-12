import asyncio
import logging
import mimetypes
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import func, select
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import public_rate_limit as public_limits
from app.auth.rate_limit import limiter
from app.config import settings
from app.database.session import SessionLocal, engine
from app.models_v2 import User
from app.routers import (
    admin_ops,
    analytics,
    assistant,
    auth,
    admin_chat,
    booking_ops,
    change_requests,
    customer_account,
    customer_loyalty,
    admin_cancellations,
    admin_b2c_dashboard,
    admin_price_drop_claims,
    admin_price_drop_notifications,
    admin_price_drop_protections,
    admin_zero_cancellation_claims,
    admin_b2c_reports,
    admin_cab,
    admin_catalogue,
    admin_catalogue_destinations,
    admin_catalogue_hotels,
    admin_catalogue_packages,
    admin_communication,
    admin_coupons,
    admin_customer_bookings,
    admin_fare_alerts,
    admin_flight_products,
    admin_pricing,
    admin_reconciliation,
    admin_reschedules,
    admin_reviews,
    admin_services,
    admin_user_activity,
    admin_ad_banners,
    b2c_audit,
    customer_admin,
    customer_cancellations,
    customer_price_drop_claims,
    customer_price_drop_protections,
    customer_special_fares,
    customer_fare_alerts,
    customer_reschedules,
    customer_assistant,
    customer_auth,
    customer_bookings,
    customer_cab_bookings,
    eticket,
    customer_chat,
    customer_destinations,
    customer_hotel_bookings,
    customer_ad_banners,
    customer_package_bookings,
    customer_profile,
    customer_recommendations,
    customer_payment_admin,
    customer_travellers,
    dashboard,
    documents,
    enquiries,
    finance,
    gaming_tour_enquiries,
    group_bookings,
    hotel_enquiries,
    manager,
    manager_approvals,
    messages,
    merchant_approvals,
    merchant_team,
    merchants,
    notifications_v2,
    passport_ocr,
    payment_returns,
    payment_webhooks,
    profile,
    providers,
    public,
    reports,
    super_admin,
    support_tickets,
    tickets,
    tour_package_enquiries,
    insurance,
    payment_admin,
    visa,
    wallet,
)
from app.services import activity_service, booking_completion_service, user_service

logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
logger = logging.getLogger("jackpots.startup")

# ---------------------------------------------------------------------------
# Schema v2 migration status
# ---------------------------------------------------------------------------
# Migration 0023 replaced the 42-table legacy schema with nine tables. The
# application is being ported module by module; only ported routers are
# registered below. An unported router would import fine but 500 on every
# request, so leaving them out gives an honest 404 instead.
#
# Ported:     auth
# Pending:    content (catalog), bookings, wishlist, reviews, notifications,
#             support_tickets, misc, users, admin, customers,
#             booking_management, payment_management, pricing,
#             admin_merchants, admin_partner_requests, partner_* (9 routers),
#             super_admin
#
# See docs/SCHEMA_V2.md for the module-by-module plan.
# ---------------------------------------------------------------------------

def docs_urls(deployed: bool) -> dict:
    """Where the interactive API docs live; nowhere on a deployed host.

    /docs, /redoc and /openapi.json publish the whole API surface (every route,
    parameter and schema) to anyone who asks (audit JP-05). Useful on a laptop,
    a free map for an attacker in production. DEPLOYED is set by the deploy
    configs themselves, so a copied .env cannot turn them back on.
    """
    if deployed:
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


app = FastAPI(
    **docs_urls(settings.deployed),
    title="JackPots World Tours & Travels API",
    description=(
        "REST API for the JackPots World Tours & Travels booking platform, covering flights, hotels, "
        "cruises, and tour packages. Authentication uses JWT access/refresh tokens with separate user "
        "and admin roles. Includes a booking and mock-payment flow, plus wishlist, reviews, "
        "notifications, and activity-log features for end users, and reporting/CSV export tools for admins."
        "\n\n**Schema v2 port in progress** — see /api/status for which modules are live."
    ),
    version="2.0.0-alpha",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ---------------------------------------------------------------------------
# Security response headers (M8)
# ---------------------------------------------------------------------------
# deploy/Caddyfile already sets these at the edge, and that is the production
# path. They are set here as well, deliberately, because an edge is not the
# only way this app is reached: deploy/nginx.conf is a supported alternative
# that set none of them, a container can be port-mapped directly during an
# incident, and a staging box behind a plain proxy inherits whatever the proxy
# forgot. A header that only exists in one deployment's config is a header you
# cannot rely on. Caddy's `header` directive replaces rather than appends, so
# nothing is duplicated where both are in play.
#
# HSTS is NOT set here. It would be wrong on the plain-HTTP origin the proxy
# talks to, and telling a browser "never use HTTP for this host" is a decision
# that belongs where TLS is actually terminated — Caddy sets it there.
_SECURITY_HEADERS = {
    # Stop a browser second-guessing Content-Type. Combined with the upload
    # allowlist and magic-byte sniff, this is what keeps a stored file from
    # ever being interpreted as script.
    "X-Content-Type-Options": "nosniff",
    # No portal here is ever meant to be framed; clickjacking a payment
    # verification or an approval button is the concrete risk.
    "X-Frame-Options": "DENY",
    # Referrer-Policy: request paths carry booking ids. Send the origin only.
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # `microphone=(self)` — OUR OWN ORIGIN ONLY, and nothing else.
    #
    # This read `microphone=()` until CR-10 shipped voice calling, and an empty
    # allowlist denies the feature to EVERY origin including this one. The
    # browser then refuses getUserMedia with NotAllowedError and never shows a
    # permission prompt at all, which is indistinguishable from a customer who
    # declined — the widget said "please allow microphone permission in your
    # browser settings" for a permission the page had told the browser not to
    # ask for. The comment above it ("none of these portals uses a
    # microphone") was true when it was written and quietly stopped being true.
    #
    # camera, geolocation and payment stay fully denied: nothing here uses them,
    # and `self` is not a free pass to hand out because it is easy to type.
    "Permissions-Policy": "geolocation=(), microphone=(self), camera=(), payment=()",
    # Content-Security-Policy. 'unsafe-inline' stays on script-src because 40-odd
    # pages carry inline <script> blocks, so this does NOT stop an injected inline
    # script; what it does do is stop script from any origin not listed, plugins
    # (object-src), <base> hijacking, framing, and form posts to other sites.
    # Every origin below is one the frontend really loads: jsDelivr (axios and
    # Chart.js, pinned with SRI), Google Identity Services and
    # Google Fonts. Tightening script-src to nonces means moving those inline
    # blocks into files first. Images and media allow any https host because
    # catalogue photos come from Wikimedia, Unsplash and others.
    "Content-Security-Policy": "; ".join([
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://accounts.google.com",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://accounts.google.com",
        "font-src 'self' data: https://fonts.gstatic.com",
        "img-src 'self' data: blob: https:",
        "media-src 'self' blob: https:",
        "connect-src 'self' ws: wss: https://accounts.google.com"
        # Local only: the frontend falls back to http://127.0.0.1:8000 for the API
        # when it is not served from the API's own origin.
        + ("" if settings.deployed else " http://127.0.0.1:* http://localhost:*"),
        "frame-src https://accounts.google.com",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self' https:",
        "frame-ancestors 'none'",
    ]),
}


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    for header, value in _SECURITY_HEADERS.items():
        # setdefault semantics: a route that deliberately sets its own value —
        # the document download's Cache-Control, for instance — keeps it.
        response.headers.setdefault(header, value)
    return response


@app.middleware("http")
async def request_metadata(request, call_next):
    """Bind who-connected-from-where for the whole request, and ask for more.

    WHY THIS EXISTS. ``system_logs`` has always had ip/browser/device columns,
    but only the four endpoints in ``routers/auth.py`` ever filled them — every
    other action was logged from a service function with no ``Request`` in
    scope, so the Admin portal's System Logs screen showed an empty Origin for
    all of them. Binding the connection once here means the ~60 existing
    ``log_activity`` calls record it without a single signature change.

    ``Accept-CH`` is what makes "Windows 11" and "Chrome 139" possible rather
    than "Windows" and "Chrome". Chromium froze ``Windows NT`` at 10.0, so the
    User-Agent genuinely cannot distinguish Windows 10 from 11; the versions
    live in the high-entropy client hints, which a browser only sends once the
    server has asked for them. This is the ask. It is request-scoped
    (``Critical-CH`` is deliberately not sent — forcing a retry of every request
    to gain a version string on the *first* one is not worth a round trip), so
    the first row a new browser writes says "Windows" and the rest say
    "Windows 11". Firefox and Safari implement none of this and are read from
    the User-Agent, which for them still carries what we need.
    """
    meta = activity_service.request_context(request)
    activity_service.bind_request(meta)
    try:
        response = await call_next(request)
    finally:
        # Reset the ContextVar for THIS request's task even if the handler
        # raised, so a request id can never leak into another request. Each
        # request runs in its own task with its own contextvars copy, so this
        # is per-request isolation, not a shared global.
        activity_service.bind_request(None)
    response.headers.setdefault("Accept-CH", activity_service.ACCEPT_CH)
    # Echo the correlation id (D5) — the inbound X-Request-ID/X-Correlation-ID
    # when valid, else the UUID4 request_context minted — so a caller can tie a
    # response (and any audit row it produced) back to its request.
    request_id = meta.get("request_id")
    if request_id:
        response.headers.setdefault("X-Request-ID", request_id)
    return response


@app.middleware("http")
async def public_rate_limit(request, call_next):
    """Per-IP limits for the public endpoints that have no decorator (audit JP-04).

    Registered before CORSMiddleware, so a 429 still carries CORS headers and the
    browser can read it. The key is the connection's address, which behind Caddy
    is the real client because gunicorn trusts its X-Forwarded-For.
    """
    if request.url.path.startswith("/api/"):
        client = request.client.host if request.client else "unknown"
        allowed, retry_after = public_limits.check(request.method, request.url.path, client)
        if not allowed:
            return JSONResponse(
                {"detail": "Too many requests. Please slow down and try again shortly."},
                status_code=429, headers={"Retry-After": str(retry_after)},
            )
    return await call_next(request)


# A wildcard origin cannot be combined with credentials: the browser refuses
# it, so the practical effect is that every authenticated cross-origin call
# fails in a way that looks like a server bug. Caught at startup rather than
# discovered from a support ticket.
if "*" in settings.cors_origins_list:
    raise RuntimeError(
        "CORS_ORIGINS contains '*', which cannot be used with allow_credentials=True. "
        "List the exact origins each portal is served from."
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PORTED_MODULES = [
    "auth", "super_admin", "merchants", "merchant_team",
    "catalog", "ticket_enquiries", "ticket_requests", "approvals", "payments", "service_requests",
    "profile", "merchant_dashboard", "reports_export", "notifications",
    "admin_dashboard", "approval_queue", "payment_management", "active_users",
    "communication", "notification_broadcast", "support_management", "live_chat",
    "super_admin_dashboard", "role_permission_management", "system_info",
    "audit_logs", "reports_summary",
    # M6 — analytics: booking mix, ops queue health, change-request money.
    "analytics",
    "documents",  # ported in Phase 3 — booking-request attachments (migration 0031)
    # Phase 4 — the post-approval operations desk (migration 0032). Distinct
    # from "approval_queue" above, which ends where this begins.
    "booking_operations",
    # M3 — cancellation & reschedule. No migration: the request types and the
    # parent_request_id link have existed since the nine-table redesign.
    "change_requests",
    # The merchant's own sign-off in front of ours. No migration: the state is
    # a JSONB sub-field on service_requests.travel_details.
    "manager_approval",
    # V1 — the B2C Customer Portal (migration 0044). Listed here because it is
    # a live module, but it is not part of the v2 B2B port: it has its own seven
    # tables, its own models Base, and shares no row with anything above.
    "customer_portal",
    # The landing page's own contact form — public, no session, relays
    # straight to the business inbox by email. No migration: nothing is
    # persisted, there is no table to add.
    "public_contact",
]
PENDING_MODULES = [
    "catalog_management",  # deliberately deferred — see docs/SCHEMA_V2.md; not in the approved spec
]

app.include_router(auth.router)
app.include_router(super_admin.router)
app.include_router(merchants.router)
app.include_router(merchant_team.router)
app.include_router(tickets.router)
app.include_router(enquiries.router)
# Hotel Enquiry — separate tables (migration 0047), separate router, same
# ticket.* permission codes. See routers/hotel_enquiries.py.
app.include_router(hotel_enquiries.router)
app.include_router(hotel_enquiries.admin_router)
# Gaming Tour Enquiry — public submission + its own Admin queue (migration
# 0086). No merchant scoping and no ticket.* permission gate: see
# models_v2.GamingTourEnquiry for why this is not shaped like the two above.
app.include_router(gaming_tour_enquiries.router)
# Tour Package Enquiry — the Contact Us page's "Enquire About Dates" form
# (migration 0091). Same public, no-merchant shape as Gaming Tour above; no
# Admin queue yet — see models_v2.TourPackageEnquiry.
app.include_router(tour_package_enquiries.router)
# Visa Service (migration 0106) — manual enquiry desk: public /api/visa/* and the
# b2c.visa.view/manage admin queue. No visa API is called; see app.routers.visa.
app.include_router(visa.router)
# Travel Insurance — website checkout and the admin desk (migration 0107).
app.include_router(insurance.router)
# Group booking passenger manifests. Alongside enquiries because it is the same
# workflow's upload step — it grants no new permission code, reusing
# ticket.request/ticket.view exactly as the booking routes do.
app.include_router(group_bookings.router)
app.include_router(profile.router)
app.include_router(dashboard.router)
app.include_router(reports.router)
app.include_router(notifications_v2.router)
app.include_router(admin_ops.router)
app.include_router(support_tickets.router)
# The Partner Assistant. Reads nothing and writes nothing — it turns a
# merchant's sentence into an intent name, and the browser then calls the
# ordinary merchant endpoints for the data. See routers/assistant.py.
app.include_router(assistant.router)
# Note there is no app.mount() for the upload directory anywhere in this file,
# and there must not be: booking documents are passport and visa scans, served
# only through documents.py's authenticated, merchant-scoped download route.
app.include_router(documents.router)
# Passport scanning (CR-8). Mounted here because it is the same class of
# data as documents.py above -- identity scans -- and carries the same rule:
# the image is reachable only through an authenticated, scope-checked route,
# never a static mount. The router answers "unavailable" of its own accord
# when no provider is configured, so mounting it is safe on a deployment
# that has not enabled OCR.
app.include_router(passport_ocr.router)
# Unauthenticated by necessity: the caller is the provider's server, and the
# signature over the raw body is what stands in for a session. Mounted apart
# from every customer and merchant router so it shares none of their deps.
app.include_router(payment_webhooks.router)
# Also unauthenticated by necessity: a hosted payment page (HDFC) redirects
# the customer's browser here. It trusts nothing it is sent -- it picks which
# order to re-verify with the provider, then lands the customer on My Trips.
app.include_router(payment_returns.router)
app.include_router(booking_ops.router)
app.include_router(change_requests.router)
# The merchant's manager signing off the service requests its own staff raised,
# before any of them reach our desk. Distinct from manager.router below: that is
# the platform Manager approving bookings, this is the merchant approving its own
# change requests, and neither holds the other's permission codes.
app.include_router(manager_approvals.router)
# M4 — the finance surface. Distinct from the payment endpoints in tickets.py
# and admin_ops.py, which move money; this one only reports on it, plus the one
# wallet write that has nowhere else to live.
app.include_router(finance.router)
# CR-2 — the Manager's approval desk, between the merchant's submission and the
# Booking Operations queue. Its own router because its permission codes are its
# own: an Admin holds none of them.
app.include_router(manager.router)
# CR-3 — the merchant's own approval desk, which replaces the platform Manager
# as the approver. Same service underneath, scoped to the caller's merchant;
# its own permission codes so a merchant can never address the platform queue.
app.include_router(merchant_approvals.router)
# CR-4c — the merchant's own wallet: balance, ledger, and telling us money has
# been sent. Separate from finance.router because that one reports on bookings
# and this one is the running account; every route here is implicitly scoped to
# the caller's merchant, so no path carries a merchant_id to tamper with.
app.include_router(wallet.router)
# CR-4d — the staff side of the same wallet: where merchants are told to send
# money, the queue that decides whether it arrived, and the reconciliation that
# proves the ledger and the cached balances still agree. Kept out of
# wallet.router because that one's defining property is that no route in it
# carries a merchant id; almost every route here does.
app.include_router(payment_admin.router)
# B2C customer payments, read-only, gated on payment.verify (admin only).
# Separate from payment_admin above, which is the MERCHANT wallet desk.
app.include_router(customer_payment_admin.router)
app.include_router(customer_admin.router)
app.include_router(admin_customer_bookings.router)
app.include_router(admin_cancellations.router)
app.include_router(admin_price_drop_claims.router)
app.include_router(admin_price_drop_notifications.router)
app.include_router(admin_price_drop_protections.router)
app.include_router(admin_zero_cancellation_claims.router)
app.include_router(customer_cancellations.router)
app.include_router(admin_reschedules.router)
app.include_router(admin_flight_products.router)
app.include_router(admin_fare_alerts.router)
app.include_router(customer_reschedules.router)
app.include_router(admin_reconciliation.router)
# B2C Reviews & Ratings (Phase 6): moderation, admin reply, rating analytics.
app.include_router(admin_reviews.router)
app.include_router(admin_coupons.router)
app.include_router(admin_pricing.router)
# Cab Booking admin desk (Cab Stage 3): bookings, assignment, fleet, suppliers,
# cab rate card. Refunds stay on the shared cancellation desk.
app.include_router(admin_cab.router)
# B2C Service Management (Phase 1): the customer-facing service registry —
# enable/disable, nav + home visibility, order, maintenance, provider status.
app.include_router(admin_services.router)
# Advertisement Banners (Demo Enhancement Pack, Feature 6): admin-managed
# storefront promotions + the public live feed and aggregate click/impression
# tracking. Admin writes are gated on b2c.advertisements.manage; the public feed
# and tracking are unauthenticated and store no per-viewer data.
app.include_router(admin_ad_banners.router)
app.include_router(customer_ad_banners.router)
# B2C Communication + User Activity (Phase 7): read-only records over the
# customer notification, ticket, chat, audit-log and session tables.
app.include_router(admin_communication.router)
app.include_router(admin_user_activity.router)
app.include_router(b2c_audit.router)
# B2C Reports + Analytics (Phase 8): exports and SQL-reproducible figures.
app.include_router(admin_b2c_reports.router)
app.include_router(admin_b2c_reports.analytics_router)
app.include_router(admin_b2c_dashboard.router)
# B2C Catalogue Management (Phase 5): flights supplier status, hotels, tour
# packages, destinations. Gated on catalog.manage (admin only).
app.include_router(admin_catalogue.router)
app.include_router(admin_catalogue_hotels.router)
app.include_router(admin_catalogue_packages.router)
app.include_router(admin_catalogue_destinations.router)
# M5 — message delivery seen by staff. Gated on notification.send, which only
# the Admin role holds: notification.view is every merchant's own bell.
app.include_router(messages.router)
# M6 — analytics. Separate from reports.py, which exports rows: this one only
# ever returns aggregates, computed in SQL. Two of its three routes are scoped
# to the caller and gated on report.view; the operations one is Admin-only,
# because queue age and operator load have no merchant-scoped meaning.
app.include_router(analytics.router)
# Provider Management (0039) — the external suppliers the desk buys tickets
# FROM. Admin-only and entirely read/write over its own two tables; it shares no
# service with the merchant, wallet or payment modules, which is what keeps
# recording a purchase source from being able to move money.
app.include_router(providers.router)
# V1 — the B2C Customer Portal (migration 0044). Last, and deliberately set
# apart: every router above reads `users`/`merchants`, and these two read the
# `customer_*` tables and nothing else. The separation is enforced by the token
# scope rather than by convention — a customer token is refused by all of the
# routers above (get_current_user rejects any scoped token), and a merchant or
# admin token is refused by these two (get_current_customer requires
# scope="customer"). Neither direction needed a change to the other side.
app.include_router(customer_auth.router)
app.include_router(customer_profile.router)
app.include_router(customer_recommendations.router)
# The saved traveller list and the booking flow. Same customer scope as the two
# above; the catalogue routes inside customer_bookings are deliberately public,
# because a seat map is not private and is browsed before signing in.
app.include_router(customer_travellers.router)
app.include_router(customer_bookings.router)
app.include_router(eticket.owner_router)
app.include_router(eticket.public_router)
# Account Center: payment history, wishlist, notifications, reviews, support
# tickets. Same customer scope; `GET /reviews` (by item) is the one public
# route in it, for the same reason the catalogue above is public.
app.include_router(customer_account.router)
app.include_router(customer_loyalty.router)
# Live chat (CR-9). Customer side only in slice 2; the admin queue and the
# WebSocket gateway land in slices 3-4.
app.include_router(customer_chat.router)
# The agent side of live chat (CR-9 slice 4). Gated by get_current_admin on
# every route: an agent reads other people's conversations by definition, so
# there is no per-caller scoping to apply here, only a role check.
app.include_router(admin_chat.router)
# The real B2C hotel system (Phase 2): its own tables, its own booking
# reference series (JPH######) — see migration 0055. Same customer scope as
# the flight booking flow; the catalogue routes (`/hotels`, `/hotels/{id}`,
# `/hotels/addons`) are public for the same reason a flight's seat map is.
# Destination discovery for the homepage shelf. Public, and READ-ONLY over the
# hotel and package catalogues — there is no destinations table and this adds
# none; see customer_destination_service for why deriving beats storing here.
# A new prefix on a new router: no existing route changed to make room for it.
app.include_router(customer_destinations.router)
# The landing page's Travel Assistant and Voice Assistant (0077). Guest-friendly
# on purpose: it answers visitors who have not signed in.
app.include_router(customer_assistant.router)
app.include_router(customer_hotel_bookings.router)
# The real B2C tour-package system (Phase 5): its own tables, its own booking
# reference series (JPP######) — see migration 0056. Same customer scope;
# the catalogue routes (`/packages`, `/packages/{id}`, `/packages/departures`,
# `/packages/addons`) are public for the same reason the hotel ones are.
app.include_router(customer_package_bookings.router)
app.include_router(customer_price_drop_claims.router)
app.include_router(customer_price_drop_protections.router)
app.include_router(customer_special_fares.router)
app.include_router(customer_fare_alerts.router)
# Cab bookings (Stage 2): its own tables and reference series (JPC######) —
# see migration 0110. Search/quote are public; bookings need a customer session.
app.include_router(customer_cab_bookings.router)
# The landing page's contact form. Deliberately last and unauthenticated —
# see routers/public.py.
app.include_router(public.router)


@app.on_event("startup")
def ensure_default_admin_exists():
    db = SessionLocal()
    try:
        user_service.ensure_default_admin(db)
        user_service.warn_if_default_admin_password(db)
        user_count = db.scalar(select(func.count()).select_from(User)) or 0
        logger.info(
            "Connected to database %s - %d existing user account(s) found.",
            engine.url.render_as_string(hide_password=True), user_count,
        )
        if user_count == 0:
            logger.warning(
                "Zero users found at startup. If this database previously had accounts, "
                "double-check DATABASE_URL in .env — you may be pointed at the wrong database "
                "instead of a genuinely fresh one."
            )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Automatic booking completion
# ---------------------------------------------------------------------------
# A ticketed booking becomes Completed once its journey has actually finished.
# Nobody presses anything; this timer is what makes that true.
#
# WHY A BARE ASYNCIO TASK AND NOT A SCHEDULER LIBRARY
# There is exactly one periodic job on this platform and it does one UPDATE. A
# scheduler dependency would add a process to deploy, a store to configure and a
# failure mode to learn, to run a loop that fits on a screen. If a second and
# third job ever appear, that is the moment to reach for APScheduler or Celery —
# not before.
#
# The sweep is synchronous SQLAlchemy, so it runs in a worker thread: doing it
# inline would block the event loop, and this API serves requests on it.
_completion_task: "asyncio.Task | None" = None


async def _completion_loop() -> None:
    interval = max(60, settings.booking_completion_interval_minutes * 60)
    while True:
        # SLEEP FIRST, DELIBERATELY. Every worker starts within a second of its
        # siblings, and the advisory lock would then have all of them contend on
        # the same tick forever. It also keeps the sweep off the critical path
        # of a deploy, when the database is busiest.
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(_run_completion_sweep)
        except asyncio.CancelledError:
            raise
        except Exception:
            # A failed tick must never kill the loop — the next one is a
            # quarter of an hour away and the work is idempotent.
            logger.exception("Booking completion sweep failed; will retry next tick.")


def _run_completion_sweep() -> None:
    # Give this background execution a unique run id so any audit/log row it
    # writes correlates to the run (D5). Reset in finally — even on failure —
    # so the id never bleeds into the next tick or another thread's context.
    activity_service.bind_request(activity_service.new_run_meta("booking-completion-sweep"))
    db = SessionLocal()
    try:
        booking_completion_service.sweep_once_locked(db)
    finally:
        db.close()
        activity_service.bind_request(None)


# ---------------------------------------------------------------------------
# The deferred payment-event sweep (Phase 7).
#
# Deliberately its own loop rather than a second job inside the completion
# sweep: they run at different cadences, and a failure in one must not stop the
# other. The pattern is copied exactly — sleep first, never let a bad tick kill
# the loop, do the blocking work on a worker thread.
#
# IT ADDS NO VERIFICATION LOGIC OF ITS OWN. It calls the same
# process_deferred_events() a live webhook would reach, so a replayed event is
# verified against the provider on exactly the same terms as a fresh one.
# ---------------------------------------------------------------------------
_payment_sweep_task: "asyncio.Task | None" = None


async def _payment_sweep_loop() -> None:
    interval = max(60, settings.payment_sweep_interval_minutes * 60)
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(_run_payment_sweep)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Deferred payment sweep failed; will retry next tick."
            )


def _run_payment_sweep() -> None:
    from app.services import payment_verification_service as verification

    # One run id for the whole payment+refund-reconciliation execution, so the
    # refund.reconcile_finalize audit rows it produces share it (D5). Reset in
    # finally, including on failure, to keep the worker thread's context clean.
    activity_service.bind_request(activity_service.new_run_meta("payment-sweep"))
    db = SessionLocal()
    try:
        tally = verification.process_deferred_events(
            db, limit=settings.payment_sweep_batch_size,
        )
        # Only speak when there was something to do. A line every five minutes
        # saying "0 events" is how a log stops being read.
        if tally.get("seen"):
            logger.info("Deferred payment sweep: %s", tally)
        # Payments a hosted page (HDFC) may have settled without a return or a
        # webhook reaching us. Same verifier; see reconcile_stale_pending.
        stale = verification.reconcile_stale_pending(
            db, limit=settings.payment_sweep_batch_size,
        )
        if stale.get("seen"):
            logger.info("Stale pending payment sweep: %s", stale)
        # Refunds still `processing`: ask each provider what became of them.
        # Read-only at the provider -- the sweep never submits a refund.
        # Last, and isolated: a refund-side fault must never cost the payment
        # recovery above, which customers who have already paid depend on.
        if settings.refund_reconcile_enabled:
            try:
                from app.services import customer_refund_service as refund_service

                refunds = refund_service.reconcile_pending_refunds(
                    db, limit=settings.payment_sweep_batch_size,
                )
                if refunds.get("seen"):
                    logger.info("Refund reconciliation sweep: %s", refunds)
            except Exception:                              # noqa: BLE001
                db.rollback()
                logger.exception("Refund reconciliation sweep failed; will retry next tick.")
        # Held TBO flight bookings: captured-but-not-ticketed. Reserve+ticket
        # each with the supplier and confirm it. Isolated and fail-closed — a
        # no-op unless FLIGHT_SUPPLIER=tbo with credentials, so nothing changes
        # for a demo/HDFC-UAT host. A supplier fault never costs the recovery above.
        try:
            from app.services import tbo_reservation_service

            held = tbo_reservation_service.resolve_held_tbo_bookings(
                db, limit=settings.payment_sweep_batch_size,
            )
            if held.get("seen"):
                logger.info("Held TBO booking resolution sweep: %s", held)
        except Exception:                                  # noqa: BLE001
            db.rollback()
            logger.exception("Held TBO resolution sweep failed; will retry next tick.")
    finally:
        db.close()
        activity_service.bind_request(None)


# ---------------------------------------------------------------------------
# The booking-confirmation outbox sweep (Phase 2 Bug 1).
#
# A confirmed booking queues its confirmation email/SMS in the same transaction
# that confirms it; this loop sends the queued rows. Same shape as the two
# sweeps above — sleep first, never let a bad tick kill the loop, do the
# blocking SQLAlchemy/SMTP work on a worker thread — and deliberately its own
# loop so a mail fault never costs the completion or payment sweeps.
# ---------------------------------------------------------------------------
_confirmation_outbox_task: "asyncio.Task | None" = None


async def _confirmation_outbox_loop() -> None:
    interval = max(60, settings.booking_confirmation_sweep_interval_minutes * 60)
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(_run_confirmation_outbox)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Booking-confirmation outbox sweep failed; will retry next tick.")


def _run_confirmation_outbox() -> None:
    from app.services import booking_confirmation_service

    activity_service.bind_request(activity_service.new_run_meta("booking-confirmation-outbox"))
    db = SessionLocal()
    try:
        tally = booking_confirmation_service.process_pending(db)
        # Only speak when there was something to do, like the payment sweep —
        # a line every minute saying "0" is how a log stops being read.
        if tally.get("seen"):
            logger.info("Booking-confirmation outbox sweep: %s", tally)
    finally:
        db.close()
        activity_service.bind_request(None)


@app.on_event("startup")
def reconcile_stale_tripjack_cab_attempts() -> None:
    """One-shot, at boot only (0113, remediation plan Phase 1): any TripJack
    booking left ``creating``/``paying`` with an EXPIRED claim lease was
    interrupted by the PREVIOUS process dying somewhere between claiming the
    operation and recording its result — a crash, not a timeout our own code
    ever saw. It is treated exactly like a timeout, never assumed to have
    succeeded or failed: pushed into the matching ``*_unknown`` state (see
    ``tripjack_cab_booking_lifecycle.reconcile_expired_leases``) for a human
    to resolve. ``reconcile_expired_leases`` itself commits; this wrapper
    only rolls back and logs on failure, so a DB hiccup here cannot block
    startup."""
    from app.services import tripjack_cab_booking_lifecycle as lifecycle

    db = SessionLocal()
    try:
        tally = lifecycle.reconcile_expired_leases(db)
        if tally.get("flagged"):
            logger.warning("TripJack cab: reconciled expired leases at boot: %s", tally)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("TripJack cab lease reconciliation failed at boot; will not retry until next boot.")
    finally:
        db.close()


@app.on_event("startup")
def log_b2c_audit_readiness() -> None:
    """Announce whether the B2C admin audit store is usable (Stage 3 M0).

    Log-only — does NOT block startup. When not ready, the audited B2C admin
    operations fail closed with 503 (readiness gate) until migration 0095 is
    applied; unaudited reads and all B2B functionality are unaffected."""
    from app.database.session import engine
    from app.services import b2c_admin_readiness
    if b2c_admin_readiness.is_ready(engine):
        logger.info("B2C admin audit store ready (customer_admin_audit_logs present and compatible).")
    else:
        logger.warning(
            "B2C admin audit store NOT ready: %s — audited B2C admin operations will return 503 "
            "until migration 0095 is applied.", b2c_admin_readiness.reason(engine),
        )


@app.on_event("startup")
def log_b2c_audit_readiness() -> None:
    """Announce whether the B2C admin audit store is usable (Stage 3 M0).

    Log-only — does NOT block startup. When not ready, the audited B2C admin
    operations fail closed with 503 (readiness gate) until migration 0095 is
    applied; unaudited reads and all B2B functionality are unaffected."""
    from app.database.session import engine
    from app.services import b2c_admin_readiness
    if b2c_admin_readiness.is_ready(engine):
        logger.info("B2C admin audit store ready (customer_admin_audit_logs present and compatible).")
    else:
        logger.warning(
            "B2C admin audit store NOT ready: %s — audited B2C admin operations will return 503 "
            "until migration 0095 is applied.", b2c_admin_readiness.reason(engine),
        )


@app.on_event("startup")
async def warn_if_otp_echo_is_on() -> None:
    """Say it loudly, every boot, if login codes are not being emailed.

    OTP_DEV_ECHO is meant for a laptop or CI, where the fixtures' addresses are
    fake and tests/ reads the code out of the login response. On a real host it
    means anyone who learns a password is handed the second factor with it, and
    nothing else about the running server would reveal that — so the only
    defence against it being set by accident is that it announces itself.
    """
    if settings.deployed and not (settings.smtp_host and settings.smtp_from_email):
        logger.error(
            "DEPLOYED host with no SMTP (SMTP_HOST / SMTP_FROM_EMAIL): customers "
            "cannot sign in — their codes cannot be emailed, and a deployed host "
            "never shows them instead. Configure SMTP in backend/.env."
        )
    if settings.otp_dev_echo:
        logger.warning(
            "OTP_DEV_ECHO is ON: login codes are NOT emailed — they are logged "
            "and returned in the API response. This is for local and CI hosts "
            "only. If this is a deployed server, unset it now."
        )


@app.on_event("startup")
async def report_payment_configuration() -> None:
    """Say on every boot whether customers can pay, and with what.

    A log and not a raise: a booking is written first and paid for second, so a
    bad payment key must not stop the platform taking bookings. But it must
    never be discovered only because a customer mentioned Pay Now did nothing —
    and a host switched to live credentials must announce that it is now moving
    real money, the way OTP_DEV_ECHO announces itself above.
    """
    from app.services import payments as payment_providers

    payment_providers.check_configuration_at_startup()


@app.on_event("startup")
async def start_booking_completion() -> None:
    global _completion_task
    if not settings.booking_completion_enabled:
        logger.info("Automatic booking completion is disabled by configuration.")
        return
    _completion_task = asyncio.create_task(_completion_loop())
    logger.info(
        "Automatic booking completion is on: sweeping every %d minute(s).",
        settings.booking_completion_interval_minutes,
    )


@app.on_event("startup")
async def start_payment_sweep() -> None:
    global _payment_sweep_task
    if not settings.payment_sweep_enabled:
        logger.info("The deferred payment sweep is disabled by configuration.")
        return
    from app.services import payments as payment_providers

    if not payment_providers.is_available():
        # No provider, so no events can ever be deferred. Not started at all,
        # rather than started and finding nothing forever.
        logger.info("No payment provider configured; deferred sweep not started.")
        return
    _payment_sweep_task = asyncio.create_task(_payment_sweep_loop())
    logger.info(
        "Deferred payment sweep is on: every %d minute(s), up to %d event(s) a pass.",
        settings.payment_sweep_interval_minutes, settings.payment_sweep_batch_size,
    )


@app.on_event("startup")
async def start_confirmation_outbox() -> None:
    global _confirmation_outbox_task
    if not (settings.booking_confirmation_enabled and settings.booking_confirmation_sweep_enabled):
        logger.info("The booking-confirmation outbox sweep is disabled by configuration.")
        return
    _confirmation_outbox_task = asyncio.create_task(_confirmation_outbox_loop())
    logger.info(
        "Booking-confirmation outbox sweep is on: every %d minute(s), up to %d message(s) a pass.",
        settings.booking_confirmation_sweep_interval_minutes, settings.booking_confirmation_batch_size,
    )


@app.on_event("shutdown")
async def stop_confirmation_outbox() -> None:
    global _confirmation_outbox_task
    if _confirmation_outbox_task is None:
        return
    _confirmation_outbox_task.cancel()
    try:
        await _confirmation_outbox_task
    except (asyncio.CancelledError, Exception):         # noqa: BLE001
        pass
    _confirmation_outbox_task = None


@app.on_event("shutdown")
async def stop_payment_sweep() -> None:
    global _payment_sweep_task
    if _payment_sweep_task is None:
        return
    _payment_sweep_task.cancel()
    try:
        await _payment_sweep_task
    except (asyncio.CancelledError, Exception):         # noqa: BLE001
        pass
    _payment_sweep_task = None


@app.on_event("shutdown")
async def stop_booking_completion() -> None:
    if _completion_task is None:
        return
    _completion_task.cancel()
    try:
        await _completion_task
    except asyncio.CancelledError:
        pass


@app.get("/api/health", tags=["health"])
def health_check():
    return {"status": "ok"}


@app.get("/api/status", tags=["health"])
def port_status():
    """Which API modules have been ported to the nine-table schema."""
    return {
        "schema": "v2-nine-table",
        "ported": PORTED_MODULES,
        "pending": PENDING_MODULES,
        "progress": f"{len(PORTED_MODULES)}/{len(PORTED_MODULES) + len(PENDING_MODULES)}",
    }


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------
# In the EC2 layout nginx serves frontend/ and proxies /api/ here. Hosts that
# run a single container have no nginx, so the app serves the frontend itself
# and both halves share one origin — which is what the frontend already assumes
# off localhost (partner-shared.js falls back to an empty API_BASE).
#
# This mount is for frontend/ only. The warning above about uploads still
# stands: passport and visa scans are never mounted, at any path.
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

# ---------------------------------------------------------------------------
# WebP needs registering by hand, and that is a stdlib gap, not a local quirk.
#
# StaticFiles serves a file through FileResponse, which types it as
# `mimetypes.guess_type(path)[0] or "application/octet-stream"`. CPython did not
# carry image/webp in its mimetypes table until 3.13; this runs on 3.12, and
# Windows adds nothing for .webp from the registry either. So guess_type returns
# None and every .webp on the site — the destination photographs AND the hotel
# photographs, which share this one mount — goes out as a binary download.
#
# Browsers sniff the RIFF/WEBP magic and render them anyway, which is why this
# was invisible. It stops being invisible behind anything that trusts the header
# instead of the bytes: a CDN deciding what to compress, a proxy with a media
# allowlist, an <img> under a restrictive CSP, or a Save As dialog offering the
# file as `goa.webp` of unknown type.
#
# add_type is the fix at the right level: it corrects the table the whole
# process reads, so it covers every current and future .webp under the mount
# without naming a file or special-casing a directory. It is safe at import
# time — add_type calls mimetypes.init() itself when the db is empty, so the
# entry cannot be overwritten by a later implicit init.
mimetypes.add_type("image/webp", ".webp")


# Public B2C pages whose old `<name>.html` address redirects (301) to the clean
# one. `index` maps to "/". Everything NOT listed keeps answering at its
# `.html` address: the B2B sign-in pages (partner-login, portal-login), the
# internal design-system reference, the 404 page, and the template pages served
# at dynamic routes (destination, destination-hotels, location, package,
# ticket-verify). Keep this in step with frontend/sitemap.xml and the footer.
LEGACY_HTML_REDIRECTS = (
    "index", "flights", "hotels", "packages", "gaming-packages", "destinations",
    "activities", "visa", "cruises", "about", "contact-us", "faqs",
    # Phase 1 marketplace service pages — clean URL served, .html → clean 301.
    "villas", "trains", "buses", "cabs", "forex", "insurance",
    "customer-support", "payment-security", "privacy-policy",
    "terms-and-conditions", "cancellation-refund-policy", "image-credits",
    "cookie-policy", "disclaimer", "my-bookings", "login", "register",
    "forgot-password", "reset-password",
)


class CleanUrlStaticFiles(StaticFiles):
    """StaticFiles plus nginx's `try_files $uri $uri.html $uri/` behaviour,
    and the caching rules that make a deploy actually reach a browser.

    `html=True` already covers the directory case (`/admin/` -> index.html);
    this adds the extensionless one (`/login` -> login.html) so the URLs keep
    working exactly as they do behind deploy/nginx.conf.

    -----------------------------------------------------------------------
    WHY THE CACHE HEADERS ARE HERE
    -----------------------------------------------------------------------
    StaticFiles sends an ETag and a Last-Modified and NO Cache-Control. With no
    explicit policy a browser is free to invent one — the HTTP spec's heuristic
    is a fraction of the file's age — so it will happily serve a page from disk
    without asking whether it changed.

    That is fine for a picture and ruinous for HTML, because every asset on
    this site is cache-busted with `?v=`: bumping that version only works if
    the DOCUMENT naming the new version is itself fresh. A stale hotels.html
    keeps requesting last week's scripts, and no amount of version bumping
    reaches it. The symptom is a change that "works on one page and not the
    others" depending on which the visitor happened to hard-refresh.

    So the two kinds of file get opposite treatment:

      HTML                 no-cache — keep a copy, but ALWAYS revalidate. With
                           the ETag already being sent this is nearly free: an
                           unchanged page answers 304 with no body.
      versioned assets     immutable for a year. Safe precisely because the URL
                           changes when the content does, which is what `?v=`
                           is for.
      everything else      an hour, revalidated after. Images and fonts change
                           rarely and are not correctness-critical.
    """

    def is_not_modified(self, response_headers, request_headers) -> bool:
        return super().is_not_modified(response_headers, request_headers)

    async def get_response(self, path: str, scope):
        response = await self._resolve(path, scope)
        self._apply_cache_policy(response, path, scope)
        return response

    async def _resolve(self, path: str, scope):
        # nginx's `try_files $uri $uri.html`: a clean URL like `/about` matches
        # no file, so the base StaticFiles answers 404 and we retry `about.html`.
        #
        # THE CATCH IS *HOW* StaticFiles SAYS 404, and it is not one way.
        # With `html=True` and a `frontend/404.html` on disk, Starlette >=0.38
        # does not raise for a missing path - it RETURNS that 404.html as a 404
        # response. Without a 404.html (and on older Starlette) it RAISES
        # StarletteHTTPException instead. Both mean exactly the same thing here,
        # so both must trigger the `.html` retry. The previous version caught
        # only the raised form, so once a 404.html existed every extensionless
        # URL on the site silently served the 404 page while its `.html` twin
        # worked - which is the regression tests/verify_canonical.py now guards.
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and path and not path.endswith(".html"):
                twin = await self._html_twin(path, scope)
                if twin is not None:
                    return twin
            raise
        if response.status_code == 404 and path and not path.endswith(".html"):
            twin = await self._html_twin(path, scope)
            if twin is not None:
                return twin
        return response

    async def _html_twin(self, path: str, scope):
        """The `<path>.html` document if it resolves, otherwise None.

        This is what turns a 404 on a clean URL into the file behind it, while
        leaving a genuinely unknown URL as the 404 it already is: an unknown
        `/nope` retries `nope.html`, which is also absent, so this returns None
        and the original 404 (the 404.html page) stands."""
        try:
            twin = await super().get_response(f"{path}.html", scope)
        except StarletteHTTPException:
            return None
        return twin if twin.status_code < 400 else None

    @staticmethod
    def _apply_cache_policy(response, path: str, scope) -> None:
        media = (response.headers.get("content-type") or "").split(";")[0].strip()
        # The directory and extensionless cases both end up serving HTML, so the
        # content type is what decides rather than the requested path.
        if media == "text/html":
            # no-store, not no-cache. no-cache only asks the browser to
            # revalidate, and a plain open (a typed or bookmarked URL, a tab
            # restored, a link) was still seen showing the previous page from
            # disk until it was refreshed - which defeats the version tags the
            # page names. no-store forbids reusing a saved copy at all, so every
            # open gets the current document (15 KB; the assets stay cached).
            response.headers["Cache-Control"] = "no-store"
            return
        # `?v=` (or any query) means the URL identifies this exact content.
        if scope.get("query_string"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return
        # Code with no version tag has nothing to tell a browser that it changed,
        # so it is revalidated on every load (an ETag makes that a cheap 304)
        # rather than trusted for an hour.
        if media in ("text/javascript", "application/javascript", "text/css", "application/json"):
            response.headers["Cache-Control"] = "no-cache"
            return
        response.headers["Cache-Control"] = "public, max-age=3600, must-revalidate"


if FRONTEND_DIR.is_dir():
    # -----------------------------------------------------------------------
    # /destination/{slug} — one page, every destination.
    # -----------------------------------------------------------------------
    # The static mount resolves `/login` to `login.html`, but it has no concept
    # of a dynamic segment: `/destination/goa` would look for a file at
    # `destination/goa`, not find one, and 404. The alternatives were a file per
    # destination — which is hardcoding the very thing that must stay
    # data-driven — or a query string, which was not what was asked for.
    #
    # So this route serves ONE html file for any slug. It deliberately does not
    # check whether the destination exists: that check belongs to the API the
    # page then calls, and doing it here would mean a database round trip
    # before a single byte of HTML, on a page whose first job is to render a
    # loading state. An unknown slug therefore loads the page and the page
    # reports "destination not found" — which is also what a direct link to a
    # since-deleted destination should do.
    #
    # Registered BEFORE the mount below, because the mount matches everything.
    #
    # THE DESTINATION FLOW IS TWO PAGES NOW: Destination -> its famous locations
    # -> hotels around one location. /destination/{slug} used to BE the hotels
    # page; it is the locations page (destination.html), and each location's
    # "View Hotels" opens /hotels/{destination}/{location}, which is the same
    # destination-hotels.html as before with the location fixed by its path.
    # Neither route checks that the place exists, for the reason above.
    _DESTINATION_PAGE = FRONTEND_DIR / "destination.html"
    _LOCATION_HOTELS_PAGE = FRONTEND_DIR / "destination-hotels.html"
    _LOCATION_PAGE = FRONTEND_DIR / "location.html"
    _PACKAGE_PAGE = FRONTEND_DIR / "package.html"

    def _page(path):
        return FileResponse(
            path,
            media_type="text/html",
            # Same rule the static mount applies to HTML: always revalidate, so
            # a deploy actually reaches a browser that has been here before.
            headers={"Cache-Control": "no-cache, must-revalidate"},
        )

    # The page a ticket's QR code opens. One html file for any token; the token is
    # checked by /api/tickets/verify/{token}, not here (same reason as above).
    @app.get("/ticket/verify/{token}", include_in_schema=False)
    def ticket_verify_page(token: str):                   # noqa: ARG001 - read by the page
        return _page(FRONTEND_DIR / "ticket-verify.html")

    @app.get("/destination/{slug}", include_in_schema=False)
    def destination_page(slug: str):                      # noqa: ARG001 — read by the page, not here
        return _page(_DESTINATION_PAGE)

    # One famous place. TWO SEGMENTS UNDER /destination, which is why it is
    # declared after the one-segment route above: FastAPI matches in order and
    # /destination/{slug} would otherwise swallow nothing here, but the pair
    # reads as a hierarchy and should stay in that order for the next reader.
    @app.get("/destination/{slug}/{place}", include_in_schema=False)
    def location_page(slug: str, place: str):             # noqa: ARG001 - read by the page
        return _page(_LOCATION_PAGE)

    @app.get("/hotels/{destination}/{location}", include_in_schema=False)
    def location_hotels_page(destination: str, location: str):  # noqa: ARG001 — read by the page
        return _page(_LOCATION_HOTELS_PAGE)

    # ONE TOUR PACKAGE, ON ITS OWN URL. The package journey is Tour Packages ->
    # a shelf (domestic / pilgrimage / international) -> the list -> THIS ->
    # the booking flow. It needs a real address for the same reasons the
    # landmark pages do: a package is a thing somebody sends to the person
    # they are travelling with, and a modal cannot be linked to.
    #
    # The id in the path is not checked here - the page loads, asks the API
    # and reports "package not found" itself, exactly as the destination
    # pages do above.
    # TWO PATHS, ONE PAGE. /package-details/{id} is what the listing links to
    # and what the flow is specified as; /package/{id} is kept because it was
    # shipped first and a URL that has been in a browser's history should not
    # start 404ing. The page takes the id from the last segment either way.
    @app.get("/package/{package_id}", include_in_schema=False)
    @app.get("/package-details/{package_id}", include_in_schema=False)
    def package_page(package_id: str):                    # noqa: ARG001 - read by the page
        return _page(_PACKAGE_PAGE)

    # -----------------------------------------------------------------------
    # LEGACY `.html` URLS -> CLEAN URLS (301).
    # -----------------------------------------------------------------------
    # The public site's canonical addresses are extensionless (/flights, not
    # /flights.html) and every link the site generates now uses them. The old
    # addresses are still in bookmarks, search indexes, emails and other sites,
    # so they answer with a PERMANENT redirect rather than a second copy of the
    # page: one URL per page for search engines, and no duplicate content.
    #
    # AN EXPLICIT LIST, NOT A PATTERN. Only the pages named here redirect. A
    # `*.html -> *` rule would also catch the template pages that are served at
    # dynamic routes (destination.html, package.html ...), the partner/portal
    # sign-in pages, and anything added to frontend/ later without anyone
    # deciding it should move. Portal directories (/admin/, /merchant/,
    # /customer/ ...) are not in the list and are matched by nothing here:
    # `/admin/index.html` is a different path from `/index.html`.
    #
    # THIS IS THE ONLY PLACE THE REDIRECT LIVES. Caddy (deploy/Caddyfile) proxies
    # every path to this app untouched, so a second rule there would only
    # duplicate this one and could drift from it.
    #
    # The query string is carried over byte-for-byte (`?signin=1`, search
    # parameters, `?token=` reset links); a #fragment never reaches the server
    # and the browser re-applies it to the redirect target on its own.
    # Registered BEFORE the static mount below, because the mount matches all.
    def _make_legacy_redirect(target: str):
        # A closure, NOT a default argument: FastAPI turns a parameter with a
        # default into a query parameter, which would let `?target=...` choose
        # where the redirect goes (an open redirect). The target is fixed here.
        def _legacy_redirect(request: Request):
            query = request.scope.get("query_string", b"").decode("latin-1")
            return RedirectResponse(
                target + (f"?{query}" if query else ""),
                status_code=301,
                # Permanent, but not forever: an hour keeps a bad rule from
                # being pinned in browsers for good while still saving the hop.
                headers={"Cache-Control": "public, max-age=3600"},
            )
        return _legacy_redirect

    # NOT `_page`: that name is the file-response helper above, which every
    # dynamic route below calls. Reusing it as a loop variable replaced the
    # function with a string and broke /destination/{slug} and friends.
    for _legacy_name in LEGACY_HTML_REDIRECTS:
        app.add_api_route(
            f"/{_legacy_name}.html",
            _make_legacy_redirect("/" if _legacy_name == "index" else f"/{_legacy_name}"),
            methods=["GET", "HEAD"], include_in_schema=False,
            name=f"legacy_html_redirect_{_legacy_name.replace('-', '_')}",
        )

    # Mounted last so every API route above wins the match first.
    app.mount("/", CleanUrlStaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    logger.info("Serving static frontend from %s", FRONTEND_DIR)
else:
    logger.warning("No frontend directory at %s - serving the API only.", FRONTEND_DIR)
