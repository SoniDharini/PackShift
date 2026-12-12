"""Shared material suitability rules for the cost and material optimisers.

A material is Eligible only when every applicable check passes on recorded
data, Ineligible when a mandatory check fails, and Unverified when data is
missing. Names, GSM and ply count are never treated as proof of strength.
"""

from __future__ import annotations

from typing import Any

from services.packaging_adapter import PackagingContext, carton_for

ELIGIBLE = "eligible"
INELIGIBLE = "ineligible"
UNVERIFIED = "unverified"
FOOD_WORDS = ("food", "biscuit", "cookie", "snack", "grocery")
MOISTURE_PASS = {"yes", "high", "moisture_resistant", "water_resistant"}
MOISTURE_FAIL = {"no", "none", "low"}
STATUS_LABELS = {
    ELIGIBLE: "Meets the recorded requirements",
    INELIGIBLE: "Not suitable",
    UNVERIFIED: "Needs supplier confirmation",
}


def _unit(value: Any) -> str:
    return str(value or "").replace(" ", "").lower()


def resolve_requirements(explicit: dict[str, Any] | None, current_record: dict[str, Any] | None, category: str) -> dict[str, Any]:
    explicit = explicit or {}
    requirement: dict[str, Any] = {
        "min_ect_value": None,
        "ect_unit": None,
        "min_bct_value": None,
        "bct_unit": None,
        "strength_source": None,
        "moisture_resistance_required": bool(explicit.get("moisture_resistance_required")),
        "food_contact_required": explicit.get("food_contact_required"),
        "printing_required": bool(explicit.get("printing_required")),
        "notes": [],
    }
    if explicit.get("min_ect_value") is not None or explicit.get("min_bct_value") is not None:
        for key in ("min_ect_value", "ect_unit", "min_bct_value", "bct_unit"):
            requirement[key] = explicit.get(key)
        requirement["strength_source"] = "Strength requirement you entered"
    elif current_record and (current_record.get("ect_value") is not None or current_record.get("bct_value") is not None):
        requirement["min_ect_value"] = current_record.get("ect_value")
        requirement["ect_unit"] = current_record.get("ect_unit")
        requirement["min_bct_value"] = current_record.get("bct_value")
        requirement["bct_unit"] = current_record.get("bct_unit")
        requirement["strength_source"] = (
            f"At least the recorded strength of your current material ({current_record['material_name']}). "
            "This assumes your current box already protects the product."
        )
    else:
        requirement["notes"].append(
            "No documented strength requirement is available for this product, so no material can be confirmed as strong enough. "
            "A supplier test or specification is needed."
        )
    if requirement["food_contact_required"] is None and any(word in category.lower() for word in FOOD_WORDS):
        requirement["notes"].append("Check whether the product touches the box directly. Food-contact approval was not assessed.")
    return requirement


def _strength_checks(record: dict[str, Any], requirement: dict[str, Any]) -> list[dict[str, str]]:
    checks = []
    for label, need_key, unit_key, value_key, value_unit_key in (
        ("Edge crush strength", "min_ect_value", "ect_unit", "ect_value", "ect_unit"),
        ("Box compression strength", "min_bct_value", "bct_unit", "bct_value", "bct_unit"),
    ):
        need = requirement.get(need_key)
        if need is None:
            continue
        value = record.get(value_key)
        unit = requirement.get(unit_key)
        if value is None:
            checks.append({"check": label, "status": "unknown", "detail": f"No {label.lower()} is recorded for this material."})
        elif _unit(record.get(value_unit_key)) != _unit(unit):
            checks.append({"check": label, "status": "unknown", "detail": f"{label} is recorded in {record.get(value_unit_key) or 'an unstated unit'}, not {unit}."})
        elif float(value) + 1e-9 >= float(need):
            checks.append({"check": label, "status": "pass", "detail": f"{value:g} {unit} meets the required {float(need):g} {unit}."})
        else:
            checks.append({"check": label, "status": "fail", "detail": f"{value:g} {unit} is below the required {float(need):g} {unit}."})
    return checks


def assess(record: dict[str, Any], context: PackagingContext, requirement: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, str]] = []
    category = record.get("material_category")
    if category in policy["carton_engine_categories"]:
        checks.append({"check": "Carton design", "status": "pass", "detail": "A folded board carton can be designed from this material."})
    elif category in (None, "unknown"):
        checks.append({"check": "Carton design", "status": "unknown", "detail": "The material type is not known, so the carton design can't be confirmed."})
    else:
        checks.append(
            {
                "check": "Carton design",
                "status": "fail",
                "detail": f"PackShift designs folded board cartons. {str(category).replace('_', ' ').capitalize()} needs a different manufacturing process.",
            }
        )
    style = record.get("box_style")
    if style and style not in policy["carton_engine_box_styles"] and style != "unknown":
        checks.append({"check": "Box style", "status": "unknown", "detail": f"This board is listed for {style} boxes. Confirm it is available for a regular slotted carton."})
    thickness = record.get("thickness_mm")
    if thickness is None:
        checks.append({"check": "Outside size", "status": "unknown", "detail": "The board thickness is not recorded, so the outside size can't be calculated."})
    else:
        outer = carton_for(context, float(thickness))["outer_mm"]
        checks.append(
            {
                "check": "Outside size",
                "status": "pass",
                "detail": f"Keeps the same inside space. Outside size {outer['length']:g} × {outer['width']:g} × {outer['height']:g} mm with {float(thickness):g} mm board.",
            }
        )
    checks.extend(_strength_checks(record, requirement))
    if requirement.get("moisture_resistance_required"):
        value = str(record.get("moisture_resistance") or "").strip().lower()
        status = "pass" if value in MOISTURE_PASS else "fail" if value in MOISTURE_FAIL else "unknown"
        checks.append({"check": "Moisture resistance", "status": status, "detail": f"Recorded moisture resistance: {record.get('moisture_resistance') or 'not recorded'}."})
    if requirement.get("food_contact_required"):
        approved = record.get("food_contact_approved")
        status = "pass" if approved is True else "fail" if approved is False else "unknown"
        checks.append({"check": "Food contact", "status": status, "detail": "Food-contact approval " + ("is recorded." if approved else "is not recorded." if approved is None else "is not given.")})
    statuses = {check["status"] for check in checks}
    status = INELIGIBLE if "fail" in statuses else UNVERIFIED if "unknown" in statuses else ELIGIBLE
    reasons = [check["detail"] for check in checks if check["status"] == ("fail" if status == INELIGIBLE else "unknown")]
    limitations = ["Protection still needs a sample or transit test before switching."]
    if not requirement.get("min_ect_value") and not requirement.get("min_bct_value"):
        limitations.append("No strength requirement was available, so strength was not used to accept or reject this material.")
    if context.fragility == "high":
        limitations.append("Extra space around a fragile product is not tested cushioning.")
    return {"status": status, "label": STATUS_LABELS[status], "checks": checks, "reasons": reasons, "limitations": limitations}
