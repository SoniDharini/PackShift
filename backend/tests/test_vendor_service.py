"""Local Ahmedabad vendor recommendation tests. No Google or network calls."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import mapping, polygon

from services import location_service, vendor_service

INSIDE = {"latitude": 23.0225, "longitude": 72.5714, "accuracy_m": 50}
OUTSIDE = {"latitude": 22.3072, "longitude": 73.1812, "accuracy_m": 50}


def synth(
    vendor_id: str,
    name: str,
    lat: float,
    lng: float,
    materials: list[str],
    *,
    packaging_types: list[str] | None = None,
    capability_status: str = "confirmed",
    active: bool = True,
) -> dict[str, Any]:
    return {
        "id": vendor_id,
        "name": name,
        "address": f"{name} Road, Ahmedabad",
        "industrial_area": "Test",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "pin": "380001",
        "latitude": lat,
        "longitude": lng,
        "coordinate_source": "test",
        "coordinate_status": "approximate",
        "materials": materials,
        "packaging_types": packaging_types or ["rsc_box"],
        "capabilities": ["corrugated_box_manufacturing"],
        "phone": "07900000000",
        "email": None,
        "website": "https://example.com",
        "active": active,
        "capability_status": capability_status,
    }


@pytest.fixture(autouse=True)
def isolate_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    square = polygon.Polygon([(72.50, 22.95), (72.70, 22.95), (72.70, 23.15), (72.50, 23.15)])
    boundary = tmp_path / "boundary.geojson"
    boundary.write_text(json.dumps({"type": "Feature", "properties": {"region": "Ahmedabad", "source": "test"}, "geometry": mapping(square)}), encoding="utf-8")
    vendors = tmp_path / "vendors.json"
    vendors.write_text(
        json.dumps(
            {
                "vendors": [
                    synth("near-confirmed", "Near Confirmed Boxes", 23.03, 72.58, ["corrugated_cardboard"]),
                    synth("far-confirmed", "Far Confirmed Boxes", 23.12, 72.68, ["corrugated_cardboard"]),
                    synth("near-potential", "Near Potential Pack", 23.025, 72.575, ["corrugated_cardboard"], capability_status="potential"),
                    synth("plastic-only", "Plastic Only Pack", 23.04, 72.56, ["plastic_packaging"]),
                    synth("recycled", "Recycled Board Works", 23.05, 72.60, ["corrugated_cardboard", "recycled_corrugated_board"]),
                    synth("inactive", "Closed Cartons", 23.03, 72.57, ["corrugated_cardboard"], active=False),
                    synth("outside", "Outside Town Pack", 22.30, 73.18, ["corrugated_cardboard"]),
                    synth("no-coords", "No Pin Boxes", 23.03, 72.57, ["corrugated_cardboard"]),
                ]
            }
        ),
        encoding="utf-8",
    )
    # Force missing coordinates on one record after write.
    payload = json.loads(vendors.read_text(encoding="utf-8"))
    for item in payload["vendors"]:
        if item["id"] == "no-coords":
            item["latitude"] = None
            item["longitude"] = None
            item["coordinate_status"] = "missing"
    vendors.write_text(json.dumps(payload), encoding="utf-8")

    monkeypatch.setattr(location_service, "BOUNDARY_PATH", boundary)
    monkeypatch.setattr(vendor_service, "VENDORS_PATH", vendors)
    location_service.reset_cache()
    vendor_service.reset_cache()
    yield
    location_service.reset_cache()
    vendor_service.reset_cache()


def search(client, **body: Any):
    payload = {**INSIDE, "material": "Standard corrugated board", "packaging_type": "Regular slotted carton", **body}
    response = client.post("/api/vendors/search", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_haversine_zero_and_reference() -> None:
    assert vendor_service.haversine_distance(23.0, 72.5, 23.0, 72.5) == 0.0
    # Ahmedabad to Vadodara is roughly 100 km straight-line.
    assert 95 < vendor_service.haversine_distance(23.0225, 72.5714, 22.3072, 73.1812) < 110


def test_material_normalization() -> None:
    assert vendor_service.normalize_material("Corrugated cardboard") == "corrugated_cardboard"
    assert vendor_service.normalize_material("Recycled-content corrugated board") == "recycled_corrugated_board"
    assert vendor_service.normalize_material("Bagasse") is None


def test_corrugated_request_ranks_confirmed_before_potential_then_by_distance(client) -> None:
    body = search(client)
    assert body["status"] == "success"
    assert body["coverage"]["status"] == "inside_supported_region"
    assert body["distance_type"] == "approximate_straight_line"
    names = [item["name"] for item in body["vendors"]]
    assert names[0] == "Near Confirmed Boxes"
    assert "Far Confirmed Boxes" in names
    assert names.index("Near Confirmed Boxes") < names.index("Far Confirmed Boxes")
    assert names.index("Near Confirmed Boxes") < names.index("Near Potential Pack")
    assert "Plastic Only Pack" not in names
    assert "Closed Cartons" not in names
    assert "Outside Town Pack" not in names
    assert body["result_count"] <= 5
    assert body["elapsed_ms"] < 1000
    first = body["vendors"][0]
    assert first["compatibility"] == "confirmed"
    assert first["directions_url"].startswith("https://www.google.com/maps/dir/?")
    assert "api=1" in first["directions_url"]
    assert first["phone"] and first["website"]


def test_recycled_requirement_is_not_confirmed_by_generic_cardboard(client) -> None:
    body = search(client, material="Recycled cardboard")
    by_name = {item["name"]: item for item in body["vendors"]}
    assert by_name["Recycled Board Works"]["compatibility"] == "confirmed"
    assert by_name["Near Confirmed Boxes"]["compatibility"] == "potential"
    assert "Plastic Only Pack" not in by_name


def test_plastic_only_vendor_rejected_for_paperboard(client) -> None:
    body = search(client, material="Paperboard")
    assert all(item["name"] != "Plastic Only Pack" for item in body["vendors"])


def test_custom_unsupported_material_returns_no_results_with_fallback(client) -> None:
    body = search(client, material="Aerogel foam wrap")
    assert body["status"] == "no_results"
    assert body["vendors"] == []
    assert "Ahmedabad" in body["fallback_search_url"]
    assert "Aerogel" in body["fallback_search_url"] or "aerogel" in body["fallback_search_url"].lower() or "foam" in body["fallback_search_url"].lower()


def test_outside_ahmedabad_does_not_return_local_distances(client) -> None:
    body = search(client, **OUTSIDE)
    assert body["status"] == "outside_region"
    assert body["vendors"] == []
    assert body["coverage"]["status"] == "outside_supported_region"


def test_uncertain_accuracy_requests_better_reading(client) -> None:
    body = search(client, latitude=22.951, longitude=72.55, accuracy_m=8000)
    assert body["status"] == "location_uncertain"
    assert body["vendors"] == []


def test_missing_coordinates_do_not_rank_ahead_of_valid_distances(client) -> None:
    body = search(client)
    names = [item["name"] for item in body["vendors"]]
    if "No Pin Boxes" in names:
        assert names.index("Near Confirmed Boxes") < names.index("No Pin Boxes")
        assert body["vendors"][names.index("No Pin Boxes")]["distance_km"] is None


def test_equal_distance_order_is_deterministic(client, monkeypatch: pytest.MonkeyPatch) -> None:
    vendors = [
        synth("a-equal", "A Equal", 23.03, 72.58, ["corrugated_cardboard"]),
        synth("b-equal", "B Equal", 23.03, 72.58, ["corrugated_cardboard"]),
    ]
    monkeypatch.setattr(vendor_service, "_vendors", vendors)
    monkeypatch.setattr(vendor_service, "_loaded", True)
    first = [item["id"] for item in search(client)["vendors"]]
    second = [item["id"] for item in search(client)["vendors"]]
    assert first == second == ["a-equal", "b-equal"]


def test_at_most_five_results(client, monkeypatch: pytest.MonkeyPatch) -> None:
    crowd = [synth(f"v{i:02d}", f"Vendor {i}", 23.03 + i * 0.001, 72.58, ["corrugated_cardboard"]) for i in range(12)]
    monkeypatch.setattr(vendor_service, "_vendors", crowd)
    monkeypatch.setattr(vendor_service, "_loaded", True)
    assert len(search(client)["vendors"]) == 5


def test_inactive_and_outside_vendors_excluded(client) -> None:
    ids = {item["id"] for item in vendor_service.loaded_vendors()}
    assert "outside" not in ids
    assert "inactive" in ids  # kept in the directory file, skipped at ranking time
    assert "near-confirmed" in ids
    assert all(item["id"] != "inactive" for item in search(client)["vendors"])


def test_invalid_request_rejected(client) -> None:
    assert client.post("/api/vendors/search", json={"latitude": 23.0}).status_code == 422
    assert client.post("/api/vendors/search", json={"latitude": 123.0, "longitude": 72.0}).status_code == 422
    assert client.post("/api/vendors/search", json={**INSIDE, "unit_cost_inr": 12}).status_code == 422


def test_production_directory_has_no_duplicates_and_valid_points(monkeypatch: pytest.MonkeyPatch) -> None:
    root = Path(__file__).resolve().parents[1] / "data" / "vendors"
    monkeypatch.setattr(location_service, "BOUNDARY_PATH", root / "ahmedabad_boundary.geojson")
    monkeypatch.setattr(vendor_service, "VENDORS_PATH", root / "vendors_ahmedabad.json")
    location_service.reset_cache()
    vendor_service.reset_cache()
    vendors = vendor_service.loaded_vendors()
    assert 15 <= len(vendors) <= 40
    ids = [item["id"] for item in vendors]
    assert len(ids) == len(set(ids))
    for item in vendors:
        assert item["latitude"] is not None and item["longitude"] is not None
        assert location_service.point_in_region(item["latitude"], item["longitude"])
        assert item.get("sources")
        assert item["coordinate_status"] in {"approximate", "verified", "exact"}


def test_health_unaffected(client) -> None:
    assert client.get("/health").json()["status"] == "ok"


def test_directions_and_fallback_urls_are_keyless() -> None:
    vendor = synth("x", "Test Pack", 23.03, 72.58, ["corrugated_cardboard"])
    url = vendor_service.directions_url(vendor)
    assert "key=" not in url and url.startswith("https://www.google.com/maps/dir/?")
    fallback = vendor_service.maps_search_url("Corrugated cardboard")
    assert "key=" not in fallback and "Ahmedabad" in fallback
