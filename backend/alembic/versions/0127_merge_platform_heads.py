"""merge platform heads — main (0113_hotel_seed_coordinates) + hotel stack (0126_ad_banners).

Strategy-C hotel-platform integration. Production's main lineage ended at
``0109_visa_callbacks`` (supplier_api_calls -> visa -> travel_insurance ->
insurance_plans -> visa_callbacks); the hotel + flight-products stack ended at
``0126_ad_banners``. Both lines descend from the shared, byte-identical
``0104_flight_booking_gst`` and create DISJOINT schema objects — verified by
op-level analysis: no table, index or add_column target is created by both
lines (main creates supplier_api_calls/visa_*/insurance_*; the stack creates
customer_*/hotel_*/loyalty_*). Reuniting them therefore needs NO schema work;
this revision only declares a single head so ``alembic upgrade head`` resolves
again.

Repo precedent for a no-op multi-head merge: ``0057_merge_ocr_customer_heads``
and ``0116_merge_hotels_flights``. Both ``upgrade()`` and ``downgrade()`` are
intentionally empty. This revision does NOT renumber or alter any existing
migration (0100-0126) and performs NO destructive operation.
"""
from typing import Sequence, Union

from alembic import op  # noqa: F401
import sqlalchemy as sa  # noqa: F401

# revision identifiers, used by Alembic.
revision: str = "0127_merge_platform_heads"
down_revision: Union[str, Sequence[str], None] = (
    "0113_hotel_seed_coordinates",
    "0126_ad_banners",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No-op: a merge revision only reunites two disjoint heads."""
    pass


def downgrade() -> None:
    """No-op: dropping this revision restores the two independent heads."""
    pass
