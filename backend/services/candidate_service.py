"""Collect candidate materials once and evaluate their suitability and cost.

The cost and material optimisers both start from this evaluation so they use
the same carton, the same requirements and the same suitability rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from services.compatibility_service import ELIGIBLE, assess, resolve_requirements
from services.cost_optimizer import estimate_unit_cost
from services.dataset_service import MaterialDataset, normalise_name
from services.packaging_adapter import PackagingContext, build_context, carton_for, check_reported

CUSTOM_FIELDS = (
    "material_category",
    "thickness_mm",
    "board_gsm",
    "price_per_kg_inr",
    "price_per_m2_inr",
    "quoted_price_per_box_inr",
    "conversion_cost_per_box_inr",
    "insert_cost_per_box_inr",
    "ect_value",
    "ect_unit",
    "recycled_content_pct",
    "data_status",
    "source",
    "preset_id",
    "ply",
    "box_style",
)
PRICE_FIELDS = ("price_per_kg_inr", "quoted_price_per_box_inr", "conversion_cost_per_box_inr")


@dataclass
class Evaluation:
    context: PackagingContext
    requirement: dict[str, Any]
    current: dict[str, Any]
    selected_record: dict[str, Any] | None
    items: list[dict[str, Any]]
    warnings: list[str] = field(default_factory=list)
    dataset: MaterialDataset | None = None

    def eligible(self) -> list[dict[str, Any]]:
        return [item for item in self.items if item["compatibility"]["status"] == ELIGIBLE]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", normalise_name(name)).strip("_")[:48] or "material"


def custom_record(entry: dict[str, Any], dataset: MaterialDataset) -> dict[str, Any]:
    """Merge what the user entered with an exact dataset match. Unknown materials get only what was entered."""
    name = re.sub(r"\s+", " ", str(entry["name"])).strip()
    match = dataset.find_by_name(name)
    record: dict[str, Any] = dict(match) if match else {"material_id": f"custom_{_slug(name)}", "material_name": name, "material_category": "unknown"}
    supplied = {key: entry.get(key) for key in CUSTOM_FIELDS if entry.get(key) is not None}
    if supplied.get("material_category") == "unknown" and match:
        supplied.pop("material_category")
    record.update(supplied)
    record["found_in_dataset"] = match is not None
    if supplied.get("data_status"):
        record["data_status"] = supplied["data_status"]
    elif any(key in supplied for key in PRICE_FIELDS) or not match:
        record["data_status"] = "user_supplied"
        record["source"] = "Details you entered" if not match else f"{record.get('source')}; prices you entered"
    return record


def evaluate(request: dict[str, Any], dataset: MaterialDataset, policy: dict[str, Any]) -> Evaluation:
    context = build_context(request)
    warnings = [*dataset.warnings, *check_reported(context, request.get("reported_result"))]
    records = {record["material_id"]: {**record, "found_in_dataset": True} for record in dataset.material_records()}
    for entry in request.get("candidate_materials") or []:
        record = custom_record(entry, dataset)
        records[record["material_id"]] = record
    current_payload = request.get("current_packaging") or {}
    current_name = current_payload.get("material_name")
    current_record = None
    if current_name:
        current_record = next((record for record in records.values() if normalise_name(record["material_name"]) == normalise_name(current_name)), None)
        current_record = current_record or dataset.find_by_name(current_name)
    if current_record is not None and current_record["material_id"] in records:
        records[current_record["material_id"]]["is_current"] = True
    requirement = resolve_requirements(request.get("requirements"), current_record, context.category)
    selected_record = None
    if context.selected_material_name:
        selected_record = next(
            (record for record in records.values() if normalise_name(record["material_name"]) == normalise_name(context.selected_material_name)),
            None,
        )
    items = []
    for record in sorted(records.values(), key=lambda item: str(item["material_id"])):
        compatibility = assess(record, context, requirement, policy)
        cost = estimate_unit_cost(record, context, requirement, dataset)
        items.append(
            {
                "record": record,
                "compatibility": compatibility,
                "cost": cost,
                "carton": carton_for(context, record.get("thickness_mm")),
            }
        )
    current = {
        "material_name": current_name,
        "found_in_dataset": current_record is not None,
        "material_id": None if current_record is None else current_record["material_id"],
        "cost_per_box_inr": current_payload.get("cost_per_box_inr"),
    }
    return Evaluation(
        context=context,
        requirement=requirement,
        current=current,
        selected_record=selected_record,
        items=items,
        warnings=warnings,
        dataset=dataset,
    )
