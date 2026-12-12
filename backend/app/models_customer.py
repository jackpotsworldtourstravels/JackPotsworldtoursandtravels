"""SQLAlchemy models for the Customer Portal (V1) — migration 0044.

Standalone module, like ``models_v2.py`` is standalone from ``app/models/``.

THE SEPARATE ``Base`` IS THE POINT, NOT AN OVERSIGHT
This module declares its own :class:`Base`, so these classes live in their own
mapper registry rather than ``models_v2.Base``'s. That is what makes the
isolation structural instead of a rule people have to remember:

    class Customer(Base):
        merchant = relationship("Merchant")     # <- raises at configure time

A string target in ``relationship()`` is resolved against the registry of the
Base it is declared on. ``Merchant`` is not in this one, so the mapper fails
loudly the first time anything touches it — at import, in every test, not in
production six months later. Two registries mean a relationship across the
B2C/B2B boundary cannot be written by accident; writing one on purpose takes
an explicit ``primaryjoin`` and a foreign key that migration 0044 does not
create.

The trade-off is that nothing here can lazy-load a merchant-side object. That
is the requirement, stated as a type error.

WHY THERE ARE NO PERMISSIONS OR ROLES ON A CUSTOMER
``users`` carries ``role`` and a ``permissions`` array because the merchant
side has staff who may do different things. A customer is one person acting for
themselves: there is nothing to grant and nobody to grant it to. ``app/auth/rbac.py``
is not imported here and must not be — a permission code that a customer could
hold would be a code an Admin screen might one day check for.
"""
from __future__ import annotations

import datetime as dt
import enum
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for the Customer Portal. Deliberately not shared."""


# ---------------------------------------------------------------------
# Enums. Names match the PostgreSQL types created by 0044, and
# ``create_type=False`` keeps SQLAlchemy from trying to re-create them.
# ---------------------------------------------------------------------
class CustomerStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    BLOCKED = "blocked"
    SUSPENDED = "suspended"


class CustomerOtpPurpose(str, enum.Enum):
    SIGNUP = "signup"
    LOGIN = "login"
    PASSWORD_RESET = "password_reset"
    EMAIL_VERIFY = "email_verify"
    MOBILE_VERIFY = "mobile_verify"


class CustomerAuditStatus(str, enum.Enum):
    SUCCESS = "success"
    FAILED = "failed"


_STATUS = SAEnum(
    CustomerStatus, name="customer_status_enum",
    values_callable=lambda e: [m.value for m in e], create_type=False,
)
_PURPOSE = SAEnum(
    CustomerOtpPurpose, name="customer_otp_purpose_enum",
    values_callable=lambda e: [m.value for m in e], create_type=False,
)
_AUDIT_STATUS = SAEnum(
    CustomerAuditStatus, name="customer_audit_status_enum",
    values_callable=lambda e: [m.value for m in e], create_type=False,
)


class AdminAuditOutcome(str, enum.Enum):
    """Outcome of a B2B-administrator action on B2C data (Stage 2)."""
    SUCCESS = "success"
    FAILURE = "failure"
    DENIED = "denied"
    PARTIAL = "partial"


#: create_type=False — migration 0095 issues CREATE TYPE, mirroring every other
#: enum here. On SQLite (tests) SAEnum renders as a checked VARCHAR, so no type.
_ADMIN_AUDIT_OUTCOME = SAEnum(
    AdminAuditOutcome, name="customer_admin_audit_outcome_enum",
    values_callable=lambda e: [m.value for m in e], create_type=False,
)


class Customer(Base):
    """Who someone is. No credentials, no address — those are their own rows."""

    __tablename__ = "customers"

    customer_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_code: Mapped[str] = mapped_column(String(20), nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    mobile: Mapped[str] = mapped_column(String(30), nullable=False)
    date_of_birth: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    status: Mapped[CustomerStatus] = mapped_column(
        _STATUS, nullable=False, default=CustomerStatus.ACTIVE,
    )
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mobile_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    #: "Continue as guest" (0079). A row with NO credentials: no customer_auth,
    #: no password, nothing to sign in with, and placeholder address fields that
    #: are excluded from the real customers' unique indexes. It exists so that a
    #: guest's wishlist, searches and bookings belong to somebody — every one of
    #: those tables is filed under customer_id — and so the isolation between
    #: two guests is the same isolation that already holds between two accounts.
    is_guest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    # All one-to-one except the log tables. `lazy="joined"` on auth would load a
    # password hash into every customer read; it is left lazy on purpose.
    auth: Mapped[Optional["CustomerAuth"]] = relationship(
        back_populates="customer", uselist=False, cascade="all, delete-orphan",
    )
    profile: Mapped[Optional["CustomerProfile"]] = relationship(
        back_populates="customer", uselist=False, cascade="all, delete-orphan",
    )

    @property
    def is_active(self) -> bool:
        return self.status is CustomerStatus.ACTIVE


class CustomerAuth(Base):
    """How they prove it. One row per customer (unique index in 0044)."""

    __tablename__ = "customer_auth"

    customer_auth_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    password_changed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_login: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    login_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Moved forward on logout; every token issued before it stops working.
    force_logout_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    customer: Mapped["Customer"] = relationship(back_populates="auth")


class CustomerIdentity(Base):
    """A federated sign-in linked to a customer (migration 0087).

    ADDITIVE, NOT A SECOND USER TABLE. The customer stays the ``customers`` row
    with its own ``customer_id``; this only records "this Google subject is that
    customer" so the same person signing in again lands on the same account and
    never a duplicate. A customer may have several rows here (one per provider)
    or none — an OTP-only customer has none, and nothing here is required to
    sign in the existing way.

    WHAT IT DELIBERATELY DOES NOT STORE: no access token, no refresh token, no
    id token. Google's ``sub`` (an opaque, stable per-user id) is the identity;
    the verified email is kept only to show which Google account is linked. The
    UNIQUE(provider, provider_user_id) index is what makes a repeat sign-in
    resolve to one customer instead of creating another.
    """

    __tablename__ = "customer_identities"
    __table_args__ = (
        UniqueConstraint("provider", "provider_user_id", name="uq_customer_identities_provider_sub"),
    )

    customer_identity_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    #: e.g. "google". Kept as text so a second provider needs no migration.
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    #: The provider's stable subject id — Google's ``sub``. NEVER the email.
    provider_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    #: The provider-verified email at link time, for display only.
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )


class CustomerProfile(Base):
    """What they told us about themselves."""

    __tablename__ = "customer_profiles"

    customer_profile_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    gender: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    address_line1: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address_line2: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    profile_photo: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    customer: Mapped["Customer"] = relationship(back_populates="profile")


class CustomerSession(Base):
    """A sign-in. Never written to ``system_logs`` — see 0044's note."""

    __tablename__ = "customer_sessions"

    customer_session_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    browser: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    device: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    login_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    last_seen_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    logout_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CustomerOtp(Base):
    """One issued code. Consumed by setting ``consumed_at``, never deleted."""

    __tablename__ = "customer_otps"

    customer_otp_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[CustomerOtpPurpose] = mapped_column(_PURPOSE, nullable=False)
    delivery_channel: Mapped[str] = mapped_column(String(20), nullable=False)
    recipient: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    consumed_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class CustomerPasswordReset(Base):
    """A reset in flight. The raw token is emailed and never stored."""

    __tablename__ = "customer_password_resets"

    customer_password_reset_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    requested_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class CustomerAuditLog(Base):
    """The customer's own trail. Separate from ``audit_logs`` by design."""

    __tablename__ = "customer_audit_logs"

    customer_audit_log_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="SET NULL"), nullable=True,
    )
    #: Copied in at write time so the trail still names the account after the
    #: FK above goes NULL. Deliberately not derived on read.
    customer_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    module: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    browser: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    device: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[CustomerAuditStatus] = mapped_column(
        _AUDIT_STATUS, nullable=False, default=CustomerAuditStatus.SUCCESS,
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class CustomerAdminAuditLog(Base):
    """B2B administrator actions performed ON B2C data, recorded IN the B2C DB.

    SEPARATE from ``customer_audit_logs`` (the customer's own trail) and from B2B
    ``audit_logs``/``system_logs``. The administrator lives in the B2B ``users``
    table; this stores their id and an identity SNAPSHOT — never a ForeignKey, so
    no relationship crosses the two Bases. Append-only: migration 0095 adds a
    BEFORE UPDATE/DELETE trigger and the app role is granted INSERT/SELECT only.
    No ``rbac`` import (this module must stay permission-code free).
    """
    __tablename__ = "customer_admin_audit_logs"

    customer_admin_audit_log_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    # actor SNAPSHOT (no FK to B2B users). Indexed once, by the named
    # ix_cust_admin_audit_actor below — no column-level index=True, which would
    # create a second, redundant index on the same column.
    admin_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    admin_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    admin_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    admin_role: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    environment: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'b2c'"))

    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    outcome: Mapped[AdminAuditOutcome] = mapped_column(_ADMIN_AUDIT_OUTCOME, nullable=False)

    #: 'financial' | 'security' | 'ordinary' — the retention bucket (D4).
    retention_class: Mapped[str] = mapped_column(String(12), nullable=False, server_default=text("'ordinary'"))

    #: Redacted business fields only — never whole rows, never secrets.
    previous_value: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    new_value: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    #: HTTP request id, background per-run id, or the WS ticket (D5).
    request_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    browser: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    device: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_cust_admin_audit_actor", "admin_user_id"),
        Index("ix_cust_admin_audit_entity", "entity_type", "entity_id"),
        Index("ix_cust_admin_audit_action", "action"),
        Index("ix_cust_admin_audit_outcome", "outcome"),
        Index("ix_cust_admin_audit_retention", "retention_class"),
        Index("ix_cust_admin_audit_created", text("created_at DESC")),
        # NB: the belt-and-braces PARTIAL UNIQUE index that makes a duplicate
        # terminal financial-success row impossible (§13.5) is Postgres-only and
        # lives in migration 0095, not here — a partial index's WHERE clause is
        # not portable to the SQLite test engine, where it would wrongly become a
        # full unique index. The primary guarantee (one SUCCEEDED transition per
        # attempt) does not depend on it.
    )


# =====================================================================
# Flight booking (0053). The portal's booking flow finally has tables to
# land in; everything below is rooted at `customers` and shares this Base.
# =====================================================================

_ITEM_TYPE = SAEnum(
    "flight", "hotel", "cruise", "package",
    name="customer_item_type_enum", create_type=False,
)
_NOTIF_TYPE = SAEnum(
    "booking_created", "booking_confirmed", "booking_cancelled",
    "booking_payment", "general",
    name="customer_notification_type_enum", create_type=False,
)
_TICKET_STATUS = SAEnum(
    "open", "in_progress", "resolved", "closed",
    name="customer_ticket_status_enum", create_type=False,
)
_TICKET_PRIORITY = SAEnum(
    "low", "normal", "high", "urgent",
    name="customer_ticket_priority_enum", create_type=False,
)

_BOOKING_STATUS = SAEnum(
    "pending", "confirmed", "cancelled", "completed",
    name="customer_booking_status_enum", create_type=False,
)
_TRAVELLER_TYPE = SAEnum(
    "adult", "child", "infant",
    name="customer_traveller_type_enum", create_type=False,
)
_ADDON_TYPE = SAEnum(
    "baggage", "meal", "service",
    name="customer_addon_type_enum", create_type=False,
)
# MUST list every value the database enum holds. Migration 0062 extended the
# Postgres type ``customer_payment_status_enum`` with ``processing``,
# ``cancelled`` and ``expired`` (``_NEW_STATUSES`` there), and the Python enum
# ``CustomerPaymentStatus`` and the payment-verification/provider mappings all
# use them. This ORM column type had been left at the original five, so reading
# a payment in one of the three newer states raised ``LookupError`` in the Enum
# result processor (a 500). Order mirrors ``CustomerPaymentStatus`` below; order
# is cosmetic — what matters is that the SET matches the database enum.
_PAYMENT_STATUS = SAEnum(
    "pending", "processing", "authorized", "captured",
    "failed", "cancelled", "expired", "refunded",
    name="customer_payment_status_enum", create_type=False,
)


class CustomerBookingStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class CustomerTravellerType(str, enum.Enum):
    ADULT = "adult"
    CHILD = "child"
    INFANT = "infant"


class CustomerAddonType(str, enum.Enum):
    BAGGAGE = "baggage"
    MEAL = "meal"
    SERVICE = "service"


class CustomerPaymentStatus(str, enum.Enum):
    """Where one payment attempt stands (migration 0044, extended by 0062).

    ``CAPTURED`` IS THE TERMINAL SUCCESS STATE — there is no ``PAID``. The two
    would be synonyms, and a second name for "the money arrived" is how two
    reads of the same row disagree. Every screen that says "Paid" to a customer
    is rendering this value.

    The provider's own status is kept verbatim beside this one in
    ``provider_status``; this column is always OUR vocabulary, mapped by the
    adapter, so nothing above the adapter branches on a vendor's spelling.
    """

    #: Written down, nothing attempted yet.
    PENDING = "pending"
    #: Handed to the provider; the customer is at the checkout.
    PROCESSING = "processing"
    #: The provider holds the funds but has not settled them.
    AUTHORIZED = "authorized"
    #: Money arrived and the backend verified it. The only success state.
    CAPTURED = "captured"
    FAILED = "failed"
    #: The customer abandoned the checkout.
    CANCELLED = "cancelled"
    #: The provider's order timed out before it was paid.
    EXPIRED = "expired"
    REFUNDED = "refunded"


class CustomerTraveller(Base):
    """One saved person in a traveller list.

    Deliberately separate from ``CustomerBookingPassenger``: this row is a
    reusable address-book entry the traveller may edit or delete, while the
    passenger row is a frozen record of who actually flew. Editing a saved
    traveller must never rewrite a ticket already issued.
    """

    __tablename__ = "customer_travellers"

    customer_traveller_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    traveller_type: Mapped[str] = mapped_column(
        _TRAVELLER_TYPE, nullable=False, default=CustomerTravellerType.ADULT.value,
    )
    title: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    #: Kept apart from first_name; booking rows get the two composed (person_names).
    middle_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    gender: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    nationality: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    passport_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    passport_expiry: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    issuing_country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    frequent_flyer_airline: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    frequent_flyer_number: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    mobile: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )


class CustomerBooking(Base):
    """One booking. The itinerary is a snapshot -- see migration 0053."""

    __tablename__ = "customer_bookings"

    customer_booking_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    booking_ref: Mapped[str] = mapped_column(String(20), nullable=False)
    #: NULL until an airline issues one. Never generated locally.
    pnr: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False,
    )
    product_type: Mapped[str] = mapped_column(String(20), nullable=False, default="flight")
    status: Mapped[str] = mapped_column(
        _BOOKING_STATUS, nullable=False, default=CustomerBookingStatus.PENDING.value,
    )
    #: one_way | round_trip | multi_city (migration 0096). A booking owns 1..N
    #: ``segments``; one flight is the ``one_way`` / single-segment case, which
    #: is every booking made before this column existed. The per-flight columns
    #: below hold a JOURNEY SUMMARY (first segment's flight + origin, last
    #: segment's destination) so every reader that predates segments keeps
    #: working; ``segments`` carries the authoritative per-leg detail.
    journey_type: Mapped[str] = mapped_column(String(16), nullable=False, default="one_way")

    airline: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    flight_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    origin_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    origin_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    destination_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    destination_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    travel_date: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    departure_time: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    arrival_time: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    duration_label: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    stops: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cabin_class: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_international: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    base_fare: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    taxes: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    seat_charges: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    baggage_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    meal_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    service_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    coupon_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: Deduplicates a resubmission of the SAME booking — see migration 0061.
    #: Unique per customer; NULL for bookings made before it existed.
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # ---- supplier references (migration 0086) ---------------------------- #
    # All NULL for a demo-provider booking, which is every booking today. They
    # carry a real supplier's own identifiers and price so a confirmed booking
    # can be traced to the order the supplier issued. The airline's PNR still
    # lands in ``pnr`` above, not here, and the supplier's price is stored
    # verbatim in its own currency — never converted into ``total_amount``.
    supplier: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    supplier_offer_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    supplier_order_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    supplier_total_amount: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    supplier_currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    supplier_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    supplier_order_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    supplier_payment_required_by: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    # ---- GST invoicing details (migration 0104) -------------------------- #
    # Optional business-invoice details a traveller provides to receive a GST
    # tax invoice (common for corporate/business flight bookings in India). ALL
    # NULLABLE: a personal booking leaves them NULL. These map one-to-one onto
    # the TBO Book request's GST fields (GSTNumber / GSTCompanyName /
    # GSTCompanyAddress / GSTCompanyEmail / GSTCompanyContactNumber), so a
    # booking made against the TBO supplier can forward them verbatim.
    gst_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    gst_company_name: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    gst_company_address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    gst_company_email: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    gst_company_contact: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    cancelled_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    @property
    def gst(self) -> Optional[dict]:
        """Nested GST block for the API response, or None when no GST was given.

        Read by ``BookingResponse`` (from_attributes) so the flat ``gst_*``
        columns surface as one optional object the UI can show on the invoice."""
        if not self.gst_number:
            return None
        return {
            "gst_number": self.gst_number,
            "company_name": self.gst_company_name,
            "company_address": self.gst_company_address,
            "company_email": self.gst_company_email,
            "company_contact": self.gst_company_contact,
        }

    passengers: Mapped[list["CustomerBookingPassenger"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerBookingPassenger.passenger_index",
    )
    addons: Mapped[list["CustomerBookingAddon"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
    )
    payments: Mapped[list["CustomerBookingPayment"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerBookingPayment.customer_booking_payment_id",
    )
    segments: Mapped[list["CustomerBookingSegment"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerBookingSegment.segment_index",
    )


class CustomerBookingSegment(Base):
    """One flight of a booking's journey (migration 0096).

    A booking owns one or more of these in ``segment_index`` order: index 0 is
    the only one for a one-way booking, 0/1 for a round trip, 0..N for multi
    city. Each carries its own itinerary AND its own fare breakdown, and the
    envelope's ``total_amount`` is the sum of every segment's ``total_amount`` —
    which is exactly what ``confirm_booking`` checks a captured payment against,
    so "payment equals the server total across all segments" is enforced by the
    existing guard rather than by trusted new code.
    """

    __tablename__ = "customer_booking_segments"

    customer_booking_segment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_booking_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_bookings.customer_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False)

    airline: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    flight_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    origin_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    origin_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    destination_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    destination_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    travel_date: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    departure_time: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    arrival_time: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    duration_label: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    stops: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cabin_class: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_international: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    base_fare: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    taxes: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    seat_charges: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    baggage_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    meal_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    service_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)

    #: NULL until a GDS issues one — never invented locally, the same rule the
    #: envelope's ``pnr`` follows.
    pnr: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    seats_json: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    addons_json: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerBooking"] = relationship(back_populates="segments")

    __table_args__ = (
        UniqueConstraint(
            "customer_booking_id", "segment_index",
            name="uq_customer_booking_segment_index",
        ),
    )


class CustomerBookingPassenger(Base):
    """Who flew. Frozen at booking time; not a link to the saved list."""

    __tablename__ = "customer_booking_passengers"

    customer_booking_passenger_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_booking_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_bookings.customer_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    passenger_index: Mapped[int] = mapped_column(Integer, nullable=False)
    #: The supplier's own passenger id for this traveller (migration 0086).
    #: NULL for a demo booking; set only when a supplier order is created and
    #: needed to echo the right ids back to the supplier at booking time.
    supplier_passenger_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    traveller_type: Mapped[str] = mapped_column(
        _TRAVELLER_TYPE, nullable=False, default=CustomerTravellerType.ADULT.value,
    )
    title: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    gender: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    nationality: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    passport_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    passport_expiry: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    issuing_country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    frequent_flyer_airline: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    frequent_flyer_number: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    seat_number: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    seat_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    is_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mobile: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerBooking"] = relationship(back_populates="passengers")


class CustomerBookingAddon(Base):
    """Baggage, a meal or a service actually bought on a booking."""

    __tablename__ = "customer_booking_addons"

    customer_booking_addon_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_booking_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_bookings.customer_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    #: NULL = the whole booking, not one traveller.
    passenger_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    addon_type: Mapped[str] = mapped_column(_ADDON_TYPE, nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerBooking"] = relationship(back_populates="addons")


class CustomerBookingPayment(Base):
    """A payment attempt. See migration 0053 -- an attempt log, not a ledger."""

    __tablename__ = "customer_booking_payments"

    customer_booking_payment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_booking_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_bookings.customer_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        _PAYMENT_STATUS, nullable=False, default=CustomerPaymentStatus.PENDING.value,
    )
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    provider: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    provider_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's id for the ORDER we asked it to collect (migration 0062).
    #: Unique per provider, so a second Pay Now finds the order that already
    #: exists rather than opening another.
    provider_order_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's id for the PAYMENT the customer actually made. Unique per
    #: provider: this is the single identifier a webhook resolves to one local
    #: row, and a lookup that could match two rows is a handler that guesses.
    provider_payment_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's own status word, stored verbatim. Never branched on above
    #: the adapter — it exists so an operator can see what we were actually told.
    provider_status: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    #: Identifies ONE Pay Now. Unique per booking, so a double-click, a reload
    #: or a retried request reuses the attempt instead of creating a second.
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: Stamped only by the verified webhook path. Never by a redirect.
    paid_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    failure_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    booking: Mapped["CustomerBooking"] = relationship(back_populates="payments")


class CustomerCancellationRequest(Base):
    """A customer's request to cancel a booking, and the admin desk's answer —
    Phase 3 of the B2C Admin Portal build-out (migration 0089).

    POLYMORPHIC BY ``product`` + ``booking_ref``, deliberately not an FK to any
    one of the three booking tables — see the migration's own docstring for
    why. ``customer_booking_admin_service.find_booking()`` (Phase 2) resolves
    it the same way that module already reads across all three.

    NO ``decided_by`` COLUMN. Recording which admin approved/rejected a
    request would need a foreign key across this module's Base into
    ``models_v2``'s ``users.user_id`` — the separation this file's own header
    calls structural rather than remembered. Every admin action here is
    recorded in the existing, portal-wide ``activity_service`` audit log
    instead, the same as Phase 1 and Phase 2's actions already are.
    """

    __tablename__ = "customer_cancellation_requests"

    cancellation_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    cancellation_ref: Mapped[str] = mapped_column(String(40), nullable=False)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    product: Mapped[str] = mapped_column(String(20), nullable=False)
    booking_ref: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="requested")
    #: NULL until an admin sets it on approval — the amount actually refunded
    #: may differ from the booking's own total (a partial refund), so this is
    #: its own field rather than a lookup of the booking at read time.
    refund_amount: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    admin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )


class CustomerRefundAttempt(Base):
    """One attempt to give money back against ONE captured payment (migration 0094).

    AN ATTEMPT LOG, NOT A LEDGER, AND THE ONLY PLACE REFUNDED MONEY IS COUNTED.
    ``customer_cancellation_requests.refund_amount`` is what the desk intends to
    pay; the rows here are what was actually asked of a provider and what the
    provider said. The amount still refundable on a payment is its captured
    amount minus the ``succeeded`` and ``processing`` rows against it -- a
    ``processing`` row counts because its money may already be on its way.

    POLYMORPHIC PAYMENT REFERENCE (``payment_table`` + ``payment_row_id``), the
    same choice the cancellation table makes for bookings: refunds span three
    payment tables, and a foreign key can only name one.

    ``*_by_user_id`` ARE PLAIN INTEGERS, NOT FOREIGN KEYS, for the reason 0089
    gave: this Base does not reach into ``users``. Every action also lands in
    the portal-wide activity log, which carries the actor's name.
    """

    __tablename__ = "customer_refund_attempts"
    # Mirrors migration 0094 so the SQLite test schema enforces the same rules.
    __table_args__ = (
        UniqueConstraint("provider", "idempotency_key", name="uq_refund_attempt_idempotency"),
        UniqueConstraint("cancellation_ref", "attempt_number", name="uq_refund_attempt_number"),
        CheckConstraint("amount_minor > 0", name="ck_refund_attempt_amount_positive"),
        Index(
            "uq_refund_attempt_provider_refund", "provider", "provider_refund_id", unique=True,
            postgresql_where=text("provider_refund_id IS NOT NULL"),
            sqlite_where=text("provider_refund_id IS NOT NULL"),
        ),
        Index(
            "uq_refund_attempt_one_in_flight", "cancellation_ref", unique=True,
            postgresql_where=text("status IN ('pending', 'processing')"),
            sqlite_where=text("status IN ('pending', 'processing')"),
        ),
    )

    refund_attempt_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    cancellation_ref: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("customer_cancellation_requests.cancellation_ref", ondelete="RESTRICT"),
        nullable=False,
    )
    #: 1, 2, 3... per cancellation. Part of the idempotency key, so a retry after
    #: a clean failure is a NEW key rather than a replay of a burned one.
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_table: Mapped[str] = mapped_column(String(40), nullable=False)
    payment_row_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_refund_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    #: pending | processing | succeeded | failed | manual_required
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    provider_status: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_response: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    #: True for money returned OUTSIDE a gateway and recorded by an operator.
    is_manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    admin_override: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    manual_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    manual_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Whether a second person had to approve before the money could move.
    approval_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    initiated_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    approved_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    completed_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    approved_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )
    completed_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class CustomerCoupon(Base):
    """A discount the site actually offers. Seeded from the landing page."""

    __tablename__ = "customer_coupons"

    customer_coupon_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    discount_type: Mapped[str] = mapped_column(String(10), nullable=False)
    discount_value: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    max_discount: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    min_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    product_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    #: Cab coupons only (migration 0110): comma-separated trip types the code
    #: applies to (oneway,round,rental,airport). NULL = every trip type. The
    #: Postgres CHECK ck_customer_coupons_trip_types (regex, so not mirrored
    #: here) also requires product_type = 'cab' when this is set.
    trip_types: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    international_only: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    #: IATA carrier code the coupon is tied to (e.g. "6E"); NULL = any airline.
    #: Only meaningful for flight coupons — matched against the flight's carrier
    #: (derived from its number) in customer_pricing_service.validate_coupon.
    airline: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    #: Total redemptions allowed across all customers; NULL = unlimited.
    usage_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: Redemptions so far, incremented at booking time (not at quote).
    times_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Whether the public Offers page / checkout panel advertises this code.
    show_on_website: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    #: Admin user id snapshot of who created it (no FK — see 0099 / the Base docstring).
    created_by: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    valid_from: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    valid_to: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


# =====================================================================
# Suppliers & Pricing (0100) — the markup added to a supplier's base price
# before it is shown, and the festival/seasonal discounts taken off the
# resulting selling price. Both are admin-managed; the pricing services read
# them (see customer_markup_service). Config is empty by default, which means
# markup 0% and no discount — i.e. prices unchanged until the owner sets values.
# =====================================================================

class SupplierMarkup(Base):
    """A percentage added to a supplier's base price for one service.

    The primary supplier is TBO. One row per (supplier, service); ``service`` is
    flight | hotel | package | other. The pricing services add this percentage to
    the base price before the customer ever sees it.
    """

    __tablename__ = "supplier_markups"
    __table_args__ = (
        UniqueConstraint("supplier", "service", name="uq_supplier_markup_service"),
    )

    supplier_markup_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    supplier: Mapped[str] = mapped_column(String(40), nullable=False, default="TBO")
    service: Mapped[str] = mapped_column(String(20), nullable=False)
    markup_percent: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class FestivalDiscount(Base):
    """A time-boxed discount taken off the final selling price (after markup).

    Shown on the site as original vs discounted price with the saving. A NULL
    ``applicable_type`` means every product; otherwise flight | hotel | package.
    """

    __tablename__ = "festival_discounts"

    festival_discount_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(10), nullable=False)  # percent | flat
    discount_value: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    applicable_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    start_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    end_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    show_on_website: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


# =====================================================================
# Customer-facing service registry (0102) — the one catalogue of travel
# services the public site offers. One row per service (flights, hotels,
# packages, villas, trains, buses, cabs, activities, visa, forex, insurance).
#
# DELIBERATELY NOT ``MerchantServiceAccess`` (models_v2). That table answers a
# B2B question — "may THIS merchant company touch this product?" — scoped per
# merchant and limited to flights/hotels/visa/holidays. This table answers a
# platform question — "does the public storefront offer this service AT ALL,
# and how does it appear?" — one global row per service, independent of any
# merchant. The two are preserved side by side on purpose (requirement 8).
# =====================================================================

class ServiceRegistry(Base):
    """One customer-facing travel service and how the storefront presents it.

    ``enabled`` is the master switch: an off service vanishes from customer
    navigation and its search / new-booking endpoints reject requests, while
    existing bookings stay reachable (enforcement lives in
    ``service_registry_service``, never in a trigger). ``maintenance_mode`` is a
    softer, temporary state: the service may still show (with a notice) but new
    searches and bookings are refused with ``maintenance_message``.

    ``integration_status`` records supplier readiness honestly —
    ``live`` | ``preview`` | ``enquiry`` | ``coming_soon`` — so the site never
    implies a real supplier where there is none (requirement: no fake inventory).
    """

    __tablename__ = "service_registry"
    __table_args__ = (
        UniqueConstraint("code", name="uq_service_registry_code"),
        Index("ix_service_registry_order", "nav_order"),
    )

    service_registry_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: Stable machine key, e.g. "flights". Never shown to customers.
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    #: Customer-facing label, e.g. "Flights".
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    #: One-line description for the admin desk and optional storefront use.
    description: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    #: Where the nav link points, e.g. "/flights".
    href: Mapped[str] = mapped_column(String(120), nullable=False)
    #: Icon key the frontend maps to a glyph (JPIcon), e.g. "flights".
    icon: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    #: Master switch. Off ⇒ hidden from nav + search/booking rejected.
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    #: Show in the customer service-directory navigation.
    nav_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    #: Show in the homepage service tiles.
    home_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    #: Lower sorts first across nav + homepage.
    nav_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    #: Temporary "down for maintenance": visible but new search/booking refused.
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    maintenance_message: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    #: Supplier/integration readiness: live | preview | enquiry | coming_soon.
    integration_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'preview'")
    )
    #: Free-text provider/supplier label for the admin desk, e.g. "TBO".
    provider: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


# =====================================================================
# Account Center (0054) — wishlist, notifications, reviews, support.
# item_type/item_id name a catalogue entry (still sample data — see
# travel-data.js), not a booking, matching what the frontend has always sent.
# =====================================================================

class CustomerWishlistItem(Base):
    """A saved flight/hotel/cruise/package. One heart per item per customer."""

    __tablename__ = "customer_wishlist"
    __table_args__ = (
        UniqueConstraint("customer_id", "item_type", "item_id", name="uq_customer_wishlist_item"),
    )

    customer_wishlist_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    item_type: Mapped[str] = mapped_column(_ITEM_TYPE, nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    #: A short free-text note the customer attaches to this saved item
    #: ("great for the kids' pool", "check price again in May"). Nullable:
    #: every existing row and every save that carries no note is NULL, which
    #: the UI renders as "no note" — there is no empty-string state, the
    #: service normalises blank input to NULL so the two never diverge.
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class CustomerNotification(Base):
    """A system-generated message — not a marketing inbox.

    Written by the code that causes it (booking created, cancelled, a payment
    attempt recorded), never composed ahead of time, so there is nothing here
    that was not actually true when it was written.
    """

    __tablename__ = "customer_notifications"

    customer_notification_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    notification_type: Mapped[str] = mapped_column(_NOTIF_TYPE, nullable=False, default="general")
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    related_ref: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class CustomerNotificationPreferences(Base):
    """One customer's channel opt-ins for outgoing email/SMS (Issue #21).

    Two categories, four switches. Booking (transactional) defaults ON so a new
    customer still gets confirmations; promotional defaults OFF, so marketing is
    strictly opt-in. In-app notifications (``CustomerNotification``) are NOT
    governed here — they are always kept. The row is created lazily on first
    GET/PUT; its absence means "all defaults", which the service returns without
    writing, so a read never mutates.
    """

    __tablename__ = "customer_notification_preferences"

    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"),
        primary_key=True,
    )
    booking_email: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    booking_sms: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    promo_email: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    promo_sms: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )


class CustomerBookingNotification(Base):
    """The outbox + delivery log for booking-confirmation email/SMS (Bug 1).

    ONE ROW PER (booking_ref, channel). A confirmed booking enqueues its rows in
    the SAME transaction that confirms the booking, so a confirmation is never
    recorded for a booking that rolled back and a rolled-back confirmation never
    leaves an orphaned row. The ``(booking_ref, channel)`` unique index is the
    idempotency key: a redelivered gateway callback or a retried request that
    reaches ``confirm_booking`` again cannot stack a second confirmation —
    ``booking_confirmation_service.enqueue`` upserts against this index.

    WHY ITS OWN TABLE AND NOT ``msg_logs``. ``msg_logs`` keys on
    ``users.user_id`` (merchants and staff) and is read by the merchant admin
    messages screen; a B2C customer is a ``customers`` row, not a user, and
    folding customer sends into that table would cross the B2C/B2B isolation the
    rest of this file keeps. This table lives on the Customer Portal ``Base``
    and files against ``customers`` like every other ``customer_*`` table.

    NO SENSITIVE PAYMENT DATA. ``subject``/``body`` hold the customer-facing
    copy the service composed — a reference, an itinerary and an amount — and
    nothing else. No card number, no gateway token, no credential is written
    here or anywhere this row is read.
    """

    __tablename__ = "customer_booking_notifications"
    __table_args__ = (
        UniqueConstraint("booking_ref", "channel", name="uq_customer_booking_notification_ref_channel"),
        CheckConstraint("channel IN ('email', 'sms')", name="ck_customer_booking_notification_channel"),
        CheckConstraint(
            "product IN ('flight', 'hotel', 'package', 'cab')", name="ck_customer_booking_notification_product",
        ),
        CheckConstraint(
            "status IN ('queued', 'sent', 'failed', 'suppressed')",
            name="ck_customer_booking_notification_status",
        ),
        Index("ix_customer_booking_notification_pending", "status", "created_at"),
    )

    customer_booking_notification_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: Not a foreign key: the three booking tables (flight/hotel/package) each
    #: own their references, so a single FK cannot point at all of them. The
    #: ``product`` column says which table ``booking_ref`` belongs to.
    booking_ref: Mapped[str] = mapped_column(String(20), nullable=False)
    product: Mapped[str] = mapped_column(String(10), nullable=False)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    #: The address or (number-masked at the point of logging, stored as given)
    #: mobile the send is addressed to, captured at enqueue so the log is
    #: meaningful even if the customer later changes their contact details.
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default=text("'queued'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    error_message: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )
    sent_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class CustomerReview(Base):
    """One review per customer per catalogue item — matches the existing
    (currently orphaned) reviews modal, which edits "my" review rather than
    ever allowing a second one to exist."""

    __tablename__ = "customer_reviews"
    __table_args__ = (
        UniqueConstraint("customer_id", "item_type", "item_id", name="uq_customer_review_item"),
        CheckConstraint("rating >= 1 AND rating <= 5", name="ck_customer_review_rating"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_customer_review_status"),
    )

    customer_review_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    item_type: Mapped[str] = mapped_column(_ITEM_TYPE, nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    # -- Moderation (0090) ---------------------------------------------------
    #: 'pending' | 'approved' | 'rejected'. The public review list serves only
    #: 'approved'; a customer editing their review resets it to 'pending'.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    #: The desk's one public reply to this review. Shown only while approved.
    admin_reply: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    replied_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    moderated_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class CustomerSupportTicket(Base):
    """The customer's own ticket thread — deliberately not the merchant/admin
    chat system in support_tickets.py, which is rooted at models_v2.User and
    out of reach from this Base by design (see the module docstring)."""

    __tablename__ = "customer_support_tickets"

    customer_support_ticket_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(_TICKET_PRIORITY, nullable=False, default="normal")
    status: Mapped[str] = mapped_column(_TICKET_STATUS, nullable=False, default="open")
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    messages: Mapped[list["CustomerSupportMessage"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan",
        order_by="CustomerSupportMessage.customer_support_message_id",
    )


class CustomerSupportMessage(Base):
    """One message on a ticket thread. NULL author = the customer."""

    __tablename__ = "customer_support_messages"

    customer_support_message_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_support_ticket_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_support_tickets.customer_support_ticket_id", ondelete="CASCADE"),
        nullable=False,
    )
    author_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    is_staff: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    ticket: Mapped["CustomerSupportTicket"] = relationship(back_populates="messages")


# =====================================================================
# Hotel system (0055). Its own tables, its own booking reference series —
# see the migration docstring for why a stay does not live on
# ``customer_bookings``. Only the status/payment/traveller-type/addon-type
# vocabularies (immediately above) are shared, because those are enums of
# words, not flight inventory.
# =====================================================================

class CustomerHotel(Base):
    """A property. What ``SAMPLE_HOTELS`` was, now served from a real table."""

    __tablename__ = "customer_hotels"

    customer_hotel_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    star_rating: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3)
    guest_rating: Mapped[Optional[float]] = mapped_column(Numeric(2, 1), nullable=True)
    #: Free-text display line — 'Banjara Hills, Hyderabad'. Kept because it is
    #: what the results card prints. It is NOT how location is determined:
    #: ``destination_id``/``location_id`` below are, and 0072 explains why.
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    distance_km: Mapped[Optional[float]] = mapped_column(Numeric(5, 1), nullable=True)
    price_per_night: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    amenities: Mapped[list[str]] = mapped_column(ARRAY(String(120)), nullable=False, default=list)
    image_key: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    images: Mapped[list[str]] = mapped_column(ARRAY(String(160)), nullable=False, default=list)
    cancellation_policy: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    # -- Geography (0072) ----------------------------------------------------
    # Nullable on purpose: a hotel whose location is unknown must stay
    # sellable. ``destination_id`` is held directly as well as being reachable
    # through the location, because a hotel can be known to be in Goa before
    # anyone has decided which part of Goa.
    destination_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("customer_destinations.customer_destination_id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    location_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("customer_locations.customer_location_id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # -- Provenance (0072) ---------------------------------------------------
    #: 'seed' for hand-written rows, 'hotelbeds' for synced ones. A sync
    #: refreshes only what it owns, so a curated row is never overwritten.
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="seed")
    #: The supplier's own hotel code. UNIQUE — this is what makes the sync
    #: idempotent: a second run updates the row instead of adding a twin.
    hotelbeds_code: Mapped[Optional[int]] = mapped_column(Integer, unique=True, nullable=True)
    last_synced_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # -- Supplier content (0072) ---------------------------------------------
    address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    postal_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    country_code: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    latitude: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)

    rooms: Mapped[list["CustomerHotelRoom"]] = relationship(
        back_populates="hotel", order_by="CustomerHotelRoom.base_price_per_night",
    )

    # -- Derived, not stored -------------------------------------------------
    # The Hotel Results card shows "Breakfast included" and offers a meal-plan
    # filter. Neither is a property-level fact in this schema: the meal plan
    # belongs to the ROOM, and a property sells several. Rather than add a
    # column that would duplicate (and could contradict) the room rows, both
    # read the rooms. Callers that touch these in a loop must eager-load
    # ``rooms`` — ``customer_hotel_catalog_service.list_hotels`` does.

    @property
    def meal_plans(self) -> list[str]:
        """Every distinct meal plan sold here, cheapest room first.

        Order follows the ``rooms`` relationship, which is already sorted by
        price, so "Breakfast included" appearing first means the cheapest room
        includes breakfast — not that it merely exists somewhere in the list.
        """
        seen: list[str] = []
        for room in self.rooms:
            if room.is_active and room.meal_plan and room.meal_plan not in seen:
                seen.append(room.meal_plan)
        return seen

    @property
    def free_cancellation(self) -> bool:
        """Whether this property's policy is a free-cancellation one.

        Read off the policy TEXT, because that text is the only cancellation
        fact the schema holds — there is no boolean to consult. The seeded
        policies all open with "Free cancellation up to N hours before
        check-in", so the prefix is the rule. Deliberately conservative: a
        policy this cannot parse reports False and the badge is simply not
        shown, rather than claiming a refund right the text may not grant.
        """
        return str(self.cancellation_policy or "").strip().lower().startswith("free cancellation")


class CustomerHotelRoom(Base):
    """One sellable room type at a property."""

    __tablename__ = "customer_hotel_rooms"

    customer_hotel_room_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    hotel_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_hotels.customer_hotel_id", ondelete="CASCADE"), nullable=False,
    )
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    bed_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    size_label: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    max_guests: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    base_price_per_night: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    meal_plan: Mapped[str] = mapped_column(String(60), nullable=False, default="Room only")
    cancellation_policy: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    perks: Mapped[list[str]] = mapped_column(ARRAY(String(60)), nullable=False, default=list)
    total_inventory: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=5)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    hotel: Mapped["CustomerHotel"] = relationship(back_populates="rooms")


class CustomerHotelBooking(Base):
    """One stay. The property/room are a snapshot -- see migration 0055."""

    __tablename__ = "customer_hotel_bookings"

    customer_hotel_booking_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    booking_ref: Mapped[str] = mapped_column(String(20), nullable=False)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False,
    )
    status: Mapped[str] = mapped_column(
        _BOOKING_STATUS, nullable=False, default=CustomerBookingStatus.PENDING.value,
    )

    hotel_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_hotels.customer_hotel_id", ondelete="RESTRICT"), nullable=False,
    )
    hotel_name: Mapped[str] = mapped_column(String(150), nullable=False)
    hotel_location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    room_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_hotel_rooms.customer_hotel_room_id", ondelete="RESTRICT"),
        nullable=False,
    )
    room_name: Mapped[str] = mapped_column(String(120), nullable=False)
    meal_plan: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    check_in_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    check_out_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    nights: Mapped[int] = mapped_column(Integer, nullable=False)
    rooms_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    adults: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    children: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    child_ages: Mapped[Optional[list[int]]] = mapped_column(ARRAY(SmallInteger), nullable=True)
    special_requests: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(60)), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    room_subtotal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    taxes: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    addon_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    coupon_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: Deduplicates a resubmission of the SAME booking — see migration 0060.
    #: Unique per customer; NULL for bookings made before it existed.
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    #: Live-supplier linkage (TBO) — see migration 0101. ALL NULLABLE: a
    #: catalogue booking (every hotel booking today) leaves them NULL and is
    #: unaffected, so these are safe to carry before TBO goes live. When the
    #: hotel supplier is TBO, they hold ITS own identifiers and voucher state.
    #: Unlike flights (migration 0086), the hotel table had none of this, which
    #: is why the switch to a live hotel supplier needed a schema change at all.
    supplier: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    #: TBO Book.BookingId — the primary supplier handle (stored as text for
    #: parity with the flight side's ``supplier_order_id``).
    supplier_booking_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: TBO Book.ConfirmationNo — the voucher/confirmation reference.
    supplier_confirmation_no: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    #: TBO Search/PreBook.BookingCode — the bookable-unit handle used at Book.
    supplier_booking_code: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    #: TBO Book.Status / HotelBookingStatus — Confirmed / hold / cancelled.
    supplier_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: TBO VoucherStatus — hold vs vouchered.
    voucher_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    #: The supplier's authoritative NetAmount, stored VERBATIM for reconciliation.
    supplier_net_amount: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    #: In the supplier's own currency, NOT converted.
    supplier_currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    #: GetBookingDetail.LastCancellationDate — deadline to voucher a hold / free-cancel.
    last_cancellation_date: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    #: SendChangeRequest.ChangeRequestId — cancellation tracking handle.
    change_request_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    cancelled_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    @property
    def product_type(self) -> str:
        """Always "hotel" — there is no column for it because there is no
        other kind of row in this table; `BookingResponse`-style schemas on
        the flight side read a real column of the same name, so this exists
        only so a hotel booking can be validated the same way."""
        return "hotel"

    guests: Mapped[list["CustomerHotelBookingGuest"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerHotelBookingGuest.guest_index",
    )
    #: One row per room actually booked, in the order the traveller configured
    #: them — see migration 0058. ``room_id``/``room_name`` above stay the
    #: FIRST room and the summary; these rows are the authority when a booking
    #: mixes room types. Ordered explicitly: "Room 2" must be the room chosen
    #: second, not whichever row came back first.
    rooms: Mapped[list["CustomerHotelBookingRoom"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerHotelBookingRoom.room_index",
    )
    addons: Mapped[list["CustomerHotelBookingAddon"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
    )
    payments: Mapped[list["CustomerHotelBookingPayment"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerHotelBookingPayment.customer_hotel_booking_payment_id",
    )


class CustomerHotelBookingRoom(Base):
    """One room on a stay, so a booking can mix room types.

    The parent booking's ``room_id``/``rooms_count`` describe "N of one type",
    which cannot express a Deluxe plus a Premium. These rows can. Prices are
    snapshotted at booking time for the same reason the parent snapshots
    ``room_name``: a later re-pricing must not rewrite a booked stay.
    """

    __tablename__ = "customer_hotel_booking_rooms"

    customer_hotel_booking_room_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    hotel_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_hotel_bookings.customer_hotel_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    room_index: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    room_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_hotel_rooms.customer_hotel_room_id", ondelete="RESTRICT"),
        nullable=False,
    )
    room_name: Mapped[str] = mapped_column(String(120), nullable=False)
    meal_plan: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    price_per_night: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerHotelBooking"] = relationship(back_populates="rooms")


class CustomerHotelBookingGuest(Base):
    """Who is staying. Frozen at booking time."""

    __tablename__ = "customer_hotel_booking_guests"

    customer_hotel_booking_guest_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    hotel_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_hotel_bookings.customer_hotel_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    guest_index: Mapped[int] = mapped_column(Integer, nullable=False)
    #: Which room on this booking the guest occupies, matching
    #: ``CustomerHotelBookingRoom.room_index`` — see migration 0059. NULL on
    #: bookings made before that migration, which genuinely never recorded it.
    room_index: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    guest_type: Mapped[str] = mapped_column(
        _TRAVELLER_TYPE, nullable=False, default=CustomerTravellerType.ADULT.value,
    )
    title: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    gender: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    nationality: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mobile: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerHotelBooking"] = relationship(back_populates="guests")


class CustomerHotelBookingAddon(Base):
    """Breakfast, a transfer, late checkout — actually bought on a stay."""

    __tablename__ = "customer_hotel_booking_addons"

    customer_hotel_booking_addon_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    hotel_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_hotel_bookings.customer_hotel_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    addon_type: Mapped[str] = mapped_column(_ADDON_TYPE, nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerHotelBooking"] = relationship(back_populates="addons")


class CustomerHotelBookingPayment(Base):
    """A payment attempt against a stay. An attempt log, not a ledger."""

    __tablename__ = "customer_hotel_booking_payments"

    customer_hotel_booking_payment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    hotel_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_hotel_bookings.customer_hotel_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        _PAYMENT_STATUS, nullable=False, default=CustomerPaymentStatus.PENDING.value,
    )
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    provider: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    provider_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's id for the ORDER we asked it to collect (migration 0062).
    #: Unique per provider, so a second Pay Now finds the order that already
    #: exists rather than opening another.
    provider_order_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's id for the PAYMENT the customer actually made. Unique per
    #: provider: this is the single identifier a webhook resolves to one local
    #: row, and a lookup that could match two rows is a handler that guesses.
    provider_payment_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's own status word, stored verbatim. Never branched on above
    #: the adapter — it exists so an operator can see what we were actually told.
    provider_status: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    #: Identifies ONE Pay Now. Unique per booking, so a double-click, a reload
    #: or a retried request reuses the attempt instead of creating a second.
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: Stamped only by the verified webhook path. Never by a redirect.
    paid_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    failure_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    booking: Mapped["CustomerHotelBooking"] = relationship(back_populates="payments")


# =====================================================================
# Geography (0070). Destinations and the locations inside them.
#
# THESE ARE MASTER DATA, NOT INVENTORY, and that distinction is the whole
# reason the tables exist. The first version of the Destinations shelf
# derived a destination from ``customer_hotels.location`` and
# ``customer_packages.name`` — so a place existed only while something was
# for sale there, and Goa, which this company sells a tour package to,
# reported "no locations available" because no Goa hotel had been loaded
# yet. A destination is a fact about the world; whether we happen to have a
# room in it today is a fact about our catalogue. Conflating the two makes
# the geography disappear whenever the inventory does.
#
# NOTHING POINTS AT THESE TABLES YET, deliberately. Hotels and packages keep
# their free-text ``location``/``name`` and are untouched by 0070 — adding a
# destination_id to them is a data-migration with a matching problem
# attached ("Banjara Hills, Hyderabad" -> which row?) and belongs in its own
# change. The hierarchy is established here so that work has something to
# point at:
#
#     Destination -> Location -> (later) Hotels, Tour Packages
# =====================================================================

class CustomerDestination(Base):
    """A place we sell travel to. Independent of whether we have stock there."""

    __tablename__ = "customer_destinations"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_customer_destination_slug"),
    )

    customer_destination_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    #: The public identifier. The API hands this out as `id` and takes it back on
    #: the locations route, so it is what the frontend keys off — never the name.
    #: Unique, because two destinations resolving to one slug would make the
    #: locations lookup ambiguous.
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    country: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    #: An image KEY, matching the convention customer_hotels/customer_packages
    #: already use — not a URL. Null until real artwork exists; the frontend has
    #: its own fallback and must not be sent a stock photograph.
    image_key: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    #: Display order for the homepage shelf. Lower first, then name.
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    #: The supplier's own code for this destination (0072). Our slug is NEVER
    #: assumed to equal it — 'goa' is ours, the supplier's is its own string —
    #: so the correspondence is stored rather than derived.
    hotelbeds_destination_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    locations: Mapped[list["CustomerLocation"]] = relationship(
        back_populates="destination",
        order_by="CustomerLocation.sort_order, CustomerLocation.name",
        cascade="all, delete-orphan",
    )


class CustomerLocation(Base):
    """Somewhere inside a destination — an area, a resort town, an island."""

    __tablename__ = "customer_locations"
    __table_args__ = (
        #: Slugs are unique WITHIN a destination, not globally: two different
        #: destinations may both have a "city-centre", and forcing those apart
        #: would mean namespacing the name itself.
        UniqueConstraint("destination_id", "slug", name="uq_customer_location_slug"),
    )

    customer_location_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    destination_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_destinations.customer_destination_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    #: One line about the place, shown on its card in the destination flow
    #: (0074). Null means the card shows the name alone.
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Artwork KEY, same convention as CustomerDestination.image_key (0074).
    image_key: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    #: The supplier's zone code for this area (0072). Same rule as the
    #: destination code above: stored, never inferred from the name.
    hotelbeds_zone_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    destination: Mapped["CustomerDestination"] = relationship(back_populates="locations")


class CustomerAssistantSession(Base):
    """One conversation with the Travel Assistant — signed in or not (0077).

    GUEST FIRST, ACCOUNT LATER. ``customer_id`` is nullable because the
    assistant answers a visitor who has never signed in; the browser holds the
    opaque ``session_key`` and sends it with each message. When that visitor
    signs in, ``/api/customer/assistant/claim`` stamps the account onto the row
    it already has, so the conversation continues rather than restarting — the
    "merge temporary history" the brief asks for, done by naming the owner of
    rows that already exist rather than by copying them.

    NOT THE SUPPORT CHAT. ``customer_conversations`` (CR-9) is a person talking
    to our staff and requires an account; this is the automated helper and has
    no agent at the other end. Two different things, two tables, no shared
    status model.
    """

    __tablename__ = "customer_assistant_sessions"

    customer_assistant_session_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: What the browser holds and sends back. Random, not guessable, and NOT a
    #: customer id — a guest has none, and a key that encoded one could be
    #: edited into somebody else's conversation.
    session_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=True, index=True,
    )
    #: 'assistant' (typed) or 'voice' (spoken). The same pipeline serves both;
    #: this records which door the traveller came through.
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="assistant")
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    last_active_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    messages: Mapped[list["CustomerAssistantMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan",
        order_by="CustomerAssistantMessage.customer_assistant_message_id",
    )


class CustomerAssistantMessage(Base):
    """One turn of that conversation: what was said, and who said it (0077)."""

    __tablename__ = "customer_assistant_messages"

    customer_assistant_message_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_assistant_sessions.customer_assistant_session_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    #: 'user' or 'assistant'. Stored rather than inferred from the order, so a
    #: gap in the history cannot silently re-attribute a line to the wrong side.
    sender: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    #: The intent this turn was understood as, for the assistant's own replies.
    #: Null on a traveller's line and on anything not understood.
    intent: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    session: Mapped["CustomerAssistantSession"] = relationship(back_populates="messages")


class CustomerAttraction(Base):
    """A famous place to visit inside a destination — Charminar, the Burj Khalifa.

    NOT A LOCATION. ``customer_locations`` are the AREAS hotels are filed under
    (Banjara Hills, Dubai Marina) and the zones the Hotelbeds sync maps to; a
    traveller does not visit an area, they visit a landmark. The destination
    page lists these, and "View Hotels" on one shows the hotels of its
    ``area_location_id`` — the nearest area we list, stated as such on the page,
    because hotels are filed by area and never by landmark (0075).
    """

    __tablename__ = "customer_attractions"
    __table_args__ = (
        UniqueConstraint("destination_id", "slug", name="uq_customer_attraction_slug"),
    )

    customer_attraction_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    destination_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_destinations.customer_destination_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    #: The nearest listed AREA, whose hotels "View Hotels" shows. Null when no
    #: listed area is close enough to call nearby (a waterfall 60 km out).
    area_location_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey("customer_locations.customer_location_id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Artwork KEY, same convention as CustomerDestination.image_key.
    image_key: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    # -- What a guidebook says about it (0080) -------------------------------
    # EVERY ONE OF THESE IS NULLABLE AND STARTS EMPTY, and the page draws only
    # the sections it has. They exist so that "best time to visit" is a fact
    # somebody edited rather than a sentence typed into a JavaScript file, and
    # an empty one is a section that does not appear - never a placeholder.
    #: The long read. `description` above stays the one-line summary the cards
    #: use; this is the article beneath it.
    long_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    best_time: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    best_time_note: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ideal_duration: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    ideal_duration_note: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    famous_for: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(60)), nullable=True)
    recommended_for: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(60)), nullable=True)
    history: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    how_to_reach: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    travel_tips: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(240)), nullable=True)
    #: More photographs of the same place - image KEYS, resolved through the
    #: same manifest image_key is. Never a URL.
    gallery: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(80)), nullable=True)
    #: Only when somebody has checked it points at the right place: this table
    #: holds no coordinates, and a map URL built from a name drops travellers
    #: wherever the search engine guessed.
    map_url: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)

    # -- A rating, and where it came from (0082) -----------------------------
    # NOT an average of our own reviews: customer_reviews holds none, for
    # landmarks or for anything else. This is a figure somebody recorded from
    # a named source, and the page prints the source beside the score - which
    # is what makes it a citation rather than a claim. All three are null
    # until then, and the hero simply shows no rating.
    rating: Mapped[Optional[float]] = mapped_column(Numeric(2, 1), nullable=True)
    rating_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rating_source: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    destination: Mapped["CustomerDestination"] = relationship()
    area: Mapped[Optional["CustomerLocation"]] = relationship()


# =====================================================================
# Tour package system (0056). Its own tables, its own booking reference
# series (JPP######) — same reasoning as 0055's hotel tables, applied to a
# trip with a departure date and a per-person price instead of a stay.
# =====================================================================

class CustomerPackage(Base):
    """A tour package. What ``SAMPLE_PACKAGES`` was, now served from a real table."""

    __tablename__ = "customer_packages"

    customer_package_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    blurb: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    days: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    price_from: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    is_international: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    #: Which shelf this trip sits on — 'holiday' or 'gaming' (migration 0069).
    #: A plain string with a CHECK, not an enum: the vocabulary is a
    #: merchandising decision and the next one should not be an ALTER TYPE.
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="holiday")
    inclusions: Mapped[list[str]] = mapped_column(ARRAY(String(120)), nullable=False, default=list)
    cancellation_policy: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    image_key: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    # -- What the listing filters on and the detail page shows (0083) --------
    #: Where the trip goes. Usually the same words as `name` today, because
    #: these packages are named for their destination - it is its own column so
    #: that "Goa Beach Escape" can be filed under Goa without being called it.
    destination: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: days - 1 for every row that exists; a column because a trip can have a
    #: night count that is not that (a red-eye out, a day trip at the end).
    nights: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    #: 'domestic' | 'pilgrimage' | 'international' - the three shelves the
    #: Tour Packages page offers. NOT the same axis as `category` above, which
    #: says holiday or gaming. A trip is filed under pilgrimage by a person,
    #: never by a flag: 0083 backfilled only the other two.
    trip_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    #: 3, 4 or 5 stars, where the trip advertises a standard. Null is the
    #: usual answer and the filter offers only the values in use.
    hotel_category: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    #: A score and WHERE IT CAME FROM, on 0082's rule: the API will not serve
    #: one without the other, and the card prints both.
    rating: Mapped[Optional[float]] = mapped_column(Numeric(2, 1), nullable=True)
    rating_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rating_source: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    #: The three lines a card shows. `inclusions` below is the contractual
    #: list on the detail page and is a different thing.
    highlights: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(120)), nullable=True)
    exclusions: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(120)), nullable=True)

    departures: Mapped[list["CustomerPackageDeparture"]] = relationship(
        back_populates="package", order_by="CustomerPackageDeparture.departure_date",
    )
    itinerary: Mapped[list["CustomerPackageItineraryDay"]] = relationship(
        back_populates="package", cascade="all, delete-orphan",
        order_by="CustomerPackageItineraryDay.day_number",
    )
    hotels: Mapped[list["CustomerPackageHotel"]] = relationship(
        back_populates="package", cascade="all, delete-orphan",
        order_by="CustomerPackageHotel.sort_order",
    )


class CustomerPackageItineraryDay(Base):
    """One day of a tour package (0083).

    A ROW PER DAY, not a paragraph with "Day 1:" in it. The page renders a
    numbered list, an editor changes one day without retyping the trip, and
    nothing has to parse prose to count the days. Empty for every package
    today: an itinerary is a promise about what a traveller will be given, and
    the detail page shows no itinerary section rather than a drafted one.
    """

    __tablename__ = "customer_package_itinerary"
    __table_args__ = (
        UniqueConstraint("package_id", "day_number", name="uq_package_itinerary_day"),
    )

    customer_package_itinerary_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    package_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_packages.customer_package_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    day_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: Image KEY, resolved through a shipped manifest. Never a URL.
    image_key: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    #: 'breakfast', 'lunch', 'dinner' - what the day includes, where it says.
    meals: Mapped[Optional[list[str]]] = mapped_column(ARRAY(String(20)), nullable=True)

    package: Mapped["CustomerPackage"] = relationship(back_populates="itinerary")


class CustomerPackageHotel(Base):
    """A hotel a package puts you in (0083).

    ``hotel_id`` is set when the property is one we actually sell, and the
    page then shows that hotel's own photograph and details. It is null when
    the name came from the tour operator and we list nothing of our own for
    it - which the page says, rather than implying we know the property.
    """

    __tablename__ = "customer_package_hotels"

    customer_package_hotel_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    package_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_packages.customer_package_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    hotel_name: Mapped[str] = mapped_column(String(150), nullable=False)
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    star_rating: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    room_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    nights: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    hotel_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("customer_hotels.customer_hotel_id", ondelete="SET NULL"),
        nullable=True,
    )
    image_key: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=100)

    package: Mapped["CustomerPackage"] = relationship(back_populates="hotels")


class CustomerPackageDeparture(Base):
    """One group-departure date at a fixed per-person price."""

    __tablename__ = "customer_package_departures"

    customer_package_departure_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    package_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_packages.customer_package_id", ondelete="CASCADE"), nullable=False,
    )
    departure_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    price_per_person: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    seats_left: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=12)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    package: Mapped["CustomerPackage"] = relationship(back_populates="departures")


class CustomerPackageBooking(Base):
    """One booking. The trip is a snapshot -- see migration 0056."""

    __tablename__ = "customer_package_bookings"

    customer_package_booking_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    booking_ref: Mapped[str] = mapped_column(String(20), nullable=False)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False,
    )
    status: Mapped[str] = mapped_column(
        _BOOKING_STATUS, nullable=False, default=CustomerBookingStatus.PENDING.value,
    )

    package_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customer_packages.customer_package_id", ondelete="RESTRICT"), nullable=False,
    )
    package_name: Mapped[str] = mapped_column(String(150), nullable=False)
    package_days: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_international: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    departure_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_package_departures.customer_package_departure_id", ondelete="RESTRICT"),
        nullable=False,
    )
    departure_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    pax_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    base_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    taxes: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    addon_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    coupon_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: Deduplicates a resubmission of the SAME booking — see migration 0061.
    #: Unique per customer; NULL for bookings made before it existed.
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    cancelled_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    @property
    def product_type(self) -> str:
        return "package"

    travellers: Mapped[list["CustomerPackageBookingTraveller"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerPackageBookingTraveller.traveller_index",
    )
    addons: Mapped[list["CustomerPackageBookingAddon"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
    )
    payments: Mapped[list["CustomerPackageBookingPayment"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerPackageBookingPayment.customer_package_booking_payment_id",
    )


class CustomerPackageBookingTraveller(Base):
    """Who is going. Frozen at booking time — passport rules mirror a
    flight's (0053): required and 6-month-checked only when the package's
    destination is international."""

    __tablename__ = "customer_package_booking_travellers"

    customer_package_booking_traveller_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    package_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_package_bookings.customer_package_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    traveller_index: Mapped[int] = mapped_column(Integer, nullable=False)
    traveller_type: Mapped[str] = mapped_column(
        _TRAVELLER_TYPE, nullable=False, default=CustomerTravellerType.ADULT.value,
    )
    title: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    gender: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    nationality: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    passport_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    passport_expiry: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    issuing_country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mobile: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerPackageBooking"] = relationship(back_populates="travellers")


class CustomerPackageBookingAddon(Base):
    """A hotel upgrade, a private guide, a transfer, insurance — bought on a trip."""

    __tablename__ = "customer_package_booking_addons"

    customer_package_booking_addon_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    package_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_package_bookings.customer_package_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    traveller_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    addon_type: Mapped[str] = mapped_column(_ADDON_TYPE, nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    booking: Mapped["CustomerPackageBooking"] = relationship(back_populates="addons")


class CustomerPackageBookingPayment(Base):
    """A payment attempt against a package booking. An attempt log, not a ledger."""

    __tablename__ = "customer_package_booking_payments"

    customer_package_booking_payment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    package_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_package_bookings.customer_package_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        _PAYMENT_STATUS, nullable=False, default=CustomerPaymentStatus.PENDING.value,
    )
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    provider: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    provider_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's id for the ORDER we asked it to collect (migration 0062).
    #: Unique per provider, so a second Pay Now finds the order that already
    #: exists rather than opening another.
    provider_order_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's id for the PAYMENT the customer actually made. Unique per
    #: provider: this is the single identifier a webhook resolves to one local
    #: row, and a lookup that could match two rows is a handler that guesses.
    provider_payment_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: The provider's own status word, stored verbatim. Never branched on above
    #: the adapter — it exists so an operator can see what we were actually told.
    provider_status: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    #: Identifies ONE Pay Now. Unique per booking, so a double-click, a reload
    #: or a retried request reuses the attempt instead of creating a second.
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: Stamped only by the verified webhook path. Never by a redirect.
    paid_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    failure_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    booking: Mapped["CustomerPackageBooking"] = relationship(back_populates="payments")


class PaymentProviderEvent(Base):
    """One webhook delivery from a payment provider (migration 0062).

    WHY THIS IS NOT AN AUDIT LOG
    ``audit_logs.changed_by`` is a merchant user id and ``customer_audit_logs``
    is keyed to a customer. A webhook has neither: it is the provider talking to
    us with no session at all. Recording it as "a person did something" would
    put a NULL where the actor goes on every single row, which is how
    ``changed_by`` already ended up meaningless on the B2B side.

    WHY IT IS WRITTEN BEFORE THE PAYMENT IS TOUCHED
    The row is inserted as ``received`` in its own transaction, and the unique
    index on ``(provider, provider_event_id)`` is what makes a redelivery
    collide. Only the request that wins that insert goes on to move money-state;
    the loser answers 200 and does nothing, because the winner either has
    already done the work or is doing it. A Python "have I seen this?" check
    cannot give that guarantee — two simultaneous deliveries both pass it.

    THE PAYLOAD IS STORED ONLY AFTER THE SIGNATURE VERIFIES.
    An unverified body is not evidence of anything and is not kept.
    """

    __tablename__ = "payment_provider_events"

    payment_provider_event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: Which adapter received it. Part of the uniqueness: two providers' event
    #: ids share no namespace.
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_payment_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    provider_order_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"),
    )
    #: received -> processed | ignored | failed. See PROVIDER_EVENT_STATUSES.
    processing_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="received", server_default=text("'received'"),
    )
    processing_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    received_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    processed_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )


#: What ``processing_status`` may hold. A plain string column rather than an
#: enum, because this is operational state on a log table and a new outcome
#: should not need a migration — ``deferred`` was added exactly that way.
#:
#:   received  — written down, not yet acted on
#:   processed — applied, or correctly required no change
#:   deferred  — recognised and DELIBERATELY not applied: a money-moving event
#:               held until the amount, currency and ownership are verified
#:               server-side. A queue, not a failure.
#:   ignored   — nothing here concerns us (unsubscribed type, unknown payment)
#:   failed    — we tried to apply it and could not; needs a human
PROVIDER_EVENT_STATUSES = (
    "received", "processed", "deferred", "ignored", "failed",
)


# =====================================================================
# Live chat (0064). CR-9.
#
# WHY THIS DOES NOT REUSE CustomerSupportTicket
# A ticket models an *issue*: it opens, it is worked, it closes, and the next
# question starts a new one. A conversation models a *relationship*: it opens
# once and stays open, and the customer scrolls up to see what was said in
# March. The brief asks for the second, and the difference is not cosmetic —
# it is why there is no subject, no category and no priority below.
#
# CustomerSupportTicket and CustomerSupportMessage remain declared for one
# release so the migrated history can be checked against its source; 0065
# removes both them and these two classes.
# =====================================================================

_CONVERSATION_STATUS = SAEnum(
    "waiting", "active", "resolved", "closed",
    name="customer_conversation_status_enum", create_type=False,
)
_CHAT_SENDER = SAEnum(
    "customer", "admin", "system",
    name="customer_chat_sender_enum", create_type=False,
)
_CHAT_MESSAGE_TYPE = SAEnum(
    "text", "image", "file", "system",
    name="customer_chat_message_type_enum", create_type=False,
)

#: The status machine, as edges. The service layer asks this rather than
#: hard-coding transitions at each call site, so "can this be reopened?" has one
#: answer. Deliberately not routed through ``lifecycle.transition`` — that
#: module's edges are booking-specific, the same reason chat_service.py gives.
CONVERSATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "waiting":  ("active", "closed"),
    "active":   ("resolved", "closed"),
    #: A resolved conversation reopens the instant the customer writes again —
    #: that is the whole difference from a ticket that has to be re-raised.
    "resolved": ("active", "closed"),
    #: Closed is terminal. The next message starts a NEW conversation, which
    #: ``uq_customer_conversation_live`` permits precisely because it excludes
    #: closed rows.
    "closed":   (),
}


class CustomerConversation(Base):
    """One customer's support thread. At most one live per customer.

    That "at most one" is ``uq_customer_conversation_live``, a unique index on
    ``customer_id`` filtered to ``status <> 'closed'`` — not a rule this class
    enforces. Two tabs opening Support Center at once both pass any Python
    check; only the database can decline the second insert.

    ``assigned_admin_id`` is a merchant-side ``users.user_id`` WITH NO FOREIGN
    KEY, and ``assigned_admin_name`` is denormalised beside it. See migration
    0064's docstring: this module has never carried a foreign key across the
    B2C/B2B line, and the display name is a historical fact that must not change
    when an admin is renamed or removed.
    """

    __tablename__ = "customer_conversations"

    conversation_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    assigned_admin_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    assigned_admin_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    status: Mapped[str] = mapped_column(
        _CONVERSATION_STATUS, nullable=False, default="waiting", server_default=text("'waiting'"),
    )
    last_message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_message_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    customer_unread_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"),
    )
    admin_unread_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"),
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    messages: Mapped[list["CustomerChatMessage"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan",
        order_by="CustomerChatMessage.message_id",
    )
    calls: Mapped[list["CustomerCall"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan",
        order_by="CustomerCall.call_id.desc()",
    )

    __table_args__ = (
        CheckConstraint(
            "customer_unread_count >= 0 AND admin_unread_count >= 0",
            name="ck_customer_conversations_unread_non_negative",
        ),
    )

    def can_transition_to(self, status: str) -> bool:
        return status in CONVERSATION_TRANSITIONS.get(self.status, ())


class CustomerChatMessage(Base):
    """One message. Soft-deleted, never removed.

    ``deleted_at`` rather than a DELETE because the other party has already read
    it: silently rewriting their history is worse than showing a tombstone.

    ``client_msg_id`` is the idempotency key a reconnecting socket resends
    against — see 0064. It is nullable so that server-authored messages (system
    events, admin replies posted over REST) need not invent one, and Postgres
    treats NULLs as distinct in the unique index over it.
    """

    __tablename__ = "customer_chat_messages"

    message_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_conversations.conversation_id", ondelete="CASCADE"),
        nullable=False,
    )
    sender_type: Mapped[str] = mapped_column(_CHAT_SENDER, nullable=False)
    sender_admin_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    sender_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    message_type: Mapped[str] = mapped_column(
        _CHAT_MESSAGE_TYPE, nullable=False, default="text", server_default=text("'text'"),
    )
    #: An internal note. Filtered out of every customer-facing query in ONE
    #: place (``chat_service._visible``) rather than at each call site, because
    #: the one time it is forgotten is the time an agent's private note about a
    #: refund is delivered to the customer.
    is_internal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false"),
    )
    client_msg_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    delivered_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    read_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    conversation: Mapped["CustomerConversation"] = relationship(back_populates="messages")
    attachments: Mapped[list["CustomerChatAttachment"]] = relationship(
        back_populates="message", cascade="all, delete-orphan",
        order_by="CustomerChatAttachment.attachment_id",
    )

    __table_args__ = (
        CheckConstraint(
            "body IS NOT NULL OR message_type <> 'text'",
            name="ck_customer_chat_messages_text_has_body",
        ),
        #: An admin message names its author by id, or by name alone for the
        #: replies 0064 migrated out of the old ticket tables, which recorded
        #: only `author_name`. A customer message carries no admin id.
        #: Widened in 0065 — see that migration for what the original broke.
        CheckConstraint(
            "(sender_type <> 'admin' AND sender_admin_id IS NULL) OR "
            "(sender_type = 'admin' AND "
            "(sender_admin_id IS NOT NULL OR sender_name IS NOT NULL))",
            name="ck_customer_chat_messages_admin_identified",
        ),
    )


class CustomerChatAttachment(Base):
    """A file on a message.

    ``storage_key`` is a ``storage.py`` key — validated by ``validate_key()``
    before it is written and never derived from the customer's filename, which
    is kept separately and used only for display and the download header.
    """

    __tablename__ = "customer_chat_attachments"

    attachment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    message_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_chat_messages.message_id", ondelete="CASCADE"), nullable=False,
    )
    storage_key: Mapped[str] = mapped_column(String(400), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    message: Mapped["CustomerChatMessage"] = relationship(back_populates="attachments")

    __table_args__ = (
        CheckConstraint(
            "file_size > 0 AND file_size <= 10485760",
            name="ck_customer_chat_attachments_size",
        ),
    )


#: See migration 0066. Ten values, because a call row exists from the first ring
#: and the transient states are real states the queue is read during.
_CALL_STATUS = SAEnum(
    "calling", "ringing", "accepted", "connected",
    "ended", "rejected", "missed", "cancelled", "busy", "failed",
    name="customer_call_status_enum", create_type=False,
)
_CALL_ENDED_BY = SAEnum(
    "customer", "admin", "system",
    name="customer_call_ended_by_enum", create_type=False,
)
_CALL_DIRECTION = SAEnum(
    "customer_to_admin", "admin_to_customer",
    name="customer_call_direction_enum", create_type=False,
)

#: Statuses in which a call still occupies the line. The partial unique index
#: `uq_customer_calls_live` is filtered on exactly this set, so the two must
#: agree — they are stated once here and the migration quotes the same list.
LIVE_CALL_STATUSES: tuple[str, ...] = ("calling", "ringing", "accepted", "connected")

#: Where a call can go from where it is. Same shape as CONVERSATION_TRANSITIONS
#: above, and used the same way: the service asks this rather than each call
#: site restating the rules, so "can a rejected call be answered?" has one
#: answer instead of one per handler.
CALL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "calling":   ("ringing", "accepted", "cancelled", "rejected", "busy", "missed", "failed"),
    "ringing":   ("accepted", "cancelled", "rejected", "missed", "failed"),
    "accepted":  ("connected", "ended", "failed"),
    "connected": ("ended", "failed"),
    # Terminal. A call that has finished never moves again — a late-arriving
    # `call_end` from a client whose socket was slow must not reopen it.
    "ended": (), "rejected": (), "missed": (), "cancelled": (), "busy": (), "failed": (),
}


class CustomerCall(Base):
    """One voice call inside a conversation (CR-10).

    Rows are created when the caller presses call, NOT when audio connects, so
    that a call nobody answered still leaves a record. See migration 0066 for
    why that matters and why ``duration_seconds`` is NULL rather than 0 for a
    call that never connected.

    ``admin_id`` is a merchant-side ``users.user_id`` with no foreign key, and
    ``admin_name`` is denormalised beside it — the same rule
    ``CustomerConversation`` follows, for the same reason.
    """

    __tablename__ = "customer_calls"

    call_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: The only call identifier a browser ever sees. Guessing an integer id is
    #: arithmetic; guessing a uuid4 is not, and every signalling frame names it.
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    conversation_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_conversations.conversation_id", ondelete="CASCADE"),
        nullable=False,
    )
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False,
    )
    admin_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    admin_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    direction: Mapped[str] = mapped_column(_CALL_DIRECTION, nullable=False)
    status: Mapped[str] = mapped_column(
        _CALL_STATUS, nullable=False, default="calling", server_default=text("'calling'"),
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    ringing_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    answered_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    connected_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    ended_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    ended_by: Mapped[Optional[str]] = mapped_column(_CALL_ENDED_BY, nullable=True)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    #: Set only while a transfer is in flight — see migration 0067 for why this
    #: is a column and not a variable. Cleared on accept, decline, timeout and
    #: hangup, so a finished call can never look transferable.
    transfer_to_admin_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    #: Kept after the handover: "this call changed hands" is the interesting
    #: fact when someone later asks why it has two agents in its history. Only
    #: ever the PREVIOUS agent — see `transfer_chain` for the whole route.
    transferred_from_admin_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    #: Total seconds spent on hold, summed over every hold this call had.
    hold_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"),
    )
    #: The open bracket of a hold in progress, NULL otherwise. The one piece of
    #: live hold state that is persisted, because `hold_seconds` cannot be
    #: summed without it. See migration 0068.
    held_since: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    #: Every completed handover, oldest first. `transferred_from_admin_id`
    #: remembers one hop and A -> B -> C overwrites A; this keeps the route.
    transfer_chain: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"),
    )

    conversation: Mapped["CustomerConversation"] = relationship(back_populates="calls")

    __table_args__ = (
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_customer_calls_duration_sane",
        ),
        CheckConstraint(
            "connected_at IS NULL OR answered_at IS NOT NULL",
            name="ck_customer_calls_connected_implies_answered",
        ),
    )

    @property
    def is_live(self) -> bool:
        return self.status in LIVE_CALL_STATUSES

    def can_transition_to(self, status: str) -> bool:
        return status in CALL_TRANSITIONS.get(self.status, ())


class CustomerActivity(Base):
    """One thing a customer looked at, saved or booked — the raw signal
    recommendation_service.py scores into suggestions. Append-only, keyed on
    customer_id and read by recency; see migration 0085 for the table and the
    privacy note that goes with it.

    ``activity_type`` is view / wishlist / booking / search and ``entity_type``
    is destination / hotel / package; both are validated at the API edge rather
    than by a DB enum, so a new kind of signal needs no migration. ``entity_id``
    is the catalogue's own id for that kind (a destination slug, a package id),
    kept as text so one column serves all three.
    """

    __tablename__ = "customer_activity"

    activity_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customers.customer_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    activity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    meta: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


# =====================================================================
# Cab Booking (migration 0110) — the server-side store that replaces the
# frontend demo's browser CabStore (cab-data.js). Reference data (models,
# fare rules, pricing settings, rental packages) is seeded with the demo's
# defaults and editable by the admin; suppliers, vehicles, drivers and
# bookings start EMPTY. Every status is a String + CHECK, mirrored here so the
# SQLite test schema enforces the same rules as Postgres.
#
# Admin ids (``*_by_user_id``, ``actor_user_id``) are plain integers, not
# foreign keys: this Base does not reach into ``users`` (see 0089).
# =====================================================================
CAB_CATEGORIES = ("hatchback", "sedan", "suv", "premium")
CAB_TRIP_TYPES = ("oneway", "round", "rental", "airport")
CAB_BOOKING_STATUSES = (
    "pending", "confirmed", "driver_assigned", "on_trip", "completed", "cancelled", "no_show",
)
CAB_SUPPLIER_STATUSES = ("active", "inactive")
CAB_VEHICLE_AVAILABILITY = ("available", "on_trip", "maintenance", "inactive")
CAB_DRIVER_AVAILABILITY = ("available", "on_trip", "off_duty", "inactive")
CAB_EVENT_ACTORS = ("customer", "admin", "system")
CAB_CANCELLED_BY = ("customer", "admin", "system")
CAB_AIRPORT_DIRECTIONS = ("to_airport", "from_airport")
#: 0112/0113 — the TripJack vendor-booking state machine
#: (``app.services.tripjack_cab_booking_lifecycle``). NULL/``'fleet'`` for
#: every own-fleet booking, forever.
CAB_SOURCE_SUPPLIERS = ("fleet", "tripjack")
CAB_TRIPJACK_BOOKING_STATUSES = (
    "not_started", "creation_failed", "booking_creation_unknown", "creating", "booking_created",
    "price_increase_pending_consent", "payment_pending", "paying", "payment_failed", "payment_unknown",
    "payment_awaiting_manual_verification", "paid", "failed_permanent",
)
CAB_TRIPJACK_CANCELLATION_STATUSES = (
    "cancellation_pending", "cancelled", "vendor_cancellation_failed",
    "vendor_cancellation_unknown", "failed_permanent",
)
CAB_TRIPJACK_ATTEMPT_OPERATIONS = (
    "create_booking", "create_payment", "get_booking_details",
    "amendment_charges", "amendment_cancellation",
)
CAB_TRIPJACK_ATTEMPT_OUTCOMES = ("started", "success", "refused", "timeout", "transport_error", "unknown")


def _cab_in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _cab_ts() -> Mapped[dt.datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def _cab_uts() -> Mapped[dt.datetime]:
    return mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )


class CustomerCabSupplier(Base):
    """A fleet operator the business sources cabs from — or its own fleet."""

    __tablename__ = "customer_cab_suppliers"
    __table_args__ = (
        UniqueConstraint("code", name="uq_customer_cab_suppliers_code"),
        CheckConstraint(_cab_in("status", CAB_SUPPLIER_STATUSES), name="ck_customer_cab_suppliers_status"),
        CheckConstraint("gstin IS NULL OR length(gstin) = 15", name="ck_customer_cab_suppliers_gstin"),
        CheckConstraint(
            "commission_pct >= 0 AND commission_pct <= 100", name="ck_customer_cab_suppliers_commission",
        ),
    )

    customer_cab_supplier_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    contact_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    commission_pct: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    is_own_fleet: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    updated_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()


class CustomerCabModel(Base):
    """A car a customer chooses between (Swift, Dzire, Innova...). ``fare_multiplier``
    scales its category's base + per-km rate, as ``mult`` did in cab-data.js."""

    __tablename__ = "customer_cab_models"
    __table_args__ = (
        UniqueConstraint("code", name="uq_customer_cab_models_code"),
        CheckConstraint(_cab_in("category", CAB_CATEGORIES), name="ck_customer_cab_models_category"),
        CheckConstraint("seats BETWEEN 1 AND 12", name="ck_customer_cab_models_seats"),
        CheckConstraint("luggage >= 0", name="ck_customer_cab_models_luggage"),
        CheckConstraint("fare_multiplier > 0", name="ck_customer_cab_models_multiplier"),
        CheckConstraint("rating IS NULL OR (rating >= 0 AND rating <= 5)", name="ck_customer_cab_models_rating"),
    )

    customer_cab_model_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    seats: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    luggage: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    has_ac: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    fuel: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    #: True when the customer gets exactly this model, not "or similar".
    is_exact_model: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fare_multiplier: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=1)
    rating: Mapped[Optional[float]] = mapped_column(Numeric(2, 1), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()


class CustomerCabVehicle(Base):
    """One physical car. ``registration_norm`` is the plate upper-cased with
    spaces and dashes removed (the service fills it), so "AP 39 TA 1234" and
    "ap39ta1234" collide on the unique constraint."""

    __tablename__ = "customer_cab_vehicles"
    __table_args__ = (
        UniqueConstraint("registration_norm", name="uq_customer_cab_vehicles_registration"),
        CheckConstraint(_cab_in("category", CAB_CATEGORIES), name="ck_customer_cab_vehicles_category"),
        CheckConstraint(
            _cab_in("availability", CAB_VEHICLE_AVAILABILITY), name="ck_customer_cab_vehicles_availability",
        ),
        CheckConstraint("seats BETWEEN 1 AND 12", name="ck_customer_cab_vehicles_seats"),
        CheckConstraint("luggage >= 0", name="ck_customer_cab_vehicles_luggage"),
        CheckConstraint("year IS NULL OR (year BETWEEN 1990 AND 2100)", name="ck_customer_cab_vehicles_year"),
        Index("ix_customer_cab_vehicles_supplier", "supplier_id"),
        Index("ix_customer_cab_vehicles_model", "model_id"),
    )

    customer_cab_vehicle_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    supplier_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_suppliers.customer_cab_supplier_id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_models.customer_cab_model_id", ondelete="SET NULL"),
        nullable=True,
    )
    registration_no: Mapped[str] = mapped_column(String(20), nullable=False)
    registration_norm: Mapped[str] = mapped_column(String(20), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    seats: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    luggage: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    has_ac: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    fuel: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    colour: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    year: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    availability: Mapped[str] = mapped_column(String(20), nullable=False, default="available")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    updated_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()


class CustomerCabDriver(Base):
    """A chauffeur. ``licence_norm`` is the licence number upper-cased with
    spaces and dashes removed; one licence, one driver."""

    __tablename__ = "customer_cab_drivers"
    __table_args__ = (
        UniqueConstraint("licence_norm", name="uq_customer_cab_drivers_licence"),
        CheckConstraint(
            _cab_in("availability", CAB_DRIVER_AVAILABILITY), name="ck_customer_cab_drivers_availability",
        ),
        CheckConstraint(
            "experience_years IS NULL OR experience_years >= 0", name="ck_customer_cab_drivers_experience",
        ),
        CheckConstraint("rating IS NULL OR (rating >= 0 AND rating <= 5)", name="ck_customer_cab_drivers_rating"),
        Index("ix_customer_cab_drivers_supplier", "supplier_id"),
        Index("ix_customer_cab_drivers_vehicle", "vehicle_id"),
    )

    customer_cab_driver_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    supplier_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_suppliers.customer_cab_supplier_id", ondelete="RESTRICT"),
        nullable=False,
    )
    #: The car this driver usually drives; a booking may assign another.
    vehicle_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_vehicles.customer_cab_vehicle_id", ondelete="SET NULL"),
        nullable=True,
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    licence_no: Mapped[str] = mapped_column(String(30), nullable=False)
    licence_norm: Mapped[str] = mapped_column(String(30), nullable=False)
    licence_expiry: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    experience_years: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    languages: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    rating: Mapped[Optional[float]] = mapped_column(Numeric(2, 1), nullable=True)
    availability: Mapped[str] = mapped_column(String(20), nullable=False, default="available")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    updated_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()


class CustomerCabFareRule(Base):
    """The rate card for one category — exactly one row per category."""

    __tablename__ = "customer_cab_fare_rules"
    __table_args__ = (
        UniqueConstraint("category", name="uq_customer_cab_fare_rules_category"),
        CheckConstraint(_cab_in("category", CAB_CATEGORIES), name="ck_customer_cab_fare_rules_category"),
        CheckConstraint(
            "base_fare >= 0 AND per_km >= 0 AND driver_allowance >= 0 "
            "AND night_charge >= 0 AND toll_per_100km >= 0",
            name="ck_customer_cab_fare_rules_non_negative",
        ),
    )

    customer_cab_fare_rule_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    base_fare: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    per_km: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    driver_allowance: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    night_charge: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    toll_per_100km: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    updated_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()


class CustomerCabPricingSettings(Base):
    """The settings every fare shares. A single row (id = 1, enforced by CHECK).
    ``pricing_version`` is bumped on every save and snapshotted onto each booking."""

    __tablename__ = "customer_cab_pricing_settings"
    __table_args__ = (
        CheckConstraint(
            "customer_cab_pricing_settings_id = 1", name="ck_customer_cab_pricing_settings_single_row",
        ),
        CheckConstraint(
            "airport_fee >= 0 AND min_km_per_day >= 0", name="ck_customer_cab_pricing_settings_non_negative",
        ),
        CheckConstraint("gst_pct >= 0 AND gst_pct <= 100", name="ck_customer_cab_pricing_settings_gst"),
        CheckConstraint(
            "night_start_hour BETWEEN 0 AND 23 AND night_end_hour BETWEEN 0 AND 23",
            name="ck_customer_cab_pricing_settings_night_hours",
        ),
        CheckConstraint(
            "partial_charge_pct >= 0 AND partial_charge_pct <= 100",
            name="ck_customer_cab_pricing_settings_partial_pct",
        ),
        CheckConstraint(
            "no_refund_hours >= 0 AND free_cancel_hours >= no_refund_hours",
            name="ck_customer_cab_pricing_settings_cancel_window",
        ),
        CheckConstraint(
            "min_lead_minutes >= 0 AND max_advance_days >= 1",
            name="ck_customer_cab_pricing_settings_booking_window",
        ),
    )

    customer_cab_pricing_settings_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    airport_fee: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    min_km_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    gst_pct: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=5)
    night_start_hour: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=22)
    night_end_hour: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=6)
    free_cancel_hours: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=6)
    partial_charge_pct: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=25)
    no_refund_hours: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    min_lead_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    max_advance_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    pricing_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[dt.datetime] = _cab_uts()


class CustomerCabRentalPackage(Base):
    """An hourly local-rental bundle (4 hrs · 40 km ...)."""

    __tablename__ = "customer_cab_rental_packages"
    __table_args__ = (
        UniqueConstraint("code", name="uq_customer_cab_rental_packages_code"),
        CheckConstraint("hours > 0 AND included_km > 0", name="ck_customer_cab_rental_packages_positive"),
    )

    customer_cab_rental_package_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    hours: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    included_km: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()


class CustomerCabBooking(Base):
    """One cab booking. The trip, the car and the fare are SNAPSHOTS taken at
    booking time, so a later rate-card or model edit never changes what the
    customer was quoted. Reference ``JPC000123`` from ``seq_customer_cab_booking_ref``.

    It plugs into the shared desks the other products use: cancellations
    (``customer_cancellation_requests.product = 'cab'``) and refunds
    (``customer_refund_attempts.payment_table = 'customer_cab_booking_payments'``).
    """

    __tablename__ = "customer_cab_bookings"
    __table_args__ = (
        UniqueConstraint("booking_ref", name="uq_customer_cab_bookings_ref"),
        CheckConstraint(_cab_in("status", CAB_BOOKING_STATUSES), name="ck_customer_cab_bookings_status"),
        CheckConstraint(_cab_in("trip_type", CAB_TRIP_TYPES), name="ck_customer_cab_bookings_trip_type"),
        CheckConstraint(_cab_in("category", CAB_CATEGORIES), name="ck_customer_cab_bookings_category"),
        CheckConstraint("passengers BETWEEN 1 AND 7", name="ck_customer_cab_bookings_passengers"),
        CheckConstraint("passengers <= seats", name="ck_customer_cab_bookings_passengers_fit"),
        CheckConstraint(
            "airport_direction IS NULL OR " + _cab_in("airport_direction", CAB_AIRPORT_DIRECTIONS),
            name="ck_customer_cab_bookings_airport_direction",
        ),
        CheckConstraint(
            "cancelled_by IS NULL OR " + _cab_in("cancelled_by", CAB_CANCELLED_BY),
            name="ck_customer_cab_bookings_cancelled_by",
        ),
        CheckConstraint(
            "trip_type = 'rental' OR drop_name IS NOT NULL", name="ck_customer_cab_bookings_drop_required",
        ),
        CheckConstraint(
            "trip_type <> 'rental' OR rental_package_code IS NOT NULL",
            name="ck_customer_cab_bookings_rental_package",
        ),
        CheckConstraint(
            "trip_type <> 'airport' OR airport_direction IS NOT NULL",
            name="ck_customer_cab_bookings_airport_needs_direction",
        ),
        CheckConstraint(
            "return_date IS NULL OR trip_type = 'round'", name="ck_customer_cab_bookings_return_round_only",
        ),
        CheckConstraint(
            "distance_km >= 0 AND base_fare >= 0 AND km_charge >= 0 AND driver_allowance >= 0 "
            "AND night_charge >= 0 AND toll_charge >= 0 AND airport_fee >= 0 AND subtotal >= 0 "
            "AND gst >= 0 AND discount >= 0 AND total_amount >= 0",
            name="ck_customer_cab_bookings_amounts_non_negative",
        ),
        # The fare snapshot must add up, exactly as cab-data.js priceFor() and
        # withCoupon() compute it. With total >= 0 this also caps the discount
        # at subtotal + gst.
        CheckConstraint(
            "subtotal = base_fare + km_charge + driver_allowance + night_charge + toll_charge + airport_fee",
            name="ck_customer_cab_bookings_subtotal_sum",
        ),
        CheckConstraint(
            "total_amount = subtotal + gst - discount", name="ck_customer_cab_bookings_total_sum",
        ),
        CheckConstraint("gst_pct >= 0 AND gst_pct <= 100", name="ck_customer_cab_bookings_gst_pct"),
        CheckConstraint(
            _cab_in("source_supplier", CAB_SOURCE_SUPPLIERS), name="ck_customer_cab_bookings_source_supplier",
        ),
        CheckConstraint(
            "tripjack_booking_status IS NULL OR " + _cab_in("tripjack_booking_status", CAB_TRIPJACK_BOOKING_STATUSES),
            name="ck_customer_cab_bookings_tripjack_booking_status",
        ),
        CheckConstraint(
            "tripjack_cancellation_status IS NULL OR "
            + _cab_in("tripjack_cancellation_status", CAB_TRIPJACK_CANCELLATION_STATUSES),
            name="ck_customer_cab_bookings_tripjack_cancellation_status",
        ),
        CheckConstraint("agent_markup_amount >= 0", name="ck_customer_cab_bookings_agent_markup_non_negative"),
        Index("ix_customer_cab_bookings_customer_created", "customer_id", "created_at"),
        Index("ix_customer_cab_bookings_status", "status"),
        Index("ix_customer_cab_bookings_pickup_at", "pickup_at"),
        Index("ix_customer_cab_bookings_driver", "driver_id"),
        Index("ix_customer_cab_bookings_vehicle", "vehicle_id"),
        Index("ix_customer_cab_bookings_supplier", "supplier_id"),
        Index(
            "uq_customer_cab_bookings_idempotency", "customer_id", "idempotency_key", unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_customer_cab_bookings_tripjack_booking_id", "tripjack_booking_id", unique=True,
            postgresql_where=text("tripjack_booking_id IS NOT NULL"),
            sqlite_where=text("tripjack_booking_id IS NOT NULL"),
        ),
    )

    customer_cab_booking_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    booking_ref: Mapped[str] = mapped_column(String(20), nullable=False)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    #: Deduplicates a resubmission of the SAME booking (the 0061 pattern).
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # -- the trip ---------------------------------------------------------
    trip_type: Mapped[str] = mapped_column(String(20), nullable=False)
    pickup_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    pickup_name: Mapped[str] = mapped_column(String(150), nullable=False)
    pickup_address: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    pickup_lat: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)
    pickup_lng: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)
    drop_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    drop_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    drop_address: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    drop_lat: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)
    drop_lng: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)
    airport_direction: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    pickup_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    return_date: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    rental_package_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    passengers: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)

    # -- the car (snapshot) and the assignment ----------------------------
    model_code: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    seats: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    supplier_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_suppliers.customer_cab_supplier_id", ondelete="SET NULL"),
        nullable=True,
    )
    vehicle_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_vehicles.customer_cab_vehicle_id", ondelete="SET NULL"),
        nullable=True,
    )
    driver_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_drivers.customer_cab_driver_id", ondelete="SET NULL"),
        nullable=True,
    )

    # -- the lead passenger -----------------------------------------------
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # -- the fare (snapshot) ----------------------------------------------
    distance_km: Mapped[float] = mapped_column(Numeric(8, 1), nullable=False, default=0)
    billable_km: Mapped[Optional[float]] = mapped_column(Numeric(8, 1), nullable=True)
    duration_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    base_fare: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    km_charge: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    driver_allowance: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    night_charge: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    toll_charge: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    airport_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    gst_pct: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    gst: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    coupon_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    pricing_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fare_breakdown: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    #: The cancellation rules in force when booked — what a later cancel is judged by.
    cancellation_policy: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    # -- the lifecycle ----------------------------------------------------
    confirmed_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()

    # -- TripJack vendor booking (0112/0113) -------------------------------
    #: Which supplier sourced the car. NULL-free, defaults to ``'fleet'`` in
    #: Python (the DB's own server_default did the one-time backfill and was
    #: then dropped — see 0112's migration docstring).
    source_supplier: Mapped[str] = mapped_column(String(20), nullable=False, default="fleet")
    tripjack_booking_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    tripjack_booking_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    tripjack_payment_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    tripjack_payment_ref: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tripjack_confirmed_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    tripjack_cancellation_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    tripjack_next_retry_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: TripJack's own frozen quote total — what ``advance_booking_creation``
    #: compares a booking response's price against (never ``total_amount``,
    #: the customer's selling price, which also carries ``agent_markup_amount``).
    vendor_total_fare: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    agent_markup_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    tripjack_payment_amount: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    tripjack_admin_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tripjack_payment_verified_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    tripjack_payment_verified_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: A compare-and-swap lease (``tripjack_cab_booking_lifecycle._claim``):
    #: who currently owns an in-flight TripJack call, and until when.
    tripjack_lease_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tripjack_lease_expires_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def product_type(self) -> str:
        return "cab"

    payments: Mapped[list["CustomerCabBookingPayment"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerCabBookingPayment.customer_cab_booking_payment_id",
    )
    events: Mapped[list["CustomerCabBookingEvent"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan",
        order_by="CustomerCabBookingEvent.customer_cab_booking_event_id",
    )


class CustomerCabBookingPayment(Base):
    """A payment attempt against a cab booking. Same shape and the same three
    partial unique indexes as the other products' payment tables (0062)."""

    __tablename__ = "customer_cab_booking_payments"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_customer_cab_booking_payments_amount"),
        Index("ix_customer_cab_booking_payments_booking", "cab_booking_id"),
        Index(
            "uq_customer_cab_booking_payments_provider_payment", "provider", "provider_payment_id", unique=True,
            postgresql_where=text("provider_payment_id IS NOT NULL"),
            sqlite_where=text("provider_payment_id IS NOT NULL"),
        ),
        Index(
            "uq_customer_cab_booking_payments_provider_order", "provider", "provider_order_id", unique=True,
            postgresql_where=text("provider_order_id IS NOT NULL"),
            sqlite_where=text("provider_order_id IS NOT NULL"),
        ),
        Index(
            "uq_customer_cab_booking_payments_idempotency", "cab_booking_id", "idempotency_key", unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    customer_cab_booking_payment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    cab_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_bookings.customer_cab_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        _PAYMENT_STATUS, nullable=False, default=CustomerPaymentStatus.PENDING.value,
    )
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    provider: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    provider_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    provider_order_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    provider_payment_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    provider_status: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: Stamped only by the verified webhook path. Never by a redirect.
    paid_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[dt.datetime] = _cab_ts()
    updated_at: Mapped[dt.datetime] = _cab_uts()

    booking: Mapped["CustomerCabBooking"] = relationship(back_populates="payments")


class CustomerCabBookingEvent(Base):
    """The booking's timeline: every status change, assignment and note.
    ``visible_to_customer`` decides whether My Bookings shows it."""

    __tablename__ = "customer_cab_booking_events"
    __table_args__ = (
        CheckConstraint(_cab_in("actor_type", CAB_EVENT_ACTORS), name="ck_customer_cab_booking_events_actor"),
        Index("ix_customer_cab_booking_events_booking", "cab_booking_id", "created_at"),
    )

    customer_cab_booking_event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    cab_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_bookings.customer_cab_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    to_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    visible_to_customer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = _cab_ts()

    booking: Mapped["CustomerCabBooking"] = relationship(back_populates="events")


class CustomerCabTripJackAttempt(Base):
    """One row per TripJack API call made for a vendor-sourced cab booking
    (0113). An outcome of ``timeout``/``transport_error`` is never treated as
    a failure — it means the result is unknown, and only a human resolves it
    (see ``app.services.tripjack_cab_booking_lifecycle`` and
    ``docs/tripjack-cab-reconciliation-runbook.md``)."""

    __tablename__ = "customer_cab_tripjack_attempts"
    __table_args__ = (
        CheckConstraint(
            _cab_in("operation", CAB_TRIPJACK_ATTEMPT_OPERATIONS),
            name="ck_customer_cab_tripjack_attempts_operation",
        ),
        CheckConstraint(
            _cab_in("outcome", CAB_TRIPJACK_ATTEMPT_OUTCOMES), name="ck_customer_cab_tripjack_attempts_outcome",
        ),
        Index("ix_customer_cab_tripjack_attempts_booking", "cab_booking_id", "operation", "attempt_number"),
        Index("ix_customer_cab_tripjack_attempts_stuck", "outcome", "started_at"),
    )

    customer_cab_tripjack_attempt_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    cab_booking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("customer_cab_bookings.customer_cab_booking_id", ondelete="CASCADE"),
        nullable=False,
    )
    operation: Mapped[str] = mapped_column(String(30), nullable=False)
    attempt_number: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False, default="started")
    lease_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    request_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    response_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[dt.datetime] = _cab_ts()
    finished_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
