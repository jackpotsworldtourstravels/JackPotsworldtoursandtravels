"""Travel Insurance — request and response shapes for the customer checkout
(insurance-flow.js) and the admin Travel Insurance desk (admin-b2c-insurance.js).

See `app.models_v2.InsuranceEnquiry` for the tables. There is no insurer or
payment-gateway API yet: the checkout's payment is a demo, and quotes, payment
references and policy numbers are values the desk enters.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.schemas.customer import _clean_mobile

STATUSES = ("NEW", "QUOTED", "PAID", "ISSUED", "CANCELLED")
OPEN_STATUSES = ("NEW", "QUOTED", "PAID")

TripType = Literal["single", "annual"]
PlanType = Literal["regular", "student"]
Gender = Literal["M", "F", "Other"]
DeskSource = Literal["phone", "whatsapp", "walk_in", "email", "website"]
Channel = Literal["email", "whatsapp", "sms"]

_PASSPORT_RE = re.compile(r"^[A-Z][0-9]{7}$")
#: A checkout's total may differ from base − discount + GST by rounding only.
_ROUNDING = Decimal("1.00")


class _In(BaseModel):
    """Every request body: surrounding whitespace is trimmed from all strings."""

    model_config = ConfigDict(str_strip_whitespace=True)


class TravellerIn(_In):
    full_name: str = Field(min_length=2, max_length=150)
    date_of_birth: dt.date | None = None
    gender: Gender | None = None
    passport_number: str | None = Field(default=None, max_length=20)
    nominee_name: str | None = Field(default=None, max_length=150)
    nominee_relation: str | None = Field(default=None, max_length=40)
    pre_existing_condition: bool = False


    @field_validator("passport_number", mode="before")
    @classmethod
    def _passport(cls, v: object) -> object:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        v = str(v).strip().upper()
        if not _PASSPORT_RE.match(v):
            raise ValueError("Passport number must be one letter followed by 7 digits, e.g. K1234567")
        return v

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: dt.date | None) -> dt.date | None:
        if v is not None and v >= dt.date.today():
            raise ValueError("Date of birth must be in the past")
        return v


class _Trip(_In):
    trip_type: TripType = "single"
    plan_type: PlanType = "regular"
    destination: str = Field(min_length=2, max_length=120)
    start_date: dt.date
    end_date: dt.date


    @model_validator(mode="after")
    def _dates(self):
        if self.end_date < self.start_date:
            raise ValueError("End date cannot be before the start date")
        if (self.end_date - self.start_date).days > 365:
            raise ValueError("A trip can be at most 365 days long")
        return self


# ---------------------------------------------------------------------------
# Customer checkout
# ---------------------------------------------------------------------------
class PurchaseCreate(_Trip):
    """What the website's payment step sends once the (demo) payment succeeds."""

    email: EmailStr
    mobile: str
    city: str | None = Field(default=None, max_length=100)
    travellers: list[TravellerIn] = Field(min_length=1, max_length=9)

    insurer: str = Field(min_length=2, max_length=80)
    plan_name: str = Field(min_length=2, max_length=120)
    sum_insured: str | None = Field(default=None, max_length=40)
    base_premium: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    discount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    gst: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    total_premium: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    promo_code: str | None = Field(default=None, max_length=30)
    payment_method: Literal["upi", "card", "netbanking", "wallet"]

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str) -> str:
        return _clean_mobile(v)

    @model_validator(mode="after")
    def _amounts(self):
        if self.discount > self.base_premium:
            raise ValueError("Discount cannot exceed the premium")
        expected = self.base_premium - self.discount + self.gst
        if abs(expected - self.total_premium) > _ROUNDING:
            raise ValueError("Total premium does not add up")
        return self


class PurchaseResponse(BaseModel):
    enquiry_reference: str
    booking_reference: str
    policy_number: str
    payment_reference: str
    status: str
    #: Lets this browser download the policy PDF without signing in.
    download_token: str


class CustomerPolicy(BaseModel):
    booking_reference: str | None
    enquiry_reference: str
    status: str
    destination: str
    start_date: dt.date
    end_date: dt.date
    number_of_travellers: int
    insurer: str | None
    plan_name: str | None
    sum_insured: str | None
    total_premium: Decimal | None
    policy_number: str | None
    issued_at: dt.datetime | None
    created_at: dt.datetime


# ---------------------------------------------------------------------------
# Admin desk
# ---------------------------------------------------------------------------
class AdminEnquiryCreate(_Trip):
    """An enquiry the desk takes by phone, WhatsApp, email or at the counter."""

    customer_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    mobile: str
    city: str | None = Field(default=None, max_length=100)
    number_of_travellers: int = Field(default=1, ge=1, le=9)
    source: DeskSource = "phone"
    customer_note: str | None = Field(default=None, max_length=4000)
    travellers: list[TravellerIn] = Field(default_factory=list, max_length=9)


    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str) -> str:
        return _clean_mobile(v)


class QuoteCreate(_In):
    insurer: str = Field(min_length=2, max_length=80)
    plan_name: str = Field(min_length=2, max_length=120)
    sum_insured: str | None = Field(default=None, max_length=40)
    premium: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    discount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    valid_until: dt.date | None = None
    note: str | None = Field(default=None, max_length=2000)
    channels: list[Channel] = Field(default_factory=lambda: ["email"])

    @model_validator(mode="after")
    def _check(self):
        if self.discount > self.premium:
            raise ValueError("Discount cannot exceed the premium")
        if self.valid_until is not None and self.valid_until < dt.date.today():
            raise ValueError("Valid-until date is in the past")
        return self


class PaymentRecord(_In):
    method: Literal["upi", "card", "netbanking", "bank_transfer", "cash", "payment_link"]
    reference: str = Field(min_length=3, max_length=80)



class CancelRequest(_In):
    reason: str = Field(min_length=3, max_length=500)


class MessageCreate(_In):
    body: str = Field(min_length=1, max_length=2000)
    channel: Channel = "whatsapp"
    #: ``out`` — sent to the customer; ``in`` — the desk logging the customer's reply.
    direction: Literal["out", "in"] = "out"



class EnquiryUpdate(_In):
    assigned_admin_id: int | None = None
    admin_notes: str | None = Field(default=None, max_length=4000)


class TravellerOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    full_name: str
    date_of_birth: dt.date | None
    gender: str | None
    passport_number: str | None
    nominee_name: str | None
    nominee_relation: str | None
    pre_existing_condition: bool


class QuoteOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    insurer: str
    plan_name: str
    sum_insured: str | None
    premium: Decimal
    discount: Decimal
    gst: Decimal
    total: Decimal
    valid_until: dt.date | None
    note: str | None
    channels: list[str] | None
    created_at: dt.datetime


class ActivityOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    kind: str
    body: str
    channel: str | None
    file_name: str | None
    has_file: bool = False
    actor_name: str | None = None
    created_at: dt.datetime


class MessagePreview(BaseModel):
    kind: str
    body: str
    channel: str | None
    created_at: dt.datetime


class EnquiryItem(BaseModel):
    id: int
    enquiry_reference: str
    booking_reference: str | None
    customer_name: str
    email: str
    mobile_number: str
    city: str | None
    trip_type: str
    plan_type: str
    destination: str
    start_date: dt.date
    end_date: dt.date
    number_of_travellers: int
    source: str
    status: str
    insurer: str | None
    plan_name: str | None
    sum_insured: str | None
    total_premium: Decimal | None
    policy_number: str | None
    assigned_admin_id: int | None
    assigned_admin_name: str | None
    payment_method: str | None
    payment_reference: str | None
    paid_at: dt.datetime | None
    issued_at: dt.datetime | None
    #: From the latest quote, so the Quotations tab needs no per-row request.
    quote_valid_until: dt.date | None = None
    quote_sent_at: dt.datetime | None = None
    #: The latest message either way, for the Messages tab's thread list.
    last_message: MessagePreview | None = None
    message_count: int = 0
    #: The activity id of the policy PDF, for the download button.
    policy_document_id: int | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class EnquiryDetail(EnquiryItem):
    customer_note: str | None
    base_premium: Decimal | None
    discount: Decimal | None
    gst: Decimal | None
    promo_code: str | None
    cancelled_at: dt.datetime | None
    cancel_reason: str | None
    admin_notes: str | None
    travellers: list[TravellerOut]
    quotes: list[QuoteOut]
    activity: list[ActivityOut]


class EnquiryCounts(BaseModel):
    total: int
    new: int
    quoted: int
    paid: int
    issued: int
    cancelled: int
    issued_this_month: int
    premium_this_month: Decimal


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
class NameCount(BaseModel):
    name: str
    count: int
    amount: Decimal = Decimal("0")


class DashboardAlert(BaseModel):
    #: ``new_waiting`` | ``quote_expiring`` | ``policy_pending`` | ``unanswered`` | ``starting_soon``.
    key: str
    count: int
    text: str
    #: The desk screen that deals with it: enquiries, quotations, policies or messages.
    screen: str
    #: For ``enquiries``: the status filter to open it with.
    status: str | None = None


class Dashboard(BaseModel):
    #: ``None`` = all time; else the number of days the period figures cover.
    period_days: int | None
    #: Current pipeline, whatever the period.
    counts: EnquiryCounts
    quoted_amount: Decimal
    #: Created in the period.
    enquiries_in_period: int
    #: Premium of paid or issued enquiries (not cancelled) paid in the period.
    premium_collected: Decimal
    policies_issued: int
    starting_soon: int
    alerts: list[DashboardAlert]
    by_source: list[NameCount]
    top_destinations: list[NameCount]
    top_insurers: list[NameCount]
    recent: list[EnquiryItem]


# ---------------------------------------------------------------------------
# Insurers & Plans catalogue
# ---------------------------------------------------------------------------
_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")


def _clean_tag(v: object) -> object:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    return str(v).strip().upper()


def _clean_perks(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    v = [p.strip() for p in v if p and p.strip()]
    if any(len(p) > 120 for p in v):
        raise ValueError("Each selling point must be at most 120 characters")
    return v


def _clean_benefits(v: dict[str, str] | None) -> dict[str, str] | None:
    if v is None:
        return None
    out = {str(k).strip(): str(x).strip() for k, x in v.items() if str(k).strip()}
    if len(out) > 12 or any(len(k) > 60 or len(x) > 60 for k, x in out.items()):
        raise ValueError("At most 12 benefits, each label and value up to 60 characters")
    return out


class PlanIn(_In):
    code: str = Field(min_length=3, max_length=40)
    insurer: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=120)
    sum_insured_usd: int = Field(gt=0, le=10_000_000)
    base_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    per_day_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    tag: str | None = Field(default=None, max_length=40)
    student_only: bool = False
    perks: list[str] = Field(default_factory=list, max_length=6)
    benefits: dict[str, str] = Field(default_factory=dict)
    on_website: bool = True
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0, le=100_000)

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = v.strip().lower()
        if not _CODE_RE.match(v):
            raise ValueError("Code must be lower-case letters, digits and dashes, e.g. icici-plus")
        return v

    _tag = field_validator("tag", mode="before")(classmethod(lambda cls, v: _clean_tag(v)))
    _perks = field_validator("perks")(classmethod(lambda cls, v: _clean_perks(v)))
    _benefits = field_validator("benefits")(classmethod(lambda cls, v: _clean_benefits(v)))


class PlanUpdate(_In):
    """Any subset of the plan's fields; the code never changes."""

    insurer: str | None = Field(default=None, min_length=2, max_length=80)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    sum_insured_usd: int | None = Field(default=None, gt=0, le=10_000_000)
    base_price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    per_day_price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    tag: str | None = Field(default=None, max_length=40)
    student_only: bool | None = None
    perks: list[str] | None = Field(default=None, max_length=6)
    benefits: dict[str, str] | None = None
    on_website: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=100_000)

    _tag = field_validator("tag", mode="before")(classmethod(lambda cls, v: _clean_tag(v)))
    _perks = field_validator("perks")(classmethod(lambda cls, v: _clean_perks(v)))
    _benefits = field_validator("benefits")(classmethod(lambda cls, v: _clean_benefits(v)))

class PublicPlan(BaseModel):
    """A plan as the website lists it."""

    model_config = {"from_attributes": True}
    code: str
    insurer: str
    name: str
    sum_insured_usd: int
    base_price: Decimal
    per_day_price: Decimal
    tag: str | None
    student_only: bool
    perks: list[str] | None
    benefits: dict[str, str] | None


class PlanOut(PublicPlan):
    id: int
    on_website: bool
    is_active: bool
    sort_order: int
    #: Enquiries paid or issued on this plan (matched by insurer and plan name).
    sold: int = 0
    updated_at: dt.datetime
