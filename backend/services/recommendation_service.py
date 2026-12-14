"""Combine cost and sustainability results into at most three clear options.

Most Affordable is the lowest-cost suitable material that is not more expensive
than the user's current pack (when a current cost is known). More Sustainable is
the highest sustainability score. Best Balance is chosen from the Pareto set.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from services import cost_optimizer, material_optimizer
from services.packaging_optimizer import retain_existing_recommendation
from services.pareto import dominates

if TYPE_CHECKING:
    from services.candidate_service import Evaluation

MOST_AFFORDABLE = "Most Affordable"
MORE_SUSTAINABLE = "More Sustainable"
BEST_BALANCE = "Best Balance"
PAPER_ALT = "Paper-based alternative"
LABEL_ORDER = {
    "lowest_cost": [MOST_AFFORDABLE, BEST_BALANCE, MORE_SUSTAINABLE, PAPER_ALT],
    "most_sustainable": [MORE_SUSTAINABLE, BEST_BALANCE, PAPER_ALT, MOST_AFFORDABLE],
    "balanced": [BEST_BALANCE, MORE_SUSTAINABLE, PAPER_ALT, MOST_AFFORDABLE],
}


def best_balance(scored: list[dict[str, Any]], policy: dict[str, Any]) -> dict[str, Any] | None:
    if not scored:
        return None
    points = {view["material_id"]: {"objectives": {"cost": view["unit_cost_inr"], "score": -view["scores"]["total"]}} for view in scored}
    pareto = [
        view
        for view in scored
        if not any(dominates(points[other["material_id"]], points[view["material_id"]], ["cost", "score"]) for other in scored if other is not view)
    ]
    weights = policy["balance_weights"]
    total = weights["cost"] + weights["sustainability"]

    def value(view: dict[str, Any]) -> float:
        return (weights["cost"] * view["scores"]["criteria"]["cost"] + weights["sustainability"] * view["scores"]["total"]) / total

    return min(pareto, key=lambda view: (-round(value(view), 6), view["unit_cost_inr"], str(view["material_id"])))


def _beats_current(unit_cost: float | None, baseline: dict[str, Any] | None, threshold_pct: float) -> bool:
    if unit_cost is None or not baseline or baseline.get("cost_per_box_inr") is None:
        return True  # no current cost → board can be "most affordable" among boards
    current = float(baseline["cost_per_box_inr"])
    if current <= 0:
        return True
    return (current - float(unit_cost)) / current * 100 >= threshold_pct


def _option(view: dict[str, Any], labels: list[str], evaluation: Evaluation, cost_result: dict[str, Any]) -> dict[str, Any]:
    baseline = cost_result.get("baseline")
    saving = None if baseline is None else cost_optimizer.savings(baseline["cost_per_box_inr"], view.get("unit_cost_inr"), evaluation.context.quantity)
    # Never keep "Most Affordable" when the option costs more than the current pack.
    if saving and saving["direction"] == "increase" and MOST_AFFORDABLE in labels:
        labels = [label for label in labels if label != MOST_AFFORDABLE]
        if not labels:
            labels = [PAPER_ALT]
    reasons = []
    if MOST_AFFORDABLE in labels:
        reasons.append("lowest estimated cost among suitable materials")
    if MORE_SUSTAINABLE in labels:
        reasons.append("highest sustainability score among scored materials")
    if BEST_BALANCE in labels and MOST_AFFORDABLE not in labels:
        reasons.append("the best available trade-off among suitable board options")
    elif BEST_BALANCE in labels and len(labels) == 1:
        reasons.append("the best trade-off between cost and sustainability")
    if PAPER_ALT in labels and not reasons:
        reasons.append("a paper-based planning alternative to plastic packaging")
    if reasons:
        explanation = f"{view['material_name']} has the {' and the '.join(reasons)}."
    else:
        explanation = f"{view['material_name']} is a suitable planning option."
    if saving and saving["direction"] == "increase":
        explanation += (
            f" It costs ₹{abs(saving['per_box_inr']):.2f} more per box than your current packaging, "
            "so it is not a cost saving."
        )
    elif saving and saving["direction"] == "decrease":
        explanation += f" It could save ₹{saving['per_box_inr']:.2f} per box."
    return {
        "labels": labels,
        "material_id": view["material_id"],
        "material_name": view["material_name"],
        "configuration": view["configuration"],
        "unit_cost_inr": view.get("unit_cost_inr"),
        "order_cost_inr": view.get("order_cost_inr"),
        "savings": saving,
        "baseline": baseline,
        "sustainability_score": None if not view.get("scores") else view["scores"]["total"],
        "environmental_benefit": material_optimizer.benefit_text(view) if view.get("sustainability") else None,
        "sustainability": view.get("sustainability"),
        "compatibility": view["compatibility"],
        "pricing_basis": view["cost"].get("pricing_basis"),
        "explanation": explanation,
        "limitations": view["compatibility"]["limitations"],
    }


def recommend(evaluation: Evaluation, policy: dict[str, Any], preference: str = "balanced") -> dict[str, Any]:
    cost_result = cost_optimizer.summarize(evaluation, policy)
    scoring = material_optimizer.score_candidates(evaluation, policy)
    material_result = material_optimizer.summarize(evaluation, policy, scoring)
    views = {view["material_id"]: view for view in scoring["views"]}
    threshold = float(policy.get("improvement_threshold", {}).get("cost_percent", 2))
    baseline = cost_result.get("baseline")
    picks: dict[str, list[str]] = {}

    affordable = cost_result.get("recommendation")
    if affordable and _beats_current(affordable.get("unit_cost_inr"), baseline, threshold):
        picks.setdefault(affordable["material_id"], []).append(MOST_AFFORDABLE)

    sustainable = material_result.get("recommendation")
    if sustainable:
        picks.setdefault(sustainable["material_id"], []).append(MORE_SUSTAINABLE)

    balance = best_balance(scoring["scored"], policy)
    if balance:
        picks.setdefault(balance["material_id"], []).append(BEST_BALANCE)

    order = LABEL_ORDER.get(preference, LABEL_ORDER["balanced"])
    options = []
    for material_id, labels in picks.items():
        view = views.get(material_id)
        if not view:
            continue
        options.append(_option(view, sorted(labels, key=lambda item: order.index(item) if item in order else 99), evaluation, cost_result))
    options.sort(key=lambda option: min((order.index(label) if label in order else 99) for label in option["labels"]))
    options = options[: policy["max_recommendations"]]

    # When every board is dearer than plastic, cost picks are empty (Most Affordable
    # is withheld). Still seed a board option so retain_existing can present an honest
    # paper alternative for Best Balance / More Sustainable.
    if not options and affordable:
        current_name = (evaluation.current.get("material_name") or "").lower()
        plastic = re.search(r"\b(plastic|pet|polymer|hdpe|pvc)\b", current_name) is not None
        if plastic and preference in {"most_sustainable", "balanced"}:
            view = views.get(affordable["material_id"])
            if view:
                seed_labels = ["More Sustainable", PAPER_ALT] if preference == "most_sustainable" else ["Best Balance", PAPER_ALT]
                options = [_option(view, seed_labels, evaluation, cost_result)]

    if not options:
        source = cost_result if cost_result["status"] not in {"success", "already_lowest_cost"} else (
            material_result if material_result.get("status") != "success" else cost_result
        )
        status, message = source["status"], source["message"]
    else:
        status = "success"
        if len(options) == 1:
            message = f"One suitable option stands out: {options[0]['material_name']} ({', '.join(options[0]['labels'])})."
        else:
            message = f"{len(options)} suitable options found."
        if not sustainable:
            message += f" {material_result['message']}"

    result = retain_existing_recommendation(
        {
            "status": status,
            "message": message,
            "preference": preference,
            "options": options,
            "cost": cost_result,
            "material": material_result,
        },
        evaluation,
        policy,
    )
    # Avoid Groq on this path — live research is optional elsewhere; planning rates stay fast.
    result["recommendation_method"] = "planning_rates"
    result["planning_note"] = "Recommendations use PackShift planning rates and the material dataset."
    shown = (result.get("options") or [None])[0] or result.get("environmental_alternative")
    result["material_optimization"] = {
        "status": result.get("status") or material_result.get("status"),
        "reason": result.get("message") or material_result.get("message") or "",
        "current_material": evaluation.current.get("material_name"),
        "recommended_material": None if not shown else shown.get("material_name"),
        "estimated_cost": None if not shown else shown.get("unit_cost_inr"),
        "environmental_advantage": None if not shown else shown.get("environmental_benefit"),
        "suitability_status": None if not shown else (shown.get("compatibility") or {}).get("status"),
        "protection_note": None if not shown else ((shown.get("limitations") or [None])[0]),
    }
    savings = None if not shown else shown.get("savings")
    result["cost_optimization"] = {
        "status": cost_result.get("status"),
        "reason": cost_result.get("message") or "",
        "current_cost": None if not baseline else baseline.get("cost_per_box_inr"),
        "recommended_cost": None if not shown else shown.get("unit_cost_inr"),
        "recommended_material": None if not shown else shown.get("material_name"),
        "savings_per_unit": None if not savings else savings.get("per_box_inr"),
        "total_savings": None if not savings else savings.get("total_inr"),
    }
    return result
