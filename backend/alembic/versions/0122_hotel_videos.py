"""Hotel Gallery Videos (Demo Enhancement Pack, Feature 2).

Creates ``hotel_videos`` and seeds clearly-marked DEMO gallery clips for the
catalogue's real cities (Hyderabad, Bengaluru). The clips are locally stored,
same-origin WebM assets under ``frontend/assets/videos/demo/`` whose every frame
carries a "SAMPLE · DEMO" ribbon and a subtitle stating they are illustrative,
not actual property footage. ``is_demo`` is true on every row and the API echoes
it, so the Videos tab can never present these as verified footage of a property.

DEPENDS ON 0121 (down_revision) and DOWNGRADE drops the table.
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "0122_hotel_videos"
down_revision: Union[str, None] = "0121_hotel_experiences"
branch_labels = None
depends_on = None


_STAY = "assets/videos/demo/demo-stay-walkthrough.webm"
_STAY_POSTER = "assets/videos/demo/demo-stay-walkthrough.jpg"
_CITY = "assets/videos/demo/demo-local-highlights.webm"
_CITY_POSTER = "assets/videos/demo/demo-local-highlights.jpg"

# (city, title, video_url, poster_url, duration_seconds, sort)
_SEED = [
    ("Hyderabad", "Sample Stay Walkthrough", _STAY, _STAY_POSTER, 5, 1),
    ("Hyderabad", "Local Highlights", _CITY, _CITY_POSTER, 5, 2),
    ("Bengaluru", "Sample Stay Walkthrough", _STAY, _STAY_POSTER, 5, 1),
    ("Bengaluru", "Local Highlights", _CITY, _CITY_POSTER, 5, 2),
]


def upgrade() -> None:
    op.create_table(
        "hotel_videos",
        sa.Column("video_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("city", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("video_url", sa.String(length=300), nullable=False),
        sa.Column("poster_url", sa.String(length=300), nullable=True),
        sa.Column("duration_seconds", sa.SmallInteger(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_hotel_videos_city_active", "hotel_videos", ["city", "is_active"])

    op.bulk_insert(
        sa.table(
            "hotel_videos",
            sa.column("city", sa.String),
            sa.column("title", sa.String),
            sa.column("video_url", sa.String),
            sa.column("poster_url", sa.String),
            sa.column("duration_seconds", sa.SmallInteger),
            sa.column("is_demo", sa.Boolean),
            sa.column("is_active", sa.Boolean),
            sa.column("sort_order", sa.SmallInteger),
        ),
        [
            {"city": c, "title": t, "video_url": v, "poster_url": p,
             "duration_seconds": d, "is_demo": True, "is_active": True, "sort_order": s}
            for (c, t, v, p, d, s) in _SEED
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_hotel_videos_city_active", table_name="hotel_videos")
    op.drop_table("hotel_videos")
