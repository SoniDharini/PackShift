"""Choose a packaging material from the loaded catalogues.

Candidates come from data/materials.json. Their prices are the existing planning
rates (rupees per square metre of the finished blank plus conversion, and an
insert only when that configuration includes one). Dataset rows that actually
carry a price are added as well. A finished carton price is never turned into a
price per kilogram.

The recommended material is the lowest planning cost unless a complete
sustainability score exists, in which case the existing balance rule applies.
A current material is kept when it is suitable and no alternative is cheaper by
more than the policy threshold.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from services.candidate_service import Evaluation, evaluate
from services.catalog import load_materials
from services.compatibility_service import ELIGIBLE
from services.cost_optimizer import savings
from services.units import money
from services.dataset_service import MaterialDataset
from services.material_optimizer import score_candidates
from services.material_resolver import resolve_material
from services.packaging_adapter import carton_for

_PLASTIC = re.compile(r"\b(plastic|pet|polymer|poly|hdpe|ldpe|pvc)\b", re.I)

PRESET_IDS = {
    "corrugated_standard": "standard",
    "corrugated_recycled": "recycled",
    "corrugated_foam": "insert",
    "corrugated_molded_fiber": "insert",
    "corrugated_paper_cushion": "insert",
}
SINGLE_WALL_MM = 3.0


def _blank(record: dict[str, Any]) -> dict[str, Any]:
    return {**{key: None for key in (
        "material_category", "box_style", "ply", "thickness_mm", "board_gsm", "price_per_kg_inr",
        "price_per_m2_inr", "conversion_cost_per_box_inr", "insert_cost_per_box_inr", "ect_value",
        "ect_unit", "recycled_content_pct", "recyclability_status", "data_status", "source",
    )}, **record}


def catalogue_candidates(resolution: dict[str, Any] | None) -> list[dict[str, Any]]:
    catalogue = load_materials()
    boards = {board["id"]: board for board in catalogue["boards"]}
    cushions = {item["id"]: item for item in catalogue["cushioning"]}
    wanted_ply = None if resolution is None else resolution.get("stated_ply")
    recycled_only = bool(resolution and resolution.get("recycled") and resolution.get("exact_match") is False)
    rows = []
    for config in catalogue["configurations"]:
        if not config.get("include_in_recommendations"):
            continue
        board = boards[config["board_id"]]
        cushion = cushions[config["cushioning_id"]]
        insert = cushion["cost_inr_per_package"] if cushion["id"] != "none" else None
        thickness = float(board["thickness_mm"])
        ply = 3 if thickness <= 4 else None
        if wanted_ply == 3 and "recycled" in board["name"].lower():
            thickness = SINGLE_WALL_MM
            ply = 3
        if wanted_ply == 3 and thickness > 4:
            continue
        if wanted_ply is not None and wanted_ply >= 5 and thickness <= 4:
            continue
        if recycled_only and "recycled" not in board["name"].lower() and insert:
            continue
        name = board["name"] if wanted_ply != 3 else f"3-ply {board['name'][0].lower()}{board['name'][1:]}"
        if insert:
            name = config["name"]
        rows.append(_blank({
            "material_id": f"catalogue_{config['id']}",
            "material_name": name,
            "material_category": board["category"],
            "box_style": "rsc",
            "ply": ply,
            "thickness_mm": thickness,
            "board_gsm": board.get("grammage_g_m2"),
            "price_per_m2_inr": board.get("price_inr_per_m2"),
            "conversion_cost_per_box_inr": board.get("conversion_cost_inr"),
            "insert_cost_per_box_inr": insert,
            "data_status": "engineering_estimate",
            "source": board.get("price_source"),
            "preset_id": PRESET_IDS.get(config["id"], "standard"),
            "configuration_id": config["id"],
            "found_in_dataset": False,
        }))
    return rows


def select_material(request: dict[str, Any], dataset: MaterialDataset, policy: dict[str, Any]) -> dict[str, Any]:
    current_name = (request.get("current_packaging") or {}).get("material_name")
    resolution = resolve_material(current_name, dataset) if current_name else None
    if resolution and not resolution["carton_geometry"] and resolution["entered_name"]:
        request = {**request, "candidate_materials": list(request.get("candidate_materials") or [])}
    candidates = catalogue_candidates(resolution if resolution and resolution["corrugated"] else None)
    extras = [row for row in (request.get("candidate_materials") or []) if isinstance(row, dict)]
    payload = {
        **request,
        "candidate_materials": [*(_candidate_payload(row) for row in candidates), *extras],
        "selected_material": request.get("selected_material") or {
            "name": candidates[0]["material_name"],
            "board_thickness_mm": candidates[0]["thickness_mm"],
        },
    }
    evaluation = evaluate(payload, dataset, policy)
    chosen = _choose(evaluation, policy)
    return _result(evaluation, chosen, resolution, policy)


def _candidate_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": row["material_name"],
        "material_category": row["material_category"],
        "thickness_mm": row["thickness_mm"],
        "board_gsm": row.get("board_gsm"),
        "price_per_m2_inr": row.get("price_per_m2_inr"),
        "conversion_cost_per_box_inr": row.get("conversion_cost_per_box_inr"),
        "insert_cost_per_box_inr": row.get("insert_cost_per_box_inr"),
        "ect_value": row.get("ect_value"),
        "ect_unit": row.get("ect_unit"),
        "data_status": row["data_status"],
        "source": row.get("source"),
        "preset_id": row.get("preset_id"),
        "ply": row.get("ply"),
        "box_style": "rsc",
    }


def _choose(evaluation: Evaluation, policy: dict[str, Any]) -> dict[str, Any] | None:
    eligible = [item for item in evaluation.items if item["compatibility"]["status"] == ELIGIBLE and item["cost"].get("unit_cost_inr") is not None]
    catalogue = [item for item in eligible if str(item["record"]["material_id"]).startswith("catalogue_") or str(item["record"]["material_id"]).startswith("custom_")]
    pool = catalogue or eligible
    if not pool:
        return None
    scoring = score_candidates(evaluation, policy)
    scored = {view["material_id"]: view for view in scoring["scored"]}
    if scored and set(scored) >= {item["record"]["material_id"] for item in pool}:
        weights = policy["balance_weights"]
        total = weights["cost"] + weights["sustainability"]

        def balance(item: dict[str, Any]) -> float:
            view = scored[item["record"]["material_id"]]
            return (weights["cost"] * view["scores"]["criteria"].get("cost", view["scores"]["total"]) + weights["sustainability"] * view["scores"]["total"]) / total

        return min(pool, key=lambda item: (-round(balance(item), 4), item["cost"]["unit_cost_inr"], item["record"]["material_id"]))
    return min(pool, key=lambda item: (item["cost"]["unit_cost_inr"], str(item["record"]["material_id"])))


def _result(evaluation: Evaluation, chosen: dict[str, Any] | None, resolution: dict[str, Any] | None, policy: dict[str, Any]) -> dict[str, Any]:
    threshold = policy.get("improvement_threshold", {}).get("cost_percent", 2)
    current_cost = evaluation.current.get("cost_per_box_inr")
    alternative = None if chosen is None else _view(chosen, evaluation)
    saving = None if alternative is None else savings(current_cost, alternative["unit_cost_inr"], evaluation.context.quantity)
    same_material = bool(
        resolution and chosen and (
            resolution.get("material_id") == chosen["record"].get("material_id")
            or (resolution.get("recycled") and "recycled" in chosen["record"]["material_name"].lower())
            or (resolution.get("entered_name") and resolution["entered_name"].lower() == chosen["record"]["material_name"].lower())
        )
    )
    meaningful = saving is not None and saving["direction"] == "decrease" and (saving["percent"] or 0) >= threshold
    # A known current price is a real cost. A higher planning estimate is not a better carton.
    keep_current = current_cost is not None and chosen is not None and not meaningful
    if chosen is None:
        status = "no_eligible_candidate" if evaluation.items else "insufficient_data"
        message = "No suitable packaging material could be confirmed from the available data."
        decision = "needs_information"
    elif resolution and resolution["exact_match"] is False and resolution["material_category"] == "unknown" and not keep_current:
        status = "insufficient_data"
        message = "We need more material information to confirm whether your existing packaging is already optimized."
        decision = "needs_information"
    elif keep_current:
        status = "already_lowest_cost"
        message = "Your current packaging is already the lowest-cost suitable option among the evaluated configurations."
        decision = "keep_existing"
    elif meaningful:
        status = "better_material_found"
        message = "PackShift has identified a lower-cost packaging option for your product."
        decision = "change_material"
    elif same_material:
        status = "already_optimized"
        message = "Your current packaging material is already optimized among the evaluated options."
        decision = "keep_existing"
    else:
        status = "estimate_available"
        message = f"{alternative['material_name']} is the recommended material from the available options."
        decision = "new_design"
    recommendation = _current_view(evaluation, resolution) if decision == "keep_existing" and current_cost is not None else alternative
    extra = None
    if keep_current and alternative and alternative["unit_cost_inr"] is not None and current_cost is not None:
        extra = _extra_cost(current_cost, alternative["unit_cost_inr"], evaluation.context.quantity)
    cost_status = "insufficient_pricing_data" if recommendation is None or recommendation["unit_cost_inr"] is None else (
        "savings_available" if meaningful else
        "already_lowest_cost" if decision == "keep_existing" else
        "estimate_available"
    )
    entered = (resolution or {}).get("entered_name") or evaluation.current.get("material_name") or ""
    plastic = bool(_PLASTIC.search(entered))
    material_reason, sustainability_status = _material_advice(
        keep_current=keep_current,
        plastic=plastic,
        alternative=alternative if keep_current else None,
        current_cost=current_cost,
        meaningful=meaningful,
    )
    return {
        "status": status,
        "decision": decision,
        "message": message,
        "explanation": _explanation(status, resolution, keep_current, plastic=plastic, alternative=alternative if keep_current else None),
        "cost_status": cost_status,
        "recommended_material": recommendation,
        "alternative": alternative if keep_current else None,
        "savings": saving if meaningful else None,
        "extra_cost": extra,
        "current_unit_cost_inr": current_cost,
        "current_material": resolution,
        "sustainability_status": sustainability_status,
        "material_reason": material_reason,
        "alternatives": [_view(item, evaluation) for item in evaluation.items if chosen and item is not chosen and item["cost"].get("unit_cost_inr") is not None][:3],
        "limitations": [
            "Planning rates are prototype assumptions, not supplier quotations.",
            "A planning estimate is not compared as a saving against the price you already pay.",
            "Shipping protection has not been tested.",
        ],
    }


def _material_advice(
    *,
    keep_current: bool,
    plastic: bool,
    alternative: dict[str, Any] | None,
    current_cost: float | None,
    meaningful: bool,
) -> tuple[str, str]:
    """Honest material copy: cost keep ≠ 'no better material' when a paper option exists."""
    if meaningful:
        return "A lower-cost suitable material was found among the evaluated options.", "cost_improvement"
    if keep_current and plastic and alternative and alternative.get("unit_cost_inr") is not None:
        unit = float(alternative["unit_cost_inr"])
        current = f"₹{float(current_cost):.2f}" if current_cost is not None else "your current price"
        return (
            f"For cost, keep your plastic pack ({current} per carton). "
            f"{alternative['material_name']} is a paper-based planning alternative at ₹{unit:.2f} per carton, "
            "but it costs more, so it is not the cost recommendation. "
            "Use Find Sustainable Material if you want that trade-off.",
            "paper_alternative_available",
        )
    if keep_current:
        return (
            "No lower-cost material was found among the evaluated options. Your current pack remains the cost recommendation.",
            "already_lowest_cost",
        )
    if alternative:
        return f"{alternative['material_name']} is the recommended material from the available options.", "estimate_available"
    return "No better material has been established using the currently available environmental information.", "insufficient_evidence"


def _extra_cost(current: float, alternative: float, quantity: int) -> dict[str, Any] | None:
    gap = money(Decimal(str(alternative)) - Decimal(str(current)))
    if gap <= 0 or current <= 0:
        return None
    return {
        "per_box_inr": gap,
        "total_inr": money(Decimal(str(gap)) * Decimal(quantity)),
        "percent": float((Decimal(str(gap)) / Decimal(str(current)) * Decimal(100)).quantize(Decimal("0.01"))),
        "direction": "increase",
    }


def _current_view(evaluation: Evaluation, resolution: dict[str, Any] | None) -> dict[str, Any]:
    cost = evaluation.current.get("cost_per_box_inr")
    quantity = evaluation.context.quantity
    name = (resolution or {}).get("entered_name") or "Your current packaging"
    return {
        "material_id": "current_packaging",
        "material_name": name,
        "preset_id": None,
        "retain_existing": True,
        "thickness_mm": None,
        "price_per_m2_inr": None,
        "conversion_cost_per_box_inr": None,
        "insert_cost_per_box_inr": None,
        "unit_cost_inr": cost,
        "order_cost_inr": None if cost is None else money(Decimal(str(cost)) * Decimal(quantity)),
        "pricing_basis": "The price entered for the current carton.",
        "pricing_method": "current_supplier_cost",
        "outer_mm": None,
        "sheet_area_m2": None,
        "compatibility": "provisional",
    }


def _explanation(
    status: str,
    resolution: dict[str, Any] | None,
    keep_current: bool = False,
    *,
    plastic: bool = False,
    alternative: dict[str, Any] | None = None,
) -> str:
    if keep_current or status == "already_lowest_cost":
        if plastic and alternative and alternative.get("unit_cost_inr") is not None:
            return (
                "Your current plastic pack is kept for cost because board planning rates are higher. "
                f"{alternative['material_name']} is shown as a paper-based alternative, not as a cost saving."
            )
        return (
            "Your current carton already meets the size requirements for this product. "
            "Other board options use planning rates and cost more, so they are shown only as alternatives."
        )
    if status == "already_optimized":
        return "Your existing material meets the available packaging requirements, and no better suitable alternative was found."
    if status == "insufficient_data":
        return "The material you entered is not in the dataset, so its strength and price were not guessed."
    if resolution and not resolution.get("exact_match") and resolution.get("corrugated"):
        return "This name matches corrugated board. The carton uses a supported single-wall profile and a planning rate, and the exact grade still needs supplier confirmation."
    return "PackShift compared the supported board options and kept the one with the lowest planning cost."


def _view(item: dict[str, Any], evaluation: Evaluation) -> dict[str, Any]:
    record = item["record"]
    carton = item.get("carton") or carton_for(evaluation.context, record.get("thickness_mm"))
    return {
        "material_id": record["material_id"],
        "material_name": record["material_name"],
        "preset_id": record.get("preset_id") or "standard",
        "thickness_mm": record.get("thickness_mm"),
        "price_per_m2_inr": record.get("price_per_m2_inr"),
        "conversion_cost_per_box_inr": record.get("conversion_cost_per_box_inr"),
        "insert_cost_per_box_inr": record.get("insert_cost_per_box_inr"),
        "unit_cost_inr": item["cost"].get("unit_cost_inr"),
        "order_cost_inr": item["cost"].get("order_cost_inr"),
        "pricing_basis": item["cost"].get("pricing_basis"),
        "pricing_method": item["cost"].get("pricing_method"),
        "outer_mm": carton.get("outer_mm"),
        "sheet_area_m2": carton.get("sheet_area_m2"),
        "compatibility": item["compatibility"]["status"],
    }
