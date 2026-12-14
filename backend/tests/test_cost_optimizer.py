from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from optimization_fixtures import mug_materials, mug_request, write_dataset
from services import cost_optimizer
from services.candidate_service import evaluate
from services.dataset_service import load_dataset, load_policy
from services.packaging_adapter import build_context


def run(tmp_path: Path, request: dict[str, Any] | None = None, materials: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    dataset = load_dataset(write_dataset(tmp_path, materials=materials))
    return cost_optimizer.summarize(evaluate(request or mug_request(), dataset, load_policy()), load_policy())


def by_id(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    groups = [[result["recommendation"]] if result["recommendation"] else [], result["alternatives"], result["needs_price"], result["needs_confirmation"], result["not_suitable"]]
    return {view["material_id"]: view for group in groups for view in group}


def test_material_weight_formula() -> None:
    assert cost_optimizer.material_weight_kg(0.14375, 1000) == Decimal("0.14375")
    assert cost_optimizer.material_weight_kg(0.5, 125) == Decimal("0.0625")


def test_mug_fixture_unit_costs_match_the_formula(tmp_path: Path) -> None:
    views = by_id(run(tmp_path))
    assert views["fixture_thin_paperboard"]["unit_cost_inr"] == 8.00
    assert views["fixture_5ply_recycled"]["unit_cost_inr"] == 14.50
    assert views["fixture_5ply_mixed"]["unit_cost_inr"] == 16.00
    assert views["fixture_5ply_kraft"]["unit_cost_inr"] == 18.50
    breakdown = views["fixture_5ply_recycled"]["cost"]["breakdown"]
    assert breakdown["sheet_area_m2"] == 0.14375
    assert breakdown["material_cost_inr"] == 5.75
    assert breakdown["wastage_cost_inr"] == 0.23
    assert breakdown["setup_cost_per_box_inr"] == 0.22


def test_mug_fixture_recommends_recycled_board_with_real_savings(tmp_path: Path) -> None:
    result = run(tmp_path)
    assert result["status"] == "success"
    assert result["recommendation"]["material_id"] == "fixture_5ply_recycled"
    assert result["baseline"] == {"type": "current_supplier_cost", "cost_per_box_inr": 25.0, "label": "What you pay now per box"}
    assert result["savings"] == {"per_box_inr": 10.5, "total_inr": 105000.0, "percent": 42.0, "direction": "decrease"}
    assert [view["material_id"] for view in result["alternatives"]] == ["fixture_5ply_mixed", "fixture_5ply_kraft"]


def test_cheaper_unsuitable_material_is_never_recommended(tmp_path: Path) -> None:
    result = run(tmp_path)
    unsuitable = {view["material_id"]: view for view in result["not_suitable"]}
    assert "fixture_thin_paperboard" in unsuitable
    assert unsuitable["fixture_thin_paperboard"]["compatibility"]["status"] == "ineligible"
    assert "Thin paperboard is cheaper but was not suitable" in result["recommendation"]["explanation"]


def test_missing_price_needs_a_quote_instead_of_zero(tmp_path: Path) -> None:
    current = by_id(run(tmp_path))["fixture_virgin_kraft"]
    assert current["unit_cost_inr"] is None
    assert current["cost"]["status"] == "needs_price"
    assert "price per kg" in current["cost"]["missing"]


def test_no_price_anywhere_returns_needs_price_and_benchmarks(tmp_path: Path) -> None:
    materials = [{**material, "price_per_kg_inr": None} for material in mug_materials()]
    result = run(tmp_path, materials=materials)
    assert result["status"] == "needs_price"
    assert result["recommendation"] is None
    assert result["savings"] is None
    assert result["market_benchmarks"]


def test_existing_box_cheaper_reports_an_increase_not_savings(tmp_path: Path) -> None:
    result = run(tmp_path, mug_request(current_packaging={"material_name": "Virgin kraft corrugated cardboard", "cost_per_box_inr": 12}))
    assert result["savings"]["direction"] == "increase"
    assert result["savings"]["per_box_inr"] == -2.5
    assert "costs less than every suitable board option" in result["message"]


def test_without_current_cost_there_is_no_saving(tmp_path: Path) -> None:
    result = run(tmp_path, mug_request(current_packaging={"material_name": "Virgin kraft corrugated cardboard"}))
    assert result["baseline"] is None
    assert result["savings"] is None
    assert any("current price per box" in item for item in result["missing_information"])


def test_selected_material_estimate_is_labelled_as_an_estimate(tmp_path: Path) -> None:
    request = mug_request(current_packaging=None, selected_material={"name": "5-ply kraft corrugated board", "board_thickness_mm": 6})
    result = run(tmp_path, request)
    assert result["baseline"]["type"] == "estimated_selected_material"
    assert result["baseline"]["cost_per_box_inr"] == 18.5
    assert "not your supplier price" in result["baseline"]["label"]


def test_no_eligible_material(tmp_path: Path) -> None:
    request = mug_request(requirements={"min_ect_value": 20, "ect_unit": "kN/m"})
    result = run(tmp_path, request)
    assert result["status"] == "no_eligible_material"
    assert result["recommendation"] is None
    assert result["savings"] is None


def test_quantity_tier_applies_when_the_order_is_large_enough(tmp_path: Path) -> None:
    views = by_id(run(tmp_path, mug_request(quantity=20000)))
    recycled = views["fixture_5ply_recycled"]
    assert recycled["cost"]["tier"] == {"min_quantity": 20000.0, "max_quantity": None}
    assert recycled["unit_cost_inr"] == 13.79


def test_minimum_order_quantity_excludes_the_price(tmp_path: Path) -> None:
    materials = mug_materials()
    materials[2]["minimum_order_qty"] = 50000
    recycled = by_id(run(tmp_path, materials=materials))["fixture_5ply_recycled"]
    assert recycled["cost"]["status"] == "below_minimum_order"
    assert recycled["unit_cost_inr"] is None


def test_yield_loss_wastage_convention(tmp_path: Path) -> None:
    materials = mug_materials()
    materials[2].update({"wastage_fraction": 0.2, "wastage_convention": "yield_loss"})
    breakdown = by_id(run(tmp_path, materials=materials))["fixture_5ply_recycled"]["cost"]["breakdown"]
    assert breakdown["wastage_convention"] == "yield_loss"
    assert breakdown["wastage_cost_inr"] == pytest.approx(5.75 * 0.2 / 0.8, abs=1e-4)


def test_optional_charges_not_supplied_are_listed_not_counted(tmp_path: Path) -> None:
    materials = mug_materials()
    materials[2]["adhesive_cost_per_box_inr"] = None
    recycled = by_id(run(tmp_path, materials=materials))["fixture_5ply_recycled"]
    assert recycled["unit_cost_inr"] == 14.2
    assert "Adhesive (not supplied)" in recycled["cost"]["not_included"]
    assert recycled["cost"]["breakdown"]["adhesive_cost_inr"] is None


def test_board_thickness_changes_outside_size_but_not_sheet_area(tmp_path: Path) -> None:
    views = by_id(run(tmp_path))
    recycled, kraft = views["fixture_5ply_recycled"]["configuration"], views["fixture_5ply_kraft"]["configuration"]
    assert recycled["internal_mm"] == kraft["internal_mm"] == {"length": 150.0, "width": 120.0, "height": 130.0}
    assert kraft["outer_mm"] == {"length": 162.0, "width": 132.0, "height": 142.0}
    assert recycled["outer_mm"] == {"length": 163.0, "width": 133.0, "height": 143.0}
    assert recycled["sheet_area_m2"] == kraft["sheet_area_m2"] == 0.14375


def test_market_benchmarks_fit_the_carton_and_are_never_recommendations(tmp_path: Path) -> None:
    result = run(tmp_path)
    benchmarks = result["market_benchmarks"]
    assert [item["size_mm"]["length"] for item in benchmarks] == [152.4, 203.2]
    assert benchmarks[0]["price_per_box_inr"] == 11.0
    assert benchmarks[0]["pack_quantity"] == 500
    assert all(item["status"] == "market_benchmark" for item in benchmarks)
    assert result["recommendation"]["material_id"].startswith("fixture_5ply")


def test_context_uses_the_existing_carton_engine() -> None:
    context = build_context(mug_request())
    assert context.internal.as_dict() == {"length": 150.0, "width": 120.0, "height": 130.0}
    assert context.blank["length_mm"] == 575.0
    assert context.blank["width_mm"] == 250.0
