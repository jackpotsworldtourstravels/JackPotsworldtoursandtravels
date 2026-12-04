"""Mock tests for the TBO hotel booking-path orchestration.

No network, no credentials, no database — a FakeHotelClient returns canned TBO
hotel dataclasses and records every call, so success / timeout / no-retry /
duplicate / price-change / validation / hold / voucher / cancellation are all
exercised deterministically.

These prove the ORCHESTRATION's guarantees (idempotence, no-retry-on-write,
GetBookingDetail reconciliation, price/validation guards, deadline enforcement,
and that IsCorporate is NOT emitted). They do NOT prove a live TBO call — sandbox
access is unavailable; this is mock-verified, not TBO-verified.
"""
from __future__ import annotations

import datetime as dt

import pytest

from app.integrations.tbo_hotel import schemas
from app.integrations.tbo_hotel.exceptions import (
    TBOHotelDeadlinePassed,
    TBOHotelPriceChanged,
    TBOHotelValidationError,
    TBOTimeout,
)
from app.services import tbo_hotel_booking_service as svc

VALID_PAN = "ABCPE1234F"          # 4th char P -> personal
CORP_PAN = "ABCCE1234F"           # 4th char C -> corporate


def _prebook(*, net=5100.0, flags=None, booking_code="BC-1", currency="INR"):
    return schemas.TBOHotelPreBook(
        booking_code=booking_code, currency=currency, net_amount=net,
        requirement_flags=flags or {}, tax_breakup=(), cancel_policies=(), raw={},
    )


def _booking(*, booking_id=777, status=schemas.STATUS_CONFIRMED, voucher=None,
             price_changed=None, net=5100.0, last_cxl=None, confirmation_no="CONF9",
             change_request_id=None, change_status=None, cancellation_charge=None,
             refund=None, invoice="INV1"):
    return schemas.TBOHotelBooking(
        booking_id=booking_id, confirmation_no=confirmation_no, booking_ref_no="REF9",
        status=status, status_label=schemas.BOOK_STATUS.get(status) if isinstance(status, int) else None,
        voucher_status=voucher, hotel_booking_status=None, is_price_changed=price_changed,
        is_cancellation_policy_changed=None, net_amount=net, invoice_number=invoice,
        last_cancellation_date=last_cxl, change_request_id=change_request_id,
        cancellation_charge=cancellation_charge, refund_amount=refund,
        change_request_status=change_status, raw={},
    )


GUESTS = [[
    {"title": "Mr", "first_name": "Asha", "last_name": "Rao",
     "mobile": "+919000000001", "email": "a@example.com", "is_lead": True},
]]


class FakeHotelClient:
    """Records calls; returns configured responses; can raise per-method."""

    def __init__(self, **responses):
        self.responses = responses
        self.calls: list[str] = []
        self.book_kwargs: list[dict] = []

    def _ret(self, name, default):
        self.calls.append(name)
        v = self.responses.get(name, default)
        if isinstance(v, Exception):
            raise v
        return v() if callable(v) else v

    def prebook(self, booking_code):
        return self._ret("prebook", _prebook())

    def book(self, **kwargs):
        self.calls.append("book")
        self.book_kwargs.append(kwargs)
        v = self.responses.get("book", _booking(status=schemas.STATUS_CONFIRMED))
        if isinstance(v, Exception):
            raise v
        return v() if callable(v) else v

    def get_booking_detail(self, **kwargs):
        self.calls.append("get_booking_detail")
        self.last_gbd = kwargs
        v = self.responses.get("get_booking_detail", _booking(status=schemas.STATUS_CONFIRMED))
        if isinstance(v, Exception):
            raise v
        return v() if callable(v) else v

    def generate_voucher(self, booking_id):
        return self._ret("generate_voucher", _booking(voucher=True))

    def send_change_request(self, booking_id, *, remarks):
        return self._ret("send_change_request", _booking(change_request_id=555, change_status=1))

    def get_change_request_status(self, crid):
        return self._ret("get_change_request_status",
                         _booking(change_status=schemas.CHANGE_PROCESSED, refund=3560.0, cancellation_charge=500.0))


def _reserve(client, **over):
    args = dict(booking_code="BC-1", guest_nationality="IN", rooms_guests=GUESTS,
                is_voucher_booking=True)
    args.update(over)
    return svc.reserve(client=client, **args)


# --------------------------------------------------------------------------- #
# 1. Successful booking reconciliation
# --------------------------------------------------------------------------- #
def test_successful_booking_is_reconciled_via_get_booking_detail():
    fake = FakeHotelClient(
        book=_booking(booking_id=777, status=schemas.STATUS_CONFIRMED),
        get_booking_detail=_booking(booking_id=777, status=schemas.STATUS_CONFIRMED, confirmation_no="FINAL1"),
    )
    res = _reserve(fake)
    assert res.confirmed is True and res.booking_id == "777"
    assert res.confirmation_no == "FINAL1"                 # authority value, not the Book one
    assert fake.calls.count("book") == 1
    assert "get_booking_detail" in fake.calls              # authority read after success


# --------------------------------------------------------------------------- #
# 2 + 3. Timeout reconciliation, and NO duplicate booking after a timeout
# --------------------------------------------------------------------------- #
def test_book_timeout_reconciles_without_retrying_the_write():
    fake = FakeHotelClient(
        book=TBOTimeout("slow"),
        get_booking_detail=_booking(booking_id=888, status=schemas.STATUS_CONFIRMED),
    )
    res = svc.reserve(
        client=fake, booking_code="BC-1", guest_nationality="IN", rooms_guests=GUESTS,
        is_voucher_booking=True,
        reconcile_hint={"confirmation_no": "CONF9", "first_name": "Asha", "last_name": "Rao"},
    )
    assert res.booking_id == "888"
    assert fake.calls.count("book") == 1                   # the write was NOT retried
    assert fake.calls.count("get_booking_detail") == 1     # resolved via reconciliation


def test_book_timeout_without_a_hint_propagates_and_never_retries():
    fake = FakeHotelClient(book=TBOTimeout("slow"))
    with pytest.raises(TBOTimeout):
        _reserve(fake)
    assert fake.calls.count("book") == 1                   # no blind retry
    assert "get_booking_detail" not in fake.calls          # nothing to reconcile against


def test_existing_booking_id_reconciles_and_never_books_again():
    fake = FakeHotelClient(get_booking_detail=_booking(booking_id=777, status=schemas.STATUS_CONFIRMED))
    res = _reserve(fake, existing_booking_id="777")
    assert res.booking_id == "777"
    assert "book" not in fake.calls                        # idempotent: no second booking
    assert "prebook" not in fake.calls


# --------------------------------------------------------------------------- #
# 4. PreBook / Book price changes
# --------------------------------------------------------------------------- #
def test_prebook_price_change_blocks_before_any_write():
    fake = FakeHotelClient(prebook=_prebook(net=6000.0))
    with pytest.raises(TBOHotelPriceChanged):
        _reserve(fake, shown_net_amount=5100.0)
    assert "book" not in fake.calls                        # never booked at the moved price


def test_book_verify_price_status_raises_price_changed():
    fake = FakeHotelClient(book=_booking(status=schemas.STATUS_VERIFY_PRICE, net=5600.0))
    with pytest.raises(TBOHotelPriceChanged):
        _reserve(fake)


def test_book_is_price_changed_flag_raises():
    fake = FakeHotelClient(book=_booking(status=schemas.STATUS_CONFIRMED, price_changed=True, net=5600.0))
    with pytest.raises(TBOHotelPriceChanged):
        _reserve(fake)


# --------------------------------------------------------------------------- #
# 5. Mandatory PAN / passport requirements (enforced before any write)
# --------------------------------------------------------------------------- #
def test_mandatory_pan_missing_is_refused_before_booking():
    fake = FakeHotelClient(prebook=_prebook(flags={"PanMandatory": True}))
    with pytest.raises(TBOHotelValidationError):
        _reserve(fake)                                     # GUESTS carry no PAN
    assert "book" not in fake.calls


def test_invalid_pan_is_refused_and_never_corporate():
    fake = FakeHotelClient(prebook=_prebook(flags={"PanMandatory": True}))
    guests = [[{**GUESTS[0][0], "pan": "NOTAPAN"}]]
    with pytest.raises(TBOHotelValidationError):
        _reserve(fake, rooms_guests=guests)
    assert "book" not in fake.calls


def test_mandatory_passport_missing_is_refused():
    fake = FakeHotelClient(prebook=_prebook(flags={"PassportMandatory": True}))
    with pytest.raises(TBOHotelValidationError):
        _reserve(fake)                                     # GUESTS carry no passport
    assert "book" not in fake.calls


def test_valid_pan_and_passport_pass_validation_and_book():
    fake = FakeHotelClient(
        prebook=_prebook(flags={"PanMandatory": True, "PassportMandatory": True}),
        book=_booking(booking_id=777),
    )
    guests = [[{**GUESTS[0][0], "pan": CORP_PAN, "passport_no": "Z1234567"}]]
    res = _reserve(fake, rooms_guests=guests)
    assert res.booking_id == "777"


# --------------------------------------------------------------------------- #
# The IsCorporate mapping is BLOCKED — never emitted into the Book request
# --------------------------------------------------------------------------- #
def test_iscorporate_is_never_placed_into_the_book_request():
    fake = FakeHotelClient(book=_booking(booking_id=777))
    guests = [[{**GUESTS[0][0], "pan": CORP_PAN}]]          # classifies corporate
    _reserve(fake, rooms_guests=guests)
    assert fake.book_kwargs, "book should have been called"
    blob = repr(fake.book_kwargs).lower()
    assert "iscorporate" not in blob and "is_corporate" not in blob
    # The Book body is the verified schema only.
    assert set(fake.book_kwargs[0]) == {
        "booking_code", "net_amount", "guest_nationality", "is_voucher_booking", "rooms"
    }
    assert fake.book_kwargs[0]["net_amount"] == 5100.0      # the PreBook snapshot


# --------------------------------------------------------------------------- #
# 6. Hold and Voucher operations
# --------------------------------------------------------------------------- #
def test_hold_booking_sends_is_voucher_false():
    fake = FakeHotelClient(book=_booking(booking_id=777, voucher=False))
    _reserve(fake, is_voucher_booking=False)
    assert fake.book_kwargs[0]["is_voucher_booking"] is False


def test_voucher_booking_sends_is_voucher_true():
    fake = FakeHotelClient(book=_booking(booking_id=777, voucher=True))
    _reserve(fake, is_voucher_booking=True)
    assert fake.book_kwargs[0]["is_voucher_booking"] is True


def test_generate_voucher_before_deadline_confirms():
    future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).isoformat()
    fake = FakeHotelClient(
        generate_voucher=_booking(booking_id=777, voucher=True),
        get_booking_detail=_booking(booking_id=777, status=schemas.STATUS_CONFIRMED, voucher=True),
    )
    res = svc.generate_voucher("777", last_cancellation_date=future, client=fake)
    assert res.is_voucher_booking is True
    assert "generate_voucher" in fake.calls and "get_booking_detail" in fake.calls


def test_generate_voucher_timeout_reconciles_without_retry():
    future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).isoformat()
    fake = FakeHotelClient(
        generate_voucher=TBOTimeout("slow"),
        get_booking_detail=_booking(booking_id=777, voucher=True),
    )
    res = svc.generate_voucher("777", last_cancellation_date=future, client=fake)
    assert res.booking_id == "777"
    assert fake.calls.count("generate_voucher") == 1       # not retried
    assert fake.calls.count("get_booking_detail") == 1


# --------------------------------------------------------------------------- #
# 8. Cancellation deadline enforcement
# --------------------------------------------------------------------------- #
def test_voucher_after_deadline_is_refused():
    past = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
    fake = FakeHotelClient()
    with pytest.raises(TBOHotelDeadlinePassed):
        svc.generate_voucher("777", last_cancellation_date=past, client=fake)
    assert "generate_voucher" not in fake.calls            # never attempted past the deadline


def test_absent_or_unparseable_deadline_does_not_block():
    fake = FakeHotelClient(get_booking_detail=_booking(booking_id=777, voucher=True))
    # None imposes nothing
    svc.generate_voucher("777", last_cancellation_date=None, client=fake)
    # unparseable imposes nothing (logged, not guessed)
    svc.enforce_voucher_before_deadline("not-a-date")


# --------------------------------------------------------------------------- #
# 7. Cancellation request + status polling
# --------------------------------------------------------------------------- #
def test_request_cancellation_returns_change_request_id_and_no_instant_refund():
    fake = FakeHotelClient(send_change_request=_booking(change_request_id=555, change_status=1))
    c = svc.request_cancellation("777", client=fake)
    assert c.change_request_id == 555
    assert c.settled is False and c.refund_amount is None   # async — never instant


def test_cancellation_status_pending_has_no_refund():
    fake = FakeHotelClient(get_change_request_status=_booking(change_status=2, refund=None))
    c = svc.reconcile_cancellation(555, client=fake)
    assert c.settled is False and c.refund_amount is None


def test_cancellation_status_processed_settles_refund():
    fake = FakeHotelClient(
        get_change_request_status=_booking(change_status=schemas.CHANGE_PROCESSED,
                                           refund=3560.0, cancellation_charge=500.0)
    )
    c = svc.reconcile_cancellation(555, client=fake)
    assert c.settled is True
    assert c.refund_amount == 3560.0 and c.cancellation_charge == 500.0
