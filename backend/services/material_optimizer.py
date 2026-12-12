"""Rank suitable materials by a transparent sustainability score.

Criteria and default weights live in data/optimization_policy.json:
carbon 35%, recyclability 25%, recycled content 20%, weight 10%, cost 10%.

    carbon_kg_per_box = material_weight_kg × carbon_factor   (kg CO2e/kg only)

Lower-is-better criteria (carbon, weight, cost) are min-max normalised to 0-100.
Recycled content is already a 0-100 percentage. Recyclability uses the policy
map. When every candidate has the same value the criterion scores 100 for all.
A material missing any criterion gets no score, and carbon values with different
lifecycle boundaries or scenarios are never ranked against each other.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from services.compatibility_service import ELIGIBLE
from services.cost_optimizer import candidate_view, material_weight_kg

if TYPE_CHECKING:
    from services.candidate_service import Evaluation

CRITERIA_LABELS = {
    "carbon": "Carbon footprint",
    "recyclability": "Recyclability",
    "recycled_content": "Recycled content",
    "weight": "Material efficiency",
    "cost": "Cost",
}
RECYCLABILITY_LABELS = {
    "widely_recyclable": "Widely recyclable",
    "recyclable_where_facilities_exist": "Recyclable where facilities exist",
    "not_recyclable": "Not recyclable",
}


def _unit(value: Any) -> str:
    return str(value or "").replace(" ", "").lower()


def _lower_is_better(values: dict[str, float]) -> dict[str, float]:
    low, high = min(values.values()), max(values.values())
    if high - low <= 1e-12:
        return {key: 100.0 for key in values}
    return {key: (high - value) / (high - low) * 100 for key, value in values.items()}


def _carbon(record: dict[str, Any], weight: Decimal | None, policy: dict[str, Any]) -> dict[str, Any]:
    factor = record.get("carbon_factor")
    if factor is None:
        return {"status": "missing", "detail": "No carbon factor is recorded."}
    if _unit(record.get("carbon_factor_unit")) != _unit(policy["comparable_carbon_unit"]):
        return {"status": "incompatible_unit", "detail": f"The carbon factor is in {record.get('carbon_factor_unit') or 'an unstated unit'}, not {policy['comparable_carbon_unit']}."}
    if not record.get("lifecycle_boundary"):
        return {"status": "missing_boundary", "detail": "The carbon factor has no lifecycle boundary, so it can't be compared."}
    if weight is None:
        return {"status": "missing_weight", "detail": "Board GSM is needed to turn the carbon factor into a value per box."}
    per_box = weight * Decimal(str(factor))
    return {
        "status": "available",
        "kg_co2e_per_box": float(per_box.quantize(Decimal("0.000001"))),
        "factor": factor,
        "unit": record.get("carbon_factor_unit"),
        "lifecycle_boundary": record["lifecycle_boundary"],
        "scenario": record.get("environmental_scenario"),
        "source": record.get("environmental_source"),
    }


def _end_of_life(evaluation: Evaluation, record: dict[str, Any], weight: Decimal | None, policy: dict[str, Any]) -> dict[str, Any] | None:
    dataset = evaluation.dataset
    name = record.get("warm_material")
    if dataset is None or not name or weight is None:
        return None
    settings = policy["warm_end_of_life"]
    baseline = dataset.warm_factor(name, settings["baseline_pathway"])
    alternate = dataset.warm_factor(name, settings["alternate_pathway"])
    if not baseline or not alternate:
        return None
    difference = (Decimal(str(alternate["factor_kg_co2e_per_kg"])) - Decimal(str(baseline["factor_kg_co2e_per_kg"]))) * weight
    return {
        "warm_material": name,
        "recycling_vs_landfill_kg_co2e_per_box": float(difference.quantize(Decimal("0.000001"))),
        "note": (
            "US EPA WARM end-of-life estimate: recycling instead of landfilling this box. "
            "It describes US waste management, not Indian manufacturing, and is not part of the score."
        ),
        "source": baseline.get("source"),
    }


def attributes(evaluation: Evaluation, item: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    record = item["record"]
    gsm = record.get("board_gsm")
    weight = None if gsm is None else material_weight_kg(evaluation.context.sheet_area_m2, gsm)
    recyclability = record.get("recyclability_status")
    return {
        "material_weight_kg": None if weight is None else float(weight.quantize(Decimal("0.000001"))),
        "carbon": _carbon(record, weight, policy),
        "recyclability_status": recyclability,
        "recyclability_label": RECYCLABILITY_LABELS.get(str(recyclability)),
        "recycled_content_pct": record.get("recycled_content_pct"),
        "end_of_life": _end_of_life(evaluation, record, weight, policy),
    }


def _missing_criteria(view: dict[str, Any], policy: dict[str, Any]) -> list[str]:
    attrs = view["sustainability"]
    weights = policy["sustainability_weights"]
    missing = []
    if attrs["carbon"]["status"] != "available":
        missing.append(CRITERIA_LABELS["carbon"])
    if attrs["recyclability_status"] not in policy["recyclability_scores"]:
        missing.append(CRITERIA_LABELS["recyclability"])
    if attrs["recycled_content_pct"] is None:
        missing.append(CRITERIA_LABELS["recycled_content"])
    if weights.get("weight") and attrs["material_weight_kg"] is None:
        missing.append(CRITERIA_LABELS["weight"])
    if weights.get("cost") and view["unit_cost_inr"] is None:
        missing.append(CRITERIA_LABELS["cost"])
    return missing


def benefit_text(view: dict[str, Any]) -> str:
    attrs = view["sustainability"]
    parts = []
    carbon = attrs["carbon"]
    if carbon["status"] == "available":
        parts.append(f"{carbon['kg_co2e_per_box'] * 1000:.0f} g CO2e per box ({str(carbon['lifecycle_boundary']).replace('_', '-')})")
    if attrs["recycled_content_pct"] is not None:
        parts.append(f"{attrs['recycled_content_pct']:g}% recycled content")
    if attrs["recyclability_label"]:
        parts.append(attrs["recyclability_label"].lower())
    if not parts:
        return "No environmental data recorded."
    text = ", ".join(parts)
    return text[0].upper() + text[1:]


def _reason(view: dict[str, Any], scored: list[dict[str, Any]]) -> str:
    strengths = [CRITERIA_LABELS[key].lower() for key, value in view["scores"]["criteria"].items() if value >= 99.999 and len(scored) > 1]
    text = f"Highest sustainability score ({view['scores']['total']:.1f} of 100) among {len(scored)} suitable material{'s' if len(scored) != 1 else ''} with complete data."
    if strengths:
        text += f" Best or equal best for {', '.join(strengths)}."
    return text


def score_candidates(evaluation: Evaluation, policy: dict[str, Any]) -> dict[str, Any]:
    weights = policy["sustainability_weights"]
    views = []
    for item in evaluation.items:
        view = candidate_view(item)
        view["sustainability"] = attributes(evaluation, item, policy)
        view["scores"] = None
        views.append(view)
    eligible = [view for view in views if view["compatibility"]["status"] == ELIGIBLE]
    complete, incomplete = [], []
    for view in eligible:
        missing = _missing_criteria(view, policy)
        view["missing_criteria"] = missing
        (incomplete if missing else complete).append(view)
    boundaries = {
        (_unit(view["sustainability"]["carbon"]["unit"]), view["sustainability"]["carbon"]["lifecycle_boundary"], view["sustainability"]["carbon"].get("scenario"))
        for view in complete
    }
    comparison_status = "not_enough_data" if not complete else "incompatible_boundaries" if len(boundaries) > 1 else "comparable"
    scored: list[dict[str, Any]] = []
    if comparison_status == "comparable":
        carbon = _lower_is_better({view["material_id"]: view["sustainability"]["carbon"]["kg_co2e_per_box"] for view in complete})
        weight = _lower_is_better({view["material_id"]: view["sustainability"]["material_weight_kg"] for view in complete})
        cost = _lower_is_better({view["material_id"]: view["unit_cost_inr"] for view in complete})
        for view in complete:
            key = view["material_id"]
            criteria = {
                "carbon": carbon[key],
                "recyclability": float(policy["recyclability_scores"][view["sustainability"]["recyclability_status"]]),
                "recycled_content": float(view["sustainability"]["recycled_content_pct"]),
                "weight": weight[key],
                "cost": cost[key],
            }
            total = sum(criteria[name] * weights[name] for name in weights) / sum(weights.values())
            view["scores"] = {"total": round(total, 2), "criteria": {name: round(value, 2) for name, value in criteria.items()}}
        scored = sorted(
            complete,
            key=lambda view: (
                -view["scores"]["total"],
                view["sustainability"]["carbon"]["kg_co2e_per_box"],
                view["unit_cost_inr"],
                str(view["material_id"]),
            ),
        )
        for index, view in enumerate(scored):
            view["rank"] = index + 1
            view["tied"] = any(other is not view and abs(other["scores"]["total"] - view["scores"]["total"]) < 0.005 for other in scored)
            view["environmental_benefit"] = benefit_text(view)
    return {"views": views, "scored": scored, "incomplete": incomplete, "comparison_status": comparison_status}


def summarize(evaluation: Evaluation, policy: dict[str, Any], scoring: dict[str, Any] | None = None) -> dict[str, Any]:
    scoring = scoring or score_candidates(evaluation, policy)
    scored, incomplete, comparison = scoring["scored"], scoring["incomplete"], scoring["comparison_status"]
    views = scoring["views"]
    eligible_count = sum(1 for view in views if view["compatibility"]["status"] == ELIGIBLE)
    best = scored[0] if scored else None
    limitations = [
        "Scores compare only the materials listed here. They are not a certified life-cycle assessment.",
        "Carbon values are compared only when they share the same unit, lifecycle boundary and scenario.",
    ]
    if best:
        status = "success"
        message = f"{best['material_name']} has the best sustainability score among suitable materials."
        if best.get("tied"):
            message += " Another material has the same score; the lower carbon value decided the order."
    elif comparison == "incompatible_boundaries":
        status = "incompatible_data"
        message = "The carbon values use different lifecycle boundaries, so they can't be ranked fairly."
    elif eligible_count and incomplete:
        status = "incomplete_data"
        message = "Suitable materials were found, but they are missing environmental data needed for a score."
    elif eligible_count == 0:
        status = "no_eligible_material"
        message = "No material can be confirmed as suitable yet, so none can be recommended."
    else:
        status = "incomplete_data"
        message = "There is not enough environmental data to compare materials."
    current_view = None
    if evaluation.current.get("material_id"):
        current_view = next((view for view in views if view["material_id"] == evaluation.current["material_id"]), None)
    return {
        "status": status,
        "message": message,
        "current_material": {
            **evaluation.current,
            "sustainability": None if current_view is None else current_view["sustainability"],
            "environmental_benefit": None if current_view is None else benefit_text(current_view),
        },
        "recommendation": None if best is None else {**best, "explanation": _reason(best, scored)},
        "ranked": scored,
        "incomplete": [{**view, "message": f"Missing {', '.join(view['missing_criteria']).lower()}."} for view in incomplete],
        "needs_confirmation": [view for view in views if view["compatibility"]["status"] == "unverified"],
        "not_suitable": [view for view in views if view["compatibility"]["status"] == "ineligible"],
        "comparison_status": comparison,
        "scoring": {"weights": policy["sustainability_weights"], "criteria": CRITERIA_LABELS, "recyclability_scores": policy["recyclability_scores"]},
        "limitations": limitations,
    }
