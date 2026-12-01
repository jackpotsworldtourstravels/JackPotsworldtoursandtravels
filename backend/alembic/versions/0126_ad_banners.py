"""Advertisement Banners — admin-managed storefront promotions (Demo Pack Feature 6).

Creates ``hotel_ad_banners`` and seeds a handful of clearly-labelled DEMO banners
across the three placements and every lifecycle state (published, scheduled,
paused, draft) so the admin desk and the customer feed both have content on a
fresh database. Seeded banners are generic travel promotions ONLY — there are no
bank/card offers or payment promotions, by requirement.

Statistics are aggregate counters on the row (``impressions`` / ``clicks``); no
per-viewer table exists, so nothing here can deanonymise a visitor.

DEPENDS ON 0125 (down_revision). DOWNGRADE drops the table.
"""
from __future__ import annotations

import datetime as _dt
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = "0126_ad_banners"
down_revision: Union[str, None] = "0125_travel_tips"
branch_labels = None
depends_on = None


_UTC = _dt.timezone.utc


def upgrade() -> None:
    op.create_table(
        "hotel_ad_banners",
        sa.Column("banner_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("headline", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=400), nullable=True),
        sa.Column("desktop_image_url", sa.String(length=600), nullable=False),
        sa.Column("mobile_image_url", sa.String(length=600), nullable=True),
        sa.Column("cta_text", sa.String(length=40), nullable=True),
        sa.Column("target_url", sa.String(length=600), nullable=False),
        sa.Column("placement", sa.String(length=20), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("impressions", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("clicks", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_hotel_ad_banners_placement_status", "hotel_ad_banners",
                    ["placement", "status"])

    banners = sa.table(
        "hotel_ad_banners",
        sa.column("name", sa.String),
        sa.column("headline", sa.String),
        sa.column("description", sa.String),
        sa.column("desktop_image_url", sa.String),
        sa.column("mobile_image_url", sa.String),
        sa.column("cta_text", sa.String),
        sa.column("target_url", sa.String),
        sa.column("placement", sa.String),
        sa.column("start_at", sa.DateTime(timezone=True)),
        sa.column("end_at", sa.DateTime(timezone=True)),
        sa.column("priority", sa.Integer),
        sa.column("status", sa.String),
        sa.column("is_demo", sa.Boolean),
        sa.column("impressions", sa.BigInteger),
        sa.column("clicks", sa.BigInteger),
    )

    def img(slug):
        return (f"/assets/destinations/{slug}-1600.webp", f"/assets/destinations/{slug}-480.webp")

    def row(name, headline, description, slug, cta, placement, *, priority=0,
            status="published", start=None, end=None, impressions=0, clicks=0):
        desktop, mobile = img(slug)
        return dict(name=name, headline=headline, description=description,
                    desktop_image_url=desktop, mobile_image_url=mobile, cta_text=cta,
                    target_url="/hotels", placement=placement, start_at=start, end_at=end,
                    priority=priority, status=status, is_demo=True,
                    impressions=impressions, clicks=clicks)

    past = _dt.datetime(2026, 11, 1, tzinfo=_UTC)
    soon_future = _dt.datetime(2026, 12, 20, tzinfo=_UTC)
    later_future = _dt.datetime(2027, 1, 10, tzinfo=_UTC)
    window_end = _dt.datetime(2027, 2, 1, tzinfo=_UTC)

    op.bulk_insert(banners, [
        # Homepage — two published, priority-ordered; one has a run window.
        row("home-goa-monsoon", "Green-season getaways to Goa",
            "Sample promotion for demonstration — explore beachside stays for the cooler months.",
            "goa", "Explore Goa stays", "homepage",
            priority=20, status="published", start=past, end=window_end,
            impressions=1280, clicks=96),
        row("home-kashmir-snow", "Discover the valleys of Kashmir",
            "Sample promotion for demonstration — find mountain stays for the snow season.",
            "kashmir", "See Kashmir hotels", "homepage",
            priority=10, status="published", impressions=940, clicks=51),
        # Homepage — scheduled (window opens in the future) and paused.
        row("home-festive-dubai", "Festive-season escapes",
            "Sample promotion for demonstration — a scheduled campaign that goes live later.",
            "dubai", "Get ready", "homepage",
            priority=15, status="scheduled", start=soon_future, end=later_future),
        row("home-hills-paused", "Summer in the hills",
            "Sample promotion for demonstration — currently paused by the marketing desk.",
            "bengaluru", "Browse hill stays", "homepage",
            priority=5, status="paused"),
        # Hotels listing — one published, one draft.
        row("list-book-early", "Book early, stay better",
            "Sample promotion for demonstration — plan ahead and browse a wider choice of stays.",
            "jaipur", "Browse hotels", "hotels_listing",
            priority=10, status="published", impressions=610, clicks=38),
        row("list-weekend-draft", "Weekend city breaks",
            "Sample promotion for demonstration — a draft not yet published.",
            "bali", "Preview", "hotels_listing",
            priority=0, status="draft"),
        # Hotel detail — one published.
        row("detail-hyderabad", "Discover more of your destination",
            "Sample promotion for demonstration — ideas for things to do around your stay.",
            "hyderabad", "Plan your trip", "hotel_detail",
            priority=0, status="published", impressions=205, clicks=12),
    ])


def downgrade() -> None:
    op.drop_index("ix_hotel_ad_banners_placement_status", table_name="hotel_ad_banners")
    op.drop_table("hotel_ad_banners")
