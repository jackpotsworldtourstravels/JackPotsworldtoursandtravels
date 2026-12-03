"""Indian PAN validation and the TBO corporate/personal classification.

PHASE 1 — PURE BUSINESS LOGIC ONLY. This module validates a PAN and derives the
``is_corporate`` flag from its fourth character, and enforces the PreBook
PAN requirements before a booking. It does **not** place any value into the TBO
hotel Book request.

WHY NO TBO FIELD IS EMITTED HERE
--------------------------------
The classification produces an ``is_corporate`` boolean, but the EXACT request
field name and location for it in the TBO HOTEL Book payload are NOT defined by
any specification available in this repository:

  * there is no TBO *hotel* API spec in the repo (the hotel enums in
    ``schemas.py`` are self-described as web-sourced, "confirm against live
    Swagger");
  * the TBO *flight* spec (``docs/TEKTRAVELS_FLIGHT_API_SPEC.*``) contains no
    ``IsCorporate`` field at all (it exposes flag fields like
    ``IsPanRequiredAtBook`` / ``IsGSTMandatory``, which are a different thing),
    and in any case does not govern the hotel Book schema.

Per the Phase-1 restriction "do not invent TBO fields or request locations",
wiring ``is_corporate`` into ``schemas.book_body`` / ``mapper._passenger`` is
deliberately left undone until TBO confirms the field. This module is the
ready-to-wire core: once the field is confirmed, the caller maps
:func:`classify_pan` output onto it.

THE CLASSIFICATION RULE (as specified by TBO)
---------------------------------------------
The fourth character of a PAN is the holder-type code:

  * ``P`` -> Personal  -> ``is_corporate = False``
  * ``C H A B G J L F T`` -> Corporate -> ``is_corporate = True``

Any other fourth character, or a PAN that fails the format check, is REJECTED
(:class:`PANValidationError`) and is NEVER classified as corporate.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import re

#: Same shape the rest of the project validates PAN against
#: (see ``app.schemas.hotel_enquiry``): five letters, four digits, one letter.
_PAN_PATTERN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")

#: Fourth-character holder-type codes, exactly as TBO specified.
PERSONAL_TYPE = "P"
CORPORATE_TYPES = frozenset("CHABGJLFT")  # C, H, A, B, G, J, L, F, T


class PANValidationError(ValueError):
    """A PAN that is absent, malformed, or whose holder-type is not classifiable.

    Raised rather than returned so an invalid PAN can never silently fall
    through to a corporate (or personal) classification.
    """


def normalise_pan(pan: Any) -> str | None:
    """Trim and upper-case a PAN; ``None``/blank -> ``None``. Never raises."""
    if pan is None:
        return None
    text = str(pan).strip().upper()
    return text or None


def is_valid_pan(pan: Any) -> bool:
    """Whether ``pan`` matches the PAN format. Blank/``None`` -> ``False``."""
    text = normalise_pan(pan)
    return bool(text and _PAN_PATTERN.match(text))


def classify_pan(pan: Any) -> bool:
    """Return ``is_corporate`` for a valid PAN; raise otherwise.

    ``P`` -> ``False`` (personal); one of ``C H A B G J L F T`` -> ``True``
    (corporate). A blank/malformed PAN, or any other fourth character, raises
    :class:`PANValidationError` and is never treated as corporate.
    """
    text = normalise_pan(pan)
    if not text:
        raise PANValidationError("PAN is required but was empty")
    if not _PAN_PATTERN.match(text):
        raise PANValidationError(f"PAN {text!r} is malformed (expected ABCDE1234F)")
    holder_type = text[3]
    if holder_type == PERSONAL_TYPE:
        return False
    if holder_type in CORPORATE_TYPES:
        return True
    raise PANValidationError(
        f"PAN {text!r} has an unclassifiable holder-type {holder_type!r} "
        f"(expected 'P' for personal or one of {sorted(CORPORATE_TYPES)} for corporate)"
    )


def _required_pan_count(flags: Mapping[str, Any]) -> int:
    """How many valid PANs the PreBook flags demand.

    ``PanCountRequired`` wins when it names a positive count; otherwise a truthy
    ``PanMandatory`` demands at least one. Both absent/falsey -> 0 (PAN
    optional). The flag names come straight from the parsed PreBook response
    (``schemas.parse_prebook`` / ``_FLAG_KEYS``) — nothing is invented here.
    """
    raw = flags.get("PanCountRequired")
    count = 0
    if isinstance(raw, bool):
        count = 1 if raw else 0
    elif isinstance(raw, (int, float)):
        count = int(raw)
    elif isinstance(raw, str) and raw.strip().isdigit():
        count = int(raw.strip())
    if bool(flags.get("PanMandatory")) and count < 1:
        count = 1
    return max(0, count)


def enforce_prebook_pan_requirements(
    flags: Mapping[str, Any], pans: Sequence[Any]
) -> list[bool]:
    """Enforce PreBook PAN rules BEFORE a booking; return per-PAN corporate flags.

    * Every PAN actually supplied must be valid — an invalid PAN is rejected
      even when PAN is optional (never classified as corporate).
    * ``PanMandatory`` / ``PanCountRequired`` set how many valid PANs are
      required; too few raises :class:`PANValidationError`.

    Returns the ``is_corporate`` classification for each supplied (valid) PAN,
    in input order. Emits no TBO request field — the caller decides placement
    once TBO confirms the schema.
    """
    supplied = [p for p in pans if normalise_pan(p) is not None]
    classified = [classify_pan(p) for p in supplied]  # raises on any invalid PAN

    required = _required_pan_count(flags)
    if len(supplied) < required:
        raise PANValidationError(
            f"TBO PreBook requires at least {required} valid PAN(s) before booking; "
            f"{len(supplied)} supplied"
        )
    return classified
