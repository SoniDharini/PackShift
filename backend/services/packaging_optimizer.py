"""One decision for Create, Redesign, cost and material optimisation.

Geometry stays in the existing carton engine. This module only decides whether
the current pack should be kept, and it refuses a cardboard swap when the
current plastic pack has to hold a liquid or block moisture.

Material and price advice comes from one live research pass shared by the
design, cost and material endpoints. The planning rates in data/materials.json
are used only for a supplied quote or when PACKSHIFT_PLANNING_RATES is on.
"""

from __future__ import annotations

import os
import re
import time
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
    if _use_live_research(request):
        return live_design_result(request, policy)
    if _request_blocks_paper(request):
        result = _keep_barrier(request)
    else:
        result = select_material(request, dataset, policy)
    return _with_planning_method(result, request)


def _use_live_research(request: dict[str, Any]) -> bool:
    """Material and price advice comes from live research only when Groq browser search is configured.

    A supplied quote stays on the calculator. Without a key, browser search or an enabled flag,
    the older planning-rate path is used instead of pretending a live comparison ran.
    """
    for row in request.get("candidate_materials") or []:
        if row.get("price_per_box_inr") or row.get("quoted_price_per_box_inr") or row.get("price_per_kg_inr") or row.get("price_per_m2_inr"):
            return False
    from services.groq_service import _settings

    settings = _settings()
    return bool(settings["browser"] and settings["enabled"] and settings["key"])


def _current_cost(request: dict[str, Any]) -> float | None:
    value = (request.get("current_packaging") or {}).get("cost_per_box_inr")
    return None if value is None else float(value)


def _current_name(request: dict[str, Any]) -> str:
    return str((request.get("current_packaging") or {}).get("material_name") or "").strip()


def _current_is_paper(request: dict[str, Any]) -> bool:
    return re.search(r"cardboard|corrugat|paper|kraft|carton|fibre|fiber", _current_name(request).lower()) is not None


def _plastic_name(request: dict[str, Any]) -> bool:
    return re.search(r"\b(plastic|pet|polymer|poly|hdpe|ldpe|pvc)\b", _current_name(request).lower()) is not None


_PLANT_BASED = re.compile(
    r"compost|biodegrad|plant[- ]based|plastic[- ]free|bagasse|bamboo|jute|cotton|cornstarch|corn starch|mushroom|mycelium|"
    r"sugarcane|palm leaf|areca|wood wool|cellulose|glassine|starch|hemp|coir|recycl|renewable"
)


def _improvement(candidate: dict[str, Any], request: dict[str, Any]) -> int:
    """2 when the source supports an environmental gain over the current pack, 1 when it is plausible
    but not confirmed, 0 when none is shown. Being paper or being cheaper is not a gain by itself."""
    if candidate["suitability"] == "unsuitable":
        return 0
    note = (candidate.get("environmental_note") or "").lower()
    supported = candidate["environmental_status"] == "supported"
    recycled = "recycled" in note
    lighter = re.search(r"lighter|lightweight|less material|less board|thinner|fewer", note) is not None
    if _current_is_paper(request) and not _plastic_name(request):
        gain = lighter or (recycled and "recycl" not in _current_name(request).lower())
        return 2 if gain and supported else 0
    if candidate["plastic"]:
        return 2 if recycled and supported else 0
    if candidate["paper_based"]:
        return 2 if supported else 1
    # Plant-based and compostable packs are not paper, but they do replace plastic.
    if _PLANT_BASED.search(f"{candidate.get('material_name') or ''} {candidate.get('packaging_type') or ''} {note}".lower()):
        return 2 if supported else 1
    return 0


def decide(request: dict[str, Any], research: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """Rank the researched candidates once. Cost, material and balance all read this."""
    from services.cost_optimizer import savings

    current = _current_cost(request)
    quantity = int(request.get("quantity") or 1)
    threshold = policy.get("improvement_threshold", {}).get("cost_percent", 2)
    candidates = (research.get("candidates") or []) if research.get("available") else []
    usable = [item for item in candidates if item["suitability"] != "unsuitable"]
    priced = [item for item in usable if item.get("comparable_unit_price_inr") is not None]

    def beats(price: float) -> bool:
        return current is not None and current > 0 and (current - price) / current * 100 >= threshold

    cheapest = min(priced, key=lambda item: item["comparable_unit_price_inr"]) if priced else None
    cheaper = bool(cheapest and beats(cheapest["comparable_unit_price_inr"]))
    strength = {item["candidate_id"]: _improvement(item, request) for item in usable}
    improvers = sorted(
        (item for item in usable if strength[item["candidate_id"]] > 0),
        key=lambda item: (-strength[item["candidate_id"]], item["comparable_unit_price_inr"] is None, item["comparable_unit_price_inr"] or 0),
    )
    try:
        from services.packaging_adapter import build_context

        area = float(build_context(request).sheet_area_m2)
    except Exception:  # noqa: BLE001 - a board-only estimate is optional
        area = None
    low_end = min((item["verified_unit_price_inr"] for item in priced), default=None)
    return {
        "current": current,
        "quantity": quantity,
        "candidates": candidates,
        "usable": usable,
        "priced": priced,
        "cheapest": cheapest,
        "cheaper": cheaper,
        "saving": savings(current, cheapest["comparable_unit_price_inr"], quantity) if cheapest and current is not None else None,
        "uncertain": bool(not cheaper and current is not None and low_end is not None and beats(low_end)),
        "greener": improvers[0] if improvers else None,
        "strength": strength,
        "both": [item for item in improvers if item["comparable_unit_price_inr"] is not None and beats(item["comparable_unit_price_inr"])],
        "area": area,
        "savings_for": lambda price: savings(current, price, quantity) if current is not None and price is not None else None,
    }


def _price_text(candidate: dict[str, Any]) -> str:
    if candidate.get("price_range_inr"):
        low, high = candidate["price_range_inr"]
        return f"₹{low:.2f} to ₹{high:.2f} per carton"
    if candidate.get("comparable_unit_price_inr") is not None:
        return f"₹{candidate['comparable_unit_price_inr']:.2f} per carton"
    return "an unconfirmed price"


def _failure_status(research: dict[str, Any]) -> str:
    reason = research.get("reason")
    if reason in {"rate_limit", "local_limit"}:
        return "rate_limited"
    if reason == "timeout":
        return "timeout"
    if reason in {"authentication", "disabled", "invalid_request"}:
        return "configuration_error"
    return "unavailable"


def cost_decision(request: dict[str, Any], research: dict[str, Any], found: dict[str, Any]) -> dict[str, Any]:
    current, quantity, cheapest, saving = found["current"], found["quantity"], found["cheapest"], found["saving"]
    decision = {
        "status": "no_price", "current_cost": current, "recommended_cost": None, "estimated_price_range": None,
        "recommended_material": None, "savings_per_unit": None, "total_savings": None,
        "reason": "No lower-cost suitable alternative could be established using available market information.",
    }
    if not research.get("available"):
        return {**decision, "status": _failure_status(research), "reason": research.get("note") or ""}
    if not cheapest:
        return decision
    name = cheapest["material_name"]
    if found["cheaper"]:
        firm = cheapest["suitability"] == "suitable"
        decision.update(
            status="savings_found" if firm else "savings_preliminary",
            recommended_cost=cheapest["comparable_unit_price_inr"], estimated_price_range=cheapest.get("price_range_inr"),
            recommended_material=name, savings_per_unit=saving["per_box_inr"], total_savings=saving["total_inr"],
            reason=(
                f"{name} is listed at {_price_text(cheapest)}. That is ₹{saving['per_box_inr']:.2f} less per carton than you pay now, "
                f"about ₹{saving['total_inr']:,.0f} on {quantity:,} cartons. "
                + ("It is a market listing, not a supplier quote." if firm else "Check that it protects your product before switching.")
            ),
        )
    elif current is None:
        decision.update(
            status="price_reference", recommended_cost=cheapest["comparable_unit_price_inr"], estimated_price_range=cheapest.get("price_range_inr"),
            recommended_material=name, reason=f"{name} is listed at {_price_text(cheapest)}. Add your current cost to see whether it saves money.",
        )
    elif found["uncertain"]:
        ranged = min(found["priced"], key=lambda item: item["verified_unit_price_inr"])
        decision.update(status="savings_uncertain", estimated_price_range=ranged.get("price_range_inr"), reason=(
            f"Savings are uncertain. {ranged['material_name']} is listed at {_price_text(ranged)}, and that range overlaps your current ₹{current:.2f}."
        ))
    else:
        decision.update(status="no_saving", reason=(
            f"No lower-cost suitable alternative could be established. The lowest confirmed price was {_price_text(cheapest)} for {name}, "
            f"which is not below your current ₹{current:.2f}."
        ))
    return decision


def material_decision(request: dict[str, Any], research: dict[str, Any], found: dict[str, Any]) -> dict[str, Any]:
    current_name = _current_name(request)
    decision = {
        "status": "no_improvement", "current_material": current_name or None, "recommended_material": None, "estimated_cost": None,
        "estimated_price_range": None, "environmental_advantage": None, "suitability_status": None, "protection_note": None,
        "reason": "No better material could be established from the available information.",
    }
    if not research.get("available"):
        return {**decision, "status": _failure_status(research), "reason": research.get("note") or ""}
    greener = found["greener"]
    if not greener:
        if research.get("status") == "no_candidates":
            decision.update(status="no_candidates", reason=f"{research.get('note') or ''} No comparison was made. Please run the search again.".strip())
        elif found["usable"] and _current_is_paper(request) and not _plastic_name(request):
            decision.update(status="already_suitable", reason="Your current packaging material is already a suitable option. No material change is recommended.")
        elif found["usable"]:
            names = ", ".join(item["material_name"] for item in found["usable"][:3])
            decision["reason"] = (
                f"The search found {names}, but none is shown to be a better material than {current_name or 'your current pack'}. "
                "No better material could be established from the available information."
            )
        elif found["candidates"]:
            decision["reason"] = (
                "The options found by the search do not protect this product well enough. "
                "No better material could be established from the available information."
            )
        return decision
    name = greener["material_name"]
    strong = found["strength"][greener["candidate_id"]] == 2
    firm = strong and greener["suitability"] == "suitable"
    price = greener.get("comparable_unit_price_inr")
    lead = f"{name} is recommended" if firm else f"{name} is a preliminary option"
    lead += f" in place of {current_name}." if current_name else "."
    evidence = f"Source evidence: {greener['environmental_note']}." if strong else "Its environmental benefit is not confirmed by the source yet."
    if price is None:
        cost = "A comparable price could not be confirmed."
    elif found["current"] is None:
        cost = f"It is listed at {_price_text(greener)}."
    else:
        gap = price - found["current"]
        if gap > 0:
            cost = f"It is listed at {_price_text(greener)}, ₹{gap:.2f} more than your current pack. That is not a cost saving."
        else:
            cost = f"It is listed at {_price_text(greener)}, ₹{-gap:.2f} less than your current pack."
    decision.update(
        status="recommended" if firm and price is not None else "recommended_price_unavailable" if firm else "preliminary",
        recommended_material=name, estimated_cost=price, estimated_price_range=greener.get("price_range_inr"),
        environmental_advantage=greener["environmental_note"] if strong else None,
        suitability_status=greener["suitability"],
        protection_note=None if greener["suitability"] == "suitable" else "Test protection with your product before switching.",
        reason=f"{lead} {evidence} {cost}",
    )
    return decision


def research_view(candidate: dict[str, Any], found: dict[str, Any], labels: list[str]) -> dict[str, Any]:
    """One researched candidate for the cost and material pages. A missing price stays missing."""
    quantity = found["quantity"]
    unit = candidate.get("comparable_unit_price_inr")
    order = None if unit is None else money(Decimal(str(unit)) * Decimal(quantity))
    if unit is not None:
        pack = candidate.get("pack_quantity") or 1
        basis = f"Price found on {candidate['price_basis']}" + (f", divided by the pack of {pack}" if pack > 1 else "") + ". Not a supplier quote."
    elif candidate.get("material_rate_inr_per_kg") is not None:
        rate, gsm, area = candidate["material_rate_inr_per_kg"], candidate.get("effective_gsm"), found.get("area")
        basis = f"Board rate ₹{rate:.2f} per kg found on {candidate['price_basis']}."
        if gsm and area:
            basis += f" At {gsm:g} gsm that is about ₹{area * gsm / 1000 * rate:.2f} of board per carton. Making charges are not included, so this is not a full price."
    elif candidate.get("unverified_price_inr") is not None:
        basis = f"A price of ₹{candidate['unverified_price_inr']:g} was reported but could not be confirmed, so it is not used."
    else:
        basis = "No published price was found for this option."
    suitability = candidate["suitability"]
    status = {"suitable": "eligible", "preliminary": "unverified", "unsuitable": "ineligible"}[suitability]
    label = {"suitable": "Suitable on the available evidence", "preliminary": "Preliminary. Needs a protection check", "unsuitable": "Not suitable"}[suitability]
    environment = None
    if candidate.get("environmental_note"):
        environment = candidate["environmental_note"] if candidate["environmental_status"] == "supported" else f"{candidate['environmental_note']} (not confirmed by the source)"
    limitations = candidate["limitations"] or ["Shipping protection has not been tested."]
    return {
        "material_id": candidate["candidate_id"],
        "material_name": candidate["material_name"],
        "material_category": "paper_based" if candidate["paper_based"] else "plastic" if candidate["plastic"] else "other",
        "found_in_dataset": False,
        "is_current": False,
        "data_status": "live_research",
        "configuration": {"ply": None, "board_gsm": candidate.get("effective_gsm"), "board_thickness_mm": None, "outer_mm": None, "internal_mm": None, "sheet_area_m2": None},
        "unit_cost_inr": unit,
        "order_cost_inr": order,
        "price_range_inr": candidate.get("price_range_inr"),
        "cost": {"status": "estimated" if unit is not None else "needs_price", "unit_cost_inr": unit, "order_cost_inr": order, "missing": [], "pricing_basis": basis, "not_included": ["taxes", "delivery"] if unit is not None else []},
        "compatibility": {"status": status, "label": label, "reasons": [limitations[0]], "limitations": limitations, "checks": []},
        "source": candidate.get("source_url"),
        "source_url": candidate.get("source_url"),
        "explanation": candidate.get("reason") or "",
        "pricing_basis": basis,
        "labels": labels,
        "savings": found["savings_for"](unit),
        "baseline": None,
        "sustainability_score": None,
        "environmental_benefit": environment,
        "limitations": limitations,
    }


def _research_fields(research: dict[str, Any], cost: dict[str, Any], material: dict[str, Any]) -> dict[str, Any]:
    retrieved = research.get("retrieved_at")
    return {
        "research_status": research.get("status") if research.get("available") else "unavailable",
        "research_reason": research.get("reason"),
        "recommendation_method": "groq_live_search" if research.get("available") else "live_unavailable",
        "research_age_minutes": round((time.time() - retrieved) / 60) if retrieved and research.get("cached") else 0,
        "sources": research.get("sources") or [],
        "cost_optimization": cost,
        "material_optimization": material,
    }


def _kept_material(request: dict[str, Any]) -> dict[str, Any] | None:
    name, current = _current_name(request), _current_cost(request)
    if not name and current is None:
        return None
    quantity = int(request.get("quantity") or 1)
    return {
        "material_id": "current_packaging",
        "material_name": name or "Your current packaging",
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


def _auto_material(candidate: dict[str, Any], quantity: int) -> dict[str, Any]:
    unit = candidate["comparable_unit_price_inr"]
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
        "pricing_basis": f"Listed on {candidate['source_url']}. Not a supplier quote.",
        "pricing_method": "verified_page_price",
    }


def live_design_result(request: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """Create and Redesign. The carton is drawn by the existing engine. This only adds the comparison."""
    from services.web_research_service import research_market

    if _request_blocks_paper(request):
        return {**_keep_barrier(request), "research_status": "not_run", "recommendation_method": "barrier_rule", "sources": []}
    research = research_market(request)
    found = decide(request, research, policy)
    cost = cost_decision(request, research, found)
    material = material_decision(request, research, found)
    kept = _kept_material(request)
    recommended = kept
    if not research.get("available"):
        decision = "research_unavailable"
    elif found["cheaper"]:
        decision, recommended = "change_material", _auto_material(found["cheapest"], found["quantity"])
    elif found["greener"] or (kept is None and found["cheapest"]):
        decision = "material_suggestion"
    elif found["usable"] and kept is not None:
        decision = "keep_existing"
    else:
        decision = "no_alternative"
    return {
        "status": "live_unavailable" if not research.get("available") else cost["status"],
        "decision": decision,
        "message": cost["reason"],
        "explanation": cost["reason"],
        "cost_status": cost["status"],
        "recommended_material": recommended,
        "alternative": None,
        "savings": found["saving"] if found["cheaper"] else None,
        "extra_cost": None,
        "current_unit_cost_inr": found["current"],
        "current_material": {"entered_name": _current_name(request) or None},
        "sustainability_status": material["status"],
        "material_reason": material["reason"],
        "alternatives": [],
        "limitations": ["Shipping protection has not been tested."],
        **_research_fields(research, cost, material),
    }


def _clear_catalogue(result: dict[str, Any]) -> None:
    """Drop every catalogue row and planning rate from a live answer."""
    targets = [result]
    if isinstance(result.get("cost"), dict):
        targets.append(result["cost"])
    for target in targets:
        for key in ("needs_price", "needs_confirmation", "not_suitable", "alternatives", "market_benchmarks", "missing_information", "ranked"):
            if key in target:
                target[key] = []
        if "recommendation" in target:
            target["recommendation"] = None
        if "savings" in target:
            target["savings"] = None
    result["environmental_alternative"] = None
    result.pop("planning_note", None)
    if "options" in result:
        result["options"] = []


def _fill_cost(target: dict[str, Any], research: dict[str, Any], found: dict[str, Any], cost: dict[str, Any]) -> None:
    cheapest = found["cheapest"]
    shown = cheapest if cheapest and (found["cheaper"] or found["current"] is None) else None
    target["recommendation"] = research_view(shown, found, ["Lower Cost"]) if shown else None
    target["savings"] = found["saving"] if found["cheaper"] else None
    target["alternatives"] = [research_view(item, found, []) for item in found["priced"] if item is not shown]
    # Unpriced materials stay available for material advice. They are not listed as missing supplier quotes.
    target["needs_price"] = []
    target["needs_confirmation"] = []
    target["not_suitable"] = [research_view(item, found, []) for item in found["candidates"] if item["suitability"] == "unsuitable"]
    target["missing_information"] = []
    target["message"] = cost["reason"]
    if not research.get("available"):
        target["status"] = "live_unavailable"
    elif shown:
        target["status"] = "success"
    elif cost["status"] == "no_saving":
        target["status"] = "no_saving"
    else:
        target["status"] = cost["status"]
    target["pricing_note"] = research.get("note") if research.get("available") else ""
    if found["current"] is not None:
        target["baseline"] = {"type": "current_supplier_cost", "cost_per_box_inr": found["current"], "label": "What you pay now per box"}


def _preference_options(research: dict[str, Any], found: dict[str, Any], cost: dict[str, Any], material: dict[str, Any], preference: str) -> tuple[list[dict[str, Any]], str, str]:
    """Rank the same researched candidates for the chosen goal. No new search is made."""
    if not research.get("available"):
        return [], research.get("note") or "", "live_unavailable"
    cheapest, greener, cheaper = found["cheapest"], found["greener"], found["cheaper"]

    def green_labels(item: dict[str, Any]) -> list[str]:
        firm = found["strength"][item["candidate_id"]] == 2 and item["suitability"] == "suitable"
        return ["More Sustainable"] if firm else ["More Sustainable", "Preliminary"]

    if preference == "lowest_cost":
        if cheapest and (cheaper or found["current"] is None):
            return [research_view(cheapest, found, ["Lower Cost"])], cost["reason"], "success"
        return [], cost["reason"], cost["status"]
    if preference == "most_sustainable":
        if greener:
            return [research_view(greener, found, green_labels(greener))], material["reason"], "success"
        return [], material["reason"], material["status"]
    if found["both"]:
        best = found["both"][0]
        gain = found["savings_for"](best["comparable_unit_price_inr"])
        message = (
            f"{best['material_name']} is both cheaper and the more sustainable choice. "
            f"It is listed at {_price_text(best)}, ₹{gain['per_box_inr']:.2f} less per carton than you pay now."
        )
        return [research_view(best, found, ["Best Balance"])], message, "success"
    options = []
    if greener:
        options.append(research_view(greener, found, green_labels(greener)))
    if cheaper and cheapest is not greener:
        options.append(research_view(cheapest, found, ["Lower Cost"]))
    if greener and cheaper:
        message = (
            f"No single option is both cheaper and more sustainable. {cheapest['material_name']} saves ₹{found['saving']['per_box_inr']:.2f} per carton, "
            f"while {greener['material_name']} is the more sustainable choice at {_price_text(greener)}."
        )
    elif greener:
        price = greener.get("comparable_unit_price_inr")
        if price is None:
            message = f"{greener['material_name']} is the more sustainable option, but its price could not be confirmed, so the cost trade-off is unknown."
        elif found["current"] is not None and price > found["current"]:
            message = (
                f"{greener['material_name']} is the more sustainable option, but it costs ₹{price - found['current']:.2f} more per carton. "
                "That is not a cost saving. Your current pack remains the lower-cost choice."
            )
        else:
            message = f"{greener['material_name']} is the more sustainable option, listed at {_price_text(greener)}."
    elif cheaper:
        message = f"{cheapest['material_name']} saves ₹{found['saving']['per_box_inr']:.2f} per carton. Its environmental benefit over your current material is not established."
    else:
        return [], material["reason"], material["status"]
    return options, message, "success"


def overlay_market_result(result: dict[str, Any], request: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """Cost and material pages read the same researched candidates. Catalogue rows are removed."""
    from services.web_research_service import research_market

    _clear_catalogue(result)
    if _request_blocks_paper(request):
        message = "Your current plastic packaging requires moisture or liquid protection, so a direct cardboard replacement is not recommended."
        result.update(status="barrier_retained", message=message, research_status="not_run", recommendation_method="barrier_rule", sources=[])
        if isinstance(result.get("cost"), dict):
            result["cost"].update(status="barrier_retained", message=message)
        return result
    research = research_market(request)
    found = decide(request, research, policy)
    cost = cost_decision(request, research, found)
    material = material_decision(request, research, found)
    if isinstance(result.get("cost"), dict) and "options" in result:
        _fill_cost(result["cost"], research, found, cost)
        result["options"], result["message"], result["status"] = _preference_options(
            research, found, cost, material, str(request.get("preference") or "balanced")
        )
    elif "market_benchmarks" in result:
        _fill_cost(result, research, found, cost)
    else:
        result["message"] = material["reason"]
        result["status"] = "live_unavailable" if not research.get("available") else material["status"]
    result.update(_research_fields(research, cost, material))
    return result


def retain_existing_recommendation(result: dict[str, Any], evaluation: Evaluation, policy: dict[str, Any]) -> dict[str, Any]:
    """Drop false cost-saving claims; keep honest paper alternatives for plastic packs."""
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
    current_name = (evaluation.current.get("material_name") or "").lower()
    plastic = re.search(r"\b(plastic|pet|polymer|hdpe|pvc)\b", current_name) is not None
    preference = str(result.get("preference") or "balanced")
    unit = dearer.get("unit_cost_inr")

    # Sustainability / balance with plastic: show a paper option, never as "Most Affordable".
    if plastic and unit is not None and preference in {"most_sustainable", "balanced"}:
        labels = ["More Sustainable", "Paper-based alternative"] if preference == "most_sustainable" else ["Best Balance", "Paper-based alternative"]
        extra = abs(float(unit) - float(current))
        paper = {
            **dearer,
            "labels": labels,
            "explanation": (
                f"{dearer['material_name']} is a paper-based planning alternative to your plastic pack. "
                f"It is estimated at ₹{float(unit):.2f} per carton, ₹{extra:.2f} more than you pay now. "
                "It is not a cost saving and not a certified sustainability score."
            ),
        }
        result["options"] = [paper]
        result["environmental_alternative"] = paper
        result["status"] = "success"
        result["message"] = paper["explanation"]
        return result

    result["options"] = []
    result["status"] = "already_lowest_cost"
    extra = ""
    if unit is not None:
        extra = f" {dearer['material_name']} was estimated at ₹{float(unit):.2f} per carton, which is more than you pay now."
    if plastic and unit is not None:
        paper = {
            **dearer,
            "labels": ["Paper-based alternative"],
            "explanation": (
                f"{dearer['material_name']} is a paper-based planning option at ₹{float(unit):.2f} per carton. "
                "It costs more than you pay now, so it is not recommended for cost reduction."
            ),
        }
        result["environmental_alternative"] = paper
        extra += " It is shown as a paper-based planning option, not as a cost saving."
    result["message"] = "No lower-cost suitable alternative was found." + extra
    return result


def _with_planning_method(result: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
    """Attach planning metadata without calling Groq (avoids timeouts on every request)."""
    result["recommendation_method"] = result.get("recommendation_method") or "planning_rates"
    result["planning_note"] = result.get("planning_note") or "PackShift used its built-in material rules and planning rates."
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
