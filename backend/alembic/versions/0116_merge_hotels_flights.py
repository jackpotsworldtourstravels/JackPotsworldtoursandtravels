"""merge Hotels (0105) and Flights (0105–0115) into one head — Strategy C.

NO-OP MERGE. Two independent lines diverge from ``0104_flight_booking_gst``:

  * Hotels : ``0105_hotel_structured_attributes`` (structured property/room
             attributes on ``customer_hotels`` / ``customer_hotel_rooms``).
  * Flights: ``0105_customer_reschedules`` → … → ``0115_fare_alert_obs_dedup``
             (reschedule, price lock, price drop, claim lifecycle, notifications,
             zero cancellation, special fares, fare alerts).

The two lines touch DISJOINT tables (verified: the Flights chain never
references ``customer_hotels``/``customer_hotel_rooms``, and the Hotels
migration never touches any flight/refund/booking table), so re-uniting them
needs no schema work — this revision only declares a single head so
``alembic upgrade head`` resolves again. Following the repository's existing
precedent for multi-head resolution (``0057_merge_ocr_customer_heads``), both
``upgrade()`` and ``downgrade()`` are intentionally empty.

This revision does NOT alter either parent's revision id or down_revision; it
adds itself as their common descendant.
"""
from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "0116_merge_hotels_flights"
down_revision: Union[str, Sequence[str], None] = (
    "0105_hotel_structured_attributes",
    "0115_fare_alert_obs_dedup",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No-op: a merge revision only reunites two disjoint heads."""
    pass


def downgrade() -> None:
    """No-op: dropping this revision restores the two independent heads."""
    pass
