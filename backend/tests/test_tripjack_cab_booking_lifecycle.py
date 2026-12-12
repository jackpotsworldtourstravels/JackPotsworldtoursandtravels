"""TripJack cab vendor-booking state machine (0113, remediation plan Phase 1).

Exercises ``app.services.tripjack_cab_booking_lifecycle`` against a fake
TripJack client (never real HTTP, never the credential-free mock module —
this tests the STATE MACHINE's own decisions, not TripJack's wire shapes,
which ``test_tripjack_cab_supplier.py`` already covers). The three rules the
remediation plan's corrections set down are each their own test:

  1. a timeout/transport failure is NEVER retried automatically;
  2. a vendor price INCREASE never proceeds without a recorded consent note,
     even via the "approve" action, which refuses an empty one;
  3. nothing reaches ``paid`` except through the explicit manual action.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.integrations.tripjack_cab import exceptions as tj_exc
from app.integrations.tripjack_cab import schemas
from app.models_customer import (
    Base,
    Customer,
    CustomerCabBooking,
    CustomerCabTripJackAttempt,
)
from app.services import cab_supplier_service as supplier
from app.services import tripjack_cab_booking_lifecycle as lifecycle
from tests.conftest import _next_id
from tests.test_cab_models import CAB_TABLES


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine, tables=[Customer.__table__, *CAB_TABLES])
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _make_customer(session) -> Customer:
    n = _next_id()
    c = Customer(
        customer_id=n, customer_code=f"CUST{n}", full_name="Cab Rider",
        email=f"rider{n}@example.test", mobile=f"9{n:09d}"[:10],
    )
    session.add(c)
    session.commit()
    return c


@pytest.fixture()
def customer(db):
    return _make_customer(db)


@pytest.fixture()
def customer_row_factory():
    """For tests that open their OWN engine/session (the multi-session and
    multi-thread transaction tests below) — the shared ``customer`` fixture
    is bound to the shared ``db`` fixture's engine, which those tests don't use."""
    return _make_customer


def _booking(db, customer, *, vendor_total_fare=1000, tripjack_booking_status=None, **overrides) -> CustomerCabBooking:
    n = _next_id()
    fare_breakdown = {
        "provider": "tripjack", "vendor_id": 42, "vehicle_type_id": "sedan", "vehicle_category_id": "sedan",
        "quotation_id": f"Q{n}", "quote_child_id": f"C{n}",
        "fare": {"onward_fare": 1000, "backward_fare": 0, "onward_tax": 0, "backward_tax": 0, "total_fare": 1000},
        "journey_info": {"journeyType": "airport_transfer", "tripType": "oneway", "pickupDateTime": "2026-12-20T09:00:00"},
        "route_detail": {"isDomestic": True, "origin": {}, "destination": {}},
    }
    kw = dict(
        booking_ref=f"JPC{n:06d}", customer_id=customer.customer_id, status="confirmed",
        idempotency_key=f"idem{n}", source_supplier="tripjack", trip_type="oneway",
        pickup_name="Airport", pickup_lat=Decimal("28.5"), pickup_lng=Decimal("77.0"),
        drop_name="City Center", drop_lat=Decimal("28.6"), drop_lng=Decimal("77.1"),
        pickup_at=dt.datetime(2026, 12, 20, 9, 0, tzinfo=dt.timezone.utc),
        passengers=1, model_code="tripjack:sedan:sedan", model_name="Sedan", category="sedan", seats=4,
        contact_name="Asha Rao", contact_phone="9876543210", contact_email="asha@example.test",
        base_fare=Decimal("1000.00"), km_charge=Decimal("0.00"), driver_allowance=Decimal("0.00"),
        night_charge=Decimal("0.00"), toll_charge=Decimal("0.00"), airport_fee=Decimal("0.00"),
        subtotal=Decimal("1000.00"), gst_pct=Decimal("0.00"), gst=Decimal("0.00"), discount=Decimal("0.00"),
        total_amount=Decimal("1000.00"), currency="INR", fare_breakdown=fare_breakdown,
        vendor_total_fare=Decimal(str(vendor_total_fare)), agent_markup_amount=Decimal("0.00"),
        tripjack_booking_status=tripjack_booking_status,
    )
    kw.update(overrides)
    b = CustomerCabBooking(**kw)
    db.add(b)
    # Committed, not just flushed: a real booking is already durably committed
    # before any lifecycle function ever touches it, and several lifecycle
    # actions now call db.rollback() on a validation error (releasing a lock
    # promptly) — rolling back an uncommitted INSERT would make the row
    # vanish entirely, which a flush-only fixture would wrongly expose.
    db.commit()
    return b


def _attempts(db, booking, operation=None):
    rows = db.query(CustomerCabTripJackAttempt).filter_by(cab_booking_id=booking.customer_cab_booking_id).all()
    return [r for r in rows if operation is None or r.operation == operation]


class _FakeClient:
    def __init__(self, *, book_result=None, book_exc=None, pay_result=None, pay_exc=None, details_rows=()):
        self.book_result, self.book_exc = book_result, book_exc
        self.pay_result, self.pay_exc = pay_result, pay_exc
        self.details_rows = details_rows
        self.create_booking_calls = 0
        self.create_payment_calls = 0

    def create_booking(self, **kwargs):
        self.create_booking_calls += 1
        if self.book_exc:
            raise self.book_exc
        return self.book_result

    def create_payment(self, **kwargs):
        self.create_payment_calls += 1
        if self.pay_exc:
            raise self.pay_exc
        return self.pay_result

    def get_booking_details(self, booking_id):
        return self.details_rows


def _cab_booking_result(booking_id="TJ1", total_price=1000.0, payment_status="PENDING") -> schemas.CabBooking:
    return schemas.CabBooking(
        booking_id=booking_id, status="CREATED", total_price=total_price, currency="INR",
        payment_status=payment_status, tracking_link=None, ride_status=None, amendment_allowed=False,
        raw={"id": booking_id, "totalPrice": total_price},
    )


def _patch_client(monkeypatch, fake):
    monkeypatch.setattr(supplier, "client", lambda: fake)


# ---------------------------------------------------------------------------
# Rule: the vendor booking id is persisted BEFORE any price check or payment.
# ---------------------------------------------------------------------------
def test_successful_booking_creation_persists_id_then_proceeds_to_payment_pending(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_result=_cab_booking_result(total_price=1000.0))
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)

    assert booking.tripjack_booking_id == "TJ1"
    assert booking.tripjack_booking_status == "payment_pending"
    attempts = _attempts(db, booking, "create_booking")
    assert len(attempts) == 1 and attempts[0].outcome == "success"


def test_duplicate_confirm_never_calls_create_booking_twice(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_result=_cab_booking_result())
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    lifecycle.advance_booking_creation(db, booking)  # already past _CREATABLE — must be a no-op

    assert fake.create_booking_calls == 1


# ---------------------------------------------------------------------------
# Correction 1 — ambiguous outcomes are never retried automatically.
# ---------------------------------------------------------------------------
def test_create_booking_timeout_lands_in_unknown_and_is_never_retried(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_exc=tj_exc.TripJackTimeout("no response"))
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "booking_creation_unknown"
    assert booking.tripjack_booking_id is None

    lifecycle.advance_booking_creation(db, booking)  # must NOT retry
    assert fake.create_booking_calls == 1
    assert booking.tripjack_booking_status == "booking_creation_unknown"


def test_create_booking_transport_error_is_also_ambiguous(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_exc=tj_exc.TripJackTransportError("connection reset"))
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "booking_creation_unknown"


# ---------------------------------------------------------------------------
# Correction 2 — retry classification: permanent vs retryable vs config error.
# ---------------------------------------------------------------------------
def test_permanent_validation_refusal_skips_straight_to_failed_permanent(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_exc=tj_exc.TripJackAPIError("missing field", status=400))
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "failed_permanent"
    assert fake.create_booking_calls == 1  # no retry budget wasted on a permanent failure


def test_retryable_refusal_is_bounded_by_max_retry_attempts(db, customer, monkeypatch):
    monkeypatch.setattr(settings, "tripjack_cab_max_retry_attempts", 2)
    booking = _booking(db, customer)
    fake = _FakeClient(book_exc=tj_exc.TripJackAPIError("internal error", status=500))
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "creation_failed"
    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "creation_failed"
    lifecycle.advance_booking_creation(db, booking)  # cap reached — no third call to TripJack
    assert booking.tripjack_booking_status == "failed_permanent"
    assert fake.create_booking_calls == 2


def test_config_error_raises_without_marking_the_booking_failed(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_exc=tj_exc.TripJackAPIError("invalid api key", status=401))
    _patch_client(monkeypatch, fake)

    with pytest.raises(lifecycle.TripJackSupplierMisconfigured):
        lifecycle.advance_booking_creation(db, booking)
    # Our credential, not this booking's problem — it must stay exactly as it was.
    assert booking.tripjack_booking_status is None


def test_not_configured_is_also_a_config_error(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_exc=tj_exc.TripJackNotConfigured("no apiKey"))
    _patch_client(monkeypatch, fake)

    with pytest.raises(lifecycle.TripJackSupplierMisconfigured):
        lifecycle.advance_booking_creation(db, booking)


def test_supplier_disabled_raises_before_any_attempt_is_logged(db, customer, monkeypatch):
    booking = _booking(db, customer)

    def _raise():
        raise supplier.CabSupplierError("TripJack is off")
    monkeypatch.setattr(supplier, "client", _raise)

    with pytest.raises(supplier.CabSupplierError):
        lifecycle.advance_booking_creation(db, booking)
    assert _attempts(db, booking) == []


# ---------------------------------------------------------------------------
# Correction 1 (price direction) — a price increase blocks payment outright.
# ---------------------------------------------------------------------------
def test_price_increase_blocks_payment_pending_consent(db, customer, monkeypatch):
    booking = _booking(db, customer, vendor_total_fare=1000)
    fake = _FakeClient(book_result=_cab_booking_result(total_price=1200.0))
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "price_increase_pending_consent"

    lifecycle.advance_payment(db, booking)  # must be a no-op — not in _PAYABLE
    assert booking.tripjack_booking_status == "price_increase_pending_consent"
    assert fake.create_payment_calls == 0


def test_approve_price_increase_refuses_an_empty_consent_note(db, customer, monkeypatch):
    booking = _booking(db, customer, vendor_total_fare=1000)
    fake = _FakeClient(book_result=_cab_booking_result(total_price=1200.0))
    _patch_client(monkeypatch, fake)
    lifecycle.advance_booking_creation(db, booking)

    with pytest.raises(ValueError):
        lifecycle.approve_price_increase_with_consent(db, booking, admin_name="ops", consent_note="   ")
    assert booking.tripjack_booking_status == "price_increase_pending_consent"


def test_approve_price_increase_with_consent_unblocks_payment(db, customer, monkeypatch):
    booking = _booking(db, customer, vendor_total_fare=1000)
    fake = _FakeClient(book_result=_cab_booking_result(total_price=1200.0))
    _patch_client(monkeypatch, fake)
    lifecycle.advance_booking_creation(db, booking)

    lifecycle.approve_price_increase_with_consent(
        db, booking, admin_name="ops", consent_note="Customer agreed to pay the extra Rs 200 by phone.",
    )
    assert booking.tripjack_booking_status == "payment_pending"


def test_price_decrease_or_match_proceeds_automatically_without_consent(db, customer, monkeypatch):
    booking = _booking(db, customer, vendor_total_fare=1000)
    fake = _FakeClient(book_result=_cab_booking_result(total_price=900.0))  # cheaper — never costs more
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "payment_pending"


def test_abandon_booking_gives_up_without_touching_customer_status(db, customer, monkeypatch):
    booking = _booking(db, customer, vendor_total_fare=1000)
    fake = _FakeClient(book_result=_cab_booking_result(total_price=5000.0))
    _patch_client(monkeypatch, fake)
    lifecycle.advance_booking_creation(db, booking)

    lifecycle.abandon_booking(db, booking, admin_name="ops", reason="Customer declined the higher price.")
    assert booking.tripjack_booking_status == "failed_permanent"
    assert booking.status == "confirmed"  # the customer's own booking status is untouched (Phase 3 territory)


# ---------------------------------------------------------------------------
# Correction 1 — manual reconciliation of an ambiguous outcome.
# ---------------------------------------------------------------------------
def test_clear_to_retry_lets_the_normal_path_try_again(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_exc=tj_exc.TripJackTimeout("no response"))
    _patch_client(monkeypatch, fake)
    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "booking_creation_unknown"

    lifecycle.clear_to_retry(db, booking, admin_name="ops", note="TripJack support confirmed nothing was created.")
    assert booking.tripjack_booking_status == "not_started"

    fake.book_exc = None
    fake.book_result = _cab_booking_result()
    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "payment_pending"


def test_attach_known_vendor_id_recovers_from_an_unknown_outcome(db, customer, monkeypatch):
    booking = _booking(db, customer, vendor_total_fare=1000)
    fake = _FakeClient(
        book_exc=tj_exc.TripJackTimeout("no response"),
        details_rows=({"status": "CREATED", "totalPrice": 1000, "currency": "INR", "paymentStatus": "PENDING"},),
    )
    _patch_client(monkeypatch, fake)
    lifecycle.advance_booking_creation(db, booking)
    assert booking.tripjack_booking_status == "booking_creation_unknown"

    lifecycle.attach_known_vendor_id(
        db, booking, vendor_booking_id="TJ-RECOVERED", admin_name="ops",
        note="TripJack support confirmed this booking exists.",
    )
    assert booking.tripjack_booking_id == "TJ-RECOVERED"
    assert booking.tripjack_booking_status == "payment_pending"  # price matched


def test_clear_to_retry_refuses_a_booking_that_is_not_ambiguous(db, customer, monkeypatch):
    booking = _booking(db, customer, tripjack_booking_status="payment_pending")
    with pytest.raises(ValueError):
        lifecycle.clear_to_retry(db, booking, admin_name="ops", note="x")


# ---------------------------------------------------------------------------
# Correction 3 — nothing reaches "paid" except through the manual action.
# ---------------------------------------------------------------------------
def test_successful_payment_stops_at_manual_verification_not_paid(db, customer, monkeypatch):
    booking = _booking(db, customer, tripjack_booking_status="payment_pending", tripjack_booking_id="TJ1")
    fake = _FakeClient(pay_result={"raw": "undocumented shape"})
    _patch_client(monkeypatch, fake)

    lifecycle.advance_payment(db, booking)
    assert booking.tripjack_booking_status == "payment_awaiting_manual_verification"
    assert float(booking.tripjack_payment_amount) == 1000.0


def test_mark_paid_confirmed_requires_a_note_and_is_the_only_way_to_reach_paid(db, customer):
    booking = _booking(
        db, customer, tripjack_booking_status="payment_awaiting_manual_verification", tripjack_booking_id="TJ1",
    )
    with pytest.raises(ValueError):
        lifecycle.mark_paid_confirmed(db, booking, admin_name="ops", note="  ")
    assert booking.tripjack_booking_status == "payment_awaiting_manual_verification"

    lifecycle.mark_paid_confirmed(db, booking, admin_name="ops", note="Confirmed paid via TripJack support call.")
    assert booking.tripjack_booking_status == "paid"
    assert booking.tripjack_payment_verified_by == "ops"
    assert booking.tripjack_payment_verified_at is not None


def test_payment_timeout_lands_in_unknown_and_check_status_never_retries_blindly(db, customer, monkeypatch):
    booking = _booking(db, customer, tripjack_booking_status="payment_pending", tripjack_booking_id="TJ1")
    fake = _FakeClient(
        pay_exc=tj_exc.TripJackTimeout("no response"),
        details_rows=({"status": "CREATED", "paymentStatus": "PENDING"},),
    )
    _patch_client(monkeypatch, fake)

    lifecycle.advance_payment(db, booking)
    assert booking.tripjack_booking_status == "payment_unknown"
    assert fake.create_payment_calls == 1

    row = lifecycle.check_payment_status_only(db, booking)  # read-only — never a blind retry
    assert row["paymentStatus"] == "PENDING"
    assert fake.create_payment_calls == 1  # unchanged — this is a GET, not a second payment attempt
    assert booking.tripjack_booking_status == "payment_unknown"  # unchanged by a read


def test_payment_retry_cap_marks_failed_permanent(db, customer, monkeypatch):
    monkeypatch.setattr(settings, "tripjack_cab_max_retry_attempts", 1)
    booking = _booking(db, customer, tripjack_booking_status="payment_pending", tripjack_booking_id="TJ1")
    fake = _FakeClient(pay_exc=tj_exc.TripJackAPIError("internal error", status=500))
    _patch_client(monkeypatch, fake)

    lifecycle.advance_payment(db, booking)
    assert booking.tripjack_booking_status == "payment_failed"
    lifecycle.advance_payment(db, booking)  # cap already reached — no second call
    assert booking.tripjack_booking_status == "failed_permanent"
    assert fake.create_payment_calls == 1


# ---------------------------------------------------------------------------
# Correction 5 — redaction. The apiKey never appears here at all (it is a
# header, never part of any body passed to these functions).
# ---------------------------------------------------------------------------
def test_redact_masks_passenger_identifying_fields():
    out = lifecycle._redact({
        "firstName": "Asha", "lastName": "Rao", "email": "asha.rao@example.test", "phone": "9876543210",
    })
    assert out["firstName"] == "A***"
    assert out["lastName"] == "R***"
    assert out["email"] == "***@example.test"
    assert out["phone"].endswith("3210") and "9876" not in out["phone"]


def test_create_booking_attempt_row_never_stores_raw_passenger_contact(db, customer, monkeypatch):
    booking = _booking(db, customer)
    fake = _FakeClient(book_result=_cab_booking_result())
    _patch_client(monkeypatch, fake)

    lifecycle.advance_booking_creation(db, booking)
    attempt = _attempts(db, booking, "create_booking")[0]
    passenger = attempt.request_json["passengerDetail"]
    assert passenger["phone"] != booking.contact_phone
    assert passenger["email"] != booking.contact_email


# ---------------------------------------------------------------------------
# Startup / crash recovery — lease expiry. Every one of the five crash
# points the remediation plan named (right after the claim commits, during
# the HTTP call, after a success response but before the id is saved, during
# payment, after a payment response but before it is saved) leaves the SAME
# signature: status stuck at "creating"/"paying" with a lease that will
# eventually expire. These tests simulate that signature directly rather
# than actually crashing a process, since the signature — not the crash
# mechanism — is what reconciliation acts on.
# ---------------------------------------------------------------------------
def _simulate_interrupted_claim(db, booking, *, operation, claiming_state, expired):
    """Writes exactly what ``_claim`` would have committed, then crashed
    right after — a lease token on both the booking and its attempt row,
    with the attempt left at ``outcome='started'``."""
    lease_token = "lease-" + str(booking.customer_cab_booking_id)
    booking.tripjack_booking_status = claiming_state
    booking.tripjack_lease_token = lease_token
    booking.tripjack_lease_expires_at = (
        dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1) if expired
        else dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=10)
    )
    attempt = CustomerCabTripJackAttempt(
        cab_booking_id=booking.customer_cab_booking_id, operation=operation,
        attempt_number=1, outcome="started", lease_token=lease_token,
    )
    db.add(attempt)
    db.commit()
    return attempt


def test_reconcile_expired_leases_flags_an_interrupted_create_booking(db, customer):
    booking = _booking(db, customer, tripjack_booking_status="not_started")
    attempt = _simulate_interrupted_claim(db, booking, operation="create_booking", claiming_state="creating", expired=True)

    tally = lifecycle.reconcile_expired_leases(db)
    assert tally["seen"] == 1 and tally["flagged"] == 1
    db.refresh(attempt)
    assert attempt.outcome == "unknown"
    assert attempt.finished_at is not None
    db.refresh(booking)
    assert booking.tripjack_booking_status == "booking_creation_unknown"
    assert booking.tripjack_lease_token is None
    assert booking.tripjack_lease_expires_at is None


def test_reconcile_expired_leases_flags_an_interrupted_payment(db, customer):
    booking = _booking(
        db, customer, tripjack_booking_status="payment_pending", tripjack_booking_id="TJ1",
    )
    _simulate_interrupted_claim(db, booking, operation="create_payment", claiming_state="paying", expired=True)

    tally = lifecycle.reconcile_expired_leases(db)
    assert tally["flagged"] == 1
    db.refresh(booking)
    assert booking.tripjack_booking_status == "payment_unknown"


def test_reconcile_expired_leases_ignores_a_lease_still_within_its_window(db, customer):
    booking = _booking(db, customer, tripjack_booking_status="not_started")
    _simulate_interrupted_claim(db, booking, operation="create_booking", claiming_state="creating", expired=False)

    tally = lifecycle.reconcile_expired_leases(db)
    assert tally["seen"] == 0
    db.refresh(booking)
    assert booking.tripjack_booking_status == "creating"  # still legitimately in flight, as far as we can tell


def test_an_expired_lease_never_authorizes_a_duplicate_booking_attempt(db, customer, monkeypatch):
    """Requirement 4's last bullet: an expired lease must never be silently
    treated as "free to retry" while the original outcome is unknown — it
    must go through the SAME ambiguous path as a real timeout, not straight
    back to a claimable state."""
    booking = _booking(db, customer, tripjack_booking_status="not_started")
    _simulate_interrupted_claim(db, booking, operation="create_booking", claiming_state="creating", expired=True)

    lifecycle.reconcile_expired_leases(db)
    db.refresh(booking)
    assert booking.tripjack_booking_status == "booking_creation_unknown"

    # A naive automatic retry must still be refused — only a human (via
    # clear_to_retry, after confirming with TripJack) may unblock it.
    fake = _FakeClient(book_result=_cab_booking_result())
    _patch_client(monkeypatch, fake)
    lifecycle.advance_booking_creation(db, booking)
    assert fake.create_booking_calls == 0
    db.refresh(booking)
    assert booking.tripjack_booking_status == "booking_creation_unknown"


# ---------------------------------------------------------------------------
# Transaction architecture — the critical fix from the code review: a
# committed claim must survive even if whatever comes after it is rolled
# back, and two workers racing the same booking must not both claim it.
# ---------------------------------------------------------------------------
def test_committed_attempt_survives_rollback_of_a_later_transaction(tmp_path, customer_row_factory):
    """Two SEPARATE sessions against the same on-disk SQLite database — the
    closest a single-process test gets to proving transaction 1's commit is
    durable independent of whatever transaction 2 does. Session A claims
    (commits); session B then deliberately writes garbage and rolls back;
    session A's claim must still be there, read back by a THIRD session."""
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    db_path = tmp_path / "lease_durability.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine, tables=[Customer.__table__, *CAB_TABLES])
    Session = sessionmaker(bind=engine)

    session_a = Session()
    customer = customer_row_factory(session_a)
    booking = _booking(session_a, customer)
    booking_id = booking.customer_cab_booking_id
    attempt_id, lease_token = lifecycle._claim(
        session_a, booking_id, "create_booking", from_states=lifecycle._CREATABLE,
        claiming_state="creating", request={"redacted": True},
    )
    session_a.close()

    session_b = Session()
    row = session_b.get(CustomerCabBooking, booking_id)
    row.tripjack_admin_note = "this write must NOT survive"
    session_b.rollback()  # deliberately discarded
    session_b.close()

    session_c = Session()
    reloaded = session_c.get(CustomerCabBooking, booking_id)
    assert reloaded.tripjack_booking_status == "creating"
    assert reloaded.tripjack_lease_token == lease_token
    assert reloaded.tripjack_admin_note != "this write must NOT survive"
    attempt = session_c.get(CustomerCabTripJackAttempt, attempt_id)
    assert attempt is not None and attempt.outcome == "started"
    session_c.close()
    engine.dispose()


def test_two_concurrent_workers_cannot_both_claim_the_same_booking(tmp_path, customer_row_factory):
    """Real OS threads, each with its OWN connection to a shared on-disk
    SQLite database, racing ``_claim`` on the SAME booking. The atomicity of
    a single conditional ``UPDATE ... WHERE <eligible>`` is a database
    guarantee independent of any particular backend's locking model — this
    is the same guarantee Postgres gives under ``READ COMMITTED``, just
    exercised here against SQLite's own serialization instead."""
    import threading

    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    db_path = tmp_path / "claim_race.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"timeout": 5})

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine, tables=[Customer.__table__, *CAB_TABLES])
    Session = sessionmaker(bind=engine)

    setup = Session()
    customer = customer_row_factory(setup)
    booking = _booking(setup, customer)
    booking_id = booking.customer_cab_booking_id
    setup.close()

    results: list[tuple[int, str] | Exception] = []
    barrier = threading.Barrier(2)

    def _worker():
        session = Session()
        try:
            barrier.wait(timeout=5)
            outcome = lifecycle._claim(
                session, booking_id, "create_booking", from_states=lifecycle._CREATABLE,
                claiming_state="creating", request={"redacted": True},
            )
            results.append(outcome)
        except lifecycle.OperationAlreadyClaimed as exc:
            results.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=_worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    successes = [r for r in results if not isinstance(r, Exception)]
    failures = [r for r in results if isinstance(r, Exception)]
    assert len(successes) == 1, f"exactly one claim must win, got {len(successes)}: {results}"
    assert len(failures) == 1

    verify = Session()
    final = verify.get(CustomerCabBooking, booking_id)
    assert final.tripjack_booking_status == "creating"
    attempts = verify.query(CustomerCabTripJackAttempt).filter_by(cab_booking_id=booking_id).all()
    assert len(attempts) == 1  # only the winning claim ever logged an attempt
    verify.close()
    engine.dispose()


# ---------------------------------------------------------------------------
# DB-failure-after-supplier-success must stay loud and recoverable, not silent.
# ---------------------------------------------------------------------------
def test_commit_failure_after_supplier_success_is_logged_critically_and_reraised(db, customer, monkeypatch, caplog):
    import logging as _logging

    booking = _booking(db, customer)
    fake = _FakeClient(book_result=_cab_booking_result())
    _patch_client(monkeypatch, fake)

    real_commit = db.commit
    calls = {"n": 0}

    def _flaky_commit():
        calls["n"] += 1
        if calls["n"] == 2:  # let the claim's own commit through; fail the result commit
            raise RuntimeError("connection lost")
        return real_commit()

    monkeypatch.setattr(db, "commit", _flaky_commit)
    with caplog.at_level(_logging.CRITICAL):
        with pytest.raises(RuntimeError):
            lifecycle.advance_booking_creation(db, booking)
    assert any("COMMITTING that result FAILED" in r.message for r in caplog.records)
