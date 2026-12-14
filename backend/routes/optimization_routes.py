"""Cost and sustainable-material optimisation routes.

These routes are separate from carton generation. If anything here fails, the
existing /api/redesign and /api/optimise routes are unaffected.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from services import cost_optimizer, material_optimizer, recommendation_service
from services.packaging_optimizer import optimize_packaging
from services.candidate_service import evaluate
from services.dataset_service import MaterialDataset, get_dataset, load_policy
from services.packaging_adapter import packaging_summary

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/optimization", tags=["optimization"])


class Axis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    length: float = Field(gt=0, le=5000)
    width: float = Field(gt=0, le=5000)
    height: float = Field(gt=0, le=5000)


class Clearance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    length: float = Field(ge=0, le=500)
    width: float = Field(ge=0, le=500)
    height: float = Field(ge=0, le=500)


class Product(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=80)
    dimensions_mm: Axis
    weight_g: float = Field(gt=0, le=100_000)
    fragility: Literal["low", "medium", "high"]
    clearance_mm: Clearance


class CurrentPackaging(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_name: str | None = Field(default=None, max_length=120)
    cost_per_box_inr: float | None = Field(default=None, gt=0, le=100_000)


class SelectedMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    board_thickness_mm: float | None = Field(default=None, gt=0, le=30)


class Requirements(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_ect_value: float | None = Field(default=None, gt=0)
    ect_unit: str | None = Field(default=None, max_length=20)
    min_bct_value: float | None = Field(default=None, gt=0)
    bct_unit: str | None = Field(default=None, max_length=20)
    moisture_resistance_required: bool = False
    food_contact_required: bool | None = None
    printing_required: bool = False


class CandidateMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    material_category: Literal["corrugated_board", "paperboard", "plastic", "molded_pulp", "foam", "other", "unknown"] = "unknown"
    thickness_mm: float | None = Field(default=None, gt=0, le=30)
    board_gsm: float | None = Field(default=None, ge=50, le=5000)
    price_per_kg_inr: float | None = Field(default=None, gt=0, le=10_000)
    price_per_m2_inr: float | None = Field(default=None, gt=0, le=100_000)
    price_per_box_inr: float | None = Field(default=None, gt=0, le=100_000)
    insert_cost_per_box_inr: float | None = Field(default=None, ge=0, le=100_000)
    conversion_cost_per_box_inr: float | None = Field(default=None, ge=0, le=100_000)
    ect_value: float | None = Field(default=None, gt=0)
    ect_unit: str | None = Field(default=None, max_length=20)
    recycled_content_pct: float | None = Field(default=None, ge=0, le=100)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a material name.")
        return value.strip()


class ReportedResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    internal_mm: Axis | None = None
    outer_mm: Axis | None = None
    sheet_area_m2: float | None = Field(default=None, gt=0)


class OptimizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: Product
    quantity: int = Field(ge=1, le=1_000_000)
    current_packaging: CurrentPackaging | None = None
    selected_material: SelectedMaterial | None = None
    requirements: Requirements | None = None
    candidate_materials: list[CandidateMaterial] = Field(default_factory=list, max_length=10)
    preference: Literal["lowest_cost", "most_sustainable", "balanced"] = "balanced"
    reported_result: ReportedResult | None = None


def dataset_dependency() -> MaterialDataset:
    return get_dataset()


def _payload(body: OptimizationRequest) -> dict[str, Any]:
    payload = body.model_dump()
    for entry in payload["candidate_materials"]:
        entry["quoted_price_per_box_inr"] = entry.pop("price_per_box_inr")
    return payload


def _unavailable(message: str) -> JSONResponse:
    return JSONResponse(status_code=503, content={"status": "error", "errors": [{"field": "service", "message": message}]})


def _with_planning_boards(payload: dict[str, Any], dataset: MaterialDataset) -> dict[str, Any]:
    """Add the priced board profiles when the dataset rows have no usable price.

    SecureShip listings identify a board category but do not carry thickness or a
    rate. The boards in materials.json are planning estimates and stay labelled
    that way. They are not added when the dataset itself failed to load.
    """
    if not dataset.available:
        return payload
    from services.auto_selector import _candidate_payload, catalogue_candidates
    from services.material_resolver import resolve_material

    current_name = (payload.get("current_packaging") or {}).get("material_name")
    resolution = resolve_material(current_name, dataset) if current_name else None
    scope = resolution if resolution and resolution.get("corrugated") else None
    boards = [
        _candidate_payload(row)
        for row in catalogue_candidates(scope)
        if row.get("price_per_m2_inr") is not None
    ]
    return {**payload, "candidate_materials": [*payload.get("candidate_materials", []), *boards]}


def _run(body: OptimizationRequest, dataset: MaterialDataset, build: Callable[..., dict[str, Any]], *, include_boards: bool = False) -> dict[str, Any] | JSONResponse:
    try:
        policy = load_policy()
        payload = _payload(body)
        from services.packaging_optimizer import _use_live_research, overlay_market_result

        # Decide live research before injecting planning boards. Boards carry
        # price_per_m2_inr and would make _use_live_research always return False.
        live = include_boards and _use_live_research(payload)
        if include_boards and not live:
            payload = _with_planning_boards(payload, dataset)
        evaluation = evaluate(payload, dataset, policy)
        result = build(evaluation, policy)
        if live:
            result = overlay_market_result(result, payload, policy)
    except Exception:  # noqa: BLE001 - an optimiser failure must not surface as a crash
        logger.exception("Optimisation failed")
        return _unavailable("The optimisation service could not complete this request. Your packaging design is not affected.")
    sources = [{"name": source, "url": source, "use": "Live research source"} for source in result.get("sources") or []] if live else dataset.sources()
    return {
        **result,
        "packaging": packaging_summary(evaluation.context),
        "data_sources": sources,
        "dataset_available": dataset.available,
        "warnings": [] if live else evaluation.warnings,
    }


@router.post("/auto")
def auto_select(body: OptimizationRequest, dataset: MaterialDataset = Depends(dataset_dependency)) -> Any:
    try:
        return optimize_packaging(_payload(body), dataset, load_policy())
    except Exception:
        logger.exception("Automatic material selection failed")
        return _unavailable("A packaging size can still be estimated. The material recommendation could not be completed.")


@router.post("/cost")
def optimize_cost(body: OptimizationRequest, dataset: MaterialDataset = Depends(dataset_dependency)) -> Any:
    return _run(body, dataset, cost_optimizer.summarize, include_boards=True)


@router.post("/material")
def optimize_material(body: OptimizationRequest, dataset: MaterialDataset = Depends(dataset_dependency)) -> Any:
    return _run(body, dataset, lambda evaluation, policy: material_optimizer.summarize(evaluation, policy), include_boards=True)


@router.post("/recommendations")
def recommendations(body: OptimizationRequest, dataset: MaterialDataset = Depends(dataset_dependency)) -> Any:
    return _run(body, dataset, lambda evaluation, policy: recommendation_service.recommend(evaluation, policy, body.preference), include_boards=True)


@router.get("/materials")
def search_materials(q: str = Query(default="", max_length=120), limit: int = Query(default=20, ge=1, le=100), dataset: MaterialDataset = Depends(dataset_dependency)) -> Any:
    try:
        records = dataset.search(q, limit)
    except Exception:  # noqa: BLE001
        logger.exception("Material search failed")
        return _unavailable("The material list is unavailable right now.")
    fields = ("material_id", "material_name", "material_category", "box_style", "ply", "board_gsm", "thickness_mm", "data_status", "source", "region", "last_updated")
    return {
        "status": "success" if dataset.available else "unavailable",
        "materials": [{key: record.get(key) for key in fields} for record in records],
        "dataset_available": dataset.available,
        "warnings": dataset.warnings,
        "data_sources": dataset.sources(),
    }
