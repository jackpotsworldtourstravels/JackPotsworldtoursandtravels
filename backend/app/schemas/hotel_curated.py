"""Schemas for Curated For You (Demo Enhancement Pack, Feature 4).

Each collection carries a human ``description`` and a ``logic`` line that states the
exact DEMO rule used to pick its hotels, so the recommendation is transparent. The
hotel cards reuse ``HotelSearchResult`` — the same shape the results grid renders —
so a curated card and a search card are identical and link to the same detail page.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.customer_hotel_booking import HotelSearchResult


class CuratedCollection(BaseModel):
    key: str
    label: str
    description: str
    #: The transparent demo rule used to select this collection's hotels.
    logic: str
    count: int = 0
    hotels: list[HotelSearchResult] = Field(default_factory=list)


class CuratedResponse(BaseModel):
    #: Always true — these are demo recommendations over a stand-in catalogue.
    is_demo: bool = True
    count: int = 0
    collections: list[CuratedCollection] = Field(default_factory=list)
