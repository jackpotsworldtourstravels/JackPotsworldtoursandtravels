"""PAN validation + TBO corporate/personal classification (Phase 1).

Covers the exact TBO rule: fourth char ``P`` -> personal, one of
``C H A B G J L F T`` -> corporate; everything else (malformed, or any other
holder-type) is rejected and never classified as corporate. Also the PreBook
``PanMandatory`` / ``PanCountRequired`` enforcement.

No network, no credentials, no TBO request field is exercised — the module
under test emits none (see pan.py for why).
"""
from __future__ import annotations

import pytest

from app.integrations.tbo_hotel.pan import (
    PANValidationError,
    classify_pan,
    enforce_prebook_pan_requirements,
    is_valid_pan,
    normalise_pan,
)


def _pan(fourth: str) -> str:
    """A well-formed PAN whose 4th (holder-type) character is ``fourth``."""
    return f"ABC{fourth}E1234F"


# --------------------------------------------------------------------------- #
# The ten holder-type categories
# --------------------------------------------------------------------------- #

def test_personal_pan_is_not_corporate():
    assert classify_pan(_pan("P")) is False


@pytest.mark.parametrize("fourth", list("CHABGJLFT"))
def test_corporate_holder_types_are_corporate(fourth):
    assert classify_pan(_pan(fourth)) is True


def test_all_ten_categories_covered_exactly():
    # P personal + 9 corporate = the full enumerated set, nothing more.
    assert classify_pan(_pan("P")) is False
    assert {classify_pan(_pan(c)) for c in "CHABGJLFT"} == {True}


# --------------------------------------------------------------------------- #
# Invalid PANs are rejected, never classified corporate
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("bad", [
    "",                 # empty
    "   ",              # blank
    "ABCPE1234",        # too short (missing final letter)
    "ABCPE1234FG",      # too long
    "ABCP12345F",       # digit where the 4th letter must be
    "ABCPE123AF",       # letter inside the digit block
    "12CPE1234F",       # digits where letters must be
    "ABCP E1234F",      # internal space
    "ABCPE-234F",       # punctuation
])
def test_malformed_pan_raises(bad):
    with pytest.raises(PANValidationError):
        classify_pan(bad)


def test_none_pan_raises():
    with pytest.raises(PANValidationError):
        classify_pan(None)


@pytest.mark.parametrize("fourth", ["E", "Z", "K", "R", "1"])
def test_unclassifiable_holder_type_raises_and_is_not_corporate(fourth):
    # A format-valid PAN whose 4th char is outside {P} ∪ corporate set must be
    # rejected — crucially it is NOT silently treated as corporate.
    candidate = _pan(fourth) if fourth.isalpha() else "ABC1E1234F"
    with pytest.raises(PANValidationError):
        classify_pan(candidate)


# --------------------------------------------------------------------------- #
# Normalisation (lower-case / whitespace) does not change validity
# --------------------------------------------------------------------------- #

def test_lowercase_and_spaces_are_normalised_then_valid():
    assert classify_pan("  abcpe1234f  ") is False          # personal
    assert classify_pan("abcce1234f") is True               # corporate
    assert is_valid_pan("abcpe1234f") is True
    assert normalise_pan("  abcpe1234f ") == "ABCPE1234F"
    assert normalise_pan(None) is None
    assert normalise_pan("   ") is None


def test_is_valid_pan_is_false_for_garbage():
    assert is_valid_pan(None) is False
    assert is_valid_pan("") is False
    assert is_valid_pan("NOTAPAN") is False


# --------------------------------------------------------------------------- #
# PreBook PanMandatory / PanCountRequired enforcement
# --------------------------------------------------------------------------- #

def test_mandatory_pan_missing_raises():
    with pytest.raises(PANValidationError):
        enforce_prebook_pan_requirements({"PanMandatory": True}, [])


def test_mandatory_pan_present_returns_classification():
    out = enforce_prebook_pan_requirements({"PanMandatory": True}, [_pan("P")])
    assert out == [False]


def test_pan_count_required_not_met_raises():
    with pytest.raises(PANValidationError):
        enforce_prebook_pan_requirements({"PanCountRequired": 2}, [_pan("P")])


def test_pan_count_required_met_classifies_each_in_order():
    out = enforce_prebook_pan_requirements(
        {"PanCountRequired": 2}, [_pan("P"), _pan("C")]
    )
    assert out == [False, True]


def test_optional_pan_absent_is_allowed():
    assert enforce_prebook_pan_requirements({}, []) == []
    assert enforce_prebook_pan_requirements({"PanMandatory": False}, [None, ""]) == []


def test_optional_but_invalid_pan_is_still_rejected():
    # Even when PAN is not mandatory, a supplied PAN that is invalid must be
    # rejected — never let a malformed value through as corporate/personal.
    with pytest.raises(PANValidationError):
        enforce_prebook_pan_requirements({"PanMandatory": False}, ["BADPAN123"])


def test_pan_count_required_as_string_digit_is_honoured():
    with pytest.raises(PANValidationError):
        enforce_prebook_pan_requirements({"PanCountRequired": "2"}, [_pan("H")])
    assert enforce_prebook_pan_requirements(
        {"PanCountRequired": "1"}, [_pan("H")]
    ) == [True]
