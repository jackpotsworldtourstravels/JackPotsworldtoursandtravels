"""What can go wrong talking to TripJack, as types the caller acts on.

The same three-way split the TBO integrations draw (see ``tbo.exceptions``),
because the three failure modes still want opposite handling:

  * missing ``apiKey`` is a deployment fact — stay on the fleet supplier;
  * a timeout or dropped connection is weather — safe to retry a READ (search,
    quotes, get-booking-details); never safe to blind-retry a WRITE (booking,
    payment, amendment) since a repeat can create a second vendor booking or
    debit the wallet twice;
  * a TripJack ``success: false`` body is a REFUSAL carrying the supplier's own
    error code/message.
"""
from __future__ import annotations


class TripJackError(Exception):
    """Base class — catch this to mean "the TripJack leg failed"."""


class TripJackNotConfigured(TripJackError):
    """No ``apiKey`` is set, so TripJack cannot be reached.

    The expected state of a deployment that has not been given a TripJack
    account yet. The correct handling is to stay on the fleet supplier.
    """


class TripJackTimeout(TripJackError):
    """TripJack did not answer inside the configured timeout.

    Safe to retry for reads (locations, lat-long, quotes, booking details,
    amendment charges). NOT safe to retry for the write calls — booking,
    payment and amendment/cancellation — because a blind repeat after a
    timeout can create a second vendor booking or debit the wallet twice. On a
    write timeout the outcome is UNKNOWN: resolve it with
    ``get_booking_details``, never by retrying.
    """


class TripJackTransportError(TripJackError):
    """The request never completed — DNS, TLS, connection reset, unreadable body."""


class TripJackAPIError(TripJackError):
    """TripJack answered, and the answer was a refusal (``success: false``, or
    an HTTP error status).

    Attributes:
        status: HTTP status code, when there was one.
        code: TripJack's own ``error.code``, when it sent one (e.g. "404 NOT_FOUND").
        detail: The error message, safe to log (TripJack never echoes the apiKey).
    """

    def __init__(self, detail: str, *, status: int | None = None, code: str | None = None) -> None:
        self.status = status
        self.code = code
        self.detail = detail
        bits = []
        if status is not None:
            bits.append(f"HTTP {status}")
        if code is not None:
            bits.append(f"code {code}")
        prefix = f"TripJack {' '.join(bits)}: " if bits else "TripJack: "
        super().__init__(f"{prefix}{detail}")


__all__ = [
    "TripJackError",
    "TripJackNotConfigured",
    "TripJackTimeout",
    "TripJackTransportError",
    "TripJackAPIError",
]
