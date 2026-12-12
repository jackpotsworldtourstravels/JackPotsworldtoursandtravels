"""Advertisement Banners (Demo Enhancement Pack, Feature 6) — the service layer.

Single source of truth for the banner lifecycle, the content/URL validation and
the privacy-safe statistics. The routers are thin: they enforce the RBAC scope,
call in here, write the audit row and commit.

LIFECYCLE
    draft ──publish──▶ published ──pause──▶ paused ──publish──▶ published
      │                   ▲                    │
      └──schedule──▶ scheduled ───────────────┘
    published / scheduled ──(end_at passes)──▶ expired   (effective, and swept)

``effective_status`` reconciles the stored status against the clock so the desk
and the customer see the same thing WITHOUT a background job: a scheduled banner
whose window has opened reads ``published``; any banner past ``end_at`` reads
``expired``. ``expire_due`` additionally persists that transition so the stored
status is honest too.

VALIDATION (enforced identically on create and edit)
* text fields reject ``<``/``>`` outright — no HTML or script can be stored, so
  nothing the admin types can inject into the storefront;
* URLs must be site-relative (``/...``) or ``http(s)://`` — ``javascript:``,
  ``data:`` and the like are refused;
* image URLs must additionally end in a raster image extension (no ``.svg``,
  which can carry script).

PRIVACY
Impressions and clicks are AGGREGATE COUNTERS incremented in place. No IP, no
identifier, no per-event row is written, so the statistics cannot deanonymise a
visitor (requirement: keep banner statistics privacy-conscious).
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Optional

from sqlalchemy import select, update as sa_update
from sqlalchemy.orm import Session

from app.models_customer import (
    AD_BANNER_PLACEMENTS,
    AD_BANNER_STATUSES,
    HotelAdBanner,
)


class BannerValidationError(ValueError):
    """Raised for invalid content, URL or lifecycle input — the router maps it
    to 400 so the message reaches the admin's form."""


class BannerStateError(ValueError):
    """Raised for an illegal lifecycle transition (e.g. deleting a published
    banner) — the router maps it to 409 Conflict."""


# --------------------------------------------------------------------------- #
# Validation helpers
# --------------------------------------------------------------------------- #
_SAFE_URL = re.compile(r"^(https?://[^\s<>\"'\\]+|/[^\s<>\"'\\]*)$", re.IGNORECASE)
_IMG_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")


def _check_text(value: Optional[str], field: str) -> Optional[str]:
    if value is None:
        return None
    value = value.strip()
    if "<" in value or ">" in value:
        raise BannerValidationError(f"{field} may not contain '<' or '>'.")
    return value


def _check_url(value: str, field: str) -> str:
    value = (value or "").strip()
    if not _SAFE_URL.match(value):
        raise BannerValidationError(
            f"{field} must be a site-relative path (starting '/') or an http(s) URL."
        )
    return value


def _check_image_url(value: str, field: str) -> str:
    value = _check_url(value, field)
    path = value.split("?", 1)[0].split("#", 1)[0].lower()
    if not path.endswith(_IMG_EXTS):
        raise BannerValidationError(
            f"{field} must point to an image ({', '.join(_IMG_EXTS)}); .svg is not allowed."
        )
    return value


def _check_placement(value: str) -> str:
    if value not in AD_BANNER_PLACEMENTS:
        raise BannerValidationError(
            f"placement must be one of {', '.join(AD_BANNER_PLACEMENTS)}."
        )
    return value


def _validate_payload(data: dict, *, partial: bool) -> dict:
    """Validate and normalise a create (partial=False) or update (partial=True)
    payload. Returns a cleaned dict holding only the keys present in ``data``."""
    out: dict = {}
    text_fields = ("name", "headline", "description", "cta_text")
    for f in text_fields:
        if f in data:
            out[f] = _check_text(data[f], f)
    for f in ("desktop_image_url", "mobile_image_url"):
        if f in data and data[f] is not None:
            out[f] = _check_image_url(data[f], f)
        elif f in data:
            out[f] = None
    if "target_url" in data and data["target_url"] is not None:
        out["target_url"] = _check_url(data["target_url"], "target_url")
    if "placement" in data and data["placement"] is not None:
        out["placement"] = _check_placement(data["placement"])
    if "priority" in data and data["priority"] is not None:
        out["priority"] = int(data["priority"])

    if not partial:
        for required in ("name", "headline", "desktop_image_url", "target_url", "placement"):
            if not out.get(required):
                raise BannerValidationError(f"{required} is required.")
    return out


# --------------------------------------------------------------------------- #
# Time + lifecycle
# --------------------------------------------------------------------------- #
def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _aware(d: Optional[dt.datetime]) -> Optional[dt.datetime]:
    """Treat a naive datetime (how SQLite returns timestamps) as UTC so window
    comparisons behave the same on SQLite and PostgreSQL."""
    if d is None:
        return None
    return d if d.tzinfo is not None else d.replace(tzinfo=dt.timezone.utc)


def effective_status(banner: HotelAdBanner, now: Optional[dt.datetime] = None) -> str:
    now = now or _now()
    s = banner.status
    if s in ("draft", "paused"):
        return s
    if s == "expired":
        return "expired"
    # stored published / scheduled — reconcile against the clock
    end = _aware(banner.end_at)
    start = _aware(banner.start_at)
    if end is not None and end <= now:
        return "expired"
    if start is not None and start > now:
        return "scheduled"
    return "published"


def is_live(banner: HotelAdBanner, now: Optional[dt.datetime] = None) -> bool:
    return effective_status(banner, now) == "published"


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #
def get(db: Session, banner_id: int) -> Optional[HotelAdBanner]:
    return db.get(HotelAdBanner, banner_id)


def list_banners(
    db: Session, *, placement: Optional[str] = None, status: Optional[str] = None
) -> list[HotelAdBanner]:
    """Admin list, highest priority first then newest. Optional filters."""
    stmt = select(HotelAdBanner)
    if placement:
        stmt = stmt.where(HotelAdBanner.placement == placement)
    if status:
        stmt = stmt.where(HotelAdBanner.status == status)
    stmt = stmt.order_by(
        HotelAdBanner.priority.desc(),
        HotelAdBanner.banner_id.desc(),
    )
    return list(db.scalars(stmt).all())


def public_list(db: Session, placement: str, now: Optional[dt.datetime] = None) -> list[HotelAdBanner]:
    """Banners that are effectively live for a placement, priority desc then
    newest. Paused, draft, future-scheduled and expired are all excluded — the
    live check is computed, so scheduling works with no background job."""
    now = now or _now()
    _check_placement(placement)
    rows = db.scalars(
        select(HotelAdBanner).where(
            HotelAdBanner.placement == placement,
            HotelAdBanner.status.in_(("published", "scheduled")),
        ).order_by(HotelAdBanner.priority.desc(), HotelAdBanner.banner_id.desc())
    ).all()
    return [b for b in rows if is_live(b, now)]


# --------------------------------------------------------------------------- #
# Writes — the caller owns the commit (atomic with its audit row)
# --------------------------------------------------------------------------- #
def create(db: Session, data: dict) -> HotelAdBanner:
    clean = _validate_payload(data, partial=False)
    banner = HotelAdBanner(
        name=clean["name"],
        headline=clean["headline"],
        description=clean.get("description"),
        desktop_image_url=clean["desktop_image_url"],
        mobile_image_url=clean.get("mobile_image_url"),
        cta_text=clean.get("cta_text"),
        target_url=clean["target_url"],
        placement=clean["placement"],
        priority=clean.get("priority", 0),
        status="draft",
        is_demo=True,
        impressions=0,
        clicks=0,
    )
    db.add(banner)
    db.flush()
    return banner


def update(db: Session, banner: HotelAdBanner, data: dict) -> HotelAdBanner:
    clean = _validate_payload(data, partial=True)
    for key, value in clean.items():
        setattr(banner, key, value)
    db.flush()
    return banner


def delete_draft(db: Session, banner: HotelAdBanner) -> None:
    if banner.status != "draft":
        raise BannerStateError("Only a draft banner can be deleted; pause then expire a live one.")
    db.delete(banner)
    db.flush()


def publish(db: Session, banner: HotelAdBanner, now: Optional[dt.datetime] = None) -> HotelAdBanner:
    now = now or _now()
    end = _aware(banner.end_at)
    if end is not None and end <= now:
        raise BannerStateError("This banner's end date has already passed; reschedule it before publishing.")
    # Publish means live NOW: clear a future start so it isn't held as scheduled.
    if _aware(banner.start_at) is not None and _aware(banner.start_at) > now:
        banner.start_at = None
    banner.status = "published"
    db.flush()
    return banner


def pause(db: Session, banner: HotelAdBanner) -> HotelAdBanner:
    if banner.status not in ("published", "scheduled"):
        raise BannerStateError("Only a published or scheduled banner can be paused.")
    banner.status = "paused"
    db.flush()
    return banner


def schedule(
    db: Session, banner: HotelAdBanner, start_at: dt.datetime, end_at: Optional[dt.datetime]
) -> HotelAdBanner:
    start = _aware(start_at)
    end = _aware(end_at)
    if end is not None and end <= start:
        raise BannerValidationError("end_at must be after start_at.")
    banner.start_at = start
    banner.end_at = end
    banner.status = "scheduled"
    db.flush()
    return banner


def expire_due(db: Session, now: Optional[dt.datetime] = None) -> int:
    """Persist the ``expired`` transition for every published/scheduled banner
    whose window has ended. Returns how many rows were flipped. Idempotent, and
    the customer feed already hides them via the computed live check, so this is
    a tidiness sweep for the admin list, not a correctness dependency."""
    now = now or _now()
    rows = db.scalars(
        select(HotelAdBanner).where(
            HotelAdBanner.status.in_(("published", "scheduled")),
            HotelAdBanner.end_at.is_not(None),
            HotelAdBanner.end_at <= now,
        )
    ).all()
    for b in rows:
        b.status = "expired"
    if rows:
        db.flush()
    return len(rows)


# --------------------------------------------------------------------------- #
# Privacy-safe statistics
# --------------------------------------------------------------------------- #
def record_impression(db: Session, banner_id: int) -> bool:
    """Atomically +1 the impression counter. No per-viewer data is stored.
    Returns True when a row was updated (the banner exists)."""
    result = db.execute(
        sa_update(HotelAdBanner)
        .where(HotelAdBanner.banner_id == banner_id)
        .values(impressions=HotelAdBanner.impressions + 1)
    )
    db.flush()
    return (result.rowcount or 0) > 0


def record_click(db: Session, banner_id: int) -> bool:
    """Atomically +1 the click counter. No per-viewer data is stored."""
    result = db.execute(
        sa_update(HotelAdBanner)
        .where(HotelAdBanner.banner_id == banner_id)
        .values(clicks=HotelAdBanner.clicks + 1)
    )
    db.flush()
    return (result.rowcount or 0) > 0


def ctr(banner: HotelAdBanner) -> float:
    imp = banner.impressions or 0
    return round((banner.clicks or 0) / imp, 4) if imp else 0.0
