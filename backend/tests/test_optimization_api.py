from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from main import app
from optimization_fixtures import mug_request, write_dataset
from routes import optimization_routes
from routes.optimization_routes import dataset_dependency
from scripts.record_packaging_snapshot import OPTIMISE_CASES, REDESIGN_CASES
from services.dataset_service import load_dataset


def client_for(directory: Path) -> TestClient:
    dataset = load_dataset(directory)
    app.dependency_overrides[dataset_dependency] = lambda: dataset
    return TestClient(app)


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    yield client_for(write_dataset(tmp_path))
    app.dependency_overrides.clear()


@pytest.fixture
def empty_api(tmp_path: Path) -> Iterator[TestClient]:
    yield client_for(tmp_path / "missing")
    app.dependency_overrides.clear()


def test_cost_endpoint_returns_the_mug_recommendation(api: TestClient) -> None:
    response = api.post("/api/optimization/cost", json=mug_request())
    assert response.status_code == 200
    body = response.json()
    assert body["recommendation"]["material_id"] == "fixture_5ply_recycled"
    assert body["savings"]["total_inr"] == 105000.0
    assert body["packaging"]["internal_mm"] == {"length": 150.0, "width": 120.0, "height": 130.0}
    assert body["packaging"]["outer_mm"] == {"length": 162.0, "width": 132.0, "height": 142.0}
    assert body["packaging"]["sheet_area_m2"] == 0.14375
    assert body["dataset_available"] is True


def test_unpriced_dataset_rows_still_get_a_board_recommendation(tmp_path: Path) -> None:
    from optimization_fixtures import MATERIAL_COLUMNS

    listing = {column: None for column in MATERIAL_COLUMNS}
    listing.update({
        "material_id": "listing_3ply_rsc",
        "material_name": "3-ply brown corrugated board, regular slotted carton (RSC)",
        "material_category": "corrugated_board",
        "box_style": "rsc",
        "ply": 3,
        "data_status": "market_listing",
    })
    api = client_for(write_dataset(tmp_path, materials=[listing]))
    try:
        request = mug_request(
            current_packaging={"material_name": "rigid virgin plastic with foam insert", "cost_per_box_inr": 5},
            candidate_materials=[],
            selected_material=None,
        )
        body = api.post("/api/optimization/recommendations", json=request).json()
        # Best Balance keeps a paper alternative; it must not be labelled Most Affordable.
        assert body["status"] == "success"
        assert body["options"]
        assert "Most Affordable" not in body["options"][0]["labels"]
        assert body["options"][0]["unit_cost_inr"] > 5
        assert "₹" in body["message"]
        lowest = api.post("/api/optimization/recommendations", json={**request, "preference": "lowest_cost"}).json()
        assert lowest["options"] == []
        assert "Most Affordable" not in (lowest.get("message") or "")
        assert lowest["status"] in {"already_lowest_cost", "incomplete_data", "needs_confirmation", "success"}
        cost = api.post("/api/optimization/cost", json=request).json()
        assert cost["status"] == "already_lowest_cost"
        assert cost["savings"]["direction"] == "increase"
        assert cost["recommendation"]["unit_cost_inr"] > 5
    finally:
        app.dependency_overrides.clear()


def test_material_and_recommendation_endpoints(api: TestClient) -> None:
    material = api.post("/api/optimization/material", json=mug_request()).json()
    assert material["recommendation"]["material_id"] == "fixture_5ply_mixed"
    recommendations = api.post("/api/optimization/recommendations", json=mug_request(preference="lowest_cost")).json()
    assert recommendations["status"] == "success"
    assert recommendations["options"][0]["labels"] == ["Most Affordable", "Best Balance"]
    assert len(recommendations["options"]) <= 3


def test_zero_quantity_is_rejected(api: TestClient) -> None:
    response = api.post("/api/optimization/cost", json=mug_request(quantity=0))
    assert response.status_code == 422
    assert response.json()["status"] == "error"
    assert response.json()["errors"][0]["field"] == "quantity"


def test_blank_custom_material_name_is_rejected(api: TestClient) -> None:
    response = api.post("/api/optimization/cost", json=mug_request(candidate_materials=[{"name": "   "}]))
    assert response.status_code == 422


def test_custom_material_found_in_dataset_uses_its_record(api: TestClient) -> None:
    request = mug_request(candidate_materials=[{"name": "Recycled 5 ply", "price_per_kg_inr": 38}])
    body = api.post("/api/optimization/cost", json=request).json()
    recycled = body["recommendation"]
    assert recycled["material_id"] == "fixture_5ply_recycled"
    assert recycled["found_in_dataset"] is True
    assert recycled["data_status"] == "user_supplied"
    assert recycled["unit_cost_inr"] == 14.2


def test_unknown_custom_material_is_not_given_cardboard_properties(api: TestClient) -> None:
    request = mug_request(candidate_materials=[{"name": "Seaweed film", "price_per_box_inr": 3}])
    body = api.post("/api/optimization/cost", json=request).json()
    custom = next(view for view in body["needs_confirmation"] if view["material_id"] == "custom_seaweed_film")
    assert custom["found_in_dataset"] is False
    assert custom["material_category"] == "unknown"
    assert custom["configuration"]["board_gsm"] is None
    assert custom["configuration"]["outer_mm"] is None
    assert custom["compatibility"]["status"] == "unverified"
    assert body["recommendation"]["material_id"] == "fixture_5ply_recycled"


def test_custom_plastic_is_not_suitable_for_a_folded_carton(api: TestClient) -> None:
    request = mug_request(candidate_materials=[{"name": "PET sheet", "material_category": "plastic", "thickness_mm": 0.5, "price_per_box_inr": 2}])
    body = api.post("/api/optimization/cost", json=request).json()
    pet = next(view for view in body["not_suitable"] if view["material_id"] == "custom_pet_sheet")
    assert pet["compatibility"]["status"] == "ineligible"
    assert "different manufacturing process" in pet["compatibility"]["reasons"][0]


def test_mismatched_browser_result_is_recalculated(api: TestClient) -> None:
    request = mug_request(reported_result={"internal_mm": {"length": 140, "width": 120, "height": 130}, "sheet_area_m2": 0.14375})
    body = api.post("/api/optimization/cost", json=request).json()
    assert any("inside size" in warning for warning in body["warnings"])
    assert body["packaging"]["internal_mm"]["length"] == 150.0


def test_missing_dataset_still_answers_with_user_materials(empty_api: TestClient) -> None:
    request = mug_request(
        candidate_materials=[
            {"name": "Supplier board", "material_category": "corrugated_board", "thickness_mm": 6, "board_gsm": 1000, "price_per_kg_inr": 40, "conversion_cost_per_box_inr": 8, "ect_value": 7, "ect_unit": "kN/m"}
        ],
        requirements={"min_ect_value": 6, "ect_unit": "kN/m"},
    )
    response = empty_api.post("/api/optimization/cost", json=request)
    assert response.status_code == 200
    body = response.json()
    assert body["dataset_available"] is False
    assert body["warnings"][0].startswith("The material dataset is unavailable")
    assert body["recommendation"]["material_id"] == "custom_supplier_board"
    assert body["recommendation"]["unit_cost_inr"] == 13.75
    assert body["market_benchmarks"] == []


def test_corrupted_dataset_is_reported_not_raised(tmp_path: Path) -> None:
    write_dataset(tmp_path)
    (tmp_path / "material_master.csv").write_text("material_id;oops\n\"unterminated", encoding="utf-8")
    api = client_for(tmp_path)
    try:
        response = api.post("/api/optimization/recommendations", json=mug_request())
        assert response.status_code == 200
        assert response.json()["dataset_available"] is False
        assert response.json()["options"] == []
        assert api.get("/api/optimization/materials?q=kraft").json()["status"] == "unavailable"
    finally:
        app.dependency_overrides.clear()


def test_material_search(api: TestClient) -> None:
    body = api.get("/api/optimization/materials", params={"q": "5 ply"}).json()
    assert body["status"] == "success"
    assert {item["material_id"] for item in body["materials"]} == {"fixture_5ply_recycled", "fixture_5ply_mixed", "fixture_5ply_kraft"}


def test_planning_boards_do_not_block_live_research_gate(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Boards must be attached only after the live gate, or Groq never runs."""
    import services.packaging_optimizer as packaging_optimizer

    calls: list[bool] = []

    def fake_live(payload: dict[str, Any]) -> bool:
        priced = any(
            row.get("price_per_m2_inr") or row.get("quoted_price_per_box_inr") or row.get("price_per_kg_inr")
            for row in payload.get("candidate_materials") or []
        )
        calls.append(priced)
        return not priced

    monkeypatch.setattr(packaging_optimizer, "_use_live_research", fake_live)
    monkeypatch.setattr(
        packaging_optimizer,
        "overlay_market_result",
        lambda result, *_a, **_k: {**result, "sources": ["https://example.test"], "recommendation_method": "groq_live_search"},
    )
    body = api.post("/api/optimization/cost", json=mug_request(candidate_materials=[])).json()
    assert calls == [False], "live gate saw planning-board prices (boards were injected too early)"
    assert any(source.get("url") == "https://example.test" for source in body.get("data_sources") or [])


def test_service_failure_does_not_break_packaging_generation(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(optimization_routes, "evaluate", broken)
    failed = api.post("/api/optimization/cost", json=mug_request())
    assert failed.status_code == 503
    assert failed.json()["errors"][0]["field"] == "service"
    assert api.post("/api/optimise", json=OPTIMISE_CASES["mug"]).status_code == 200
    assert api.post("/api/redesign", json=REDESIGN_CASES["laptop"]).status_code == 200
    assert api.get("/health").status_code == 200
