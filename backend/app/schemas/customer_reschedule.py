"""Flight reschedule — customer and admin views (Phase 3B). Allow-lists, the same
discipline the other customer/admin schemas use."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel


# --------------------------------------------------------------------- options
class RescheduleOption(BaseModel):
    flight_number: str
    flight_key: str
    airline: str
    travel_date: str
    departure: str | None = None
    arrival: str | None = None
    duration_label: str | None = None
    base_fare: float
    taxes: float
    fare_difference: float
    change_fee: float
    amount_payable: float


class RescheduleOptions(BaseModel):
    """Priced alternative flights for a chosen new date. A DEMO estimate; a
    reschedule is payable, never a refund."""

    booking_ref: str
    eligible: bool
    reason: str | None = None
    currency: str
    new_travel_date: str
    change_fee: float
    options: list[RescheduleOption]


# -------------------------------------------------------------------- requests
class RescheduleRequestCreate(BaseModel):
    booking_ref: str
    new_flight_number: str
    new_travel_date: dt.date
    reason: str | None = None


class CustomerRescheduleSummary(BaseModel):
    reschedule_ref: str
    booking_ref: str
    product: str
    status: str
    status_label: str
    reason: str | None = None
    original_flight_number: str | None = None
    original_travel_date: dt.date | None = None
    new_flight_number: str
    new_travel_date: dt.date
    new_departure: str | None = None
    new_arrival: str | None = None
    fare_difference: float | None = None
    change_fee: float | None = None
    amount_payable: float | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class CustomerRescheduleList(BaseModel):
    items: list[CustomerRescheduleSummary]
    total: int


# ----------------------------------------------------------------------- admin
class AdminRescheduleCustomerRef(BaseModel):
    id: int
    name: str
    email: str


class AdminRescheduleListItem(BaseModel):
    reschedule_ref: str
    booking_ref: str
    product: str
    status: str
    customer: AdminRescheduleCustomerRef
    original_flight_number: str | None = None
    original_travel_date: dt.date | None = None
    new_flight_number: str
    new_travel_date: dt.date
    fare_difference: float | None = None
    change_fee: float | None = None
    amount_payable: float | None = None
    reason: str | None = None
    admin_notes: str | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class AdminRescheduleList(BaseModel):
    items: list[AdminRescheduleListItem]
    total: int


class RescheduleDecision(BaseModel):
    action: str  # approve | reject
    admin_notes: str | None = None
