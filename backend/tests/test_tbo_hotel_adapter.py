"""The TBO hotel adapter, pinned without a network or real credentials.

Reuses the same FakeSession idea as the flight adapter test: scripted responses
keyed by URL, call counting, throwaway credentials. No real TBO call is made.

WHAT IS PINNED
  * the lite Search envelope (Status.Code): 200 maps rooms, 201 is an empty but
    successful result, anything else is a refusal;
  * PreBook's authoritative NetAmount + requirement flags;
  * the classic Book / cancel envelope (top-level ResponseStatus) and its
    re-auth-once on an expired session;
  * the NO-RETRY rule on the Book write;
  * BookingCode threaded from Search into the mapped room;
  * the catalogue default of the hotel supplier switch (unchanged behaviour).
"""
from __future__ import annotations

import pytest
import requests

import app.config
from app.integrations.tbo.shared import TBOSession
from app.integrations.tbo_hotel import mapper, schemas
from app.integrations.tbo_hotel.client import TBOHotelClient
from app.integrations.tbo_hotel.exceptions import TBOAPIError, TBOTimeout
from app.services import hotel_supplier_service as hss

TOKEN = "705d0324-56eb-48a0-9e8e-bd6ed9f853d5"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, routes):
        self._routes = routes
        self.calls = []
        # Per-call records so a test can pin WHAT was sent (not just WHERE):
        # body + headers + auth + verb, keyed the same way as .calls.
        self.bodies: list[dict] = []
        self.auths: list[tuple[str, str] | None] = []
        self.methods: list[str] = []

    def post(self, url, headers=None, json=None, timeout=None, auth=None):
        self.calls.append(url)
        self.bodies.append(dict(json or {}))
        self.auths.append(auth)
        self.methods.append("POST")
        return self._lookup(url)

    def get(self, url, headers=None, timeout=None, auth=None):
        # GET carries no body; record an empty one so index parity with
        # .calls / .auths / .methods is kept.
        self.calls.append(url)
        self.bodies.append({})
        self.auths.append(auth)
        self.methods.append("GET")
        return self._lookup(url)

    def _lookup(self, url):
        for needle, value in self._routes.items():
            if needle in url:
                if isinstance(value, list):
                    value = value.pop(0)
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"no fake route for {url}")

    def count(self, needle):
        return sum(1 for u in self.calls if needle in u)

    def auth_for(self, needle):
        """The auth value sent on the first call whose URL contains ``needle``."""
        for url, auth in zip(self.calls, self.auths):
            if needle in url:
                return auth
        raise AssertionError(f"no call matched {needle}")

    def body_for(self, needle):
        """The body sent on the first call whose URL contains ``needle``."""
        for url, body in zip(self.calls, self.bodies):
            if needle in url:
                return body
        raise AssertionError(f"no call matched {needle}")


AUTH_OK = FakeResponse(200, {"Status": 1, "TokenId": TOKEN, "Member": {"MemberId": 1, "AgencyId": 2}})


def _client(routes, *, static_username=None, static_password=None):
    fake = FakeSession({"/Authenticate": AUTH_OK, **routes})
    sess = TBOSession(
        client_id="SANDBOX_CID", username="jackpots-api", password="pw",
        end_user_ip="203.0.113.9", shared_base_url="http://shared.test/SharedData.svc/rest",
        session=fake,
    )
    client = TBOHotelClient(
        session=sess,
        search_base_url="http://affiliate.test/HotelAPI",
        book_base_url="http://hotelbe.test/hotelservice.svc/rest",
        static_base_url="http://static.test/TBOHolidays_HotelAPI",
        static_username=static_username,
        static_password=static_password,
    )
    return client, fake


SEARCH_OK = FakeResponse(200, {
    "Status": {"Code": 200, "Description": "Successful"},
    "HotelResult": [{
        "HotelCode": "1402689", "Currency": "INR",
        "Rooms": [{
            "Name": ["Standard Room"], "BookingCode": "BC-1", "MealType": "Breakfast_For_2",
            "IsRefundable": True, "TotalFare": 5000, "TotalTax": 500, "BasePrice": 4500,
            "CancelPolicies": [{"FromDate": "2026-10-01", "CancellationCharge": 500}],
        }],
    }],
})


def _search_args(**over):
    args = dict(
        check_in="2026-10-10", check_out="2026-10-12", hotel_codes="1402689",
        guest_nationality="IN", pax_rooms=[{"adults": 2, "children": 0}],
    )
    args.update(over)
    return args


# --------------------------------------------------------------------------- #
# Search (lite surface)
# --------------------------------------------------------------------------- #

def test_search_200_maps_rooms_with_the_booking_code():
    client, _ = _client({"/Search": SEARCH_OK})
    options = client.search(**_search_args())
    hotels = mapper.options_to_hotels(options)
    assert hotels[0]["supplier_hotel_code"] == "1402689" and hotels[0]["currency"] == "INR"
    room = hotels[0]["rooms"][0]
    assert room["booking_code"] == "BC-1" and room["supplier_booking_code"] == "BC-1"
    assert room["total"] == 5000.0 and room["refundable"] is True
    assert room["mealPlan"] == "Breakfast_For_2"


def test_search_201_is_an_empty_but_successful_result():
    client, _ = _client({"/Search": FakeResponse(200, {"Status": {"Code": 201, "Description": "No rooms"}})})
    assert client.search(**_search_args()) == ()


def test_search_other_code_is_a_refusal():
    client, _ = _client({"/Search": FakeResponse(200, {"Status": {"Code": 500, "Description": "upstream error"}})})
    with pytest.raises(TBOAPIError) as exc:
        client.search(**_search_args())
    assert exc.value.code == 500


# --------------------------------------------------------------------------- #
# PreBook
# --------------------------------------------------------------------------- #

def test_prebook_reads_net_amount_and_flags():
    payload = {"Status": {"Code": 200}, "HotelResult": [{"Currency": "INR", "Rooms": [{
        "BookingCode": "BC-1", "NetAmount": 5100, "PanMandatory": False, "PassportMandatory": True,
        "GSTAllowed": True, "TaxBreakup": [{"TaxType": "Tax_CGST", "TaxAmount": 90}],
        "CancelPolicies": [{"FromDate": "2026-10-01"}],
    }]}]}
    client, _ = _client({"/PreBook": FakeResponse(200, payload)})
    pb = client.prebook("BC-1")
    assert pb.net_amount == 5100.0 and pb.booking_code == "BC-1"
    assert pb.requirement_flags["PassportMandatory"] is True
    assert pb.tax_breakup[0]["TaxType"] == "Tax_CGST"


# --------------------------------------------------------------------------- #
# Book + cancel (classic surface, top-level ResponseStatus)
# --------------------------------------------------------------------------- #

BOOK_OK = FakeResponse(200, {
    "VoucherStatus": True, "Status": 1, "HotelBookingStatus": "Confirmed",
    "BookingId": 1288527, "ConfirmationNo": "CNF1", "BookingRefNo": "REF1",
    "IsPriceChanged": False, "ResponseStatus": 1, "Error": {"ErrorCode": 0},
})


def test_book_parses_confirmation_and_ids():
    client, _ = _client({"/book/": BOOK_OK})
    rooms = mapper.rooms_to_book([[{"first_name": "A", "last_name": "B", "mobile": "9", "email": "x@y.z"}]])
    b = client.book(booking_code="BC-1", net_amount=5100, guest_nationality="IN",
                    is_voucher_booking=True, rooms=rooms)
    assert b.booking_id == 1288527 and b.confirmation_no == "CNF1"
    assert b.status == 1 and b.status_label == "Confirmed" and b.voucher_status is True


def test_book_is_not_retried_after_a_timeout():
    client, fake = _client({"/book/": requests.Timeout("slow")})
    with pytest.raises(TBOTimeout):
        client.book(booking_code="BC-1", net_amount=5100, guest_nationality="IN",
                    is_voucher_booking=True, rooms=[{"HotelPassenger": []}])
    assert fake.count("/book/") == 1


def test_expired_session_reauths_once_on_a_classic_read():
    expired = FakeResponse(200, {"ResponseStatus": 4, "Error": {"ErrorMessage": "InValidSession"}})
    ok = FakeResponse(200, {"ChangeRequestId": 199350, "CancellationCharge": 100,
                            "RefundAmount": 3560, "ChangeRequestStatus": 3, "ResponseStatus": 1, "Error": {}})
    client, fake = _client({"/GetChangeRequestStatus": [expired, ok]})
    r = client.get_change_request_status(199350)
    assert r.refund_amount == 3560.0 and r.change_request_status == 3
    assert fake.count("/Authenticate") == 2
    assert fake.count("/GetChangeRequestStatus") == 2


# --------------------------------------------------------------------------- #
# The switch's catalogue default is unchanged
# --------------------------------------------------------------------------- #

def test_switch_defaults_to_catalogue(monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "catalogue")
    assert hss.active_provider() == "catalogue"
    env = hss.search_hotels({})
    assert env["provider"] == "catalogue" and env["results"] == []


def test_switch_recognises_tbo(monkeypatch):
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "tbo")
    assert hss.active_provider() == "tbo"
    monkeypatch.setattr(app.config.settings, "hotel_supplier", "nonsense")
    assert hss.active_provider() == "catalogue"             # unknown -> safe default


# --------------------------------------------------------------------------- #
# Static content — HTTP Basic auth, separate credentials, no TokenId
# --------------------------------------------------------------------------- #

STATIC_OK = FakeResponse(200, {
    "Status": {"Code": 200, "Description": "Successful"},
    "HotelDetails": [{"HotelCode": "1402689", "HotelName": "Grand Test"}],
})


def test_static_sends_basic_auth_when_credentials_configured():
    """The Holidays static host uses its OWN username/password pair — Basic
    auth on the call, and the shared TokenId stays off the wire there."""
    client, fake = _client(
        {"/Hoteldetails": STATIC_OK},
        static_username="TBOStaticAPITest", static_password="pw-static",
    )
    client.hotel_details("1402689")
    assert fake.auth_for("/Hoteldetails") == ("TBOStaticAPITest", "pw-static")
    body = fake.body_for("/Hoteldetails")
    # No session fields leaked onto the static surface.
    assert "TokenId" not in body and "EndUserIp" not in body
    # And Authenticate was NOT called for a static-only operation.
    assert fake.count("/Authenticate") == 0


def test_static_sends_no_auth_when_credentials_unset():
    """A fresh checkout (no static creds) still calls the static host, just
    without an Authorization header — the pre-existing behaviour. Pass empty
    strings explicitly so the test does not depend on the server's own .env."""
    client, fake = _client(
        {"/CityList": STATIC_OK},
        static_username="", static_password="",
    )
    client.city_list("IN")
    assert fake.auth_for("/CityList") is None
    assert fake.count("/Authenticate") == 0


def test_country_list_is_a_get_not_a_post():
    """``CountryList`` on the TBO Holidays static host answers 405 on POST —
    pin that it goes out as GET with no body."""
    client, fake = _client(
        {"/CountryList": STATIC_OK},
        static_username="TBOStaticAPITest", static_password="pw-static",
    )
    client.country_list()
    # Find the CountryList call and inspect its verb + body.
    for url, method, body in zip(fake.calls, fake.methods, fake.bodies):
        if "/CountryList" in url:
            assert method == "GET"
            assert body == {}
            break
    else:
        raise AssertionError("CountryList was never called")
    assert fake.auth_for("/CountryList") == ("TBOStaticAPITest", "pw-static")


def test_static_treats_half_a_pair_as_unset():
    """Basic auth needs BOTH halves — a username with no password must not
    produce Authorization: Basic base64(user:) on the wire."""
    client, fake = _client(
        {"/CityList": STATIC_OK},
        static_username="TBOStaticAPITest", static_password="   ",
    )
    client.city_list("IN")
    assert fake.auth_for("/CityList") is None


def test_live_hotel_search_uses_agency_basic_auth_not_static_or_token():
    """The lite host (Search/PreBook) takes HTTP Basic on the AGENCY login —
    verified live 2026-12-10 (TokenId alone → 401). Never the static pair, and
    no TokenId in the body."""
    client, fake = _client(
        {"/Search": SEARCH_OK},
        static_username="TBOStaticAPITest", static_password="pw-static",
    )
    client.search(**_search_args())
    assert fake.auth_for("/Search") == ("jackpots-api", "pw")
    body = fake.body_for("/Search")
    assert "TokenId" not in body and body["EndUserIp"] == "203.0.113.9"
    assert fake.count("/Authenticate") == 0  # no token needed for Search


def test_rooms_to_book_marks_one_lead_with_contact():
    rooms = mapper.rooms_to_book([[
        {"first_name": "A", "last_name": "B", "mobile": "9", "email": "x@y.z"},
        {"first_name": "C", "last_name": "D", "type": "child", "age": 8},
    ]])
    pax = rooms[0]["HotelPassenger"]
    assert pax[0]["LeadPassenger"] is True and pax[0]["Email"] == "x@y.z"
    assert pax[1]["LeadPassenger"] is False and pax[1]["Age"] == 8 and pax[1]["PaxType"] == 2
    assert "Email" not in pax[1]


# --------------------------------------------------------------------------- #
# Live HotelBE wraps each answer in "<Method>Result" (seen 2026-12-10)
# --------------------------------------------------------------------------- #
def test_wrapped_getbookingdetail_error_is_raised_not_swallowed():
    # The exact shape the live HotelBE host returned for an unknown BookingId.
    refused = FakeResponse(200, {"GetBookingDetailResult": {
        "ResponseStatus": 2, "Status": 0, "BookingId": 0,
        "Error": {"ErrorCode": 2, "ErrorMessage": "Unable to retrieve BookingDetail"},
    }})
    client, _ = _client({"/Getbookingdetail": refused})
    with pytest.raises(TBOAPIError, match="Unable to retrieve BookingDetail"):
        client.get_booking_detail(booking_id=1)


def test_wrapped_book_result_is_parsed():
    wrapped = FakeResponse(200, {"BookResult": {
        "ResponseStatus": 1, "Error": {"ErrorCode": 0}, "Status": 1, "BookingId": 4242,
        "ConfirmationNo": "CNF-1", "IsPriceChanged": False,
    }})
    client, fake = _client({"/book/": wrapped})
    booked = client.book(booking_code="BC-1", net_amount=5000, guest_nationality="IN",
                         is_voucher_booking=True, rooms=[{"HotelPassenger": []}])
    assert (booked.booking_id, booked.confirmation_no, booked.status) == (4242, "CNF-1", 1)
    assert fake.count("/book/") == 1


def test_wrapped_invalid_session_reauths_once_on_reads():
    expired = FakeResponse(200, {"GetBookingDetailResult": {
        "ResponseStatus": 4, "Error": {"ErrorMessage": "InValidSession"}}})
    ok = FakeResponse(200, {"GetBookingDetailResult": {
        "ResponseStatus": 1, "Error": {}, "Status": 1, "BookingId": 7, "ConfirmationNo": "C7"}})
    client, fake = _client({"/Getbookingdetail": [expired, ok]})
    assert client.get_booking_detail(booking_id=7).booking_id == 7
    assert fake.count("/Authenticate") == 2


def test_flat_classic_payload_still_reads_unchanged():
    from app.integrations.tbo_hotel.client import _unwrap_result
    flat = {"ResponseStatus": 1, "BookingId": 1, "SomethingResult": {"x": 1}}
    assert _unwrap_result(flat) is flat


def test_classic_host_sends_agency_basic_auth_and_token():
    """HotelBE refuses Book without the Basic header ("Empty Header in
    request", live 2026-12-10); it still takes the TokenId in the body."""
    ok = FakeResponse(200, {"BookResult": {"ResponseStatus": 1, "Error": {}, "Status": 1,
                                           "BookingId": 9, "ConfirmationNo": "C9"}})
    client, fake = _client({"/book/": ok})
    client.book(booking_code="BC-1", net_amount=1, guest_nationality="IN",
                is_voucher_booking=True, rooms=[{"HotelPassenger": []}])
    assert fake.auth_for("/book/") == ("jackpots-api", "pw")
    assert fake.body_for("/book/")["TokenId"] == TOKEN


def test_search_room_price_falls_back_to_total_fare():
    """Live Search rooms carry TotalFare/TotalTax but no NetAmount
    (2026-12-10); PreBook carries NetAmount. ``price`` reads whichever exists."""
    live_shape = FakeResponse(200, {"Status": {"Code": 200}, "HotelResult": [{
        "HotelCode": "1047981", "Currency": "INR",
        "Rooms": [{"Name": ["Standard Room"], "BookingCode": "BC-9",
                   "TotalFare": 2736.52, "TotalTax": 132.22, "MealType": "Room_Only"}],
    }]})
    client, _ = _client({"/Search": live_shape})
    [opt] = client.search(**_search_args())
    room = opt.rooms[0]
    assert room.net_amount is None and room.price == 2736.52
    prebook_shape = schemas._room({"TotalFare": 2736.52, "NetAmount": 2737.18})
    assert prebook_shape.price == 2737.18
