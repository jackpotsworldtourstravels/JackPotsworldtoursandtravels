"""Tests for Curated For You recommendation logic (Feature 4).

``curate()`` is pure — it reads plain attributes and returns collection dicts — so
it is tested directly against lightweight fakes, no database. The live endpoint and
serialisation are exercised end-to-end in browser verification against a disposable
PostgreSQL (CustomerHotel uses ARRAY columns SQLite cannot create, the same reason
the experiences/videos service tests gate their DB paths on PostgreSQL).
"""
from __future__ import annotations

from types import SimpleNamespace

from app.services import customer_hotel_curated_service as curated


def H(hid, name, city, stars, rating, price, *, amenities=(), highlights=(),
      location="", property_type=None):
    return SimpleNamespace(
        customer_hotel_id=hid, name=name, city=city, star_rating=stars,
        guest_rating=rating, price_per_night=price, amenities=list(amenities),
        highlights=list(highlights), location=location, property_type=property_type,
    )


def _catalogue():
    """A fake catalogue that mirrors the shape of the real seed after Feature 4."""
    return [
        H(1, "Taj Palace", "Hyderabad", 5, 4.6, 12500, amenities=["Pool", "Spa"]),
        H(4, "Radisson", "Hyderabad", 4, 4.1, 6400, amenities=["Breakfast", "Parking"]),
        H(6, "Novotel Bengaluru", "Bengaluru", 4, 4.2, 7300, amenities=["Gym"]),
        H(7, "Sea Breeze Resort", "Goa", 5, 4.6, 14000, amenities=["Beachfront", "Pool"],
          highlights=["Sea-view rooms"], property_type="Resort"),
        H(8, "Coral Sands Beachfront", "Goa", 4, 4.3, 8800, amenities=["Beachfront", "Family rooms"],
          highlights=["Kids pool"], property_type="Resort"),
        H(10, "Hillcrest Retreat Munnar", "Munnar", 4, 4.4, 6800,
          highlights=["Weekend getaway"], property_type="Homestay"),
        H(11, "FamilyStay Suites Jaipur", "Jaipur", 4, 4.2, 5200,
          highlights=["Family-friendly", "Kids play area"], property_type="Apartment"),
        H(12, "Budget Inn Express Pune", "Pune", 3, 3.9, 2400, highlights=["Budget-friendly"],
          property_type="Hotel"),
        H(13, "Lakeside Weekend Villas", "Lonavala", 4, 4.3, 7200,
          highlights=["Weekend getaway"], property_type="Villa"),
    ]


def _by_key(collections):
    return {c["key"]: c for c in collections}


def test_each_returned_collection_has_logic_and_hotels():
    cols = curated.curate(_catalogue())
    assert cols, "expected at least one collection"
    for c in cols:
        assert c["logic"].strip(), f"{c['key']} must explain its demo logic"
        assert c["label"] and c["description"]
        assert c["hotels"], "empty collections must be omitted"


def test_beachfront_matches_only_beach_properties():
    cols = _by_key(curated.curate(_catalogue()))
    ids = {h.customer_hotel_id for h in cols["beachfront"]["hotels"]}
    assert ids == {7, 8}  # the two Goa beachfront resorts, nothing landlocked


def test_luxury_matches_five_star_or_top_price_band():
    cols = _by_key(curated.curate(_catalogue()))
    ids = {h.customer_hotel_id for h in cols["luxury"]["hotels"]}
    assert 1 in ids and 7 in ids          # 5-star
    assert 12 not in ids and 11 not in ids  # budget/mid never luxury


def test_family_matches_family_signals():
    cols = _by_key(curated.curate(_catalogue()))
    ids = {h.customer_hotel_id for h in cols["family"]["hotels"]}
    assert {8, 11} <= ids                 # kids pool / family-friendly
    assert 1 not in ids                   # a plain city hotel is not family-tagged


def test_weekend_matches_getaway_or_villa_homestay():
    cols = _by_key(curated.curate(_catalogue()))
    ids = {h.customer_hotel_id for h in cols["weekend"]["hotels"]}
    assert {10, 13} <= ids                # homestay + villa, both weekend-tagged


def test_budget_matches_low_price_or_low_stars():
    cols = _by_key(curated.curate(_catalogue()))
    ids = {h.customer_hotel_id for h in cols["budget"]["hotels"]}
    assert 12 in ids                      # cheapest + 3-star
    assert 7 not in ids                   # the priciest is never budget


def test_popular_destinations_leads_with_busiest_cities():
    cols = _by_key(curated.curate(_catalogue()))
    pop = cols["popular"]["hotels"]
    assert pop, "popular destinations should not be empty"
    # Hyderabad (2 rows) and Goa (2 rows) are the busiest; their top-rated lead.
    cities = {h.city for h in pop}
    assert "Hyderabad" in cities and "Goa" in cities


def test_themed_collections_ordered_by_rating_desc():
    # The themed collections lead with the strongest match. "popular" is excluded:
    # it is grouped by destination (top cities first), then by rating within a city.
    cols = _by_key(curated.curate(_catalogue()))
    for key, c in cols.items():
        if key == "popular":
            continue
        ratings = [float(h.guest_rating) for h in c["hotels"]]
        assert ratings == sorted(ratings, reverse=True)


def test_empty_catalogue_yields_no_collections():
    assert curated.curate([]) == []
