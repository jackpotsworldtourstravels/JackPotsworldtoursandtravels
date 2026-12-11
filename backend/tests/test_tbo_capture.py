"""Certification capture masks secrets and writes request/response JSON."""
import json

from app.config import settings
from app.integrations.tbo import capture


def test_capture_masks_and_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "tbo_capture_dir", str(tmp_path))
    capture.record(
        url="http://x/Search", path="/Search",
        request={"Password": "pw", "TokenId": "tok", "Nested": [{"TokenId": "t2"}], "AdultCount": "2"},
        response={"Response": {"TokenId": "t3", "ResponseStatus": 1}},
        status=200, duration_ms=5, correlation_id="c1",
    )
    line = json.loads((tmp_path / "tbo_calls.jsonl").read_text("utf-8").splitlines()[0])
    # Password hidden; TokenId kept so TBO can check one token ran throughout.
    assert line["request"]["Password"] == "***" and line["request"]["TokenId"] == "tok"
    assert line["request"]["Nested"][0]["TokenId"] == "t2"
    assert line["response"]["Response"]["TokenId"] == "t3"
    assert line["request"]["AdultCount"] == "2"
    assert len(list(tmp_path.glob("*_Search_request.json"))) == 1


def test_capture_off_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "tbo_capture_dir", None)
    capture.record(url="u", path="/Search", request={}, response={}, status=200, duration_ms=1, correlation_id="c")
    assert not list(tmp_path.iterdir())
