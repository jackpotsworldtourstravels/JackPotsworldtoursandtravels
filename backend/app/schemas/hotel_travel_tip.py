"""Schemas for Travel Tips (Demo Enhancement Pack, Feature 5).

``is_demo`` rides on the response so the client always labels the guidance as demo
editorial content to verify before travelling — never a booking or a guarantee.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class TravelTipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    city: str
    overview: str
    best_time: str
    getting_around: str
    nearby_attractions: list[str] = Field(default_factory=list)
    practical: list[str] = Field(default_factory=list)
    is_demo: bool = True


class HotelTravelTipsResponse(BaseModel):
    #: The hotel's destination (may be null for a property with no city recorded).
    city: str | None = None
    is_demo: bool = True
    #: False when this destination has no seeded tips — an honest empty state.
    has_tips: bool = False
    tips: TravelTipOut | None = None
