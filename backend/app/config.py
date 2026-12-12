from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    #: The RUNTIME application database URL — used ONLY by the application engine
    #: in app/database/session.py. In a role-separated deployment this is the
    #: least-privilege runtime role (DML only, no DDL). Alembic never uses it
    #: directly; see ``alembic_url`` and ``migration_database_url`` below.
    database_url: str
    #: Optional MIGRATION database URL — used ONLY by Alembic (backend/alembic/env.py).
    #: Set this to the migration/owner role (CREATE + ownership) in environments
    #: that separate migration from runtime credentials. When unset, Alembic falls
    #: back to ``database_url`` so single-role local dev and CI keep working
    #: unchanged. The runtime application engine MUST NOT use this.
    migration_database_url: str | None = None
    #: Enforce verified TLS (sslmode=verify-full against the RDS CA bundle) on the
    #: runtime database connection when ``deployed`` is true. Default True keeps
    #: production — which talks to RDS over TLS — unchanged. Set False ONLY where the
    #: deployed database is a trusted, network-isolated Postgres with no TLS (e.g. the
    #: staging compose stack, whose postgres container publishes no host port and is
    #: reachable only on the internal compose network). Ignored when not deployed.
    database_require_ssl: bool = True
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    reset_token_expire_minutes: int = 60
    cors_origins: str = "http://127.0.0.1:5500,http://localhost:5500"
    debug: bool = False

    # Base URL of the deployed frontend, used to build the absolute link sent in
    # password-reset emails (the API itself only ever returns a relative path).
    frontend_base_url: str = "http://localhost:8420"

    # SMTP for transactional email (currently just password-reset links). If
    # smtp_host is unset, email sending is skipped and a warning is logged —
    # the reset flow still works via the admin "reset customer password" action.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    smtp_from_email: str | None = None
    smtp_from_name: str = "JackPots World Tours & Travels"

    # ------------------------------------------------------------------ SMS
    # Configurable SMS provider adapter (Phase 2 Bug 1). The platform has never
    # sent SMS; this is the seam. ``sms_provider`` names the adapter and
    # ``sms_enabled`` is the master switch — OFF by default so no code path can
    # send a live SMS until a deployment deliberately turns it on and configures
    # a real provider. With it off, the adapter is a no-op that records the
    # attempt as suppressed, exactly as ``lifecycle_emails_enabled`` gates mail.
    #
    #   console  -> logs a one-line, number-masked record and "sends" nothing.
    #               The default, and what tests and local/dev use.
    #   http     -> POSTs to a generic HTTP gateway (``sms_http_*`` below). The
    #               one real adapter; credentials come from the environment and
    #               are never logged.
    sms_enabled: bool = False
    sms_provider: str = "console"
    #: The alphanumeric/short-code sender id shown to the recipient. Not a
    #: secret; providers that ignore it simply drop it.
    sms_sender_id: str = "JKPOTS"
    #: Generic HTTP gateway for ``sms_provider = "http"``. The body is posted as
    #: form fields named by ``sms_http_*_field``; the api key goes in a bearer
    #: header. All optional so an unconfigured "http" provider fails closed
    #: (recorded failed) rather than raising.
    sms_http_url: str | None = None
    sms_http_api_key: str | None = None
    sms_http_to_field: str = "to"
    sms_http_body_field: str = "message"
    sms_http_sender_field: str = "sender"
    sms_http_timeout_seconds: int = 10

    # -------------------------------------------------- Booking confirmations
    # Customer booking-confirmation email/SMS (Phase 2 Bug 1). A confirmed
    # booking enqueues one delivery row per channel in the SAME transaction that
    # confirms it (atomic, idempotent per booking_ref+channel); a background
    # sweep then sends them best-effort and records the outcome, so a slow or
    # failing provider never rolls back a confirmation or blocks the request.
    booking_confirmation_enabled: bool = True
    booking_confirmation_sweep_enabled: bool = True
    #: Minutes between outbox sweeps. Clamped to >= 60s at the loop like the
    #: other sweeps, but the default is intentionally tighter than the 15-minute
    #: completion sweep — a customer expects their confirmation promptly.
    booking_confirmation_sweep_interval_minutes: int = 1
    booking_confirmation_batch_size: int = 100
    #: A delivery is retried on failure up to this many attempts, then parked as
    #: permanently failed and surfaced to staff. Keeps a dead address or a
    #: misconfigured provider from being retried forever.
    booking_confirmation_max_attempts: int = 5

    #: H2 Phase 1 — how long a hotel room-night HOLD survives before it lapses.
    #: A booking is written with its nights held; payment confirmation turns the
    #: hold permanent, and an unpaid/abandoned booking's holds expire after this
    #: many minutes and free the night again (so a dropped checkout never blocks
    #: inventory forever). Must comfortably exceed a normal checkout.
    hotel_reservation_hold_minutes: int = 30

    # THIS IS A DEV/TEST HOST: never email login OTPs, return them in the API
    # response instead. Local and CI only.
    #
    # Whether SMTP exists and whether OTPs are emailed used to be the same
    # question: no SMTP meant dev delivery meant the code came back in
    # `dev_otp`. Configuring SMTP so the CONTACT FORM could send mail therefore
    # silently switched every login to email delivery as well, and the test
    # suite — which reads `dev_otp` from the login response — could no longer
    # sign in at all. Each failed attempt still spent one of the five OTP
    # requests an account gets per hour, so the suite locked itself out within
    # a single run.
    #
    # This flag separates the two. SMTP still carries the contact form, the
    # password-reset link and everything else; OTP delivery is forced to dev
    # mode here, so codes are logged and returned rather than mailed to the
    # fake addresses the fixtures use — which also keeps a suite run from
    # spending dozens of sends against the real mailbox's daily quota.
    #
    # It defaults to False, so a host that sets nothing behaves exactly as it
    # always did. NEVER set it on a deployed host: it hands anyone who knows a
    # password the second factor as well.
    otp_dev_echo: bool = False

    # True on a deployed host, and set by deploy/docker-compose.yml itself —
    # in `environment:`, which overrides the server's backend/.env — so it
    # cannot be forgotten or copied away with a .env file.
    #
    # It matters more than otp_dev_echo's warning suggests since the customer
    # sign-in became passwordless (/api/customer/auth/request-otp): a code
    # returned in the API response there is not a second factor handed over,
    # it is the WHOLE sign-in — anyone could type a customer's email and read
    # the code back. So on a deployed host customer codes are always emailed
    # and never returned, whatever otp_dev_echo or SMTP say, and a code that
    # cannot be emailed fails the request instead of falling back to dev mode.
    # Locally it stays False and nothing changes.
    deployed: bool = False

    # Where booking-request documents (passports, visas, IDs) are written.
    # Deliberately OUTSIDE any served directory and never mounted with
    # StaticFiles — these files are returned only through an authenticated
    # endpoint that re-checks merchant scope on every read. Point this at a
    # volume with restricted filesystem permissions in production.
    upload_root: str = str(BACKEND_DIR.parent / "uploads")
    #: Per-file cap, in megabytes. A passport scan is well under this.
    max_upload_mb: int = 10

    #: Inbox alerted when a visa enquiry arrives or a customer uploads a
    #: requested document. Unset = the business inbox the contact form uses.
    visa_desk_email: str | None = None

    # Where those documents are actually stored: "local" (the machine's own
    # disk, at upload_root) or "s3". Use s3 wherever the server is disposable —
    # on EC2 an instance refresh takes its disk with it, and these files must
    # outlive any one server. The bucket must be private; downloads are proxied
    # through the authenticated endpoint either way, never served by URL.
    storage_backend: str = "local"
    s3_bucket: str | None = None
    s3_region: str | None = None
    #: Key prefix inside the bucket, so one bucket can hold other things safely.
    s3_prefix: str = "documents"
    #: Override only for an S3-compatible service or a local test double.
    s3_endpoint_url: str | None = None
    #: Server-side encryption. "AES256" is S3-managed keys; set to a KMS mode
    #: only alongside a key policy that the instance role can actually use.
    s3_sse: str = "AES256"

    # -----------------------------------------------------------------------
    # Passport scanning (CR-8).
    # -----------------------------------------------------------------------
    # OFF by default, and "off" is a real answer rather than a fault: a
    # deployment that has never configured OCR renders no Scan button at all,
    # exactly as it does for SMTP. These settings went missing from this file
    # while the CR-8 branch sat untracked, which left get_provider() reading
    # attributes that did not exist -- an AttributeError on import rather than
    # the orderly "unavailable" the factory was written to give.
    #
    # WHICH PROVIDER READS THE DOCUMENT:
    #   "none"       -- no scanning offered (default)
    #   "local"      -- read on this server, no vendor, no credentials
    #   "azure"      -- Azure Document Intelligence
    #   "miniailive" -- MiniAiLive ID Document Recognition server
    # "simulated" is refused by name in the factory: it fabricated a passenger
    # from the checksum of the upload and never opened the image.
    ocr_provider: str = "none"
    #: How long any provider gets before the scan is abandoned as a timeout.
    ocr_timeout_seconds: float = 30.0
    #: How long the HTTP request itself waits for a result before handing back
    #: a job id for the form to poll. Keeps a slow read off the request thread
    #: without making the merchant wait on a spinner that may not resolve.
    ocr_inline_wait_seconds: float = 8.0

    #: Azure Document Intelligence. Both must be set for OCR_PROVIDER=azure;
    #: the provider refuses at construction rather than on the first scan.
    ocr_azure_endpoint: str | None = None
    ocr_azure_key: str | None = None
    ocr_azure_model: str = "prebuilt-idDocument"
    ocr_azure_api_version: str = "2024-11-30"

    #: Local extraction. dpi is the render resolution for PDF input; raising it
    #: costs time and helps only if the source is genuinely higher-resolution.
    ocr_local_dpi: int = 300
    ocr_local_max_pages: int = 2

    #: MiniAiLive ID Document Recognition. The BACKEND is the only component
    #: that may talk to it -- never the browser -- so none of this is ever
    #: serialised into a page or an API response.
    #:
    #: NOTE ON THE TIMEOUT NAME: the integration brief specifies
    #: MINIAILIVE_TIMEOUT=30000, i.e. milliseconds. Every other timeout in this
    #: codebase is seconds, and a 30000 dropped into a seconds field is an
    #: eight-hour hang rather than a visible misconfiguration, so the unit is
    #: in the name here and the value is seconds.
    miniailive_base_url: str = "http://127.0.0.1:8082"
    miniailive_id_endpoint: str = "/api/check_id"
    miniailive_timeout_seconds: float = 30.0
    #: Sent as the licence/API credential if the installed server requires one.
    miniailive_api_key: str | None = None

    #: The six-month rule. A passport must remain valid for this many months
    #: BEYOND the travel date or the passenger cannot be submitted. Applies to
    #: a scanned expiry exactly as it does to a typed one.
    passport_validity_months: int = 6

    # -----------------------------------------------------------------------
    # Taking money from a customer (B2C package/flight/hotel checkout).
    # -----------------------------------------------------------------------
    # OFF by default, and "off" is a real answer rather than a fault: a
    # deployment that has never configured payments shows the honest "no
    # payment is taken yet" notice the checkout already renders, exactly as it
    # does for SMTP and for OCR.
    #
    # THIS IS THE B2C SIDE ONLY. The merchant wallet, wallet_topups and the
    # payments table are the B2B side and are untouched by any of it -- a
    # merchant tops up by bank transfer and an admin verifies it by hand, which
    # is a different mechanism with different rules.
    #
    #   "none"     -- no online payment offered (default)
    #   "hdfc"     -- HDFC SmartGateway, hosted payment page (HDFC_SG_* below)
    #   "mock"     -- takes no money, cannot report a success; local/CI only
    payment_provider: str = "none"

    #: "test" | "live". Guards two things: the mock provider refuses to be
    #: selected outside test, and a live host announces on every boot that it
    #: is taking real money. It does NOT choose the credentials -- the keys
    #: below do that, because test and live keys are simply different
    #: strings and a mismatch should fail at the provider rather than be
    #: second-guessed here.
    payment_environment: str = "test"

    #: "demo" | "real" | unset. DEMO is a local stand-in for a gateway we have
    #: not integrated yet: the checkout shows its payment methods and, on Pay,
    #: a "demo payment complete" screen -- no provider is opened and NOTHING is
    #: recorded as paid; the booking stays `pending` exactly as with no gateway.
    #: Unset means demo on a local host and real wherever DEPLOYED is true.
    #: Demo is REFUSED on a deployed host or with PAYMENT_ENVIRONMENT=live --
    #: see payments.payment_mode(). Real is the existing provider path above.
    payment_mode: str = ""

    #: SANDBOX PAYMENTS ON A DEPLOYED HOST -- TWO CONTROLS, BOTH OFF BY DEFAULT.
    #: A deployed (DEPLOYED=true) host collects through HDFC only with
    #: PAYMENT_ENVIRONMENT=live on a recognised HDFC PRODUCTION host. Anything
    #: else -- a UAT gateway, or a host that is not exactly a recognised one --
    #: is refused: a sandbox takes no money yet marks the booking confirmed,
    #: which on a public site is a customer told they paid when they did not.
    #: Controlled UAT on the live host (the bank's security audit needs exactly
    #: that) takes BOTH of these, on a recognised UAT host:
    #:
    #:   ALLOW_SANDBOX_PAYMENTS=true               the deliberate switch
    #:   SANDBOX_PAYMENT_CUSTOMER_IDS=11,42        who may open a checkout
    #:
    #: The flag alone allows nobody (an empty list is a closed door, never "all
    #: customers"), so forgetting the list cannot reopen the site. Callbacks for
    #: orders already open (return URL, webhook, reconcile, sweep) are never
    #: affected. See app/services/payments/sandbox_guard.py.
    allow_sandbox_payments: bool = False
    sandbox_payment_customer_ids: str = ""
    #: Apply the sandbox rules above on a NON-deployed host too (default off, so nothing
    #: changes for anyone who does not set it). For controlled HDFC UAT from a laptop
    #: through a tunnel: with it on, HDFC checkout needs ALLOW_SANDBOX_PAYMENTS=true, a
    #: non-empty SANDBOX_PAYMENT_CUSTOMER_IDS and a recognised UAT host, and only the
    #: listed customers may open one -- exactly as on a deployed host, without having to
    #: set DEPLOYED=true (which also changes OTP delivery, docs and other behaviour).
    enforce_sandbox_allowlist: bool = False
    #: EXPLICIT, TEMPORARY opt-in: let ANY signed-in customer open a sandbox checkout instead of
    #: only the ids in SANDBOX_PAYMENT_CUSTOMER_IDS. Default OFF. It still needs
    #: ALLOW_SANDBOX_PAYMENTS=true and a recognised UAT gateway host, and it never applies to
    #: production. A sandbox takes no money yet confirms the booking, so with this on every
    #: customer can "pay" for nothing: use it only for a supervised test (for example HDFC's own
    #: testers), and remove it afterwards. A loud warning is logged on every boot.
    sandbox_allow_all_customers: bool = False

    #: How long the provider gets to answer before the attempt is abandoned.
    #: A timeout on order creation is reported distinctly from a refusal,
    #: because after one we do not know whether an order exists and the retry
    #: must reuse the same idempotency key.
    payment_timeout_seconds: float = 20.0

    #: The deferred-event sweep. Phase 5 records a money-moving webhook and
    #: leaves it ``deferred``; Phase 6 verifies it against the provider. A
    #: delivery that arrived while the provider was unreachable, or while the
    #: payment was still in flight, stays deferred — this is what comes back
    #: for it. Without the sweep those events sit forever and a customer who
    #: paid never gets confirmed.
    payment_sweep_enabled: bool = True
    #: Minutes between passes. Short enough that a transient provider outage
    #: resolves within one booking session; long enough not to hammer the
    #: provider's API on a backlog that is waiting on something else.
    payment_sweep_interval_minutes: int = 5
    #: Events per pass. Bounded so one bad afternoon cannot turn a tick into an
    #: hour-long transaction.
    payment_sweep_batch_size: int = 100

    # -----------------------------------------------------------------------
    # Refunds (customer_refund_service). No refund is executed by importing or
    # configuring any of this: a refund moves only when an admin with
    # `refund.execute` initiates it against a captured payment.
    #: Maker-checker. A refund of at least this many minor units (paise) must be
    #: approved by a SECOND person holding `refund.authorize` before any money
    #: moves or is recorded as returned. 0 means EVERY refund needs a second
    #: approver -- the safe default for an action that sends money out.
    refund_approval_threshold_minor: int = 0
    #: Whether the periodic sweep also asks providers about refunds that are
    #: still `processing`. Reading only; it never submits a refund.
    refund_reconcile_enabled: bool = True
    #: A `processing` refund younger than this is left alone by the sweep, so it
    #: cannot race the request that created it.
    refund_reconcile_min_age_seconds: int = 120
    #: A refund still `processing` after this many hours is flagged stale.
    refund_stale_hours: int = 24

    # -----------------------------------------------------------------------
    # DEMO flight cancellation policy (flight_cancellation_policy.py).
    # -----------------------------------------------------------------------
    # The configurable rules behind the customer cancellation QUOTE in demo
    # supplier mode. They decide how much of the base fare the airline keeps as a
    # cancellation charge by how far ahead of departure the cancellation is made,
    # and which components come back. They compute an ESTIMATE only — no money
    # moves here; the real refund is customer_refund_service's job and is capped
    # at the captured amount. A live supplier (TBO) returns its own charges
    # through its adapter and never consults these.
    flight_cancel_far_days: int = 7          # >= this many days before departure: cheapest slab
    flight_cancel_mid_days: int = 2          # mid slab applies between mid and far days
    flight_cancel_base_pct_far: float = 25   # % of base fare kept as the charge, far slab
    flight_cancel_base_pct_mid: float = 50
    flight_cancel_base_pct_near: float = 100  # inside mid_days: base fare forfeited
    flight_cancel_taxes_refundable: bool = True
    flight_cancel_service_fee: float = 0      # flat platform fee kept from the refund

    # DEMO flight RESCHEDULE policy (flight_reschedule_policy.py). The flat change
    # fee kept on a date change; the fare difference (new - original, never
    # negative into the payable) is added on top. A reschedule is payable, never a
    # refund. A live supplier prices a reissue from its own offer instead.
    flight_reschedule_change_fee: float = 1500

    # -----------------------------------------------------------------------
    # HDFC SmartGateway (API integration, Basic Auth). PAYMENT_PROVIDER=hdfc.
    # See services/payments/hdfc_provider.py and docs/HDFC_SMARTGATEWAY.md.
    #
    # NONE OF THESE MAY REACH A BROWSER except the merchant id, which HDFC
    # itself sends to the frontend. The API key authenticates every call to
    # HDFC; the webhook password authenticates HDFC's calls to us; the response
    # key verifies the signed return URL.
    #
    # NO DEFAULT BASE URL, ON PURPOSE. UAT is https://smartgateway.hdfcuat.bank.in
    # per HDFC's docs; production is a deliberate configuration change, and the
    # adapter refuses the production host while PAYMENT_ENVIRONMENT is test.
    # -----------------------------------------------------------------------
    hdfc_sg_base_url: str | None = None
    #: Issued by the bank. Not a secret (HDFC sends it to the browser too).
    hdfc_sg_merchant_id: str | None = None
    #: Generated on the SmartGateway dashboard: Settings -> Security -> API Keys.
    hdfc_sg_api_key: str | None = None
    #: payment_page_client_id. Optional: "hdfcmaster" on the UAT host and the
    #: merchant id elsewhere, which is what HDFC's docs prescribe.
    hdfc_sg_client_id: str | None = None
    #: x-resellerid. HDFC documents the value "hdfc_reseller".
    hdfc_sg_reseller_id: str = "hdfc_reseller"
    #: Where HDFC sends the customer back. https, no query string (HDFC's rule).
    #: Optional: defaults to {FRONTEND_BASE_URL}/api/payments/hdfc/return.
    hdfc_sg_return_url: str | None = None
    #: The dashboard Webhook tab's username and password. HDFC sends them as
    #: Authorization: Basic base64(username:password) on every webhook.
    hdfc_sg_webhook_username: str | None = None
    hdfc_sg_webhook_password: str | None = None
    #: Optional. The dashboard "Response Key", used when "Use signed response"
    #: is on. With it set, a return without a valid signature is not believed.
    hdfc_sg_response_key: str | None = None
    #: How long HDFC gets to answer. A timeout is "unknown", never "failed".
    hdfc_sg_timeout_seconds: float = 20.0

    # -----------------------------------------------------------------------
    # HDFC UAT audit login — email + password, NO OTP, ONE account only.
    # -----------------------------------------------------------------------
    # HDFC's security audit needs to sign into a dedicated test account with an
    # email and a password. The normal customer sign-in is passwordless
    # (/request-otp -> emailed code -> /verify-otp), and on a deployed host the
    # code is ALWAYS emailed and never returned — which an auditor with no
    # access to that mailbox cannot complete. This names the ONE customer id
    # allowed to use POST /api/customer/auth/uat-login, which verifies a password
    # with the existing customer_auth_service and issues the ORDINARY customer
    # session, skipping only the OTP step — for this id and no other.
    #
    # FAIL-CLOSED, OFF BY DEFAULT. Unset / empty / anything that is not a plain
    # integer disables the endpoint entirely (it answers 404, as if the route did
    # not exist), so a fresh checkout, CI, and above all production — which never
    # sets this — have no password-only login at all. Typed as a raw string, not
    # int, on purpose: an int field makes pydantic REJECT an unparseable value and
    # crash the process at boot, and a crash is NOT "disabled". Read
    # ``hdfc_uat_login_customer_id_int`` (the property below) everywhere, never
    # this raw field.
    #
    # It is ALSO refused on any production-looking host regardless of this value
    # (see app/routers/customer_auth.py), so even copied into a production .env by
    # mistake it cannot turn password-only login on there.
    hdfc_uat_login_customer_id: str | None = None

    @property
    def hdfc_uat_login_customer_id_int(self) -> int | None:
        """The single customer id allowed the UAT password login, or None (off).

        Fail-closed: None / empty / whitespace / any non-integer value → None.
        """
        raw = (self.hdfc_uat_login_customer_id or "").strip()
        if raw.isascii() and raw.isdigit():
            return int(raw)
        return None

    #: EXPLICIT site-hostname allowlist for the UAT audit login (POST
    #: /api/customer/auth/uat-login), ON TOP OF the production refusal above.
    #: Comma-separated; each is compared case-insensitively against the request's
    #: own Host — the external hostname the reverse proxy (Caddy) forwards
    #: unchanged. Defaults to the UAT site and nothing else. Fail-closed: an empty
    #: value allows NO host, so the endpoint stays 404 everywhere until a host is
    #: named. The production hostname is deliberately absent and must never be
    #: added here — password-only login belongs on UAT only.
    uat_login_allowed_hosts: str = "uat.jackpotsworldtours.com"

    @property
    def uat_login_allowed_host_set(self) -> frozenset[str]:
        """The lowercased hostnames the UAT password login may be served on."""
        raw = self.uat_login_allowed_hosts or ""
        return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())

    # -----------------------------------------------------------------------
    # Which emails actually leave the building.
    # -----------------------------------------------------------------------
    # OFF, and that is the intended production posture. The platform notifies
    # people about roughly thirty lifecycle events — enquiry raised, quotation
    # sent, booking approved, ticket issued, wallet credited, payment approved —
    # and all of them are things the merchant sees in the portal the moment they
    # happen. Mailing every one turned an active account into a mailbox nobody
    # reads, and the in-app notification is the record either way.
    #
    # WHAT THIS DOES **NOT** TOUCH: the Login OTP and the password-reset mail.
    # Those are the two messages a person cannot get *in* the portal, because
    # they are how you get into it. They call ``email_service`` directly and
    # never pass through ``delivery_service.deliver``, so this flag cannot
    # switch them off — see the module docstring there.
    #
    # A FLAG RATHER THAN A DELETION. The M5 delivery machinery — per-merchant
    # opt-out, msg_logs recording every attempt, the failed-send screen — is
    # intact and correct; what changed is the business's answer to "should we
    # mail this?". Setting LIFECYCLE_EMAILS_ENABLED=true restores the previous
    # behaviour in full, which is also how the verification suite exercises the
    # send path without mailing anyone during an ordinary run.
    lifecycle_emails_enabled: bool = False

    # -----------------------------------------------------------------------
    # Group booking size.
    # -----------------------------------------------------------------------
    # The largest party a GROUP booking may carry, and the only place that
    # number is written. Groups are corporate, tour, pilgrimage, educational and
    # event travel, so the 99 that bounds an ordinary booking is not a ceiling
    # they should inherit.
    #
    # ONE SETTING, TWO GATES, DELIBERATELY. It bounds both the "Number of
    # Passengers" a group enquiry may state and the row count an uploaded
    # manifest may carry (``group_booking_service.MAX_ROWS``). Two numbers here
    # is how a merchant enquires for 400 seats and is then refused the sheet
    # that lists them — the contradiction has to be unrepresentable, not merely
    # avoided by keeping two constants in step.
    #
    # ONE WAY AND ROUND TRIP ARE UNAFFECTED. Their 99 is enforced in
    # ``EnquiryCreate._check`` against ``trip_type``, not by this setting.
    group_booking_max_passengers: int = 1000

    # -----------------------------------------------------------------------
    # Automatic booking completion (booking_completion_service).
    # -----------------------------------------------------------------------
    # A ticketed booking becomes Completed once its scheduled journey is over,
    # on a timer rather than by an Admin pressing a button. All four knobs have
    # working defaults; none needs to be set for the feature to run.
    booking_completion_enabled: bool = True
    #: How often the sweep runs. Completion is never urgent to the minute — the
    #: journey ended whenever it ended — so this trades promptness for load, and
    #: a quarter of an hour is well inside the resolution anyone reads a booking
    #: status at.
    booking_completion_interval_minutes: int = 15
    #: Extra hours after the scheduled departure before a booking is considered
    #: finished. Zero implements the rule as specified — travel time has passed,
    #: so the booking is complete — and is the honest default, because the
    #: platform records a *departure* time and has never been told a flight
    #: duration or an arrival time. Raise it if the desk would rather a booking
    #: stayed Ticket Issued until the aircraft has plausibly landed.
    booking_completion_buffer_hours: int = 0
    #: Most a single sweep will complete. Only ever reached on the first run
    #: after this shipped (every booking ticketed for a journey already behind
    #: us completes at once); after that a tick has a handful at most. Bounded
    #: so that first run cannot become one enormous transaction.
    booking_completion_batch_size: int = 500
    #: Minutes east of UTC that bare travel dates and "HH:MM" departure times
    #: are written in. 330 is IST, which is where this business and every
    #: departure board it quotes actually are. It is NOT the server's timezone —
    #: every real timestamp in this database is UTC and stays UTC; this exists
    #: only to turn "10 Aug, 09:30" into an instant.
    booking_local_utc_offset_minutes: int = 330

    # -----------------------------------------------------------------------
    # Partner Assistant (services/assistant).
    # -----------------------------------------------------------------------
    # The merchant-facing assistant in the Classic portal. Same provider shape
    # as passport OCR: a name here, a deterministic default that needs no
    # vendor, and no vendor string outside services/assistant/.
    #
    #   none        the built-in keyword matcher. THE DEFAULT, and a complete
    #               feature — every capability works, no key, no network call.
    #   anthropic   Claude classifies the merchant's phrasing instead. Needs
    #               ASSISTANT_API_KEY and the 'anthropic' package.
    #
    # WHAT THE MODEL IS FOR, AND WHY THIS IS SAFE TO TURN ON. It decides *what
    # was asked*, never *what the answer is*: its whole output is one member of
    # a Python enum plus, at most, a reference copied out of the merchant's own
    # sentence. It is never shown a balance, a booking, a fare or a passenger,
    # so it cannot state one wrongly. Every figure a merchant sees is fetched
    # afterwards by the browser, under that merchant's own token, from the same
    # endpoints the rest of the portal reads. Switching the provider off
    # therefore costs some tolerance for unusual phrasing and cannot change a
    # number on any screen.
    assistant_enabled: bool = True
    assistant_provider: str = "none"
    assistant_api_key: str | None = None
    #: Only consulted when the provider is 'anthropic'.
    assistant_model: str = "claude-opus-5"
    #: Kept short deliberately: this sits in front of a chat box, and falling
    #: back to the keyword matcher is a better answer than a spinner.
    assistant_timeout_seconds: float = 12.0
    #: Messages per IP per minute. Low enough that a stuck client cannot bill an
    #: afternoon of classifications, high enough for the way the panel is
    #: actually used: the quick-action chips each cost a call, so a merchant who
    #: opens the assistant and taps through half of them before typing anything
    #: is already at a dozen inside a few seconds. 20 left almost no headroom
    #: over that; 30 keeps two clear bursts and is still nowhere near a script.
    assistant_rate_per_minute: int = 30

    # --- Gaming Tour Packages: FAIL-CLOSED feature flag (Stage 1A) ---
    # Bound to env GAMING_TOUR_PACKAGES_ENABLED. Deliberately typed as a raw
    # string, not bool: a bool field makes pydantic REJECT an unparseable value
    # and crash the process at startup, and a crash is NOT the same as
    # "disabled". Here, any value that is missing, empty, unreadable, or not an
    # explicit truthy token leaves Gaming DISABLED. Read `gaming_enabled` (the
    # property below) everywhere — never this raw field directly.
    gaming_tour_packages_enabled: str | None = None

    @property
    def gaming_enabled(self) -> bool:
        """True only when Gaming Tour Packages are EXPLICITLY enabled.

        Fail-closed: None / empty / whitespace / "false" / any unrecognised
        value → False. Only "true"/"1"/"yes"/"on" (case-insensitive) → True.
        """
        raw = (self.gaming_tour_packages_enabled or "").strip().lower()
        return raw in {"true", "1", "yes", "on"}

    # -----------------------------------------------------------------------
    # Travel Assistant (services/travel_ai_assistant + services/travel_ai).
    # -----------------------------------------------------------------------
    # The CUSTOMER-facing one — the panel and the voice popup on the landing
    # page. Same shape again, and for the same reason: the understanding is
    # swappable, the answer is not.
    #
    #   none     the built-in reader. THE DEFAULT, and a complete feature: it
    #            is what every rule in the brief is written against, it needs
    #            no vendor, no key and no network call, and it is what runs
    #            when a model is unreachable, slow or talking nonsense.
    #   openai   an OpenAI-compatible chat endpoint classifies the sentence
    #            first. Needs TRAVEL_AI_API_KEY.
    #   local    the same wire protocol pointed at a model you host yourself
    #            (Ollama, vLLM, LM Studio). Needs TRAVEL_AI_BASE_URL and no key.
    #
    # WHAT THE MODEL IS ALLOWED TO DECIDE. One intent name out of a fixed list,
    # and the place names it copies OUT OF THE TRAVELLER'S OWN SENTENCE — every
    # one of which is checked back against that sentence before it is used. It
    # never writes the reply, never sees a fare, a room, a booking or a
    # passenger, and cannot reach the database. So the worst a bad answer from
    # it can do is open the wrong search screen, which the rules then would
    # have opened correctly; it can never state a price or an availability,
    # because no part of this feature knows one.
    travel_ai_provider: str = "none"
    travel_ai_api_key: str | None = None
    #: OpenAI-compatible base. Point it at a local server for 'local'.
    travel_ai_base_url: str = "https://api.openai.com/v1"
    #: The model is configuration, never code. `gpt-6-luna` is OpenAI's small, low-cost
    #: tier that supports function calling (checked against the model list in OpenAI's
    #: docs, October 2026); change it here when that list changes — and confirm the
    #: name against your own account's available models before relying on it.
    travel_ai_model: str = "gpt-6-luna"
    #: Short on purpose. This sits in front of someone speaking into a
    #: microphone, and the rules answering instantly beats a spinner.
    travel_ai_timeout_seconds: float = 6.0
    #: Which wire format `plan` speaks: 'responses' (OpenAI's Responses API, the
    #: recommended one) or 'chat' (Chat Completions, which local servers speak). The
    #: 'local' provider defaults to 'chat'.
    travel_ai_api_style: str | None = None
    #: Optional reasoning effort for models that take one ('none', 'low', …). Left
    #: unset the parameter is not sent. Lower is faster and cheaper, and routing a
    #: sentence to one of eight tools needs no deliberation.
    travel_ai_reasoning_effort: str | None = None
    #: The model is consulted only for messages the rules do not settle, or that
    #: are this many words long or longer (natural, conversational phrasing). Short
    #: replies — "Delhi", "tomorrow", "Hotels in Goa" — never cost a model call.
    travel_ai_min_words: int = 7
    #: How long a conversation's search state is honoured. After this the next
    #: message starts a fresh search, so a stale destination or day cannot follow a
    #: traveller into an unrelated question.
    travel_ai_context_ttl_seconds: int = 1800

    # ------------------------------------------------- invoice identity ----
    # WHO THE INVOICE SAYS IT IS FROM, AND WHY MOST OF IT IS EMPTY.
    #
    # An invoice carries legal identifiers — GSTIN, PAN, CIN, a registered
    # office — and this platform has nowhere to read them from: there is no
    # company-profile table, and nothing in `merchants` describes US. So they
    # are settings, and every one of them defaults to the EMPTY STRING.
    #
    # THE EMPTY DEFAULT IS THE POINT, not an oversight waiting to be tidied. A
    # plausible-looking placeholder on a tax document is worse than a blank in
    # every direction: a merchant may file against it, it can be mistaken for a
    # real registration, and nothing downstream can tell an invented GSTIN from
    # a correct one. `invoice_service` prints the LABEL and leaves the value
    # blank for each of these, which states "we have not supplied this" — which
    # is true — rather than asserting a number nobody verified.
    #
    # Fill them in from the real certificates, via backend/.env, when they
    # exist. No code change is needed; the invoice starts printing them the
    # moment they are non-empty.
    #
    # Only two are populated here, and only because they are already published
    # on the product itself and carry no legal weight:
    company_legal_name: str = "JACKPOTS WORLD TOURS & TRAVELS"
    company_website: str = "jackpotsworldtours.com"

    company_regd_office: str = ""
    company_corp_office: str = ""
    company_email: str = ""
    company_phone: str = ""
    company_state: str = ""
    company_gstin: str = ""
    company_pan: str = ""
    company_cin: str = ""

    #: Terms printed at the foot of the invoice, one per line as
    #: ``LABEL|text``. Empty means the built-in neutral set is used — see
    #: ``invoice_service.NEUTRAL_TERMS``, which states only things that are
    #: true of this document and of airline tickets generally, and makes no
    #: claim about jurisdiction, payment terms or interest. Those are the
    #: clauses a business has to decide for itself, so they are left to be
    #: configured here rather than guessed.
    invoice_terms: str = ""

    # ------------------------------------------------- FLIGHT SUPPLIER ------
    # The flight SUPPLIER switch. "demo" (the default) is the seeded sample
    # provider the site runs on today — the frontend serves it client-side and
    # never calls the supplier. "tbo" activates the TBO adapter, and ONLY then
    # are TBO credentials read.
    # FLIGHT_SUPPLIER: "demo" (default, client-side sample) | "tbo" |
    # "mock". "mock" returns credential-free, clearly-labelled results in the TBO
    # adapter shape for local/CI end-to-end verification — NEVER for production.
    flight_supplier: str = "demo"

    # ----------------------------------------------------- TBO / TEKTRAVELS -
    # The CHOSEN sole supplier for BOTH flights and hotels (Travel Boutique
    # Online). One Authenticate (the SharedData service) issues a TokenId that
    # serves both products. The adapters live under integrations/tbo (flights +
    # shared auth) and integrations/tbo_hotel (hotels).
    #
    # NOTHING HERE MAY EVER REACH A BROWSER. The username/password identify the
    # API account; they are strictly server-side, never logged, and read in
    # exactly one place — integrations/tbo/shared.py. The switches
    # (flight_supplier_service / hotel_supplier_service) only go live when
    # FLIGHT_SUPPLIER / HOTEL_SUPPLIER names "tbo", so a fresh checkout — with
    # these four credentials unset — stays on the demo flights and catalogue
    # hotels it serves today. Absent credentials are NOT an error.
    #
    # EndUserIp is the PUBLIC IP of the calling server and MUST be whitelisted
    # with TBO or every call fails; it is a credential-grade setting, not a
    # cosmetic one. ClientId and UserName are TBO-assigned per account and
    # differ between UAT and production — do NOT default either to any value.
    # For THIS account (per TBO's 23-Nov credentials email) the UAT ClientId is
    # "ApiIntegrationNew" and the UAT UserName is "Jackpot". "HYDJ389" is a LIVE
    # PRODUCTION User ID and must NEVER be used for UAT. The passwords live only
    # in backend/.env (never here, never committed).
    tbo_client_id: str | None = None
    tbo_username: str | None = None
    tbo_password: str | None = None
    tbo_end_user_ip: str | None = None
    tbo_timeout_seconds: float = 30.0
    #: Certification capture: when set, every TBO call's full request/response
    #: JSON (Password/TokenId masked) is written under this directory.
    tbo_capture_dir: str | None = None
    #: HOST BASES. These default to the DOCUMENTED PRODUCTION hosts for
    #: reference and completeness. For SANDBOX testing they MUST be overridden
    #: (in backend/.env) with the exact sandbox base URLs from the Postman
    #: collection TBO issues with the account — sandbox paths/payloads are
    #: identical; only host, credentials and ClientId differ. Because the four
    #: credentials above are unset by default, no call is made to these hosts
    #: until TBO is deliberately activated.
    tbo_shared_base_url: str = "http://Sharedapi.tektravels.com/SharedData.svc/rest"
    tbo_air_base_url: str = "http://api.tektravels.com/BookingEngineService_Air/AirService.svc/rest"
    tbo_hotel_search_base_url: str = "https://affiliate.tektravels.com/HotelAPI"
    tbo_hotel_book_base_url: str = "https://HotelBE.tektravels.com/hotelservice.svc/rest"
    tbo_hotel_static_base_url: str = "http://api.tbotechnology.in/TBOHolidays_HotelAPI"

    # ----------------------------------------------------- TBO HOTEL STATIC -
    # DEDICATED STATIC-DATA CREDENTIALS for the TBO Holidays HotelAPI host
    # (``tbo_hotel_static_base_url``). TBO's support team issues a SEPARATE
    # username/password pair for pulling static content (CountryList, CityList,
    # TBOHotelCodeList, Hoteldetails) — not the agency's live API account. They
    # authenticate with HTTP Basic auth on that host only; they are never used
    # on Authenticate, Search, PreBook, Book or any classic HotelService call.
    #
    # LEAVING BOTH UNSET IS SUPPORTED: the static methods then send no
    # Authorization header, which is how the existing tests and a fresh
    # checkout behave. Supplying one without the other is treated as "unset" —
    # Basic auth needs the pair, and half of it is simply unavailable.
    #
    # NEVER logged, NEVER echoed and NEVER reach a browser: like the other TBO
    # secrets they live only in backend/.env on the server.
    tbo_hotel_static_username: str | None = None
    tbo_hotel_static_password: str | None = None

    # ------------------------------------------------------- HOTEL SUPPLIER -
    # The hotel SUPPLIER switch — the analogue of FLIGHT_SUPPLIER, which did not
    # exist for hotels before TBO. "catalogue" (the default) is the DATABASE
    # catalogue the site runs on today (customer_hotel_* tables): unchanged,
    # and what a fresh checkout serves. "tbo" activates the live hotel adapter
    # under integrations/tbo_hotel, and ONLY then are TBO credentials read.
    # HOTEL_SUPPLIER: "catalogue" (default, DB) | "tbo" | "mock". "mock" returns
    # credential-free, clearly-labelled supplier-shaped results for local/CI
    # end-to-end verification — NEVER for production.
    hotel_supplier: str = "catalogue"

    # --------------------------------------------------- CAB SUPPLIER -------
    # The cab SUPPLIER switch — the analogue of FLIGHT_SUPPLIER/HOTEL_SUPPLIER.
    # "fleet" (the default) is the site's own fleet, priced from the database
    # rate card: unchanged. "tripjack" activates the live adapter under
    # integrations/tripjack_cab, and ONLY then are TripJack credentials read.
    # "mock" returns credential-free, clearly-labelled supplier-shaped results
    # for local/CI end-to-end verification — NEVER for production. A customer
    # always sees ONE supplier's cards; the two are never merged.
    cab_supplier: str = "fleet"
    #: NEVER logged, NEVER echoed and NEVER reach a browser.
    tripjack_cab_api_key: str | None = None
    tripjack_cab_env: str = "uat"
    #: PLACEHOLDERS. Set the real UAT/production host in backend/.env before
    #: ever setting CAB_SUPPLIER=tripjack with a live key — these defaults are
    #: never dialled in "mock" mode (cab_supplier_service._MockClient takes
    #: over instead, with no network call at all).
    tripjack_cab_uat_base_url: str = "https://apitest-cabs.tripjack.com"
    tripjack_cab_prod_base_url: str = "https://tripjack.com"
    tripjack_cab_timeout_seconds: float = 30.0
    #: A clean, retryable refusal (5xx, or anything unrecognised) is retried up
    #: to this many times before tripjack_cab_booking_lifecycle gives up and
    #: marks the booking failed_permanent.
    tripjack_cab_max_retry_attempts: int = 5
    #: Identify OUR agency to TripJack on confirm_vendor_booking — never the
    #: customer's own contact details, which travel separately as `passenger`.
    tripjack_agent_email: str | None = None
    tripjack_agent_phone: str | None = None
    #: int | str, not just str: every downstream call site that takes an agent
    #: id (cab_supplier_service.confirm_vendor_booking, tripjack_cab_certification's
    #: own config, the Booking API payload builder in integrations/tripjack_cab/schemas.py)
    #: already types it ``int | str`` — TripJack's own doc gives a numeric-looking
    #: example ("617306") but the API itself has not been independently confirmed
    #: to require one type over the other, so this stays as permissive as the
    #: rest of the integration.
    tripjack_agent_id: int | str | None = None
    #: The ``paymentStatus`` value on TripJack's Get Booking Details response that
    #: means "the wallet debit actually succeeded". Left unset on purpose: the
    #: doc's only example shows "PENDING", never a success value, so nothing may
    #: be auto-confirmed as paid until a real UAT response establishes it. While
    #: this is None, every TripJack payment stops at payment_awaiting_manual_verification.
    tripjack_cab_payment_confirmation_value: str | None = None
    #: TripJack's own wallet/ledger user id for the Payment API call — distinct
    #: from the customer's HDFC payment, which never touches this module.
    tripjack_pay_user_id: str | None = None

    # ------------------------------------------------- GOOGLE SIGN-IN -------
    # "Continue with Google" for the customer portal, an ADDITIONAL method
    # beside OTP — never a replacement. The frontend uses Google Identity
    # Services to obtain an ID token; the backend verifies that token
    # (issuer, audience, expiry, signature via Google's JWKS) before it will
    # authenticate anyone. The client id is public and is exposed to the
    # browser on purpose; absent, the feature simply stays off and the button
    # is not shown.
    #
    # THE CLIENT SECRET IS NOT USED BY THE ID-TOKEN FLOW. It is kept here only
    # because the same Google OAuth client carries one and a future
    # authorization-code flow would need it; it must never reach a browser and
    # is never logged. Leave it blank for the current flow.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    #: Accepted issuers for a Google ID token, per Google's OIDC discovery.
    google_allowed_issuers: str = "https://accounts.google.com,accounts.google.com"
    #: How long the short-lived "finish sign-up" token (carrying the verified
    #: Google subject while the new customer supplies the one field Google does
    #: not provide — a mobile number) stays valid.
    google_pending_signup_ttl_minutes: int = 20

    # ------------------------------------------------ Loyalty & Rewards (DEMO) --
    #: Feature 3 "simulate-earn" is a DEMO-ONLY trigger that awards SIMULATED
    #: points with no monetary value. It is ON for local/dev so the demo works,
    #: but it is FORCED OFF on any deployed host (``deployed=True``) regardless of
    #: this flag — so a production host can never accidentally let a customer
    #: award themselves points. See ``loyalty_demo_earn_enabled`` and
    #: customer_loyalty.simulate_earn (which returns 404 when it is off).
    loyalty_demo_earn: bool = True

    @property
    def loyalty_demo_earn_enabled(self) -> bool:
        """True only when demo earning is enabled AND this is not a deployed host.

        The ``deployed`` term is the hard stop: setting LOYALTY_DEMO_EARN=true in a
        production environment still yields False, satisfying "production config
        cannot accidentally enable demo earning".
        """
        return bool(self.loyalty_demo_earn) and not self.deployed

    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="after")
    def _forbid_mock_supplier_when_deployed(self) -> "Settings":
        """A deployed host must never serve the credential-free mock suppliers.

        The mock flight/hotel providers exist only for local/CI end-to-end
        verification; selecting one on a deployed host would serve synthetic
        inventory to real customers. FAIL STARTUP with a clear error rather
        than silently falling back, so the misconfiguration is caught at boot.
        """
        if self.deployed:
            for var, value in (
                ("FLIGHT_SUPPLIER", (self.flight_supplier or "").strip().lower()),
                ("HOTEL_SUPPLIER", (self.hotel_supplier or "").strip().lower()),
                ("CAB_SUPPLIER", (self.cab_supplier or "").strip().lower()),
            ):
                if value == "mock":
                    raise ValueError(
                        f"{var}=mock is not permitted when DEPLOYED=true. The mock "
                        "supplier is credential-free and for local/CI only. Set "
                        f"{var} to a real provider (flights: demo/tbo; "
                        "hotels: catalogue/tbo; cabs: fleet/tripjack) or unset it "
                        "to use the default."
                    )
        return self

    # ---------------------------------------------------------------- CR-9 --
    #: Live chat fan-out and WebSocket tickets.
    #:
    #: REQUIRED IN ANY DEPLOYMENT RUNNING MORE THAN ONE WORKER, and this one
    #: runs two (`WEB_CONCURRENCY=2`). Gunicorn forks independent processes, so
    #: a chat connection registry held in Python memory is per-process: a
    #: customer on worker 1 and an agent on worker 2 never see each other and
    #: roughly half of all messages vanish with no error anywhere.
    #:
    #: Left unset, the app falls back to an in-process broker that is correct
    #: ONLY for a single worker. chat_broker.py warns loudly at start-up rather
    #: than letting that go unnoticed — the same shape as storage_backend's
    #: local/S3 split.
    redis_url: str | None = None
    #: How long a WebSocket ticket is valid. Short because it is exchanged
    #: immediately: the browser WebSocket constructor cannot send an
    #: Authorization header, so a one-time ticket stands in for it.
    chat_ticket_ttl_seconds: int = 60
    #: Per-socket send ceiling. A fast typist does not reach 20 messages in
    #: 10 seconds; a script does.
    chat_rate_burst: int = 20
    chat_rate_window_seconds: int = 10

    # ----------------------------------------------------------------- CR-10
    # Voice calling (WebRTC). Signalling rides the chat socket; MEDIA NEVER
    # TOUCHES THIS SERVER. These settings only describe how two browsers should
    # find each other.
    #
    #: Whether the call buttons appear at all. A kill switch that does not need
    #: a deploy to pull: a call feature that is misbehaving should be
    #: switch-offable while chat keeps working, because chat is the thing
    #: customers actually depend on.
    #: The git commit this process was deployed from, set by
    #: deploy/docker-compose.yml. "unknown" outside a deployment.
    app_commit: str = "unknown"
    voice_calls_enabled: bool = True
    #: Comma-separated STUN URLs. Google's public server is the default and is
    #: enough for most home and office networks: it tells a browser its own
    #: public address so the two peers can try to connect directly.
    stun_urls: str = "stun:stun.l.google.com:19302,stun:stun1.l.google.com:19302"
    #: TURN — and this one is not optional in practice, whatever its default
    #: suggests.
    #:
    #: STUN only works when at least one side can accept an inbound packet.
    #: Behind symmetric NAT or carrier-grade NAT it cannot, and the call fails
    #: with no error a customer can act on. India's mobile networks run CGNAT
    #: as standard — Jio and Airtel both — so a meaningful share of this
    #: customer base is exactly the population STUN does not serve. TURN relays
    #: the audio when a direct path cannot be found; without it those calls do
    #: not degrade, they simply never connect.
    #:
    #: Left empty the app still runs and still places calls, and
    #: `/api/customer/chat/ice` logs a warning saying which calls will fail.
    #: See docs/CR-10_VOICE_CALLS.md for the coturn deployment.
    #: coturn's `static-auth-secret`. WHEN SET, THIS WINS over the static
    #: username/password below and every browser gets its own credential that
    #: expires. See `call_signaling.ice_config`. Generated by
    #: deploy/setup-coturn.sh, which writes the same value into turnserver.conf.
    turn_static_auth_secret: str = ""
    #: How long a minted TURN credential lasts. An hour is far longer than any
    #: call and short enough that a scraped credential is worthless by the time
    #: anyone gets around to using it.
    turn_credential_ttl_seconds: int = 3600
    turn_urls: str = ""
    turn_username: str = ""
    turn_password: str = ""
    #: How long a browser may reuse an ICE config before asking again. Short,
    #: because TURN credentials are short-lived by design.
    ice_ttl_seconds: int = 3600

    @property
    def stun_url_list(self) -> list[str]:
        return [u.strip() for u in self.stun_urls.split(",") if u.strip()]

    @property
    def turn_url_list(self) -> list[str]:
        return [u.strip() for u in self.turn_urls.split(",") if u.strip()]

    @property
    def turn_configured(self) -> bool:
        """TURN is usable if there are URLs AND some way to authenticate."""
        if not self.turn_url_list:
            return False
        return bool(
            self.turn_static_auth_secret
            or (self.turn_username and self.turn_password)
        )

    @property
    def upload_root_path(self) -> Path:
        return Path(self.upload_root).resolve()

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def alembic_url(self) -> str:
        """The database URL Alembic connects with (backend/alembic/env.py).

        Prefers ``migration_database_url`` (the migration/owner role) when set.

        FAIL-CLOSED IN DEPLOYED ENVIRONMENTS: when ``deployed`` is true
        (staging/production) and ``migration_database_url`` is unset, this
        **raises** instead of silently falling back to the restricted runtime
        ``database_url`` — so a deployed migration can never run as the runtime
        role. A separate migration step must supply ``MIGRATION_DATABASE_URL``.

        LOCAL DEV / CI (``deployed`` false): falls back to ``database_url`` so
        single-role local dev and CI behave exactly as before.

        The runtime application engine (app/database/session.py) never uses this
        — it always uses ``database_url`` — which is what isolates the migration
        credential from all runtime code."""
        if self.migration_database_url:
            return self.migration_database_url
        if self.deployed:
            raise RuntimeError(
                "MIGRATION_DATABASE_URL is required to run database migrations in a "
                "deployed (staging/production) environment. Refusing to fall back to the "
                "runtime DATABASE_URL — set MIGRATION_DATABASE_URL for the separate "
                "migration step (see deploy/migrate.sh)."
            )
        return self.database_url

settings = Settings()
