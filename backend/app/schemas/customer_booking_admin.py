"""What the admin desk sees about a B2C booking — Phase 2 of the B2C Admin
Portal build-out. An allow-list, the same discipline every other admin/*
schema in this package uses.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from pydantic import BaseModel


class BookingCustomerRef(BaseModel):
    id: int
    name: str
    email: str
    mobile: str | None = None


class BookingListItem(BaseModel):
    booking_id: str
    customer: BookingCustomerRef
    service_type: str
    destination: str
    travel_date: dt.date | None
    amount: Decimal
    payment_status: str
    booking_status: str


class BookingList(BaseModel):
    items: list[BookingListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class BookingTraveller(BaseModel):
    name: str
    type: str


class BookingPaymentInfo(BaseModel):
    transaction_id: str | None
    method: str | None
    status: str
    amount: Decimal | None


class BookingBreakdown(BaseModel):
    """Price breakdown — only the fields a product actually stores are set
    (flights carry a base fare and supplier cost; hotels/packages carry only
    the total)."""
    base_fare: Decimal | None = None
    supplier_cost: Decimal | None = None
    total: Decimal


class BookingSupplier(BaseModel):
    reference: str | None = None
    status: str | None = None


class BookingFlight(BaseModel):
    """Flight-only identifiers — None for hotels and packages."""
    airline: str | None = None
    flight_number: str | None = None
    pnr: str | None = None


class BookingTimelineEvent(BaseModel):
    label: str
    when: dt.datetime | None = None


class BookingDetail(BaseModel):
    booking_id: str
    customer: BookingCustomerRef
    service_type: str
    destination: str
    travel_date: dt.date | None
    passengers: list[BookingTraveller]
    amount: Decimal
    currency: str
    booking_status: str
    created_at: dt.datetime
    payment: BookingPaymentInfo
    #: Added in Phase 2 (Booking Management): price breakdown, supplier
    #: reference and a status timeline. All optional so existing rows validate.
    breakdown: BookingBreakdown | None = None
    supplier: BookingSupplier | None = None
    flight: BookingFlight | None = None
    timeline: list[BookingTimelineEvent] = []


class BookingStatusUpdate(BaseModel):
    status: str


class DashboardBookingCounts(BaseModel):
    total: int
    flight: int
    hotel: int
    package: int
    gaming: int
