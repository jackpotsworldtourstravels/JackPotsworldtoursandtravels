"""Admin Advertisement Banners — ``/api/admin/ad-banners`` (Demo Pack Feature 6).

The management desk for the storefront's promotional banners: create, edit and
delete drafts, drive the lifecycle (publish / pause / schedule), preview the
customer render and read the aggregate impression/click counts.

Reads require ``b2c.advertisements.view`` (or the manage scope); every write
requires ``b2c.advertisements.manage``. A super admin holds both implicitly; a
B2B-only admin holds neither. Every write records a B2C admin-audit row
(``customer_admin_audit_logs``) atomically with the change — the
``record_in_session`` readiness gate makes the change fail closed if the audit
store is unwritable, so nothing lands unaudited.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.rbac import P, require_scope
from app.database.session import get_db
from app.models_customer import AdminAuditOutcome, HotelAdBanner
from app.models_v2 import User
from app.schemas.hotel_ad_banner import (
    AdBannerAdminOut,
    AdBannerCreate,
    AdBannerPublicOut,
    AdBannerSchedule,
    AdBannerStats,
    AdBannerUpdate,
)
from app.services import admin_ad_banner_service as svc
from app.services import customer_admin_audit_service as b2c_audit

router = APIRouter(prefix="/api/admin", tags=["admin-advertisements"])

_NOT_FOUND = "No such banner."
_ENTITY = "ad_banner"


def _to_admin_out(banner: HotelAdBanner) -> AdBannerAdminOut:
    data = AdBannerAdminOut.model_validate(banner)
    return data.model_copy(update={
        "effective_status": svc.effective_status(banner),
        "is_live": svc.is_live(banner),
    })


def _to_public_out(banner: HotelAdBanner) -> AdBannerPublicOut:
    return AdBannerPublicOut(
        banner_id=banner.banner_id,
        headline=banner.headline,
        description=banner.description,
        desktop_image_url=banner.desktop_image_url,
        mobile_image_url=banner.mobile_image_url or banner.desktop_image_url,
        cta_text=banner.cta_text,
        target_url=banner.target_url,
        placement=banner.placement,
        is_demo=banner.is_demo,
    )


def _require(db: Session, banner_id: int) -> HotelAdBanner:
    banner = svc.get(db, banner_id)
    if banner is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    return banner


def _map_service_error(exc: Exception) -> HTTPException:
    if isinstance(exc, svc.BannerStateError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, svc.BannerValidationError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    raise exc


def _audit(db: Session, user: User, action: str, banner: Optional[HotelAdBanner], new: Optional[dict] = None):
    b2c_audit.record_in_session(
        db, admin=user, action=action, outcome=AdminAuditOutcome.SUCCESS,
        entity_type=_ENTITY,
        entity_id=None if banner is None else banner.banner_id,
        new=new,
    )


# --------------------------------------------------------------------------- reads
@router.get(
    "/ad-banners", response_model=list[AdBannerAdminOut], summary="List advertisement banners",
    description="Requires `b2c.advertisements.view` (or manage). Highest priority first, then newest. Optional `placement` / `status` filters.",
)
def list_banners(
    placement: Optional[str] = Query(default=None),
    banner_status: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_VIEW, P.B2C_ADVERTISEMENTS_MANAGE)),
):
    return [_to_admin_out(b) for b in svc.list_banners(db, placement=placement, status=banner_status)]


@router.get(
    "/ad-banners/{banner_id}", response_model=AdBannerAdminOut, summary="Get one banner",
    responses={404: {"description": _NOT_FOUND}},
)
def get_banner(
    banner_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_VIEW, P.B2C_ADVERTISEMENTS_MANAGE)),
):
    return _to_admin_out(_require(db, banner_id))


@router.get(
    "/ad-banners/{banner_id}/preview", response_model=AdBannerPublicOut,
    summary="Preview the customer render of a banner",
    description="Requires view (or manage). Returns exactly the public payload the storefront would receive, regardless of the banner's current status.",
    responses={404: {"description": _NOT_FOUND}},
)
def preview_banner(
    banner_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_VIEW, P.B2C_ADVERTISEMENTS_MANAGE)),
):
    return _to_public_out(_require(db, banner_id))


@router.get(
    "/ad-banners/{banner_id}/stats", response_model=AdBannerStats,
    summary="Aggregate impressions and clicks for a banner",
    description="Requires view (or manage). Aggregate counters only — no per-viewer data exists.",
    responses={404: {"description": _NOT_FOUND}},
)
def banner_stats(
    banner_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_VIEW, P.B2C_ADVERTISEMENTS_MANAGE)),
):
    banner = _require(db, banner_id)
    return AdBannerStats(banner_id=banner.banner_id, impressions=banner.impressions,
                         clicks=banner.clicks, ctr=svc.ctr(banner))


# --------------------------------------------------------------------------- writes
@router.post(
    "/ad-banners", response_model=AdBannerAdminOut, status_code=status.HTTP_201_CREATED,
    summary="Create a banner (as a draft)",
    description="Requires `b2c.advertisements.manage`. New banners start in `draft`.",
)
def create_banner(
    payload: AdBannerCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_MANAGE)),
):
    try:
        banner = svc.create(db, payload.model_dump())
    except (svc.BannerValidationError, svc.BannerStateError) as exc:
        raise _map_service_error(exc)
    _audit(db, user, "advertisement.create", banner,
           new={"placement": banner.placement, "name": banner.name})
    db.commit()
    db.refresh(banner)
    return _to_admin_out(banner)


@router.patch(
    "/ad-banners/{banner_id}", response_model=AdBannerAdminOut, summary="Edit a banner",
    description="Requires manage. Only the fields sent are written; status and scheduling move through their own endpoints.",
    responses={404: {"description": _NOT_FOUND}},
)
def update_banner(
    banner_id: int, payload: AdBannerUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_MANAGE)),
):
    banner = _require(db, banner_id)
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No fields to update.")
    try:
        svc.update(db, banner, data)
    except (svc.BannerValidationError, svc.BannerStateError) as exc:
        raise _map_service_error(exc)
    _audit(db, user, "advertisement.update", banner, new={"changed": sorted(data)})
    db.commit()
    db.refresh(banner)
    return _to_admin_out(banner)


@router.delete(
    "/ad-banners/{banner_id}", status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a draft banner",
    description="Requires manage. Only a `draft` may be deleted; pause a live banner and let it expire instead.",
    responses={404: {"description": _NOT_FOUND}, 409: {"description": "Not a draft."}},
)
def delete_banner(
    banner_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_MANAGE)),
):
    banner = _require(db, banner_id)
    try:
        svc.delete_draft(db, banner)
    except svc.BannerStateError as exc:
        raise _map_service_error(exc)
    _audit(db, user, "advertisement.delete", None, new={"banner_id": banner_id})
    db.commit()
    return None


@router.post(
    "/ad-banners/{banner_id}/publish", response_model=AdBannerAdminOut, summary="Publish a banner",
    description="Requires manage. Makes the banner live now; a future start is cleared and an already-ended banner is refused.",
    responses={404: {"description": _NOT_FOUND}, 409: {"description": "Window already ended."}},
)
def publish_banner(
    banner_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_MANAGE)),
):
    banner = _require(db, banner_id)
    try:
        svc.publish(db, banner)
    except (svc.BannerValidationError, svc.BannerStateError) as exc:
        raise _map_service_error(exc)
    _audit(db, user, "advertisement.publish", banner, new={"status": banner.status})
    db.commit()
    db.refresh(banner)
    return _to_admin_out(banner)


@router.post(
    "/ad-banners/{banner_id}/pause", response_model=AdBannerAdminOut, summary="Pause a banner",
    description="Requires manage. A paused banner stops displaying immediately and can be published again later.",
    responses={404: {"description": _NOT_FOUND}, 409: {"description": "Not published/scheduled."}},
)
def pause_banner(
    banner_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_MANAGE)),
):
    banner = _require(db, banner_id)
    try:
        svc.pause(db, banner)
    except svc.BannerStateError as exc:
        raise _map_service_error(exc)
    _audit(db, user, "advertisement.pause", banner, new={"status": banner.status})
    db.commit()
    db.refresh(banner)
    return _to_admin_out(banner)


@router.post(
    "/ad-banners/{banner_id}/schedule", response_model=AdBannerAdminOut, summary="Schedule a banner",
    description="Requires manage. Sets the run window and moves the banner to `scheduled`; it goes live automatically when the window opens.",
    responses={404: {"description": _NOT_FOUND}, 400: {"description": "end_at before start_at."}},
)
def schedule_banner(
    banner_id: int, payload: AdBannerSchedule,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_MANAGE)),
):
    banner = _require(db, banner_id)
    try:
        svc.schedule(db, banner, payload.start_at, payload.end_at)
    except (svc.BannerValidationError, svc.BannerStateError) as exc:
        raise _map_service_error(exc)
    _audit(db, user, "advertisement.schedule", banner,
           new={"start_at": str(payload.start_at), "end_at": str(payload.end_at)})
    db.commit()
    db.refresh(banner)
    return _to_admin_out(banner)


@router.post(
    "/ad-banners/expire-sweep", summary="Expire banners whose window has ended",
    description="Requires manage. Flips any published/scheduled banner past its end date to `expired`. Idempotent; the customer feed already hides them.",
)
def expire_sweep(
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_ADVERTISEMENTS_MANAGE)),
):
    n = svc.expire_due(db)
    if n:
        _audit(db, user, "advertisement.expire_sweep", None, new={"expired": n})
    db.commit()
    return {"expired": n}
