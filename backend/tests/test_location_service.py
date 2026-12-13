"""Ahmedabad geofencing tests. No network calls."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import mapping, polygon

from services import location_service

# Known points inside / outside the dissolved AMC ward union used in production data.
INSIDE = (23.0225, 72.5714)  # central Ahmedabad
OUTSIDE = (22.3072, 73.1812)  # Vadodara
VATVA = (22.9752916, 72.6430213)
KATHWADA = (23.0374531, 72.6866802)  # industrial estate outside the ward union


@pytest.fixture(autouse=True)
def fresh_boundary():
    location_service.reset_cache()
    yield
    location_service.reset_cache()


def test_production_boundary_loads_and_covers_ahmedabad() -> None:
    assert location_service.boundary_ready()
    assert location_service.coverage_status(*INSIDE) == "inside_supported_region"
    assert location_service.coverage_status(*VATVA) == "inside_supported_region"
    assert location_service.coverage_status(*OUTSIDE) == "outside_supported_region"
    assert location_service.coverage_status(*KATHWADA) == "outside_supported_region"
    assert "Data{Meet}" in location_service.boundary_meta()["attribution"]


def test_boundary_edge_point_is_inside(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    square = polygon.Polygon([(72.5, 23.0), (72.6, 23.0), (72.6, 23.1), (72.5, 23.1)])
    path = tmp_path / "boundary.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {"region": "Ahmedabad"}, "geometry": mapping(square)}), encoding="utf-8")
    monkeypatch.setattr(location_service, "BOUNDARY_PATH", path)
    location_service.reset_cache()
    assert location_service.coverage_status(23.0, 72.5) == "inside_supported_region"
    assert location_service.coverage_status(23.05, 72.55) == "inside_supported_region"
    assert location_service.coverage_status(23.2, 72.55) == "outside_supported_region"


def test_multipolygon_and_hole(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    outer = [(72.5, 23.0), (72.7, 23.0), (72.7, 23.2), (72.5, 23.2), (72.5, 23.0)]
    hole = [(72.55, 23.05), (72.65, 23.05), (72.65, 23.15), (72.55, 23.15), (72.55, 23.05)]
    path = tmp_path / "boundary.geojson"
    path.write_text(
        json.dumps({"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [outer, hole]}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(location_service, "BOUNDARY_PATH", path)
    location_service.reset_cache()
    assert location_service.coverage_status(23.02, 72.52) == "inside_supported_region"
    assert location_service.coverage_status(23.10, 72.60) == "outside_supported_region"


@pytest.mark.parametrize("lat,lng", [(91.0, 72.5), (23.0, 200.0), (float("nan"), 72.5), (23.0, float("inf"))])
def test_invalid_coordinates(lat: float, lng: float) -> None:
    assert location_service.coverage_status(lat, lng) == "invalid_coordinates"


def test_reversed_lat_lng_is_outside_ahmedabad() -> None:
    # longitude, latitude mistakenly swapped would land far from Ahmedabad.
    assert location_service.coverage_status(72.5714, 23.0225) == "outside_supported_region"


def test_poor_accuracy_near_edge_is_uncertain(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    square = polygon.Polygon([(72.5, 23.0), (72.6, 23.0), (72.6, 23.1), (72.5, 23.1)])
    path = tmp_path / "boundary.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": mapping(square)}), encoding="utf-8")
    monkeypatch.setattr(location_service, "BOUNDARY_PATH", path)
    location_service.reset_cache()
    assert location_service.coverage_status(23.001, 72.55, accuracy_m=5000) == "location_uncertain"
    assert location_service.coverage_status(23.05, 72.55, accuracy_m=50) == "inside_supported_region"
    assert location_service.coverage_status(23.05, 72.55, accuracy_m=20000) == "location_uncertain"


def test_missing_boundary_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(location_service, "BOUNDARY_PATH", tmp_path / "missing.geojson")
    location_service.reset_cache()
    assert location_service.coverage_status(*INSIDE) == "boundary_unavailable"
