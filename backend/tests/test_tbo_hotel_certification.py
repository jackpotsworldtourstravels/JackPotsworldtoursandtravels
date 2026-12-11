"""TBO certification capture + the 8-case runner, pinned with no network.

WHAT IS PINNED
  * capture is OFF unless a recording is open, and writes nothing then;
  * inside a recording, every call's request and response is written in full,
    with TokenId and Password masked everywhere (Authenticate included);
  * the eight cases match TBO's certification page (rooms/adults/children);
  * a dry run searches + prebooks but never calls Book;
  * an executed case books once and reads GetBookingDetail, and the evidence
    folder holds Search → PreBook → Book → GetBookingDetail plus summary.json;
  * a Pending booking is rechecked once with GetBookingDetail after the wait;
  * a failing case is recorded as an error without stopping the others.
"""
from __future__ import annotations

import datetime as dt
import json

import pytest

from app.integrations.tbo import capture
from app.integrations.tbo.shared import TBOSession
from app.integrations.tbo_hotel.client import TBOHotelClient
from app.services import tbo_hotel_certification as cert

TOKEN = "705d0324-56eb-48a0-9e8e-bd6ed9f853d5"
PASSWORD = "s3cret-api-pw"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = json.dumps(self._payload)
        self.headers = headers or {}

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, routes):
        self._routes = routes
        self.calls: list[str] = []

    def post(self, url, headers=None, json=None, timeout=None, auth=None):
        self.calls.append(url)
        return self._lookup(url)

    def get(self, url, headers=None, timeout=None, auth=None):
        self.calls.append(url)
        return self._lookup(url)

    def _lookup(self, url):
        for needle, value in self._routes.items():
            if needle in url:
                if isinstance(value, list):
                    value = value.pop(0) if len(value) > 1 else value[0]
                return value
        raise AssertionError(f"no fake route for {url}")

    def count(self, needle):
        return sum(1 for u in self.calls if needle in u)


AUTH_OK = FakeResponse(200, {"Status": 1, "TokenId": TOKEN, "Member": {"MemberId": 1, "AgencyId": 2}})
SEARCH_OK = FakeResponse(200, {
    "Status": {"Code": 200, "Description": "Successful"},
    "HotelResult": [{
        "HotelCode": "1402689", "Currency": "INR",
        "Rooms": [
            {"Name": ["Deluxe"], "BookingCode": "BC-2", "TotalFare": 9000, "NetAmount": 9000},
            {"Name": ["Standard"], "BookingCode": "BC-1", "TotalFare": 5000, "NetAmount": 5000},
        ],
    }],
}, headers={"sessionId": "sess-123", "Set-Cookie": "x=y"})
PREBOOK_OK = FakeResponse(200, {
    "Status": {"Code": 200, "Description": "Successful"},
    "HotelResult": [{"Currency": "INR", "Rooms": [{"BookingCode": "BC-1", "NetAmount": 5000}]}],
})
BOOK_OK = FakeResponse(200, {"ResponseStatus": 1, "Status": 1, "BookingId": 555,
                             "ConfirmationNo": "CONF-9", "IsPriceChanged": False})
DETAIL_OK = FakeResponse(200, {"ResponseStatus": 1, "Status": 1, "BookingId": 555,
                               "ConfirmationNo": "CONF-9", "VoucherStatus": True})
CODES_OK = FakeResponse(200, {"Status": {"Code": 200}, "Hotels": [{"HotelCode": "1402689"}]})


def _client(**routes):
    fake = FakeSession({
        "/Authenticate": AUTH_OK, "/Search": SEARCH_OK, "/PreBook": PREBOOK_OK,
        "/book/": BOOK_OK, "/Getbookingdetail": DETAIL_OK, "/TBOHotelCodeList": CODES_OK,
        **routes,
    })
    sess = TBOSession(
        client_id="SANDBOX_CID", username="jackpots-api", password=PASSWORD,
        end_user_ip="203.0.113.9", shared_base_url="http://shared.test/SharedData.svc/rest",
        session=fake,
    )
    client = TBOHotelClient(
        session=sess, search_base_url="http://affiliate.test/HotelAPI",
        book_base_url="http://hotelbe.test/hotelservice.svc/rest",
        static_base_url="http://static.test/TBOHolidays_HotelAPI",
    )
    return client, fake


def _cfg(tmp_path, **over):
    base = dict(
        out_dir=tmp_path / "evidence", check_in=dt.date(2027, 1, 15), nights=2,
        guest_nationality="IN", lead_email="qa@example.com", lead_phone="9000000000",
        domestic_city_code="100", international_hotel_codes=["1402689"],
        pending_recheck_seconds=120,
    )
    base.update(over)
    return cert.CertConfig(**base)


# --------------------------------------------------------------------------- #
# Capture
# --------------------------------------------------------------------------- #
def test_capture_is_off_without_a_recording(tmp_path):
    client, _ = _client()
    assert capture.active() is None
    client.search(check_in="2027-01-15", check_out="2027-01-17", hotel_codes="1",
                  guest_nationality="IN", pax_rooms=[{"adults": 1}])
    assert not any(tmp_path.iterdir())


def test_capture_writes_full_bodies_with_secrets_masked(tmp_path):
    client, _ = _client()
    with capture.recording(tmp_path) as sink:
        client.search(check_in="2027-01-15", check_out="2027-01-17", hotel_codes="1402689",
                      guest_nationality="IN", pax_rooms=[{"adults": 1}])
        client.authenticate()
    names = [p.name for p in sink.files]
    assert names == ["01-Search.json", "02-Authenticate.json"]
    raw = "".join(p.read_text(encoding="utf-8") for p in sink.files)
    assert TOKEN not in raw and PASSWORD not in raw
    auth = json.loads(sink.files[1].read_text(encoding="utf-8"))
    assert auth["request"]["Password"] == capture.MASK
    assert auth["response"]["body"]["TokenId"] == capture.MASK
    search = json.loads(sink.files[0].read_text(encoding="utf-8"))
    assert search["basic_auth_attached"] is True  # the pair itself is never written
    assert "TokenId" not in search["request"]
    assert search["request"]["HotelCodes"] == "1402689"
    assert search["response"]["body"]["HotelResult"][0]["Rooms"][1]["BookingCode"] == "BC-1"
    assert search["response"]["headers"] == {"sessionId": "sess-123"}  # cookie dropped


def test_mask_scrubs_nested_keys_and_inline_strings():
    out = capture.mask({"a": [{"tokenid": "t"}], "msg": 'echo {"Password": "p"} and t'}, "t")
    assert out["a"][0]["tokenid"] == capture.MASK
    assert '"Password": "' + capture.MASK in out["msg"]
    assert out["msg"].endswith(capture.MASK)


# --------------------------------------------------------------------------- #
# Cases
# --------------------------------------------------------------------------- #
def test_the_eight_cases_match_tbo():
    shape = [(c.number, c.scope, [(a, len(k)) for a, k in c.rooms]) for c in cert.CASES]
    rooms = [[(1, 0)], [(2, 2)], [(1, 0), (1, 0)], [(1, 2), (2, 0)]]
    assert shape == [(i + 1, "domestic", r) for i, r in enumerate(rooms)] + [
        (i + 5, "international", r) for i, r in enumerate(rooms)
    ]


def test_guests_have_one_contact_lead_per_room_and_child_ages(tmp_path):
    case = cert.CASES[3]  # 1 adult + 2 children ; 2 adults
    rooms = cert.guests_for(case, _cfg(tmp_path))
    assert [len(r) for r in rooms] == [3, 2]
    for r in rooms:
        leads = [g for g in r if g.get("is_lead")]
        assert len(leads) == 1 and leads[0]["email"] == "qa@example.com"
    kids = [g for g in rooms[0] if g["pax_type"] == "child"]
    assert [k["age"] for k in kids] == [6, 9]
    assert all(g["first_name"].isalpha() and g["last_name"].isalpha() for r in rooms for g in r)


def test_dry_run_never_books(tmp_path):
    client, fake = _client()
    results = cert.run(_cfg(tmp_path), case_numbers=[1, 5], client=client)
    assert [r.outcome for r in results] == ["dry run: searched + prebooked, not booked"] * 2
    assert fake.count("/book/") == 0
    assert results[0].booking_code == "BC-1"  # cheapest room picked
    assert (tmp_path / "evidence" / "INDEX.md").exists()


def test_executed_case_books_once_and_bundles_the_flow(tmp_path):
    client, fake = _client()
    [r] = cert.run(_cfg(tmp_path, execute=True), case_numbers=[2], client=client)
    assert r.outcome == "confirmed"
    assert (r.booking_id, r.confirmation_no) == ("555", "CONF-9")
    assert fake.count("/book/") == 1
    case_dir = tmp_path / "evidence" / "case-02-domestic"
    files = sorted(p.name for p in case_dir.iterdir())
    ops = [f.split("-", 1)[1] for f in files if f[0].isdigit()]
    assert ops == ["Search.json", "PreBook.json", "book.json", "Getbookingdetail.json"]
    auth = sorted(p.name for p in (tmp_path / "evidence" / "authenticate").iterdir())
    assert auth == ["01-Authenticate.json"]
    summary = json.loads((case_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["confirmation_no"] == "CONF-9"
    book = json.loads((case_dir / "03-book.json").read_text(encoding="utf-8"))
    rooms = book["request"]["HotelRoomsDetails"]
    assert len(rooms) == 1 and len(rooms[0]["HotelPassenger"]) == 4
    assert book["request"]["NetAmount"] == 5000


def test_pending_booking_is_rechecked_after_the_wait(tmp_path):
    pending = FakeResponse(200, {"ResponseStatus": 1, "Status": 2, "BookingId": 555})  # not confirmed yet
    client, fake = _client(**{"/Getbookingdetail": [pending, DETAIL_OK]})
    waits: list[float] = []
    [r] = cert.run(_cfg(tmp_path, execute=True), case_numbers=[5], client=client, sleep=waits.append)
    assert waits == [120]
    assert r.pending_rechecked and r.outcome == "confirmed"
    assert fake.count("/Getbookingdetail") == 2


def test_a_failing_case_does_not_stop_the_rest(tmp_path):
    refused = FakeResponse(200, {"Status": {"Code": 500, "Description": "No session"}})
    client, _ = _client(**{"/PreBook": [refused, PREBOOK_OK]})
    results = cert.run(_cfg(tmp_path), case_numbers=[1, 2], client=client)
    assert results[0].outcome == "error" and "No session" in results[0].error
    assert results[1].outcome.startswith("dry run")


def test_codes_from_code_list_reads_defensively():
    assert cert.codes_from_code_list({"Hotels": [{"HotelCode": 7}, {"HotelCode": ""}]}) == ["7"]
    assert cert.codes_from_code_list({"HotelCodes": ["8", "9"]}) == ["8", "9"]
    with pytest.raises(ValueError):
        cert.resolve_codes(None, [], None)  # type: ignore[arg-type]


def test_runner_picks_cheapest_by_total_fare_when_search_has_no_net_amount(tmp_path):
    search_live = FakeResponse(200, {"Status": {"Code": 200}, "HotelResult": [{
        "HotelCode": "1047981", "Currency": "INR",
        "Rooms": [{"Name": ["Deluxe"], "BookingCode": "BC-2", "TotalFare": 9000},
                  {"Name": ["Standard"], "BookingCode": "BC-1", "TotalFare": 2736.52}],
    }]})
    client, _ = _client(**{"/Search": search_live})
    [r] = cert.run(_cfg(tmp_path), case_numbers=[1], client=client)
    assert (r.booking_code, r.search_net_amount) == ("BC-1", 2736.52)
