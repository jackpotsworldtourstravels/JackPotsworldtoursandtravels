"""Hotel guests -> TBO PaxRooms: allocation and child-age validation.

No network, no credentials, no database. The TBO client is replaced by a fake
that records what the site search hands it; the TBO ``/Search`` body is then
built by the real ``schemas.search_body`` from exactly those arguments.

WHAT IS PINNED
  * every adult lands in exactly one room (3 adults / 2 rooms is 2 + 1, not the
    old 1 + 1), children keep their ages and their order;
  * the picker's per-room detail (``pax_rooms``) is sent as given;
  * a child must have exactly one whole-number age in 0..12 (TBO's PaxType
    rule as recorded in integrations/tbo_hotel/mapper.py); a missing, extra,
    non-numeric, negative or over-age value is a ``HotelGuestsError``, and the
    route answers 400 ``{code, message}`` — never a guessed age, never
    ``Children: 2, ChildrenAges: []`` sent to TBO;
  * a party with no children behaves exactly as before.
"""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.config
from app.database.session import get_db
from app.integrations.tbo_hotel import schemas
from app.routers import customer_hotel_bookings
from app.services import hotel_supplier_service as hss
from app.services.hotel_supplier_service import HotelGuestsError, _pax_rooms


def room(adults, ages=()):
    return {"adults": adults, "children": len(ages), "children_ages": list(ages)}


# --------------------------------------------------------------------------- #
# Allocation (flat counts)
# --------------------------------------------------------------------------- #

def test_one_room_one_adult():
    assert _pax_rooms({"adults": "1", "rooms": "1"}) == [room(1)]


def test_no_params_keeps_the_old_default_of_two_adults_one_room():
    assert _pax_rooms({}) == [room(2)]


def test_two_rooms_three_adults_puts_every_adult_in_a_room():
    rooms = _pax_rooms({"adults": "3", "rooms": "2"})
    assert rooms == [room(2), room(1)]
    assert sum(r["adults"] for r in rooms) == 3


@pytest.mark.parametrize("adults,count,expected", [
    (5, 2, [3, 2]),
    (7, 3, [3, 2, 2]),
    (5, 4, [2, 1, 1, 1]),
    (4, 4, [1, 1, 1, 1]),
    (9, 4, [3, 2, 2, 2]),
])
def test_uneven_adults_are_spread_first_rooms_first(adults, count, expected):
    rooms = _pax_rooms({"adults": str(adults), "rooms": str(count)})
    assert [r["adults"] for r in rooms] == expected
    assert sum(r["adults"] for r in rooms) == adults


def test_two_rooms_four_adults_two_children_flat_counts():
    rooms = _pax_rooms({"adults": "4", "children": "2", "rooms": "2", "child_ages": "[5, 9]"})
    assert rooms == [room(2, [5]), room(2, [9])]


def test_uneven_children_keep_their_ages_in_order():
    rooms = _pax_rooms({"adults": "3", "children": "3", "rooms": "2", "child_ages": "[4, 7, 11]"})
    assert rooms == [room(2, [4, 7]), room(1, [11])]


def test_fewer_adults_than_rooms_is_refused():
    with pytest.raises(HotelGuestsError, match="at least one adult"):
        _pax_rooms({"adults": "1", "rooms": "2"})


@pytest.mark.parametrize("count", ["0", "5", "-1"])
def test_room_count_outside_one_to_four_is_refused(count):
    with pytest.raises(HotelGuestsError, match="between 1 and 4 rooms"):
        _pax_rooms({"adults": "8", "rooms": count})


@pytest.mark.parametrize("field", ["adults", "children", "rooms"])
@pytest.mark.parametrize("bad", ["two", "2.5", "1e1", "[2]"])
def test_non_numeric_counts_are_refused(field, bad):
    with pytest.raises(HotelGuestsError, match="whole number"):
        _pax_rooms({"adults": "2", "rooms": "1", field: bad})


# --------------------------------------------------------------------------- #
# Explicit per-room detail (the picker)
# --------------------------------------------------------------------------- #

PICKER_2R_4A_2C = json.dumps([
    {"adults": 2, "children": 1, "childAges": [5]},
    {"adults": 2, "children": 1, "childAges": [9]},
])


def test_two_rooms_four_adults_two_children_from_the_picker():
    assert _pax_rooms({"pax_rooms": PICKER_2R_4A_2C}) == [room(2, [5]), room(2, [9])]


def test_picker_detail_is_authoritative_over_flat_counts():
    detail = json.dumps([{"adults": 3, "children": 0}, {"adults": 1, "children": 0}])
    # The flat counts would spread as 2 + 2; the traveller chose 3 + 1.
    assert _pax_rooms({"pax_rooms": detail, "adults": "4", "rooms": "2"}) == [room(3), room(1)]


@pytest.mark.parametrize("key", ["childAges", "child_ages", "children_ages"])
def test_every_age_key_spelling_is_read(key):
    detail = json.dumps([{"adults": 2, "children": 2, key: [3, 12]}])
    assert _pax_rooms({"pax_rooms": detail}) == [room(2, [3, 12])]


def test_picker_detail_as_a_list_not_a_string():
    assert _pax_rooms({"pax_rooms": [{"adults": 1, "children": 1, "childAges": [0]}]}) == [room(1, [0])]


def test_room_without_adults_is_refused():
    with pytest.raises(HotelGuestsError, match="at least one adult"):
        _pax_rooms({"pax_rooms": json.dumps([{"children": 0}])})


def test_room_with_zero_adults_is_refused():
    with pytest.raises(HotelGuestsError, match=r"at least one adult \(room 2\)"):
        _pax_rooms({"pax_rooms": json.dumps([{"adults": 2}, {"adults": 0}])})


def test_more_than_four_rooms_in_detail_is_refused():
    with pytest.raises(HotelGuestsError, match="between 1 and 4 rooms"):
        _pax_rooms({"pax_rooms": json.dumps([{"adults": 1}] * 5)})


@pytest.mark.parametrize("raw", ["[{", "not json", "{\"adults\": 2}", "[1, 2]"])
def test_malformed_room_detail_is_refused_not_ignored(raw):
    with pytest.raises(HotelGuestsError, match="could not be read"):
        _pax_rooms({"pax_rooms": raw, "adults": "2"})


def test_blank_room_detail_falls_back_to_counts():
    # The page sends pax_rooms='' when it has no per-room list.
    assert _pax_rooms({"pax_rooms": "", "adults": "3", "rooms": "2"}) == [room(2), room(1)]


# --------------------------------------------------------------------------- #
# Child ages
# --------------------------------------------------------------------------- #

def test_valid_ages_at_both_ends_of_the_range():
    assert _pax_rooms({"adults": "2", "children": "2", "child_ages": "[0, 12]"}) == [room(2, [0, 12])]


def test_zero_children_with_no_ages_is_unchanged():
    assert _pax_rooms({"adults": "2", "children": "0"}) == [room(2)]
    assert _pax_rooms({"adults": "2", "children": "0", "child_ages": ""}) == [room(2)]
    assert _pax_rooms({"adults": "2", "children": "0", "child_ages": "[]"}) == [room(2)]


def test_children_with_missing_ages_are_refused():
    with pytest.raises(HotelGuestsError, match="age for each child: 2 children, 0 ages"):
        _pax_rooms({"adults": "2", "children": "2"})


def test_children_with_an_empty_age_list_are_refused():
    with pytest.raises(HotelGuestsError, match="age for each child"):
        _pax_rooms({"adults": "2", "children": "2", "child_ages": "[]"})
    with pytest.raises(HotelGuestsError, match="age for each child"):
        _pax_rooms({"pax_rooms": json.dumps([{"adults": 2, "children": 1, "childAges": []}])})


def test_fewer_ages_than_children_is_refused():
    with pytest.raises(HotelGuestsError, match="2 children, 1 age given"):
        _pax_rooms({"adults": "2", "children": "2", "child_ages": "[5]"})


def test_more_ages_than_children_is_refused():
    with pytest.raises(HotelGuestsError, match="1 child, 2 ages given"):
        _pax_rooms({"adults": "2", "children": "1", "child_ages": "[5, 9]"})


def test_ages_with_no_children_are_refused():
    with pytest.raises(HotelGuestsError, match="no children were selected"):
        _pax_rooms({"adults": "2", "child_ages": "[5]"})


@pytest.mark.parametrize("bad", ['["five"]', '[null]', '[5.5]', '[true]', '[""]', '[[5]]'])
def test_non_numeric_ages_are_refused(bad):
    with pytest.raises(HotelGuestsError, match="whole number"):
        _pax_rooms({"adults": "2", "children": "1", "child_ages": bad})


def test_unreadable_age_list_is_refused():
    with pytest.raises(HotelGuestsError, match="could not be read"):
        _pax_rooms({"adults": "2", "children": "1", "child_ages": "[5"})


@pytest.mark.parametrize("age", [-1, 13, 17, 99])
def test_negative_and_out_of_range_ages_are_refused(age):
    with pytest.raises(HotelGuestsError, match="between 0 and 12"):
        _pax_rooms({"adults": "2", "children": "1", "child_ages": json.dumps([age])})
    with pytest.raises(HotelGuestsError, match="between 0 and 12"):
        _pax_rooms({"pax_rooms": json.dumps([{"adults": 2, "children": 1, "childAges": [age]}])})


def test_age_error_names_the_room():
    detail = json.dumps([
        {"adults": 2, "children": 1, "childAges": [5]},
        {"adults": 2, "children": 2, "childAges": [9]},
    ])
    with pytest.raises(HotelGuestsError, match=r"\(room 2\)"):
        _pax_rooms({"pax_rooms": detail})


def test_guests_error_is_still_a_value_error():
    # Existing callers that catch ValueError keep working.
    assert issubclass(HotelGuestsError, ValueError)


# --------------------------------------------------------------------------- #
# The TBO /Search body, through a fake supplier
# --------------------------------------------------------------------------- #

class FakeTBOClient:
    """Stands in for TBOHotelClient: records the search, returns no hotels."""

    calls: list[dict] = []

    def __init__(self, *a, **k):
        pass

    def search(self, **kwargs):
        FakeTBOClient.calls.append(kwargs)
        return ()

    def hotel_details(self, codes):
        return []


@pytest.fixture()
def fake_tbo(monkeypatch):
    FakeTBOClient.calls = []
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "tbo")
    monkeypatch.setattr(hss, "TBOHotelClient", FakeTBOClient)
    return FakeTBOClient


def tbo_body(params):
    base = {"check_in": "2026-12-20", "check_out": "2026-12-22",
            "hotel_codes": "1402689", "guest_nationality": "IN"}
    hss.search_site_hotels({**base, **params})
    (kwargs,) = FakeTBOClient.calls
    return schemas.search_body(**kwargs)


def test_tbo_body_one_room_one_adult(fake_tbo):
    body = tbo_body({"adults": "1", "rooms": "1"})
    assert body["NoOfRooms"] == 1
    assert body["PaxRooms"] == [{"Adults": 1, "Children": 0, "ChildrenAges": []}]


def test_tbo_body_two_rooms_four_adults_two_children(fake_tbo):
    body = tbo_body({"adults": "4", "children": "2", "rooms": "2",
                     "child_ages": "[5,9]", "pax_rooms": PICKER_2R_4A_2C})
    assert body["NoOfRooms"] == 2
    assert body["PaxRooms"] == [
        {"Adults": 2, "Children": 1, "ChildrenAges": [5]},
        {"Adults": 2, "Children": 1, "ChildrenAges": [9]},
    ]


def test_tbo_body_two_rooms_three_adults(fake_tbo):
    body = tbo_body({"adults": "3", "rooms": "2"})
    assert body["NoOfRooms"] == 2
    assert body["PaxRooms"] == [
        {"Adults": 2, "Children": 0, "ChildrenAges": []},
        {"Adults": 1, "Children": 0, "ChildrenAges": []},
    ]


def test_tbo_is_not_called_when_ages_are_missing(fake_tbo):
    with pytest.raises(HotelGuestsError):
        tbo_body({"adults": "2", "children": "2"})
    assert FakeTBOClient.calls == []


def test_search_body_refuses_children_without_ages():
    # Last guard at the supplier contract, for any caller that skips _pax_rooms.
    with pytest.raises(ValueError, match="exactly one age"):
        schemas.search_body(check_in="2026-12-20", check_out="2026-12-22",
                            hotel_codes="1", guest_nationality="IN",
                            pax_rooms=[{"adults": 2, "children": 2}])


# --------------------------------------------------------------------------- #
# The route: a clean 400 the page can show
# --------------------------------------------------------------------------- #

@pytest.fixture()
def http(monkeypatch):
    monkeypatch.setattr(
        "app.services.service_registry_service.assert_available",
        lambda db, code: None,
    )
    api = FastAPI()
    api.include_router(customer_hotel_bookings.router)
    api.dependency_overrides[get_db] = lambda: None
    return TestClient(api)


def test_route_returns_400_with_code_and_message_for_missing_ages(http, monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    r = http.get("/api/customer/hotels/search",
                 params={"destination": "Goa", "adults": 2, "children": 2})
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail["code"] == "invalid_guests"
    assert detail["message"].startswith("Please choose an age for each child")
    assert "Traceback" not in r.text


def test_route_returns_400_for_an_over_age_child(http, monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    r = http.get("/api/customer/hotels/search", params={
        "destination": "Goa",
        "pax_rooms": json.dumps([{"adults": 2, "children": 1, "childAges": [14]}]),
    })
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "invalid_guests"


def test_route_mock_search_with_valid_party_still_succeeds(http, monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    r = http.get("/api/customer/hotels/search", params={
        "destination": "Goa", "adults": 4, "children": 2, "rooms": 2,
        "pax_rooms": PICKER_2R_4A_2C,
    })
    assert r.status_code == 200
    assert r.json()["provider"] == "mock" and r.json()["results"]


def test_route_other_value_errors_keep_their_plain_400(http, monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "mock")
    r = http.get("/api/customer/hotels/search", params={"adults": 2})
    assert r.status_code == 400
    assert isinstance(r.json()["detail"], str)
