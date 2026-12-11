"""Response schemas for Activities & Experiences (Feature 1).

Read-only, demo content. ``is_demo`` is carried on every item AND on the envelope
so the client cannot render these as bookable supplier inventory by accident, and
``indicative_price_inr`` is explicitly an indicative demo price, never a quote.
"""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ExperienceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    experience_id: int
    category: str
    name: str
    description: str
    duration: str | None = None
    location: str | None = None
    #: An indicative DEMO price in INR — never charged, never a quote. None hides it.
    indicative_price_inr: Decimal | None = None
    #: A category illustration key (e.g. ``exp-spa``) — not a photo of the place.
    image_key: str | None = None
    highlights: list[str] = Field(default_factory=list)
    is_demo: bool = True


class ExperienceGroup(BaseModel):
    category: str
    label: str
    experiences: list[ExperienceOut]


class HotelExperiencesResponse(BaseModel):
    """The whole Activities & Experiences block for one hotel's destination."""

    city: str | None = None
    #: True whenever any item is demo content — always true for the seeded set.
    is_demo: bool = True
    count: int = 0
    groups: list[ExperienceGroup] = Field(default_factory=list)
