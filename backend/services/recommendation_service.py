"""Combine cost and sustainability results into at most three clear options.

Most Affordable is the lowest-cost suitable material. More Sustainable is the
highest sustainability score. Best Balance is chosen only from materials that
no other suitable material beats on both cost and score (Pareto set), using the
balance weights in the policy. One material can carry several labels.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from services import cost_optimizer, material_optimizer
from services.packaging_optimizer import retain_existing_recommendation
from services.pareto import dominates

if TYPE_CHECKING:
    from services.candidate_service import Evaluation

MOST_AFFORDABLE = "Most Affordable"
MORE_SUSTAINABLE = "More Sustainable"
BEST_BALANCE = "Best Balance"
LABEL_ORDER = {
    "lowest_cost": [MOST_AFFORDABLE, BEST_BALANCE, MORE_SUSTAINABLE],
    "most_sustainable": [MORE_SUSTAINABLE, BEST_BALANCE, MOST_AFFORDABLE],
    "balanced": [BEST_BALANCE, MOST_AFFORDABLE, MORE_SUSTAINABLE],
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


def _option(view: dict[str, Any], labels: list[str], evaluation: Evaluation, cost_result: dict[str, Any]) -> dict[str, Any]:
    baseline = cost_result.get("baseline")
    saving = None if baseline is None else cost_optimizer.savings(baseline["cost_per_box_inr"], view.get("unit_cost_inr"), evaluation.context.quantity)
    reasons = []
    if MOST_AFFORDABLE in labels:
        reasons.append("lowest estimated cost among suitable materials")
    if MORE_SUSTAINABLE in labels:
        reasons.append("highest sustainability score")
    if BEST_BALANCE in labels and len(labels) == 1:
        reasons.append("the best trade-off between cost and sustainability; no other suitable material is both cheaper and greener")
    explanation = f"{view['material_name']} has the {' and the '.join(reasons)}."
    if saving and saving["direction"] == "increase":
        explanation += f" It costs ₹{abs(saving['per_box_inr']):.2f} more per box than your current packaging."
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
    picks: dict[str, list[str]] = {}
    affordable = cost_result.get("recommendation")
    if affordable:
        picks.setdefault(affordable["material_id"], []).append(MOST_AFFORDABLE)
    sustainable = material_result.get("recommendation")
    if sustainable:
        picks.setdefault(sustainable["material_id"], []).append(MORE_SUSTAINABLE)
    balance = best_balance(scoring["scored"], policy)
    if balance:
        picks.setdefault(balance["material_id"], []).append(BEST_BALANCE)
    order = LABEL_ORDER.get(preference, LABEL_ORDER["balanced"])
    options = [_option(views[material_id], sorted(labels, key=order.index), evaluation, cost_result) for material_id, labels in picks.items()]
    options.sort(key=lambda option: min(order.index(label) for label in option["labels"]))
    options = options[: policy["max_recommendations"]]
    if not options:
        source = cost_result if cost_result["status"] != "success" else material_result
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
    from services.groq_service import _settings, planning_advice

    if not _settings()["browser"]:
        advice = planning_advice(evaluation)
        result["recommendation_method"] = advice["method"]
        result["planning_note"] = advice["note"]
        if advice.get("accepted"):
            result["ai_candidates"] = advice["accepted"]
    return result
