"""Flight Product D — Special Fares service (v1, demo-only, fail-closed).

NO real supplier or payment. SQLite in memory. Covers config + server-side
validation, EXPLICIT supplier capability (never inferred from ResultFareType),
category availability, per-passenger eligibility (age rules, isolation,
fail-closed), demo offer derivation (no invented price), quote + revalidation,
the booking snapshot, and demo/live separation. All ages/discounts are test
config values — none is a baked-in business rule.
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models_customer import Base, CustomerBooking, CustomerBookingPassenger, FlightProductConfig
from app.services import flight_products_service as fp
from app.services import special_fares_service as sf
from tests.conftest import _next_id


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[
        FlightProductConfig.__table__, CustomerBooking.__table__, CustomerBookingPassenger.__table__,
    ])
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _config(db, *, enabled=True, categories=None):
    settings = {"categories": categories if categories is not None else {
        "student": {"enabled": True, "min_age": 12, "max_age": 30, "demo_discount_pct": 15},
        "senior": {"enabled": True, "min_age": 60, "demo_discount_pct": 20},
        "corporate": {"enabled": True},
        "promotional": {"enabled": True, "demo_discount_pct": 10},
    }}
    db.add(FlightProductConfig(product_code="special_fares", enabled=enabled, settings=settings))
    db.flush()


def _pax(dob=None):
    return {"date_of_birth": dob}


# ═══ Config + validation (Stage A) ═══════════════════════════════════════════
def test_settings_merge_over_defaults(db):
    _config(db, categories={"senior": {"enabled": True, "min_age": 60, "demo_discount_pct": 20}})
    s = db  # noqa
    merged = sf.settings(db)
    assert set(merged["categories"]) == set(sf.CATEGORIES)
    assert merged["categories"]["senior"]["min_age"] == 60
    assert merged["categories"]["student"]["enabled"] is False     # default kept


def test_validate_config_rejects_unknown_category(db):
    with pytest.raises(sf.SpecialFareError) as e:
        sf.validate_config({"categories": {"armed_forces": {"enabled": True}}})
    assert e.value.code == "unknown_category"


def test_validate_config_rejects_bad_values(db):
    for bad in ({"categories": {"student": {"min_age": 40, "max_age": 20}}},
                {"categories": {"senior": {"demo_discount_pct": 150}}},
                {"categories": {"student": {"min_age": -1}}}):
        with pytest.raises(sf.SpecialFareError):
            sf.validate_config(bad)


def test_validate_config_allows_unset(db):
    sf.validate_config({"categories": {"student": {"enabled": True}}})   # no ages set → fine (unavailable later)


# ═══ Supplier capability (Stage B) — explicit ════════════════════════════════
def test_supplier_capability_is_explicit(db):
    assert sf.supplier_capability("demo")["corporate"] == "unsupported"
    assert sf.supplier_capability("demo")["student"] == "supported"
    assert sf.supplier_capability("tbo") == {c: "unverified" for c in sf.CATEGORIES}
    assert sf.supplier_capability("mystery")["student"] == "unsupported"     # unknown → fail-closed


def test_corporate_unavailable_in_demo(db):
    _config(db)
    st = sf.category_status(db, "corporate")
    assert st["available"] is False and st["reason"] == "supplier_unsupported"


def test_live_categories_unverified_unavailable(db, monkeypatch):
    _config(db)
    monkeypatch.setattr(sf.supplier, "active_provider", lambda: "tbo")
    monkeypatch.setattr(sf.products, "mode", lambda: "live")
    for cat in sf.CATEGORIES:
        st = sf.category_status(db, cat)
        assert st["available"] is False          # nothing live is offered


def test_available_categories_demo(db):
    _config(db)
    avail = {c["category"] for c in sf.available_categories(db)}
    assert avail == {"student", "senior", "promotional"}      # corporate excluded (unsupported in demo)


def test_disabled_product_offers_nothing(db):
    _config(db, enabled=False)
    assert sf.available_categories(db) == []


def test_unconfigured_category_not_available(db):
    _config(db, categories={"senior": {"enabled": True, "demo_discount_pct": 20}})  # no min_age
    st = sf.category_status(db, "senior")
    assert st["available"] is False and st["reason"] == "not_configured"


# ═══ Eligibility (Stage C) ═══════════════════════════════════════════════════
def _dob_for_age(age):
    return (dt.date.today() - dt.timedelta(days=age * 365 + 10)).isoformat()


def test_senior_eligible_by_age(db):
    _config(db)
    r = sf.evaluate_eligibility(db, "senior", _pax(_dob_for_age(65)))
    assert r["eligible"] and r["snapshot"]["rule"] == "min_age"


def test_senior_below_age_rejected(db):
    _config(db)
    r = sf.evaluate_eligibility(db, "senior", _pax(_dob_for_age(55)))
    assert not r["eligible"] and r["reason"].startswith("below_min_age")


def test_student_within_band(db):
    _config(db)
    assert sf.evaluate_eligibility(db, "student", _pax(_dob_for_age(20)))["eligible"]


def test_student_outside_band_rejected(db):
    _config(db)
    assert not sf.evaluate_eligibility(db, "student", _pax(_dob_for_age(40)))["eligible"]


def test_eligibility_requires_dob(db):
    _config(db)
    r = sf.evaluate_eligibility(db, "senior", _pax(None))
    assert not r["eligible"] and r["reason"] == "date_of_birth_required"


def test_per_passenger_isolation(db):
    _config(db)
    senior = sf.evaluate_eligibility(db, "senior", _pax(_dob_for_age(70)))
    young = sf.evaluate_eligibility(db, "senior", _pax(_dob_for_age(30)))
    assert senior["eligible"] and not young["eligible"]      # evaluated independently


def test_corporate_fail_closed(db):
    _config(db)
    r = sf.evaluate_eligibility(db, "corporate", _pax(_dob_for_age(40)))
    assert not r["eligible"]


def test_promotional_no_eligibility_gate(db):
    _config(db)
    r = sf.evaluate_eligibility(db, "promotional", _pax(None))
    assert r["eligible"] and r["snapshot"]["rule"] == "supplier_returned"


def test_eligibility_snapshot_has_no_document(db):
    _config(db)
    snap = sf.evaluate_eligibility(db, "student", _pax(_dob_for_age(20)))["snapshot"]
    text = str(snap).lower()
    assert "passport" not in text and "document" not in text and "id_number" not in text


# ═══ Offer derivation (Stage D) ══════════════════════════════════════════════
def test_demo_offer_floored_discount(db):
    _config(db)
    offer = sf.special_offer(db, "senior", 100000)       # 20% off → 80000
    assert offer["demo"] is True and offer["special_price_minor"] == 80000
    assert offer["discount_minor"] == 20000 and offer["supplier_confirmed"] is False


def test_no_invented_price_when_discount_unset(db):
    _config(db, categories={"senior": {"enabled": True, "min_age": 60}})  # no demo_discount_pct
    assert sf.special_offer(db, "senior", 100000) is None


def test_no_offer_for_unsupported_category(db):
    _config(db)
    assert sf.special_offer(db, "corporate", 100000) is None


def test_live_offer_requires_supplier_confirmation(db, monkeypatch):
    _config(db)
    monkeypatch.setattr(sf.supplier, "active_provider", lambda: "tbo")
    monkeypatch.setattr(sf.products, "mode", lambda: "live")
    # even the capability is unverified → unavailable → no offer, confirmed or not
    assert sf.special_offer(db, "senior", 100000, supplier_confirmed_price_minor=70000) is None


# ═══ Quote + revalidation (Stage E) ══════════════════════════════════════════
def test_quote_eligible(db):
    _config(db)
    q = sf.quote(db, "senior", _pax(_dob_for_age(65)), 100000)
    assert q["special_price_minor"] == 80000 and q["eligibility"]["rule"] == "min_age"


def test_quote_ineligible_raises(db):
    _config(db)
    with pytest.raises(sf.SpecialFareError) as e:
        sf.quote(db, "senior", _pax(_dob_for_age(40)), 100000)
    assert e.value.code == "not_eligible"


def test_revalidate_price_change_blocks(db):
    _config(db)
    q = sf.quote(db, "senior", _pax(_dob_for_age(65)), 100000)   # special 80000
    with pytest.raises(sf.SpecialFareError) as e:
        sf.revalidate(db, q, category="senior", passenger=_pax(_dob_for_age(65)),
                      current_regular_price_minor=120000)        # special now 96000
    assert e.value.code == "fare_revalidation_required"


def test_revalidate_category_change_blocks(db):
    _config(db)
    q = sf.quote(db, "senior", _pax(_dob_for_age(65)), 100000)
    with pytest.raises(sf.SpecialFareError) as e:
        sf.revalidate(db, q, category="student", passenger=_pax(_dob_for_age(20)),
                      current_regular_price_minor=100000)
    assert e.value.code == "category_changed"


def test_revalidate_same_price_ok(db):
    _config(db)
    q = sf.quote(db, "senior", _pax(_dob_for_age(65)), 100000)
    fresh = sf.revalidate(db, q, category="senior", passenger=_pax(_dob_for_age(65)),
                          current_regular_price_minor=100000)
    assert fresh["special_price_minor"] == 80000


# ═══ Booking snapshot (Stage E persistence) ══════════════════════════════════
def _passenger_row(db):
    b = CustomerBooking(customer_booking_id=_next_id(), booking_ref=f"JPB-{_next_id()}",
                        customer_id=_next_id(), product_type="flight", status="confirmed",
                        journey_type="one_way", total_amount=1000, currency="INR")
    db.add(b)
    db.flush()
    p = CustomerBookingPassenger(customer_booking_passenger_id=_next_id(),
                                 customer_booking_id=b.customer_booking_id, passenger_index=0,
                                 traveller_type="adult", first_name="A", last_name="B")
    db.add(p)
    db.flush()
    return p


def test_confirm_snapshot_writes_columns(db):
    _config(db)
    q = sf.quote(db, "senior", _pax(_dob_for_age(65)), 100000)
    p = _passenger_row(db)
    sf.confirm_snapshot(p, category="senior", quote_result=q, mode="demo")
    db.flush()
    assert p.special_fare_category == "senior" and p.special_fare_mode == "demo"
    assert p.special_fare_price_minor == 80000 and p.regular_price_minor == 100000
    assert p.special_fare_eligibility["rule"] == "min_age"
    assert p.special_fare_terms_version == sf.TERMS_VERSION


def test_confirm_snapshot_fail_closed_without_quote(db):
    _config(db)
    p = _passenger_row(db)
    with pytest.raises(sf.SpecialFareError):
        sf.confirm_snapshot(p, category="senior", quote_result={}, mode="demo")


def test_special_fares_is_built_and_default_disabled(db):
    assert "special_fares" in fp.IMPLEMENTED
    cap = fp.capability(db, "special_fares")       # no config row → disabled
    assert cap["built"] is True and cap["available"] is False
