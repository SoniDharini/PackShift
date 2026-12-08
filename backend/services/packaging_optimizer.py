"""One decision for Create, Redesign, cost and material optimisation.

Geometry stays in the existing carton engine. This module only decides whether
the current pack should be kept, and it refuses a cardboard swap when the
current plastic pack has to hold a liquid or block moisture.

Board prices come from data/materials.json. Those are planning rates, not
supplier quotes. A separate rate card is not added because that file already
stores thickness, grammage and a price per square metre.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from services.auto_selector import select_material
from services.candidate_service import Evaluation
from services.dataset_service import MaterialDataset
from services.units import money

BARRIER_WORDS = ("bottle", "liquid", "beverage", "oil", "shampoo", "sauce", "juice", "drink", "lotion", "detergent", "water")


def paper_replacement_blocked(evaluation: Evaluation) -> bool:
    name = (evaluation.current.get("material_name") or "").lower()
    if not re.search(r"\b(plastic|pet|polymer|hdpe|pvc)\b", name):
        return False
    if evaluation.requirement.get("moisture_resistance_required"):
        return True
    text = f"{evaluation.context.product_name} {evaluation.context.category}".lower()
    return any(re.search(rf"\b{word}\b", text) for word in BARRIER_WORDS)


def calibrated_same_material_cost(current_cost: float, current_area: float, new_area: float, material_cost_share: float | None) -> float | None:
    """Scale only the material share of a known price when the board and process stay the same.

    The share has to be supplied from configuration. Nothing here invents one.
    """
    if material_cost_share is None or current_cost <= 0 or current_area <= 0 or new_area <= 0:
        return None
    share = Decimal(str(material_cost_share))
    if share < 0 or share > 1:
        return None
    ratio = Decimal(str(new_area)) / Decimal(str(current_area))
    estimate = Decimal(str(current_cost)) * ((Decimal(1) - share) + share * ratio)
    return money(estimate)


def optimize_packaging(request: dict[str, Any], dataset: MaterialDataset, policy: dict[str, Any]) -> dict[str, Any]:
    """Same entry for a new design and for a redesign. A blocked plastic pack is kept."""
    if _request_blocks_paper(request):
        result = _keep_barrier(request)
    else:
        result = select_material(request, dataset, policy)
    if _use_live_research(request):
        return apply_live_research(result, request, policy)
    return _with_planning_method(result, request)


def _use_live_research(request: dict[str, Any]) -> bool:
    """Live research replaces catalogue rates. An explicit test price stays on the calculator."""
    from services.groq_service import _settings

    settings = _settings()
    if not (settings["browser"] and settings["enabled"] and settings["key"]):
        return False
    for row in request.get("candidate_materials") or []:
        if row.get("price_per_box_inr") or row.get("quoted_price_per_box_inr") or row.get("price_per_kg_inr") or row.get("price_per_m2_inr"):
            return False
    return True


def apply_live_research(result: dict[str, Any], request: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """Replace a catalogue price with a page-verified market price, or keep the current pack."""
    from services.cost_optimizer import savings
    from services.web_research_service import UNAVAILABLE, research_market

    research = research_market(request)
    result["recommendation_method"] = research["method"]
    result["planning_note"] = research["note"]
    result["sources"] = research.get("sources") or []
    if result.get("status") == "barrier_retained":
        return result
    suitable = [row for row in research["candidates"] if row.get("verified_unit_price_inr") and row.get("suitability") != "unsuitable"]
    current = (request.get("current_packaging") or {}).get("cost_per_box_inr")
    quantity = int(request.get("quantity") or 1)
    if not research["available"]:
        return _live_unavailable(result, current, research.get("note") or UNAVAILABLE)
    if not suitable:
        return _retain_current(result, request, current, "No lower-cost suitable alternative could be established using available market information.")
    best = min(suitable, key=lambda row: row["verified_unit_price_inr"])
    threshold = policy.get("improvement_threshold", {}).get("cost_percent", 2)
    saving = savings(current, best["verified_unit_price_inr"], quantity) if current is not None else None
    if saving and (saving["direction"] != "decrease" or (saving["percent"] or 0) < threshold):
        retained = _retain_current(result, request, current, "No lower-cost suitable alternative could be established using available market information.")
        if _plastic_name(request) and best["verified_unit_price_inr"] > float(current):
            retained["environmental_alternative"] = _auto_material(best, quantity)
            retained["planning_note"] = (
                f"{best['material_name']} is a separate paper-based option at ₹{best['verified_unit_price_inr']:.2f} per carton. "
                "It is not a cost saving. Environmental superiority is only as strong as the cited page."
            )
        return retained
    recommended = _auto_material(best, quantity)
    result["decision"] = "change_material"
    result["status"] = "verified_market_price"
    result["recommended_material"] = recommended
    result["alternative"] = None
    result["extra_cost"] = None
    result["savings"] = saving
    result["current_unit_cost_inr"] = current
    result["message"] = (
        f"{best['material_name']} is supported by a price on {best['source_url']}. "
        "This is a market reference, not a supplier quotation."
    )
    result["material_reason"] = best.get("evidence") or result["message"]
    result["sustainability_status"] = "source_evidence_only"
    return result


def research_view(candidate: dict[str, Any], quantity: int) -> dict[str, Any]:
    unit = candidate["verified_unit_price_inr"]
    order = money(Decimal(str(unit)) * Decimal(quantity))
    basis = f"Verified {candidate['price_basis'].replace('_', ' ')} on the cited page. Not a supplier quotation."
    return {
        "material_id": candidate["candidate_id"],
        "material_name": candidate["material_name"],
        "material_category": "other",
        "found_in_dataset": False,
        "is_current": False,
        "data_status": "verified_page",
        "configuration": {"ply": None, "board_gsm": None, "board_thickness_mm": None, "outer_mm": None, "internal_mm": None, "sheet_area_m2": None},
        "unit_cost_inr": unit,
        "order_cost_inr": order,
        "cost": {"status": "estimated", "unit_cost_inr": unit, "order_cost_inr": order, "missing": [], "pricing_basis": basis, "included": ["price text found on the cited page"], "not_included": ["taxes", "delivery"]},
        "compatibility": {"status": "eligible", "label": "Verified", "reasons": [candidate.get("evidence") or "The cited page contains this price."], "limitations": candidate["limitations"], "checks": []},
        "source": candidate["source_url"],
        "source_url": candidate["source_url"],
        "explanation": candidate.get("evidence") or "",
        "pricing_basis": basis,
        "labels": ["Verified market price"],
        "savings": None,
        "baseline": None,
        "sustainability_score": None,
        "environmental_benefit": None,
        "limitations": candidate["limitations"],
    }


def overlay_market_result(result: dict[str, Any], request: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """Cost and material pages share one verified research result and drop catalogue prices."""
    from services.cost_optimizer import savings
    from services.web_research_service import research_market

    research = research_market(request)
    _clear_catalogue(result)
    suitable = [row for row in research["candidates"] if row.get("verified_unit_price_inr") and row.get("suitability") != "unsuitable"]
    current = (request.get("current_packaging") or {}).get("cost_per_box_inr")
    quantity = int(request.get("quantity") or 1)
    preference = str(request.get("preference") or "balanced")
    threshold = policy.get("improvement_threshold", {}).get("cost_percent", 2)
    best = min(suitable, key=lambda row: row["verified_unit_price_inr"]) if suitable else None
    saving = savings(current, best["verified_unit_price_inr"], quantity) if best and current is not None else None
    cheaper = bool(saving and saving["direction"] == "decrease" and (saving["percent"] or 0) >= threshold)
    product = str((request.get("product") or {}).get("name") or "this product")
    material_choice = _material_choice(request, research, best, cheaper, preference)
    cost_view = research_view(best, quantity) if best and (cheaper or current is None) else None
    if cost_view and saving and cheaper:
        cost_view["savings"] = saving
        cost_view["labels"] = ["Lower Cost"]
    if "market_benchmarks" in result:
        result["recommendation"] = cost_view
        result["savings"] = saving if cheaper else None
        result["pricing_note"] = research["note"]
        result["message"] = _market_message(request, research, best, cheaper, current)
        result["status"] = "live_unavailable" if not research["available"] else ("success" if cost_view else "insufficient_evidence")
        if current is not None:
            result["baseline"] = {"type": "current_supplier_cost", "cost_per_box_inr": float(current), "label": "What you pay now per box"}
    if "options" in result and isinstance(result.get("cost"), dict):
        shown = material_choice["view"]
        if shown and saving and cheaper and shown.get("material_id") == (cost_view or {}).get("material_id"):
            shown["savings"] = saving
        result["options"] = [shown] if shown else []
        result["cost"]["recommendation"] = cost_view
        result["cost"]["savings"] = saving if cheaper else None
        result["cost"]["message"] = _market_message(request, research, best, cheaper, current)
        result["planning_note"] = material_choice["reason"]
        result["message"] = material_choice["reason"] if preference != "lowest_cost" else result["cost"]["message"]
        if not research["available"]:
            result["status"] = "live_unavailable"
            result["message"] = research["note"]
        elif shown:
            result["status"] = "success"
        elif preference == "lowest_cost":
            result["status"] = "insufficient_evidence"
        elif _current_is_paper(request):
            result["status"] = "already_sustainable"
            result["message"] = "Your current material is already a suitable sustainable option. No material change is recommended."
        else:
            result["status"] = "insufficient_evidence"
            result["message"] = f"No better sustainable alternative could be established for {product}."
    result["recommendation_method"] = "groq_live_search" if research.get("available") else "live_unavailable"
    result["research_status"] = "success" if research.get("available") else "unavailable"
    result["sources"] = research.get("sources") or []
    return result


def _clear_catalogue(result: dict[str, Any]) -> None:
    targets = [result]
    if isinstance(result.get("cost"), dict):
        targets.append(result["cost"])
    for target in targets:
        for key in ("needs_price", "needs_confirmation", "not_suitable", "alternatives", "market_benchmarks", "missing_information"):
            if key in target:
                target[key] = []
        if "recommendation" in target and "options" not in result:
            target["recommendation"] = None
    result["environmental_alternative"] = None
    if "options" in result:
        result["options"] = []


def _material_choice(request: dict[str, Any], research: dict[str, Any], best: dict[str, Any] | None, cheaper: bool, preference: str) -> dict[str, Any]:
    quantity = int(request.get("quantity") or 1)
    if not research.get("available"):
        return {"view": None, "reason": research.get("note") or ""}
    if preference == "lowest_cost":
        if best and (cheaper or (request.get("current_packaging") or {}).get("cost_per_box_inr") is None):
            view = research_view(best, quantity)
            view["labels"] = ["Lower Cost"]
            return {"view": view, "reason": f"{best['material_name']} is the lowest verified price for this product. Source: {best['source_url']}."}
        return {"view": None, "reason": "No lower-cost suitable alternative could be established using available market information."}
    if preference == "most_sustainable":
        if _current_is_paper(request) and not cheaper:
            return {"view": None, "reason": "Your current material is already a suitable sustainable option. No material change is recommended."}
        if best:
            view = research_view(best, quantity)
            view["labels"] = ["More Sustainable"]
            view["environmental_benefit"] = best.get("evidence") or "The cited page is the evidence for this option."
            if not cheaper and (request.get("current_packaging") or {}).get("cost_per_box_inr") is not None:
                view["savings"] = None
                return {"view": view, "reason": f"{best['material_name']} is a paper-based option supported by {best['source_url']}. It costs ₹{best['verified_unit_price_inr']:.2f}, which is more than the current pack, so it is not a cost saving."}
            return {"view": view, "reason": f"{best['material_name']} is the researched alternative for this product. {best.get('evidence') or ''}".strip()}
        return {"view": None, "reason": "No better sustainable alternative could be established."}
    if best and cheaper:
        view = research_view(best, quantity)
        view["labels"] = ["Best Balance"]
        return {"view": view, "reason": f"{best['material_name']} is cheaper on the cited page and suitable to compare for this product."}
    if _current_is_paper(request):
        return {"view": None, "reason": "Your current material is already a suitable sustainable option. No material change is recommended."}
    return {"view": None, "reason": "No better sustainable alternative could be established."}


def _market_message(request: dict[str, Any], research: dict[str, Any], best: dict[str, Any] | None, cheaper: bool, current: Any) -> str:
    if not research["available"]:
        return research["note"]
    if best and cheaper:
        return f"{best['material_name']} is the lowest verified suitable price. Source: {best['source_url']}."
    if best and current is None:
        return f"{best['material_name']} has a verified market reference of ₹{best['verified_unit_price_inr']:.2f}. This is not a supplier quotation."
    return "No lower-cost suitable alternative could be established using available market information."


def _sustainability_message(request: dict[str, Any], research: dict[str, Any], best: dict[str, Any] | None, cheaper: bool) -> str:
    if not research["available"]:
        return research["note"]
    if best and cheaper:
        return f"Recommended material: {best['material_name']}. {best.get('evidence') or 'The cited page supports this price.'}"
    current = ((request.get("current_packaging") or {}).get("material_name") or "").lower()
    if re.search(r"recycl", current) and re.search(r"cardboard|corrugat|paper|kraft", current):
        return "Your current packaging material is already a suitable sustainable option among the alternatives evaluated."
    return "No better sustainable alternative could be established."


def _auto_material(candidate: dict[str, Any], quantity: int) -> dict[str, Any]:
    unit = candidate["verified_unit_price_inr"]
    return {
        "material_id": candidate["candidate_id"],
        "material_name": candidate["material_name"],
        "preset_id": None,
        "retain_existing": False,
        "thickness_mm": None,
        "price_per_m2_inr": None,
        "conversion_cost_per_box_inr": None,
        "insert_cost_per_box_inr": None,
        "unit_cost_inr": unit,
        "order_cost_inr": money(Decimal(str(unit)) * Decimal(quantity)),
        "pricing_basis": f"Verified on {candidate['source_url']}. Not a supplier quotation.",
        "pricing_method": "verified_page_price",
    }


def _retain_current(result: dict[str, Any], request: dict[str, Any], current: Any, message: str) -> dict[str, Any]:
    quantity = int(request.get("quantity") or 1)
    name = (request.get("current_packaging") or {}).get("material_name") or "Your current packaging"
    result["decision"] = "keep_existing"
    result["status"] = "already_lowest_cost"
    result["message"] = message
    result["material_reason"] = _sustainability_message(request, {"available": True, "candidates": []}, None, False)
    result["savings"] = None
    result["alternative"] = None
    result["extra_cost"] = None
    result["recommended_material"] = {
        "material_id": "current_packaging",
        "material_name": name,
        "preset_id": None,
        "retain_existing": True,
        "thickness_mm": None,
        "price_per_m2_inr": None,
        "conversion_cost_per_box_inr": None,
        "insert_cost_per_box_inr": None,
        "unit_cost_inr": current,
        "order_cost_inr": None if current is None else money(Decimal(str(current)) * Decimal(quantity)),
        "pricing_basis": "The price entered for the current pack.",
        "pricing_method": "current_supplier_cost",
    }
    return result


def _current_is_paper(request: dict[str, Any]) -> bool:
    current = ((request.get("current_packaging") or {}).get("material_name") or "").lower()
    return re.search(r"cardboard|corrugat|paper|kraft", current) is not None


def _live_unavailable(result: dict[str, Any], current: Any, message: str) -> dict[str, Any]:
    result["decision"] = "research_unavailable"
    result["status"] = "live_unavailable"
    result["message"] = message
    result["savings"] = None
    result["alternative"] = None
    result["extra_cost"] = None
    recommended = result.get("recommended_material") or {}
    recommended["preset_id"] = None
    recommended["retain_existing"] = True
    recommended["thickness_mm"] = None
    recommended["unit_cost_inr"] = current
    recommended["price_per_m2_inr"] = None
    recommended["conversion_cost_per_box_inr"] = None
    recommended["pricing_method"] = "unavailable"
    result["recommended_material"] = recommended
    return result


def _plastic_name(request: dict[str, Any]) -> bool:
    current = ((request.get("current_packaging") or {}).get("material_name") or "").lower()
    return re.search(r"\b(plastic|pet|polymer|hdpe|pvc)\b", current) is not None


def retain_existing_recommendation(result: dict[str, Any], evaluation: Evaluation, policy: dict[str, Any]) -> dict[str, Any]:
    """Do not present a more expensive board as the recommendation when the user already pays less."""
    if paper_replacement_blocked(evaluation):
        result["options"] = []
        result["status"] = "barrier_retained"
        result["message"] = (
            "Your current plastic packaging requires moisture or liquid protection, "
            "so a direct cardboard replacement is not recommended."
        )
        return result
    current = evaluation.current.get("cost_per_box_inr")
    if current is None or not result.get("options"):
        return result
    threshold = policy.get("improvement_threshold", {}).get("cost_percent", 2)
    cheaper = [
        option
        for option in result["options"]
        if option.get("savings") and option["savings"]["direction"] == "decrease" and (option["savings"]["percent"] or 0) >= threshold
    ]
    if cheaper:
        result["options"] = cheaper
        return result
    dearer = result["options"][0]
    result["options"] = []
    result["status"] = "already_lowest_cost"
    extra = ""
    if dearer.get("unit_cost_inr") is not None:
        extra = f" {dearer['material_name']} was estimated at ₹{dearer['unit_cost_inr']:.2f} per carton, which is more than you pay now."
    current_name = (evaluation.current.get("material_name") or "").lower()
    plastic = re.search(r"\b(plastic|pet|polymer|hdpe|pvc)\b", current_name) is not None
    if plastic and dearer.get("unit_cost_inr") is not None:
        result["environmental_alternative"] = {**dearer, "labels": ["Paper-based alternative"]}
        extra += " It is shown as a paper-based planning option, not as a cost saving and not as a certified sustainability score."
    result["message"] = "No lower-cost suitable alternative was found." + extra
    return result


def _with_planning_method(result: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
    from services.groq_service import planning_advice

    advice = planning_advice(request)
    result["recommendation_method"] = advice["method"]
    result["planning_note"] = advice["note"]
    accepted = advice.get("accepted") or []
    if accepted:
        result["ai_candidates"] = accepted
    return result


def _request_blocks_paper(request: dict[str, Any]) -> bool:
    current = ((request.get("current_packaging") or {}).get("material_name") or "").lower()
    if not re.search(r"\b(plastic|pet|polymer|hdpe|pvc)\b", current):
        return False
    if (request.get("requirements") or {}).get("moisture_resistance_required"):
        return True
    product = request.get("product") or {}
    text = f"{product.get('name', '')} {product.get('category', '')}".lower()
    return any(re.search(rf"\b{word}\b", text) for word in BARRIER_WORDS)


def _keep_barrier(request: dict[str, Any]) -> dict[str, Any]:
    current = request.get("current_packaging") or {}
    cost = current.get("cost_per_box_inr")
    quantity = int(request.get("quantity") or 1)
    return {
        "status": "barrier_retained",
        "decision": "keep_existing",
        "message": "Your current plastic packaging requires moisture or liquid protection, so a direct cardboard replacement is not recommended.",
        "explanation": "Cardboard was not offered as a replacement because this pack has to hold a liquid or keep moisture out.",
        "cost_status": "already_lowest_cost",
        "recommended_material": {
            "material_id": "current_packaging",
            "material_name": current.get("material_name") or "Your current packaging",
            "preset_id": None,
            "retain_existing": True,
            "thickness_mm": None,
            "price_per_m2_inr": None,
            "conversion_cost_per_box_inr": None,
            "insert_cost_per_box_inr": None,
            "unit_cost_inr": cost,
            "order_cost_inr": None if cost is None else money(Decimal(str(cost)) * Decimal(quantity)),
            "pricing_basis": "The price entered for the current pack.",
            "pricing_method": "current_supplier_cost",
        },
        "alternative": None,
        "savings": None,
        "extra_cost": None,
        "current_unit_cost_inr": cost,
        "current_material": {"entered_name": current.get("material_name"), "material_category": "plastic"},
        "sustainability_status": "insufficient_evidence",
        "material_reason": "A cardboard replacement was not evaluated because the current pack has a barrier function.",
        "alternatives": [],
        "limitations": ["Shipping protection has not been tested."],
    }
