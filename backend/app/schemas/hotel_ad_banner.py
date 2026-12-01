"""Schemas for Advertisement Banners (Demo Enhancement Pack, Feature 6).

Two faces:

* the ADMIN models (``AdBannerCreate`` / ``AdBannerUpdate`` / ``AdBannerSchedule``
  / ``AdBannerAdminOut`` / ``AdBannerStats``) drive the management desk. The
  write models are ``extra="forbid"`` so a typo'd or unexpected field is a 422,
  never a silently-ignored change;
* the PUBLIC model (``AdBannerPublicOut``) is what the storefront receives. It
  deliberately omits the internal ``name`` and every statistic — a customer sees
  the creative, never the operator's label or the counters.

Content/URL validation (no HTML, safe URL schemes) lives in
``admin_ad_banner_service`` so it is enforced identically on create and edit.
"""
from __future__ import annotations

import datetime as dt
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models_customer import AD_BANNER_PLACEMENTS


# --------------------------------------------------------------------------- #
# Admin write models
# --------------------------------------------------------------------------- #
class AdBannerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    headline: str = Field(min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=400)
    desktop_image_url: str = Field(min_length=1, max_length=600)
    mobile_image_url: Optional[str] = Field(default=None, max_length=600)
    cta_text: Optional[str] = Field(default=None, max_length=40)
    target_url: str = Field(min_length=1, max_length=600)
    placement: str
    priority: int = Field(default=0, ge=0, le=1000)


class AdBannerUpdate(BaseModel):
    """Every field optional; only those sent are written. Status, scheduling and
    the counters are NOT editable here — they move through the lifecycle
    endpoints (publish / pause / schedule) and the public tracking calls."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    headline: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=400)
    desktop_image_url: Optional[str] = Field(default=None, min_length=1, max_length=600)
    mobile_image_url: Optional[str] = Field(default=None, max_length=600)
    cta_text: Optional[str] = Field(default=None, max_length=40)
    target_url: Optional[str] = Field(default=None, min_length=1, max_length=600)
    placement: Optional[str] = None
    priority: Optional[int] = Field(default=None, ge=0, le=1000)


class AdBannerSchedule(BaseModel):
    """Set a banner's run window and move it to ``scheduled``. ``end_at`` is
    optional (an open-ended run); when present it must be after ``start_at`` —
    checked in the service."""

    model_config = ConfigDict(extra="forbid")

    start_at: dt.datetime
    end_at: Optional[dt.datetime] = None


# --------------------------------------------------------------------------- #
# Admin read models
# --------------------------------------------------------------------------- #
class AdBannerAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    banner_id: int
    name: str
    headline: str
    description: Optional[str] = None
    desktop_image_url: str
    mobile_image_url: Optional[str] = None
    cta_text: Optional[str] = None
    target_url: str
    placement: str
    start_at: Optional[dt.datetime] = None
    end_at: Optional[dt.datetime] = None
    priority: int
    status: str
    #: ``status`` reconciled against the clock: a scheduled banner whose window
    #: has started reads ``published`` and one past ``end_at`` reads ``expired``,
    #: so the desk sees what the customer sees without a background job. Computed
    #: by the router (defaulted here so ``model_validate`` of the ORM row, which
    #: has no such attribute, succeeds before ``model_copy`` fills it in).
    effective_status: str = ""
    #: True when the banner is actually displaying to customers right now.
    is_live: bool = False
    is_demo: bool
    impressions: int
    clicks: int
    created_at: Optional[dt.datetime] = None
    updated_at: Optional[dt.datetime] = None


class AdBannerStats(BaseModel):
    """Aggregate-only statistics. No per-viewer data exists to return."""

    banner_id: int
    impressions: int
    clicks: int
    #: Click-through rate as a fraction (clicks / impressions), 0.0 when unseen.
    ctr: float


# --------------------------------------------------------------------------- #
# Public (storefront) model — no internal name, no statistics
# --------------------------------------------------------------------------- #
class AdBannerPublicOut(BaseModel):
    banner_id: int
    headline: str
    description: Optional[str] = None
    #: The device-appropriate image is resolved server-side with a desktop
    #: fallback, so the client always has something to show.
    desktop_image_url: str
    mobile_image_url: Optional[str] = None
    cta_text: Optional[str] = None
    target_url: str
    placement: str
    is_demo: bool = True


class AdBannerPublicList(BaseModel):
    placement: str
    count: int
    banners: list[AdBannerPublicOut] = Field(default_factory=list)


#: Re-exported so routers can validate a placement query param against the one
#: source of truth without importing the model module twice.
PLACEMENTS: tuple[str, ...] = tuple(AD_BANNER_PLACEMENTS)
