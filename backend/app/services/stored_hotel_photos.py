"""Turn a stored hotel photograph path into a displayable URL.

Rows imported earlier from a hotel content supplier keep a relative photograph
path in ``customer_hotels.images``. The supplier integration itself has been
removed, but those stored paths still have to display, so this one pure
function remains. It makes no network call and holds no credential.

Remove it together with ``customer_hotels.hotelbeds_code`` (migration 0110)
once ``backend/scripts/audit_hotelbeds_usage.sql`` returns zero on production.
"""
from __future__ import annotations

IMAGE_HOST = "https://photos.hotelbeds.com/giata/"
IMAGE_SIZES = {
    "thumb": "small/",      # 74px
    "small": "medium/",     # 117px
    "standard": "",         # 320px, the bare base
    "large": "bigger/",     # 800px
    "xl": "xl/",            # 1024px
    "xxl": "xxl/",          # 2048px
    "original": "original/",
}


def image_url(path: str, size: str = "large") -> str:
    """Build a displayable URL from a stored relative path.

    An unknown size falls back to the 320px base rather than raising.
    """
    prefix = IMAGE_SIZES.get(size, "")
    return f"{IMAGE_HOST}{prefix}{path.lstrip('/')}"
