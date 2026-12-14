"""Synthetic checks for the shared packaging decision.

The rupee amounts are fixture inputs. They are not production prices.
"""

from __future__ import annotations

from pathlib import Path

from optimization_fixtures import mug_request, write_dataset
from services.cost_optimizer import material_weight_kg
from services.dataset_service import load_dataset, load_policy
from services.packaging_adapter import carton_for, build_context
from services.packaging_optimizer import calibrated_same_material_cost, optimize_packaging
from services.recommendation_service import recommend
from services.candidate_service import evaluate
from services.units import money
from decimal import Decimal


def _board(name: str, price: float, ect: float = 6) -> dict:
    return {
        "name": name,
        "material_category": "corrugated_board",
        "thickness_mm": 4,
        "quoted_price_per_box_inr": price,
        "ect_value": ect,
        "ect_unit": "kN/m",
        "data_status": "user_supplied",
    }


def test_plastic_switches_to_a_cheaper_suitable_board(tmp_path: Path) -> None:
    request = mug_request(
        quantity=1000,
        product={
            "name": "Folded shirt",
            "category": "Apparel",
            "dimensions_mm": {"length": 200, "width": 150, "height": 40},
            "weight_g": 300,
            "fragility": "low",
            "clearance_mm": {"length": 5, "width": 5, "height": 5},
        },
        current_packaging={"material_name": "Plastic mailer", "cost_per_box_inr": 12},
        candidate_materials=[_board("Recycled corrugated board", 5)],
        requirements={"min_ect_value": 4, "ect_unit": "kN/m"},
    )
    result = optimize_packaging(request, load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["decision"] == "change_material"
    assert result["recommended_material"]["unit_cost_inr"] == 5
    assert result["savings"]["per_box_inr"] == 7
    assert result["savings"]["percent"] == 58.33
    assert result["savings"]["total_inr"] == 7000


def test_liquid_plastic_is_not_replaced_by_cardboard(tmp_path: Path) -> None:
    request = mug_request(
        product={
            "name": "Water bottle",
            "category": "Drinkware",
            "dimensions_mm": {"length": 70, "width": 70, "height": 200},
            "weight_g": 500,
            "fragility": "low",
            "clearance_mm": {"length": 5, "width": 5, "height": 5},
        },
        current_packaging={"material_name": "PET plastic bottle", "cost_per_box_inr": 12},
        candidate_materials=[_board("Recycled corrugated board", 5)],
    )
    result = optimize_packaging(request, load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["decision"] == "keep_existing"
    assert result["status"] == "barrier_retained"
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert "not recommended" in result["message"]


def test_cardboard_can_move_to_a_cheaper_board(tmp_path: Path) -> None:
    request = mug_request(
        quantity=1000,
        current_packaging={"material_name": "3-ply corrugated board", "cost_per_box_inr": 12},
        candidate_materials=[_board("Lighter corrugated board", 10, ect=6)],
        requirements={"min_ect_value": 4, "ect_unit": "kN/m"},
    )
    result = optimize_packaging(request, load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["recommended_material"]["unit_cost_inr"] == 10
    assert result["savings"]["per_box_inr"] == 2
    assert result["savings"]["percent"] == 16.67
    assert result["savings"]["total_inr"] == 2000


def test_suitable_current_cost_is_retained(tmp_path: Path) -> None:
    request = mug_request(
        quantity=1000,
        current_packaging={"material_name": "3-ply corrugated board", "cost_per_box_inr": 12},
        candidate_materials=[_board("Heavier corrugated board", 14)],
    )
    result = optimize_packaging(request, load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["decision"] == "keep_existing"
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert result["savings"] is None


def test_cheap_weak_board_is_rejected(tmp_path: Path) -> None:
    request = mug_request(
        quantity=1000,
        current_packaging={"material_name": "3-ply corrugated board", "cost_per_box_inr": 12},
        candidate_materials=[_board("Thin board", 5, ect=1), _board("Adequate board", 10, ect=6)],
        requirements={"min_ect_value": 4, "ect_unit": "kN/m"},
    )
    result = optimize_packaging(request, load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["recommended_material"]["unit_cost_inr"] == 10
    assert result["recommended_material"]["material_name"] == "Adequate board"


def test_cost_follows_the_generated_sheet_not_a_catalogue_sku(tmp_path: Path) -> None:
    request = mug_request(
        product={
            "name": "Odd sized part",
            "category": "General",
            "dimensions_mm": {"length": 317, "width": 143, "height": 58},
            "weight_g": 800,
            "fragility": "low",
            "clearance_mm": {"length": 8, "width": 8, "height": 8},
        },
        current_packaging=None,
        candidate_materials=[],
        selected_material=None,
    )
    result = optimize_packaging(request, load_dataset(write_dataset(tmp_path)), load_policy())
    chosen = result["recommended_material"]
    context = build_context(request)
    carton = carton_for(context, chosen["thickness_mm"])
    expected = money(Decimal(str(carton["sheet_area_m2"])) * Decimal(str(chosen["price_per_m2_inr"])) + Decimal(str(chosen["conversion_cost_per_box_inr"])))
    assert chosen["unit_cost_inr"] == expected
    assert chosen["sheet_area_m2"] == carton["sheet_area_m2"]


def test_weight_cost_is_not_doubled() -> None:
    assert material_weight_kg(0.20, 500) == Decimal("0.1")
    assert money(Decimal("0.1") * Decimal(40) + Decimal(2)) == 6


def test_same_material_area_scaling_uses_only_a_configured_share() -> None:
    assert calibrated_same_material_cost(12, 0.20, 0.10, None) is None
    assert calibrated_same_material_cost(12, 0.20, 0.10, 0.5) == 9


def test_material_page_keeps_a_cheaper_current_pack(tmp_path: Path) -> None:
    dataset = load_dataset(write_dataset(tmp_path))
    policy = load_policy()
    request = mug_request(current_packaging={"material_name": "3-ply corrugated board", "cost_per_box_inr": 5})
    result = recommend(evaluate(request, dataset, policy), policy, "balanced")
    assert result["status"] == "already_lowest_cost"
    assert result["options"] == []
    assert "No lower-cost suitable alternative was found." in result["message"]


def test_plastic_balance_does_not_call_a_dearer_board_most_affordable(tmp_path: Path) -> None:
    dataset = load_dataset(write_dataset(tmp_path))
    policy = load_policy()
    # Below every fixture board price so no option is a true cost saving.
    request = mug_request(current_packaging={"material_name": "Virgin Plastic", "cost_per_box_inr": 3})
    result = recommend(evaluate(request, dataset, policy), policy, "balanced")
    assert result["options"]
    option = result["options"][0]
    assert "Most Affordable" not in option["labels"]
    assert "Paper-based alternative" in option["labels"] or "Best Balance" in option["labels"]
    assert option["savings"]["direction"] == "increase"
    assert "more than you pay now" in option["explanation"].lower()
    assert "most affordable" not in option["explanation"].lower()
