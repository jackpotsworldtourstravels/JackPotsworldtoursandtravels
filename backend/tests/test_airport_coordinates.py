"""Tests for ``app.services.airport_coordinates.nearest_airport`` (H3.3), and a
sanity check that migration 0120's seeded hotel coordinates resolve to the airport
each property's neighbourhood actually sits by.
"""
from __future__ import annotations

import importlib.util
import os

from app.services import airport_coordinates as ac


def test_banjara_hills_nearest_is_hyderabad():
    near = ac.nearest_airport(17.4126, 78.4448)   # Banjara Hills centroid
    assert near is not None
    assert near["code"] == "HYD"
    assert 10 <= near["distanceKm"] <= 30, near


def test_outer_ring_road_nearest_is_bengaluru():
    near = ac.nearest_airport(12.9560, 77.7010)   # ORR Bengaluru centroid
    assert near is not None
    assert near["code"] == "BLR"
    assert near["distanceKm"] < 45, near


def test_no_coordinates_returns_none():
    assert ac.nearest_airport(None, None) is None
    assert ac.nearest_airport(17.4, None) is None


def test_point_far_from_every_sold_airport_returns_none():
    # Deep in the South Atlantic — no sold airport within max_km.
    assert ac.nearest_airport(-40.0, -30.0) is None


def test_max_km_guard_excludes_a_distant_airport():
    # Banjara Hills is ~19 km from HYD; a 5 km ceiling must reject even that.
    assert ac.nearest_airport(17.4126, 78.4448, max_km=5.0) is None


def _load_seed():
    path = os.path.join(os.path.dirname(__file__), "..", "alembic", "versions",
                        "0120_hotel_seed_coordinates.py")
    spec = importlib.util.spec_from_file_location("mig0120", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._SEED


def test_seeded_hotel_coordinates_are_sane_and_resolve_correctly():
    seed = _load_seed()
    assert len(seed) == 6
    expected_airport = {"Hyderabad": "HYD", "Bengaluru": "BLR"}
    for _id, name, city, cc, lat, lng in seed:
        # Inside India's bounding box — never 0,0 or a transposed pair.
        assert 6.0 <= lat <= 37.0, (name, lat)
        assert 68.0 <= lng <= 98.0, (name, lng)
        assert cc == "IN"
        near = ac.nearest_airport(lat, lng)
        assert near is not None, name
        assert near["code"] == expected_airport[city], (name, near)
