from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from optimization_fixtures import mug_request, write_dataset
from services.auto_selector import select_material
from services.cost_optimizer import material_weight_kg
from services.dataset_service import load_dataset, load_policy
from services.material_resolver import resolve_material
from services.units import money


def test_custom_corrugated_name_resolves_category_and_ply(tmp_path: Path) -> None:
    found = resolve_material("3-ply recycled corrugated board", load_dataset(write_dataset(tmp_path)))
    assert found["material_category"] == "corrugated_board"
    assert found["corrugated"] is True
    assert found["recycled"] is True
    assert found["stated_ply"] == 3
    assert found["exact_match"] is False
    assert found["carton_geometry"] is True


def test_plastic_is_not_treated_as_corrugated(tmp_path: Path) -> None:
    found = resolve_material("PET plastic container", load_dataset(write_dataset(tmp_path)))
    assert found["material_category"] == "plastic"
    assert found["carton_geometry"] is False


def test_stated_ply_is_not_replaced(tmp_path: Path) -> None:
    result = select_material(
        mug_request(current_packaging={"material_name": "3-ply recycled corrugated board", "cost_per_box_inr": 80}),
        load_dataset(write_dataset(tmp_path)),
        load_policy(),
    )
    assert result["recommended_material"]["thickness_mm"] == 3
    assert "recycled" in result["recommended_material"]["material_name"].lower()
    assert result["recommended_material"]["outer_mm"]["length"] == 156


def test_create_selects_a_material_without_a_user_choice(tmp_path: Path) -> None:
    request = mug_request(current_packaging=None, selected_material=None)
    result = select_material(request, load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["recommended_material"]["preset_id"] == "recycled"
    assert result["recommended_material"]["unit_cost_inr"] is not None
    assert result["cost_status"] == "estimate_available"


def test_current_material_already_optimized_when_nothing_is_cheaper(tmp_path: Path) -> None:
    result = select_material(
        mug_request(current_packaging={"material_name": "Recycled-content corrugated board", "cost_per_box_inr": 10}),
        load_dataset(write_dataset(tmp_path)),
        load_policy(),
    )
    assert result["decision"] == "keep_existing"
    assert result["status"] == "already_lowest_cost"
    assert result["recommended_material"]["unit_cost_inr"] == 10
    assert "lowest-cost" in result["message"]
    assert "No lower-cost material was found" in result["material_reason"]
    assert result["sustainability_status"] == "already_lowest_cost"


def test_plastic_keep_surfaces_paper_alternative(tmp_path: Path) -> None:
    result = select_material(
        mug_request(
            quantity=240,
            current_packaging={
                "material_name": "Plastic",
                "cost_per_box_inr": 12,
                "dimensions_mm": {"length": 250, "width": 220, "height": 180},
            },
        ),
        load_dataset(write_dataset(tmp_path)),
        load_policy(),
    )
    assert result["decision"] == "keep_existing"
    assert result["cost_status"] == "already_lowest_cost"
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert result["alternative"] is not None
    assert result["alternative"]["unit_cost_inr"] > 12
    assert result["sustainability_status"] == "paper_alternative_available"
    assert "paper-based" in result["material_reason"].lower()
    assert "plastic" in result["explanation"].lower()
    assert "No better material has been established" not in result["material_reason"]


def test_cheaper_material_reports_savings(tmp_path: Path) -> None:
    request = mug_request(
        quantity=1000,
        current_packaging={"material_name": "3-ply corrugated board", "cost_per_box_inr": 5},
        candidate_materials=[{
            "name": "Quoted lighter carton",
            "material_category": "corrugated_board",
            "thickness_mm": 3,
            "quoted_price_per_box_inr": 4.50,
            "data_status": "user_supplied",
        }],
    )
    result = select_material(request, load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["decision"] == "change_material"
    assert result["cost_status"] == "savings_available"
    assert result["recommended_material"]["unit_cost_inr"] == 4.5
    assert result["savings"]["per_box_inr"] == 0.5
    assert result["savings"]["percent"] == 10
    assert result["savings"]["total_inr"] == 500


def test_existing_five_rupee_carton_is_retained(tmp_path: Path) -> None:
    result = select_material(
        mug_request(
            quantity=1000,
            product={
                "name": "Book",
                "category": "Books",
                "dimensions_mm": {"length": 210, "width": 150, "height": 40},
                "weight_g": 400,
                "fragility": "low",
                "clearance_mm": {"length": 0, "width": 0, "height": 0},
            },
            current_packaging={"material_name": "3 ply standard corrugated board", "cost_per_box_inr": 5.19},
        ),
        load_dataset(write_dataset(tmp_path)),
        load_policy(),
    )
    assert result["decision"] == "keep_existing"
    assert result["recommended_material"]["retain_existing"] is True
    assert result["recommended_material"]["unit_cost_inr"] == 5.19
    assert result["savings"] is None
    alternative = result["alternative"]["unit_cost_inr"]
    assert alternative > 5.19
    extra = result["extra_cost"]
    assert extra["per_box_inr"] == money(Decimal(str(alternative)) - Decimal("5.19"))
    assert extra["total_inr"] == money((Decimal(str(alternative)) - Decimal("5.19")) * 1000)
    assert "lowest-cost" in result["message"]


def test_percentage_uses_the_actual_baseline() -> None:
    from services.auto_selector import _extra_cost

    change = _extra_cost(5, 26.14, 1000)
    assert change["per_box_inr"] == 21.14
    assert change["percent"] == 422.8
    assert change["total_inr"] == 21140
    assert change["direction"] == "increase"


def test_manufacturing_cost_is_not_doubled() -> None:
    weight = material_weight_kg(0.20, 500)
    assert weight == Decimal("0.1")
    material_cost = weight * Decimal(40)
    unit = money(material_cost + Decimal(2))
    assert material_cost == Decimal(4)
    assert unit == 6
    assert money(Decimal(str(unit)) * Decimal(1000)) == 6000


def test_finished_carton_price_is_not_combined_with_material_cost(tmp_path: Path) -> None:
    from services.candidate_service import evaluate
    from services.cost_optimizer import estimate_unit_cost

    dataset = load_dataset(write_dataset(tmp_path))
    evaluation = evaluate(mug_request(), dataset, load_policy())
    cost = estimate_unit_cost(
        {"material_id": "quoted", "material_name": "Quoted carton", "data_status": "user_supplied", "quoted_price_per_box_inr": 12, "price_per_kg_inr": 40, "board_gsm": 500, "conversion_cost_per_box_inr": 2},
        evaluation.context,
        evaluation.requirement,
        dataset,
    )
    assert cost["unit_cost_inr"] == 12
    assert cost["pricing_method"] == "finished_carton"
    assert cost["order_cost_inr"] == 120000


def test_unknown_material_does_not_invent_properties(tmp_path: Path) -> None:
    found = resolve_material("Seaweed film", load_dataset(write_dataset(tmp_path)))
    assert found["exact_match"] is False
    assert found["record"] is None
    assert found["material_category"] == "unknown"
    result = select_material(
        mug_request(current_packaging={"material_name": "Seaweed film", "cost_per_box_inr": 30}),
        load_dataset(write_dataset(tmp_path)),
        load_policy(),
    )
    assert result["status"] == "insufficient_data"
    assert result["recommended_material"]["preset_id"] == "recycled"
