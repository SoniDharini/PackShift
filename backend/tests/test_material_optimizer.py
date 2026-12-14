from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from optimization_fixtures import mug_materials, mug_request, write_dataset
from services import material_optimizer, recommendation_service
from services.candidate_service import evaluate
from services.dataset_service import load_dataset, load_policy


def evaluation_for(tmp_path: Path, materials: list[dict[str, Any]] | None = None, request: dict[str, Any] | None = None):
    return evaluate(request or mug_request(), load_dataset(write_dataset(tmp_path, materials=materials)), load_policy())


def material(tmp_path: Path, materials: list[dict[str, Any]] | None = None, request: dict[str, Any] | None = None) -> dict[str, Any]:
    return material_optimizer.summarize(evaluation_for(tmp_path, materials, request), load_policy())


def test_policy_weights_match_the_specification() -> None:
    assert load_policy()["sustainability_weights"] == {"carbon": 0.35, "recyclability": 0.25, "recycled_content": 0.2, "weight": 0.2}


def test_mug_fixture_scores_and_ranking(tmp_path: Path) -> None:
    result = material(tmp_path)
    assert result["status"] == "success"
    assert result["comparison_status"] == "comparable"
    scores = {view["material_id"]: view["scores"]["total"] for view in result["ranked"]}
    assert scores == {"fixture_5ply_mixed": 92.0, "fixture_5ply_recycled": 84.09, "fixture_5ply_kraft": 45.0}
    assert result["recommendation"]["material_id"] == "fixture_5ply_mixed"
    mixed = result["ranked"][0]
    assert mixed["sustainability"]["carbon"]["kg_co2e_per_box"] == pytest.approx(0.0790625, abs=1e-6)
    assert mixed["scores"]["criteria"]["recyclability"] == 100.0
    assert mixed["environmental_benefit"] == "79 g CO2e per box (cradle-to-gate), 60% recycled content, widely recyclable"


def test_ineligible_material_is_not_ranked(tmp_path: Path) -> None:
    result = material(tmp_path)
    assert "fixture_thin_paperboard" not in {view["material_id"] for view in result["ranked"]}
    assert "fixture_thin_paperboard" in {view["material_id"] for view in result["not_suitable"]}


def test_missing_environmental_data_gives_no_score(tmp_path: Path) -> None:
    materials = mug_materials()
    materials[3]["carbon_factor"] = None
    result = material(tmp_path, materials)
    assert "fixture_5ply_mixed" not in {view["material_id"] for view in result["ranked"]}
    incomplete = {view["material_id"]: view for view in result["incomplete"]}
    assert incomplete["fixture_5ply_mixed"]["scores"] is None
    assert "Carbon footprint" in incomplete["fixture_5ply_mixed"]["missing_criteria"]
    assert result["recommendation"]["material_id"] == "fixture_5ply_recycled"


def test_no_environmental_data_at_all(tmp_path: Path) -> None:
    materials = [{**item, "carbon_factor": None} for item in mug_materials()]
    result = material(tmp_path, materials)
    assert result["status"] == "incomplete_data"
    assert result["recommendation"] is None
    assert result["ranked"] == []


def test_incompatible_lifecycle_boundaries_are_not_ranked(tmp_path: Path) -> None:
    materials = mug_materials()
    materials[4]["lifecycle_boundary"] = "cradle_to_grave"
    result = material(tmp_path, materials)
    assert result["comparison_status"] == "incompatible_boundaries"
    assert result["status"] == "incompatible_data"
    assert result["ranked"] == []


def test_wrong_carbon_unit_is_not_compared(tmp_path: Path) -> None:
    materials = mug_materials()
    materials[3]["carbon_factor_unit"] = "kg CO2e/box"
    incomplete = {view["material_id"]: view for view in material(tmp_path, materials)["incomplete"]}
    assert incomplete["fixture_5ply_mixed"]["sustainability"]["carbon"]["status"] == "incompatible_unit"


def test_identical_values_score_100_and_ties_are_flagged(tmp_path: Path) -> None:
    materials = mug_materials()
    for item in materials[2:]:
        item.update({"carbon_factor": 0.8, "recycled_content_pct": 50, "price_per_kg_inr": 40, "conversion_cost_per_box_inr": 8, "setup_cost_inr": 2200})
    result = material(tmp_path, materials)
    assert all(view["scores"]["total"] == 90.0 for view in result["ranked"])
    assert all(view["tied"] for view in result["ranked"])
    assert all(view["scores"]["criteria"]["carbon"] == 100.0 for view in result["ranked"])
    assert [view["material_id"] for view in result["ranked"]] == ["fixture_5ply_kraft", "fixture_5ply_mixed", "fixture_5ply_recycled"]


def test_warm_end_of_life_is_reported_separately_from_the_score(tmp_path: Path) -> None:
    recycled = next(view for view in material(tmp_path)["ranked"] if view["material_id"] == "fixture_5ply_recycled")
    end_of_life = recycled["sustainability"]["end_of_life"]
    assert end_of_life["recycling_vs_landfill_kg_co2e_per_box"] == pytest.approx((-3.456117 - 0.200213) * 0.14375, abs=1e-6)
    assert "not part of the score" in end_of_life["note"]
    assert "end_of_life" not in recycled["scores"]["criteria"]


def test_recommendations_merge_labels_and_skip_dominated_options(tmp_path: Path) -> None:
    result = recommendation_service.recommend(evaluation_for(tmp_path), load_policy(), "balanced")
    labels = {option["material_id"]: option["labels"] for option in result["options"]}
    assert labels == {"fixture_5ply_recycled": ["Best Balance", "Most Affordable"], "fixture_5ply_mixed": ["More Sustainable"]}
    assert result["options"][0]["material_id"] == "fixture_5ply_recycled"
    assert result["options"][0]["savings"]["per_box_inr"] == 10.5
    assert "fixture_5ply_kraft" not in labels


def test_preference_changes_the_order_not_the_options(tmp_path: Path) -> None:
    result = recommendation_service.recommend(evaluation_for(tmp_path), load_policy(), "most_sustainable")
    assert [option["material_id"] for option in result["options"]] == ["fixture_5ply_mixed", "fixture_5ply_recycled"]
    assert result["options"][0]["labels"] == ["More Sustainable"]


def test_single_option_when_one_material_wins_everything(tmp_path: Path) -> None:
    materials = [item for item in mug_materials() if item["material_id"] != "fixture_5ply_mixed"]
    result = recommendation_service.recommend(evaluation_for(tmp_path, materials), load_policy(), "balanced")
    assert len(result["options"]) == 1
    assert set(result["options"][0]["labels"]) == {"Best Balance", "Most Affordable", "More Sustainable"}
    assert "Most Affordable" in result["message"] or "Best Balance" in result["message"]


def test_zero_options_explain_why(tmp_path: Path) -> None:
    request = mug_request(requirements={"min_ect_value": 20, "ect_unit": "kN/m"})
    result = recommendation_service.recommend(evaluation_for(tmp_path, request=request), load_policy(), "balanced")
    assert result["options"] == []
    assert result["status"] == "no_eligible_material"
    assert "None of the available materials" in result["message"]
