"""Response schemas for Gallery Videos (Feature 2). Demo footage; ``is_demo`` is
carried on every item and the envelope so the gallery labels it a sample."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class VideoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    video_id: int
    title: str
    video_url: str
    poster_url: str | None = None
    duration_seconds: int | None = None
    is_demo: bool = True


class HotelVideosResponse(BaseModel):
    city: str | None = None
    is_demo: bool = True
    count: int = 0
    videos: list[VideoOut] = Field(default_factory=list)
