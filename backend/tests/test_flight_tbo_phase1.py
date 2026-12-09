"""Phase 1 (flights) wiring: offer-handle length (B1) and supplier persistence.

Unit-level, no DB and no network: the schema cap is a pure pydantic check, and
``_persist_supplier_offer`` is exercised with the flight-supplier service's
functions monkeypatched (demo no-op; TBO records the handle + supplier price;
a failed price fetch fails closed). Mock-verified; not TBO-verified.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.schemas.customer_booking import FlightInput
from app.services import customer_booking_service as svc
from app.services import flight_supplier_service as fss


class _FakeDB:
    def flush(self):  # _persist_supplier_offer only flushes
        pass


# --------------------------------------------------------------------------- B1
def test_flight_input_accepts_a_full_length_tbo_handle():
    # A TBO offer handle is a long "<TraceId>|<ResultIndex>" pair (~1,300 chars).
    # The old 80-char cap rejected a TBO booking with HTTP 422; 2000 holds it.
    handle = "TRACE" + "A" * 1300 + "|RESULTINDEX" + "B" * 100
    assert len(handle) > 80
    fi = FlightInput(flight_key=handle, flight_number="6E 815")
    assert fi.flight_key == handle


def test_flight_input_still_rejects_an_absurd_handle():
    with pytest.raises(Exception):
        FlightInput(flight_key="x" * 2001, flight_number="6E 815")


def test_passenger_pan_is_shape_validated():
    from app.schemas.customer_booking import PassengerInput
    p = PassengerInput(first_name="Asha", last_name="Rao", pan="abcde1234f")
    assert p.pan == "ABCDE1234F"               # uppercased
    with pytest.raises(Exception):
        PassengerInput(first_name="Asha", last_name="Rao", pan="NOTAPAN")


# --------------------------------------------------- _persist_supplier_offer ---
def _booking():
    return SimpleNamespace(
        booking_ref="JPB1", supplier=None, supplier_offer_id=None,
        supplier_total_amount=None, supplier_currency=None,
    )


def test_persist_supplier_offer_is_noop_under_demo(monkeypatch):
    monkeypatch.setattr(fss, "active_provider", lambda: fss.DEMO)
    b = _booking()
    svc._persist_supplier_offer(_FakeDB(), b, {"flight_key": "demo-key"})
    assert b.supplier is None and b.supplier_offer_id is None


def test_persist_supplier_offer_records_handle_and_supplier_price(monkeypatch):
    monkeypatch.setattr(fss, "active_provider", lambda: fss.TBO)
    monkeypatch.setattr(fss, "tbo_available", lambda: True)
    quote = SimpleNamespace(fare=SimpleNamespace(offered_fare=5500.0, currency="INR"))
    monkeypatch.setattr(fss, "revalidate_offer", lambda oid: quote)
    b = _booking()
    svc._persist_supplier_offer(_FakeDB(), b, {"flight_key": "TRACE|R1"})
    assert b.supplier == "tbo" and b.supplier_offer_id == "TRACE|R1"
    assert float(b.supplier_total_amount) == 5500.0 and b.supplier_currency == "INR"


def test_persist_supplier_offer_fails_closed_when_price_fetch_fails(monkeypatch):
    from app.integrations.tbo.exceptions import TBOTimeout
    monkeypatch.setattr(fss, "active_provider", lambda: fss.TBO)
    monkeypatch.setattr(fss, "tbo_available", lambda: True)

    def _boom(oid):
        raise TBOTimeout("slow")

    monkeypatch.setattr(fss, "revalidate_offer", _boom)
    b = _booking()
    svc._persist_supplier_offer(_FakeDB(), b, {"flight_key": "TRACE|R1"})
    # Handle is still recorded; the price is left unset so the checkout guard
    # refuses (supplier_price_missing) rather than selling blind.
    assert b.supplier == "tbo" and b.supplier_offer_id == "TRACE|R1"
    assert b.supplier_total_amount is None
