"""Request bodies for the Cab admin desk (``/api/admin/cabs``).

Shape checks only (types, lengths, ranges). Business validation -- licence and
registration formats, supplier status, overlapping assignments, pricing
version -- lives in the services so it holds for every caller.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.customer_cab_booking import CabTripCriteria


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ----------------------------------------------------------------- suppliers
class SupplierCreate(_Body):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=150)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    gstin: str | None = Field(default=None, max_length=20)
    commission_pct: Decimal = Field(default=Decimal(0), ge=0, le=100)
    is_own_fleet: bool = False


class SupplierUpdate(_Body):
    code: str | None = Field(default=None, min_length=2, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    gstin: str | None = Field(default=None, max_length=20)
    commission_pct: Decimal | None = Field(default=None, ge=0, le=100)
    is_own_fleet: bool | None = None


class SupplierStatus(_Body):
    status: str = Field(pattern=r"^(active|inactive)$")


# ----------------------------------------------------------------- vehicles
class VehicleCreate(_Body):
    supplier_id: int
    registration_no: str = Field(min_length=4, max_length=20)
    model_code: str | None = Field(default=None, max_length=40)
    category: str | None = Field(default=None, max_length=20)
    seats: int | None = Field(default=None, ge=1, le=12)
    luggage: int | None = Field(default=None, ge=0, le=20)
    has_ac: bool | None = True
    fuel: str | None = Field(default=None, max_length=20)
    colour: str | None = Field(default=None, max_length=40)
    year: int | None = None
    notes: str | None = Field(default=None, max_length=2000)


class VehicleUpdate(_Body):
    supplier_id: int | None = None
    registration_no: str | None = Field(default=None, min_length=4, max_length=20)
    model_code: str | None = Field(default=None, max_length=40)
    category: str | None = Field(default=None, max_length=20)
    seats: int | None = Field(default=None, ge=1, le=12)
    luggage: int | None = Field(default=None, ge=0, le=20)
    has_ac: bool | None = None
    fuel: str | None = Field(default=None, max_length=20)
    colour: str | None = Field(default=None, max_length=40)
    year: int | None = None
    notes: str | None = Field(default=None, max_length=2000)


class MaintenanceToggle(_Body):
    on: bool
    note: str | None = Field(default=None, max_length=500)


# ----------------------------------------------------------------- drivers
class DriverCreate(_Body):
    supplier_id: int
    full_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=10, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    licence_no: str = Field(min_length=15, max_length=30)
    licence_expiry: dt.date
    experience_years: int | None = Field(default=None, ge=0, le=60)
    languages: str | None = Field(default=None, max_length=200)
    rating: Decimal | None = Field(default=None, ge=0, le=5)
    vehicle_id: int | None = None
    notes: str | None = Field(default=None, max_length=2000)


class DriverUpdate(_Body):
    supplier_id: int | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Field(default=None, min_length=10, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    licence_no: str | None = Field(default=None, min_length=15, max_length=30)
    licence_expiry: dt.date | None = None
    experience_years: int | None = Field(default=None, ge=0, le=60)
    languages: str | None = Field(default=None, max_length=200)
    rating: Decimal | None = Field(default=None, ge=0, le=5)
    vehicle_id: int | None = None
    notes: str | None = Field(default=None, max_length=2000)


class DriverAvailability(_Body):
    availability: str = Field(pattern=r"^(available|off_duty)$")


# ----------------------------------------------------------------- pricing
class _Versioned(_Body):
    #: The ``pricing_version`` the admin's screen was showing; a stale one is refused.
    expected_version: int = Field(ge=1)


class FareRuleUpdate(_Versioned):
    base_fare: Decimal | None = Field(default=None, ge=0)
    per_km: Decimal | None = Field(default=None, ge=0)
    driver_allowance: Decimal | None = Field(default=None, ge=0)
    night_charge: Decimal | None = Field(default=None, ge=0)
    toll_per_100km: Decimal | None = Field(default=None, ge=0)


class PricingSettingsUpdate(_Versioned):
    airport_fee: Decimal | None = Field(default=None, ge=0)
    min_km_per_day: int | None = None
    gst_pct: Decimal | None = Field(default=None, ge=0, le=100)
    night_start_hour: int | None = None
    night_end_hour: int | None = None
    free_cancel_hours: int | None = None
    partial_charge_pct: Decimal | None = Field(default=None, ge=0, le=100)
    no_refund_hours: int | None = None
    min_lead_minutes: int | None = None
    max_advance_days: int | None = None


class RentalPackageCreate(_Versioned):
    code: str = Field(min_length=2, max_length=20)
    hours: int
    included_km: int
    sort_order: int = 0
    is_active: bool = True


class RentalPackageUpdate(_Versioned):
    hours: int | None = None
    included_km: int | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class CabModelUpdate(_Versioned):
    fare_multiplier: Decimal | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class PricingPreviewRequest(CabTripCriteria):
    model_code: str | None = Field(default=None, max_length=40)


# ----------------------------------------------------------------- bookings
class AssignRequest(_Body):
    driver_id: int
    vehicle_id: int
    note: str | None = Field(default=None, max_length=1000)


class UnassignRequest(_Body):
    note: str | None = Field(default=None, max_length=1000)


class StatusChange(_Body):
    status: str = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=1000)


class AdminCancelRequest(_Body):
    reason: str = Field(min_length=3, max_length=500)
    #: Defaults to the full captured amount (owner decision D5).
    refund_amount: Decimal | None = Field(default=None, ge=0)


class NoteRequest(_Body):
    note: str = Field(min_length=1, max_length=2000)
