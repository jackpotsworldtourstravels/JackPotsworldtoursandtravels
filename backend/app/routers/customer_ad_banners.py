"""Customer Advertisement Banners — ``/api/customer/ad-banners`` (Feature 6).

The PUBLIC storefront feed. Returns only the banners that are effectively live
for a placement (published, or a scheduled window that has opened, within its
run window); paused, draft, future-scheduled and expired are never returned.
The payload is the public one — no internal name, no statistics.

Impression and click tracking are aggregate-only: each call increments a single
counter on the banner row. No IP, identifier or per-event row is stored, so the
endpoints are safe to leave unauthenticated and cannot deanonymise a visitor.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models_customer import HotelAdBanner
from app.schemas.hotel_ad_banner import AdBannerPublicList, AdBannerPublicOut
from app.services import admin_ad_banner_service as svc

router = APIRouter(prefix="/api/customer", tags=["customer-advertisements"])


def _public_out(banner: HotelAdBanner) -> AdBannerPublicOut:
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


@router.get(
    "/ad-banners", response_model=AdBannerPublicList,
    summary="Live advertisement banners for a placement (DEMO)",
    description=(
        "Public. Returns the banners currently displaying at the given placement "
        "(`homepage`, `hotels_listing` or `hotel_detail`), highest priority first. "
        "Demo marketing content — no bank/card or payment offers."
    ),
)
def list_live_banners(
    placement: str = Query(..., description="homepage | hotels_listing | hotel_detail"),
    db: Session = Depends(get_db),
):
    try:
        rows = svc.public_list(db, placement)
    except svc.BannerValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    return AdBannerPublicList(
        placement=placement, count=len(rows),
        banners=[_public_out(b) for b in rows],
    )


@router.post(
    "/ad-banners/{banner_id}/impression", status_code=status.HTTP_204_NO_CONTENT,
    summary="Record a banner impression (aggregate only)",
    description="Public. Increments the banner's aggregate impression counter. No viewer data is stored.",
    responses={404: {"description": "No such banner."}},
)
def track_impression(banner_id: int, db: Session = Depends(get_db)):
    if not svc.record_impression(db, banner_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such banner.")
    db.commit()
    return None


@router.post(
    "/ad-banners/{banner_id}/click", status_code=status.HTTP_204_NO_CONTENT,
    summary="Record a banner click (aggregate only)",
    description="Public. Increments the banner's aggregate click counter. No viewer data is stored.",
    responses={404: {"description": "No such banner."}},
)
def track_click(banner_id: int, db: Session = Depends(get_db)):
    if not svc.record_click(db, banner_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such banner.")
    db.commit()
    return None
