"""Unit tests for ``app.services.geo_distance.haversine_km`` (H3)."""
from __future__ import annotations

from app.services.geo_distance import haversine_km


def test_same_point_is_zero():
    assert haversine_km(17.4126, 78.4448, 17.4126, 78.4448) == 0.0


def test_symmetry():
    a = haversine_km(17.2403, 78.4294, 13.1979, 77.7063)
    b = haversine_km(13.1979, 77.7063, 17.2403, 78.4294)
    assert abs(a - b) < 1e-9


def test_hyderabad_to_bengaluru_airport_distance():
    # HYD (Shamshabad) to BLR (Devanahalli): ~455 km great-circle.
    d = haversine_km(17.2403, 78.4294, 13.1979, 77.7063)
    assert 440 < d < 470, d


def test_one_degree_of_latitude_is_about_111km():
    d = haversine_km(0.0, 0.0, 1.0, 0.0)
    assert 110 < d < 112, d
