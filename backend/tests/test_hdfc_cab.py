"""CAB bookings through the real HDFC SmartGateway adapter (Cab Stage 5).

Every other cab payment test drives the MOCK provider. This file proves the
cab verifier (payment_verification_cab_service) under the HDFC adapter's own
rules: the webhook is authenticated by Basic auth, its body is never believed,
the booking is settled only from HDFC's Order Status read, the amount and
order id must match exactly, a duplicate event changes nothing, and a capture
landing after the rider cancelled opens a full refund for the maker-checker
desk instead of reviving the booking.

HDFC's HTTP API is ``FakeHDFC``; no network, no money. This is NOT a UAT
browser test -- see docs/CAB_HDFC_SANDBOX_TEST_PLAN.md for that.
"""

from __future__ import annotations

import base64
import datetime as dt
from decimal import Decimal

import pytest
import requests
from sqlalchemy import func, select

from app import models_customer as m
from app.services import payment_event_service as events
from app.services import payment_verification_service as verification
from app.services import payments as P
from app.services.payments.base import WebhookVerificationError
from app.services.payments.hdfc_provider import HDFCSmartGatewayProvider
from tests.hdfc_fakes import FakeHDFC, FakeResponse, make_provider, order_doc, webhook_body
from tests.test_admin_cab_api import _booking, _customer, env  # noqa: F401  (env is a fixture)
from tests.test_hdfc_flow import AUTH

TOTAL = Decimal("1050")


@pytest.fixture()
def hdfc(monkeypatch):
    p = make_provider()
    real = P.get_provider_named
    monkeypatch.setattr(P, "get_provider_named",
                        lambda name: p if (name or "").lower() == "hdfc" else real(name))
    return p


def _pending(e, *, status="pending", minutes_ago=10):
    """A cab booking with an open HDFC checkout of Rs 1050, as checkout leaves it."""
    b = _booking(e, status=status, total=TOTAL, paid=None)
    key = f"cab-{b.booking_ref}"
    oid = HDFCSmartGatewayProvider.order_id_for(b.booking_ref, key)
    with e.Session() as s:
        s.add(m.CustomerCabBookingPayment(
            cab_booking_id=b.customer_cab_booking_id, method="gateway", amount=TOTAL, currency="INR",
            status="pending", provider="hdfc", provider_order_id=oid, idempotency_key=key,
            created_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minutes_ago)))
        s.commit()
    return b, oid


def _status(monkeypatch, oid, **kw):
    kw.setdefault("amount", 1050)
    return FakeHDFC(monkeypatch, {f"GET /orders/{oid}": FakeResponse(200, order_doc(oid, **kw))})


def _deliver(e, provider, body, auth=AUTH):
    with e.Session() as s:
        return events.handle(s, provider.name, provider.verify_webhook(body, auth))[0]


def _state(e, b):
    with e.Session() as s:
        bk = s.get(m.CustomerCabBooking, b.customer_cab_booking_id)
        pay = s.scalars(select(m.CustomerCabBookingPayment).where(
            m.CustomerCabBookingPayment.cab_booking_id == b.customer_cab_booking_id)).one()
        # The outbox holds one row per channel (email, sms), unique per
        # (booking_ref, channel): a second confirmation would add rows.
        rows = s.scalars(select(m.CustomerBookingNotification.channel).where(
            m.CustomerBookingNotification.booking_ref == b.booking_ref)).all()
        assert len(rows) == len(set(rows)), rows
        return bk.status, pay.status, len(rows)


def test_verified_webhook_confirms_once_and_duplicates_change_nothing(env, hdfc, monkeypatch):
    b, oid = _pending(env)
    _status(monkeypatch, oid)
    assert _deliver(env, hdfc, webhook_body(oid, event_id="evt_A", amount=1050)) == events.PROCESSED
    assert _deliver(env, hdfc, webhook_body(oid, event_id="evt_A", amount=1050)) == "duplicate"
    _deliver(env, hdfc, webhook_body(oid, event_id="evt_B", amount=1050))       # a replay under a new id
    status, pay, outbox = _state(env, b)
    assert (status, pay) == ("confirmed", "captured")
    assert outbox == 2                                                         # email + sms, once each


def test_a_webhook_with_wrong_credentials_is_refused_before_anything_is_read(env, hdfc, monkeypatch):
    b, oid = _pending(env)
    calls = _status(monkeypatch, oid)
    bad = {"Authorization": "Basic " + base64.b64encode(b"someone:guessed-wrong").decode()}
    with pytest.raises(WebhookVerificationError):
        hdfc.verify_webhook(webhook_body(oid, amount=1050), bad)
    with pytest.raises(WebhookVerificationError):
        hdfc.verify_webhook(webhook_body(oid, amount=1050), {})
    assert _state(env, b)[:2] == ("pending", "pending")
    assert calls.calls == []                                 # HDFC never asked


def test_under_payment_is_refused(env, hdfc, monkeypatch):
    b, oid = _pending(env)
    _status(monkeypatch, oid, amount=1)                      # HDFC says Rs 1 was charged
    _deliver(env, hdfc, webhook_body(oid, amount=1050))      # the webhook body is not believed
    status, pay, outbox = _state(env, b)
    assert status == "pending" and pay != "captured" and outbox == 0


def test_another_orders_document_is_refused(env, hdfc, monkeypatch):
    b, oid = _pending(env)
    FakeHDFC(monkeypatch, {f"GET /orders/{oid}": FakeResponse(200, order_doc("JPSOMEONEELSE00001", amount=1050))})
    _deliver(env, hdfc, webhook_body(oid, amount=1050))
    assert _state(env, b)[:2] != ("confirmed", "captured")


def test_a_failed_payment_is_recorded_and_confirms_nothing(env, hdfc, monkeypatch):
    b, oid = _pending(env)
    _status(monkeypatch, oid, status="AUTHORIZATION_FAILED", bank_error_message="Declined")
    _deliver(env, hdfc, webhook_body(oid, event_name="ORDER_FAILED", status="AUTHORIZATION_FAILED", amount=1050))
    status, pay, outbox = _state(env, b)
    assert (status, pay, outbox) == ("pending", "failed", 0)


def test_success_claimed_while_hdfc_says_pending_confirms_nothing(env, hdfc, monkeypatch):
    b, oid = _pending(env)
    _status(monkeypatch, oid, status="PENDING_VBV")
    assert _deliver(env, hdfc, webhook_body(oid, status="CHARGED", amount=1050)) == events.DEFERRED
    status, pay, outbox = _state(env, b)
    assert status == "pending" and pay != "captured" and outbox == 0


def test_capture_after_the_rider_cancelled_opens_a_full_refund_not_a_revival(env, hdfc, monkeypatch):
    b, oid = _pending(env, status="cancelled")
    _status(monkeypatch, oid)
    _deliver(env, hdfc, webhook_body(oid, event_id="evt_late", amount=1050))
    _deliver(env, hdfc, webhook_body(oid, event_id="evt_late2", amount=1050))  # replay: no second request
    status, pay, outbox = _state(env, b)
    assert status == "cancelled" and pay == "captured" and outbox == 0
    with env.Session() as s:
        reqs = s.scalars(select(m.CustomerCancellationRequest).where(
            m.CustomerCancellationRequest.booking_ref == b.booking_ref)).all()
        assert len(reqs) == 1 and Decimal(str(reqs[0].refund_amount)) == TOTAL
        # the money is only OWED: nothing is refunded until two people act on the desk
        assert s.scalar(select(func.count()).select_from(m.CustomerRefundAttempt)) == 0


def test_the_sweep_settles_a_payment_nothing_announced_and_survives_an_outage(env, hdfc, monkeypatch):
    b, oid = _pending(env, minutes_ago=30)
    FakeHDFC(monkeypatch, {f"GET /orders/{oid}": requests.Timeout("slow")})
    with env.Session() as s:
        assert verification.reconcile_stale_pending(s)["retryable"] == 1
    assert _state(env, b)[:2] == ("pending", "pending")                # slow is never "failed"
    _status(monkeypatch, oid)
    with env.Session() as s:
        assert verification.reconcile_stale_pending(s)["captured"] == 1
    assert _state(env, b) == ("confirmed", "captured", 2)
