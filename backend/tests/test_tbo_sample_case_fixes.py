"""The four fixes TBO's Sample Verification rules call for before Book/Ticket.

1. Per-passenger Fare = per-type FareBreakdown total / PassengerCount.
2. Child/infant titles are TBO's Mstr/Miss ("Master" is not a TBO title).
3. (capture) TokenId stays visible — see test_tbo_capture.py.
4. A price change at Ticket is re-sent once with IsPriceChangeAccepted, never
   above what the customer paid.
"""
from __future__ import annotations

import pytest

from app.integrations.tbo import mapper, schemas
from app.integrations.tbo.exceptions import TBOPriceChanged
from app.services import tbo_flight_booking_service as svc

# The 5 Dec UAT FareQuote breakdown for 2 adults + 1 child + 1 infant (IX 7039).
BREAKDOWN = [
    {"PassengerType": 1, "PassengerCount": 2, "Currency": "INR", "BaseFare": 2002, "Tax": 3272,
     "YQTax": 1700.0, "TransactionFee": 0, "AdditionalTxnFeeOfrd": 0, "AdditionalTxnFeePub": 0.0,
     "TaxBreakUp": [{"key": "YQTax", "value": 1700}], "SegmentDetails": [{"FlightInfoIndex": "1"}]},
    {"PassengerType": 2, "PassengerCount": 1, "Currency": "INR", "BaseFare": 1001, "Tax": 1636,
     "YQTax": 850.0},
    {"PassengerType": 3, "PassengerCount": 1, "Currency": "INR", "BaseFare": 0, "Tax": 3000,
     "YQTax": 0.0},
]

PAX = [
    {"title": "Mr", "first_name": "A", "last_name": "One", "pax_type": "adult", "gender": "M"},
    {"title": "Mrs", "first_name": "B", "last_name": "Two", "pax_type": "adult", "gender": "F"},
    {"title": "Master", "first_name": "C", "last_name": "Kid", "pax_type": "child", "gender": "M",
     "date_of_birth": "2018-01-20"},
    {"title": "Mr", "first_name": "D", "last_name": "Baby", "pax_type": "infant", "gender": "F",
     "date_of_birth": "2025-09-01"},
]


# --------------------------------------------------------------------------- 1
def test_each_adult_carries_half_the_adult_total():
    out = mapper.passengers_to_book(PAX, BREAKDOWN)
    adult = out[0]["Fare"]
    assert adult["BaseFare"] == 1001 and adult["Tax"] == 1636 and adult["YQTax"] == 850
    assert out[1]["Fare"] == adult
    # Child and infant are alone in their type, so unchanged.
    assert out[2]["Fare"]["BaseFare"] == 1001 and out[3]["Fare"]["Tax"] == 3000


def test_per_passenger_fare_sums_back_to_the_quote():
    out = mapper.passengers_to_book(PAX, BREAKDOWN)
    assert sum(p["Fare"]["BaseFare"] for p in out) == 2002 + 1001 + 0
    assert sum(p["Fare"]["Tax"] for p in out) == 3272 + 1636 + 3000


def test_fare_sends_no_breakdown_nodes():
    fare = mapper.passengers_to_book(PAX, BREAKDOWN)[0]["Fare"]
    assert "TaxBreakUp" not in fare and "SegmentDetails" not in fare and "PassengerCount" not in fare


# --------------------------------------------------------------------------- 2
def test_child_and_infant_titles_follow_gender():
    out = mapper.passengers_to_book(PAX, BREAKDOWN)
    assert [p["Title"] for p in out] == ["Mr", "Mrs", "Mstr", "Miss"]


@pytest.mark.parametrize("given,expected", [("Master", "Mstr"), ("mr.", "Mr"), ("MS", "Ms"), ("Dr", "Dr")])
def test_adult_titles_are_respelled_not_replaced(given, expected):
    out = mapper.passengers_to_book([{"title": given, "first_name": "A", "last_name": "B",
                                      "pax_type": "adult", "gender": "M"}], BREAKDOWN)
    assert out[0]["Title"] == expected


def test_child_with_unknown_gender_keeps_respelled_title():
    out = mapper.passengers_to_book([{"title": "Master", "first_name": "A", "last_name": "B",
                                      "pax_type": "child"}], BREAKDOWN)
    assert out[0]["Title"] == "Mstr"


# --------------------------------------------------------------------------- 4
def _ticket_answer(*, changed: bool, fare: float, ticketed: bool = False, nested: bool = True) -> dict:
    itin = {
        "BookingId": 777, "PNR": "K7QX2M", "Status": 1 if ticketed else 0,
        "Fare": {"Currency": "INR", "OfferedFare": fare, "PublishedFare": fare},
        "Passenger": [{"PaxId": 1, "Ticket": {"TicketId": 9, "TicketNumber": "0981234567", "Status": "OK"}}]
        if ticketed else [],
    }
    body = {"PNR": "K7QX2M", "BookingId": 777, "IsPriceChanged": changed, "IsTimeChanged": False,
            "TicketStatus": 8 if changed else 1, "SSRDenied": False, "FlightItinerary": itin}
    return {"ResponseStatus": 1, "Response": body} if nested else body


def test_ticket_response_nested_shape_is_read():
    it = schemas.parse_itinerary(_ticket_answer(changed=True, fare=12000))
    assert it.pnr == "K7QX2M" and it.booking_id == 777
    assert it.is_price_changed is True and it.ticket_status == 8


def test_flat_shape_still_read():
    it = schemas.parse_itinerary(_ticket_answer(changed=False, fare=11973, ticketed=True, nested=False))
    assert it.is_price_changed is False and it.tickets[0].ticket_number == "0981234567"


class _Calls:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.accepted: list[bool] = []

    def __call__(self, accept: bool):
        self.accepted.append(accept)
        return schemas.parse_itinerary(self.answers.pop(0))


def test_no_price_change_is_one_call():
    calls = _Calls(_ticket_answer(changed=False, fare=11973, ticketed=True))
    svc.issue_ticket(calls, shown_amount=11973)
    assert calls.accepted == [False]


def test_lower_or_equal_new_price_is_accepted_once():
    calls = _Calls(_ticket_answer(changed=True, fare=11900), _ticket_answer(changed=False, fare=11900, ticketed=True))
    it = svc.issue_ticket(calls, shown_amount=11973)
    assert calls.accepted == [False, True] and it.tickets


def test_higher_new_price_is_refused_and_not_resent():
    calls = _Calls(_ticket_answer(changed=True, fare=12500))
    with pytest.raises(TBOPriceChanged):
        svc.issue_ticket(calls, shown_amount=11973)
    assert calls.accepted == [False]


def test_without_a_shown_price_the_change_is_accepted_once():
    calls = _Calls(_ticket_answer(changed=True, fare=12500), _ticket_answer(changed=True, fare=12600))
    it = svc.issue_ticket(calls)
    # Accepted once; a second change is returned as-is, not chased.
    assert calls.accepted == [False, True] and it.is_price_changed is True
