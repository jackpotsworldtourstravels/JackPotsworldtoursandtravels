"""Request bodies for the Visa Service (app.routers.visa).

Responses are plain dicts shaped exactly like the objects the frontend's
VisaService has always handed the screens (visa-data.js), so the customer and
admin pages did not change when the backend arrived.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

VisaStatus = Literal[
    "new", "under_review", "documents_pending", "documents_received",
    "processing", "approved", "rejected", "cancelled",
]

_SLUG = re.compile(r"^[a-z0-9-]{2,40}$")
_CODE = re.compile(r"^[a-z0-9_-]{2,40}$")
_FORMATS = {"pdf", "jpg", "jpeg", "png"}


def _clean(v: Optional[str]) -> str:
    return (v or "").strip()


# --------------------------------------------------------------- public submit
class _Applicant(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    gender: str = Field(min_length=1, max_length=20)
    dob: dt.date
    nationality: str = Field(min_length=2, max_length=60)
    residence: str = Field(min_length=2, max_length=60)
    birth_place: str = Field(min_length=1, max_length=60)
    marital: str = Field("", max_length=20)


class _Contact(BaseModel):
    email: EmailStr
    mobile: str = Field(min_length=8, max_length=20)
    whatsapp: str = Field("", max_length=20)
    address: str = Field(min_length=3, max_length=200)
    city: str = Field(min_length=1, max_length=60)
    state: str = Field(min_length=1, max_length=60)
    postal: str = Field(min_length=3, max_length=10)
    country: str = Field(min_length=2, max_length=60)


class _Passport(BaseModel):
    number: str = Field(min_length=5, max_length=20)
    type: str = Field(min_length=1, max_length=20)
    issued: dt.date
    expiry: dt.date
    country: str = Field(min_length=2, max_length=60)
    place: str = Field("", max_length=60)

    @field_validator("number")
    @classmethod
    def _passport_chars(cls, v: str) -> str:
        v = v.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{5,20}", v):
            raise ValueError("Passport number may contain letters and digits only.")
        return v

    @model_validator(mode="after")
    def _expiry_after_issue(self):
        if self.expiry <= self.issued:
            raise ValueError("Passport expiry must be after the issue date.")
        return self


class _History(BaseModel):
    travelled: bool = False
    travelled_detail: str = Field("", max_length=300)
    refused: bool = False
    refused_detail: str = Field("", max_length=300)


class _Employment(BaseModel):
    type: str = Field(min_length=1, max_length=40)
    company: str = Field("", max_length=80)
    designation: str = Field("", max_length=60)
    income: str = Field("", max_length=40)
    sponsor: str = Field(min_length=1, max_length=40)


class VisaEnquiryCreate(BaseModel):
    """The JSON half of the multipart submission (field ``payload``)."""

    dest: str = Field(min_length=2, max_length=40)
    visa_type: str = Field(min_length=2, max_length=40)
    travellers: int = Field(ge=1, le=9)
    purpose: str = Field(min_length=2, max_length=60)
    arrival: dt.date
    departure: dt.date
    applicant: _Applicant
    contact: _Contact
    passport: _Passport
    history: _History = _History()
    employment: _Employment

    @model_validator(mode="after")
    def _dates(self):
        today = dt.date.today()
        if self.arrival < today:
            raise ValueError("Arrival date cannot be in the past.")
        if self.departure < self.arrival:
            raise ValueError("Departure must be on or after arrival.")
        if self.applicant.dob >= today:
            raise ValueError("Date of birth must be in the past.")
        if self.passport.expiry < today:
            raise ValueError("The passport has expired.")
        return self


class VisaTrackRequest(BaseModel):
    reference: str = Field(min_length=10, max_length=24)
    email: EmailStr

    @field_validator("reference")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()


# ------------------------------------------------------------------ admin: work
class VisaStatusChange(BaseModel):
    status: VisaStatus
    note: str = Field("", max_length=500)
    notify: bool = False

    @model_validator(mode="after")
    def _note_required(self):
        if self.status in ("rejected", "cancelled") and not self.note.strip():
            raise ValueError("Add a note explaining this status.")
        return self


class VisaNoteCreate(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class VisaDocumentRequest(BaseModel):
    docs: list[str] = Field(min_length=1, max_length=20)
    message: str = Field("", max_length=600)
    notify: bool = True


class VisaDocumentState(BaseModel):
    state: Literal["verified", "reupload"]
    reason: str = Field("", max_length=200)
    notify: bool = True

    @model_validator(mode="after")
    def _reason_required(self):
        if self.state == "reupload" and not self.reason.strip():
            raise ValueError("Give the customer a reason for the re-upload.")
        return self


class VisaAssign(BaseModel):
    admin_id: Optional[int] = None


class VisaEnquiryEdit(BaseModel):
    visa_type: str = Field(min_length=2, max_length=40)
    travellers: int = Field(ge=1, le=9)
    arrival: dt.date
    departure: dt.date
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    mobile: str = Field(min_length=8, max_length=20)
    purpose: str = Field("", max_length=60)
    reason: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _dates(self):
        if self.departure < self.arrival:
            raise ValueError("Departure must be on or after arrival.")
        return self


# ---------------------------------------------------------- admin: catalogue
class VisaDestinationIn(BaseModel):
    slug: str
    name: str = Field(min_length=2, max_length=80)
    short: Optional[str] = Field(None, max_length=40)
    code: str = Field(min_length=2, max_length=2)
    region: str = Field(min_length=2, max_length=30)
    order: int = Field(99, ge=1, le=999)
    tagline: str = Field("", max_length=120)
    intro: str = Field("", max_length=400)
    facts: dict[str, str] = Field(default_factory=dict)
    trending: bool = False
    active: bool = False

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        v = v.strip()
        if not _SLUG.fullmatch(v):
            raise ValueError("Slug: lowercase letters, numbers and hyphens.")
        return v

    @field_validator("code")
    @classmethod
    def _cc(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Za-z]{2}", v):
            raise ValueError("Country code must be 2 letters.")
        return v.upper()


class VisaDestinationPatch(BaseModel):
    """Partial update — only the fields sent are written (the list's toggles send one)."""
    name: Optional[str] = Field(None, min_length=2, max_length=80)
    short: Optional[str] = Field(None, max_length=40)
    code: Optional[str] = Field(None, min_length=2, max_length=2)
    region: Optional[str] = Field(None, min_length=2, max_length=30)
    order: Optional[int] = Field(None, ge=1, le=999)
    tagline: Optional[str] = Field(None, max_length=120)
    intro: Optional[str] = Field(None, max_length=400)
    facts: Optional[dict[str, str]] = None
    trending: Optional[bool] = None
    active: Optional[bool] = None


class VisaTypeIn(BaseModel):
    dest: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=80)
    category: str = Field("Tourist", max_length=20)
    duration: str = Field(min_length=1, max_length=40)
    entry: str = Field(min_length=1, max_length=20)
    stay: str = Field("", max_length=60)
    processing: str = Field(min_length=1, max_length=60)
    price: Optional[int] = Field(None, ge=0, le=10_000_000)
    tag: Optional[str] = Field(None, max_length=30)
    description: str = Field("", max_length=300)
    active: bool = True


class VisaTypePatch(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=80)
    category: Optional[str] = Field(None, max_length=20)
    duration: Optional[str] = Field(None, min_length=1, max_length=40)
    entry: Optional[str] = Field(None, min_length=1, max_length=20)
    stay: Optional[str] = Field(None, max_length=60)
    processing: Optional[str] = Field(None, min_length=1, max_length=60)
    price: Optional[int] = Field(None, ge=0, le=10_000_000)
    clear_price: bool = False
    tag: Optional[str] = Field(None, max_length=30)
    description: Optional[str] = Field(None, max_length=300)
    active: Optional[bool] = None


class VisaRequirement(BaseModel):
    doc: str = Field(min_length=2, max_length=40)
    mandatory: bool
    enabled: bool = True


class VisaRequirementsIn(BaseModel):
    requirements: list[VisaRequirement] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def _one_required(self):
        if not any(r.mandatory and r.enabled for r in self.requirements):
            raise ValueError("At least one document must be required.")
        if len({r.doc for r in self.requirements}) != len(self.requirements):
            raise ValueError("A document is listed twice.")
        return self


class VisaDocumentKindIn(BaseModel):
    code: Optional[str] = None
    name: str = Field(min_length=2, max_length=80)
    help: str = Field("", max_length=160)
    formats: list[str] = Field(min_length=1, max_length=4)
    maxMB: int = Field(ge=1, le=20)

    @field_validator("code")
    @classmethod
    def _code(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _CODE.fullmatch(v):
            raise ValueError("Code: lowercase letters, numbers, - and _.")
        return v

    @field_validator("formats")
    @classmethod
    def _formats(cls, v: list[str]) -> list[str]:
        v = [f.lower().strip() for f in v]
        bad = [f for f in v if f not in _FORMATS]
        if bad:
            raise ValueError("Formats must be pdf, jpg, jpeg or png.")
        return sorted(set(v), key=["pdf", "jpg", "jpeg", "png"].index)


# ---------------------------------------------------------- "Talk to an expert"
_IN_MOBILE = re.compile(r"^[6-9]\d{9}$")
CALLBACK_OTHER = "other"


class VisaCallbackCreate(BaseModel):
    """The Visa page's call-back form: a catalogue country (or "other"), a name, an Indian mobile."""
    country: str = Field(max_length=40)
    full_name: str = Field(max_length=100)
    mobile: str = Field(max_length=20)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2 or not re.search(r"[A-Za-z]", v):
            raise ValueError("Please enter your full name.")
        return v

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str) -> str:
        digits = re.sub(r"[\s-]", "", v)
        if digits.startswith("+91"):
            digits = digits[3:]
        elif len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if not _IN_MOBILE.match(digits):
            raise ValueError("Please enter a valid 10-digit Indian mobile number.")
        return digits

    @field_validator("country")
    @classmethod
    def _country(cls, v: str) -> str:
        v = v.strip().lower()
        if v != CALLBACK_OTHER and not _SLUG.match(v):
            raise ValueError("Please choose the country you are travelling to.")
        return v


class VisaCallbackUpdate(BaseModel):
    """Staff update from the Visa Support page. Every field is optional; at least one must change."""
    status: Optional[Literal["new", "contacted", "not_reachable", "resolved"]] = None
    #: Send to change the assignee; null unassigns. Omit to leave it as is.
    admin_id: Optional[int] = None
    assign: bool = False
    note: str = Field(default="", max_length=2000)
