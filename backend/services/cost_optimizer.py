"""Lowest estimated manufacturing cost among suitable materials.

Formulas (all money in INR, rounded half-up to the paisa on the unit total):

    material_weight_kg = sheet_area_m2 × board_gsm / 1000
    material_cost      = material_weight_kg × price_per_kg
    wastage_cost       = material_cost × f                 (additional_consumption)
                       = material_cost × f / (1 − f)       (yield_loss: f of the input is lost)
    unit_cost          = material_cost + wastage_cost + conversion + printing + adhesive + setup / quantity
    unit_cost          = unit_cost × (1 − discount%)       (only when a verified quantity tier applies)

board_gsm is the combined grammage of the whole board. The sheet area comes from
the existing carton engine and does not change with board thickness. Missing
prices stay missing; optional charges that were not supplied are listed as not
included instead of being counted as zero.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from services.compatibility_service import ELIGIBLE, UNVERIFIED
from services.packaging_adapter import PackagingContext
from services.units import money

if TYPE_CHECKING:
    from services.candidate_service import Evaluation
    from services.dataset_service import MaterialDataset

TAX_NOTE = "Excludes GST and transport unless the supplier price includes them."


def material_weight_kg(sheet_area_m2: float, board_gsm: float) -> Decimal:
    return Decimal(str(sheet_area_m2)) * Decimal(str(board_gsm)) / Decimal(1000)


def _tier(dataset: MaterialDataset | None, record: dict[str, Any], quantity: int) -> dict[str, Any] | None:
    if dataset is None or record.get("data_status") == "user_supplied":
        return None
    applicable = [
        tier
        for tier in dataset.price_tiers(str(record["material_id"]))
        if tier.get("min_quantity") is not None
        and quantity >= tier["min_quantity"]
        and (tier.get("max_quantity") is None or quantity <= tier["max_quantity"])
        and (not record.get("supplier_name") or tier.get("supplier_name") in (None, record.get("supplier_name")))
    ]
    return max(applicable, key=lambda tier: tier["min_quantity"]) if applicable else None


def _pricing_basis(record: dict[str, Any]) -> str:
    status = record.get("data_status")
    if status == "verified_supplier":
        return f"Supplier quotation from {record.get('supplier_name') or 'a supplier'}, verified {record.get('last_updated') or 'on an unknown date'}"
    if status == "user_supplied":
        return "Prices you entered"
    if status == "test_fixture":
        return "Synthetic test data, not a supplier price"
    if status == "engineering_estimate":
        return "PackShift planning rate, not a supplier quote"
    if status == "indicative_listing":
        return "Indicative listed price, not a verified quotation"
    return "No price recorded"


def estimate_unit_cost(record: dict[str, Any], context: PackagingContext, requirement: dict[str, Any], dataset: MaterialDataset | None) -> dict[str, Any]:
    quantity = context.quantity
    basis = _pricing_basis(record)
    minimum = record.get("minimum_order_qty")
    if minimum is not None and quantity < minimum:
        return {
            "status": "below_minimum_order",
            "unit_cost_inr": None,
            "order_cost_inr": None,
            "message": f"The supplier's minimum order is {int(minimum):,} boxes.",
            "missing": [],
            "pricing_basis": basis,
        }
    quote = record.get("quoted_price_per_box_inr")
    if quote is not None:
        unit = money(Decimal(str(quote)))
        return {
            "status": "estimated",
            "unit_cost_inr": unit,
            "order_cost_inr": money(Decimal(str(unit)) * Decimal(quantity)),
            "breakdown": {"quoted_price_per_box_inr": unit},
            "material_weight_kg": None
            if record.get("board_gsm") is None
            else float(material_weight_kg(context.sheet_area_m2, record["board_gsm"]).quantize(Decimal("0.000001"))),
            "included": ["Quoted price per box"],
            "not_included": [TAX_NOTE],
            "pricing_basis": f"{basis} (finished carton price; board and conversion are not added again)",
            "pricing_method": "finished_carton",
            "tier": None,
            "missing": [],
        }
    per_area = record.get("price_per_m2_inr")
    if per_area is not None and record.get("price_per_kg_inr") is None:
        if record.get("conversion_cost_per_box_inr") is None:
            return {
                "status": "needs_price",
                "unit_cost_inr": None,
                "order_cost_inr": None,
                "missing": ["conversion cost per box"],
                "message": "Needs conversion cost per box to estimate the cost.",
                "pricing_basis": basis,
                "pricing_method": "finished_sheet",
            }
        board = Decimal(str(context.sheet_area_m2)) * Decimal(str(per_area))
        conversion = Decimal(str(record["conversion_cost_per_box_inr"]))
        insert = Decimal(str(record.get("insert_cost_per_box_inr") or 0))
        included = ["Board by sheet area", "Conversion"]
        not_included = ["Wastage (the sheet price applies to the finished blank, and the loaded waste factor is 0)"]
        if record.get("insert_cost_per_box_inr"):
            included.append("Protective insert")
        else:
            not_included.append("Protective insert")
        not_included.append(TAX_NOTE)
        unit = money(board + conversion + insert)
        return {
            "status": "estimated",
            "unit_cost_inr": unit,
            "order_cost_inr": money(Decimal(str(unit)) * Decimal(quantity)),
            "material_weight_kg": None
            if record.get("board_gsm") is None
            else float(material_weight_kg(context.sheet_area_m2, record["board_gsm"]).quantize(Decimal("0.000001"))),
            "breakdown": {
                "sheet_area_m2": context.sheet_area_m2,
                "price_per_m2_inr": per_area,
                "material_cost_inr": money(board, 4),
                "conversion_cost_inr": money(conversion, 4),
                "insert_cost_inr": money(insert, 4) if record.get("insert_cost_per_box_inr") else None,
            },
            "included": included,
            "not_included": not_included,
            "pricing_basis": f"{basis} (price per square metre of the finished blank)",
            "pricing_method": "finished_sheet",
            "tier": None,
            "missing": [],
        }
    tier = _tier(dataset, record, quantity)
    price = tier["price_per_kg_inr"] if tier and tier.get("price_per_kg_inr") is not None else record.get("price_per_kg_inr")
    conversion = tier["conversion_cost_per_box_inr"] if tier and tier.get("conversion_cost_per_box_inr") is not None else record.get("conversion_cost_per_box_inr")
    gsm = record.get("board_gsm")
    missing = [
        label
        for label, value in (
            ("board GSM (whole board)", gsm),
            ("price per kg", price),
            ("conversion cost per box", conversion),
        )
        if value is None
    ]
    if requirement.get("printing_required") and record.get("printing_cost_per_box_inr") is None:
        missing.append("printing cost per box")
    weight = None if gsm is None else material_weight_kg(context.sheet_area_m2, gsm)
    if missing:
        return {
            "status": "needs_price",
            "unit_cost_inr": None,
            "order_cost_inr": None,
            "material_weight_kg": None if weight is None else float(weight.quantize(Decimal("0.000001"))),
            "missing": missing,
            "message": f"Needs {', '.join(missing)} to estimate the cost.",
            "pricing_basis": basis,
        }
    assert weight is not None and price is not None and conversion is not None
    included = ["Board material", "Conversion"]
    not_included: list[str] = []
    material_cost = weight * Decimal(str(price))
    wastage_cost = Decimal(0)
    fraction = record.get("wastage_fraction")
    convention = record.get("wastage_convention")
    if fraction is None:
        not_included.append("Wastage (not supplied)")
    elif convention == "yield_loss":
        wastage_cost = material_cost * Decimal(str(fraction)) / (Decimal(1) - Decimal(str(fraction)))
        included.append(f"Wastage ({float(fraction) * 100:g}% of input lost)")
    else:
        convention = "additional_consumption"
        wastage_cost = material_cost * Decimal(str(fraction))
        included.append(f"Wastage ({float(fraction) * 100:g}% extra material)")
    printing = Decimal(0)
    if requirement.get("printing_required"):
        printing = Decimal(str(record["printing_cost_per_box_inr"]))
        included.append("Printing")
    else:
        not_included.append("Printing (not requested)")
    adhesive = Decimal(0)
    if record.get("adhesive_cost_per_box_inr") is None:
        not_included.append("Adhesive (not supplied)")
    else:
        adhesive = Decimal(str(record["adhesive_cost_per_box_inr"]))
        included.append("Adhesive")
    setup = Decimal(0)
    if record.get("setup_cost_inr") is None:
        not_included.append("Setup (not supplied)")
    else:
        setup = Decimal(str(record["setup_cost_inr"])) / Decimal(quantity)
        included.append("Setup spread over the order")
    subtotal = material_cost + wastage_cost + Decimal(str(conversion)) + printing + adhesive + setup
    discount = Decimal(0)
    if tier and tier.get("discount_percent") is not None:
        discount = subtotal * Decimal(str(tier["discount_percent"])) / Decimal(100)
        included.append(f"Quantity discount ({tier['discount_percent']:g}%)")
    unit = money(subtotal - discount)
    not_included.append(TAX_NOTE)
    return {
        "status": "estimated",
        "unit_cost_inr": unit,
        "order_cost_inr": money(Decimal(str(unit)) * Decimal(quantity)),
        "material_weight_kg": float(weight.quantize(Decimal("0.000001"))),
        "breakdown": {
            "sheet_area_m2": context.sheet_area_m2,
            "board_gsm": gsm,
            "price_per_kg_inr": price,
            "material_cost_inr": money(material_cost, 4),
            "wastage_cost_inr": money(wastage_cost, 4),
            "wastage_convention": None if fraction is None else convention,
            "conversion_cost_inr": money(Decimal(str(conversion)), 4),
            "printing_cost_inr": money(printing, 4) if requirement.get("printing_required") else None,
            "adhesive_cost_inr": None if record.get("adhesive_cost_per_box_inr") is None else money(adhesive, 4),
            "setup_cost_per_box_inr": None if record.get("setup_cost_inr") is None else money(setup, 4),
            "discount_inr": money(discount, 4),
        },
        "included": included,
        "not_included": not_included,
        "pricing_basis": basis,
        "pricing_method": "raw_material",
        "tier": None if tier is None else {"min_quantity": tier["min_quantity"], "max_quantity": tier.get("max_quantity")},
        "missing": [],
    }


def savings(baseline: float | None, optimized: float | None, quantity: int) -> dict[str, Any] | None:
    if baseline is None or optimized is None:
        return None
    per_box = money(Decimal(str(baseline)) - Decimal(str(optimized)))
    total = money(Decimal(str(per_box)) * Decimal(quantity))
    percent = None if baseline <= 0 else float((Decimal(str(per_box)) / Decimal(str(baseline)) * Decimal(100)).quantize(Decimal("0.01")))
    direction = "decrease" if per_box > 0 else "increase" if per_box < 0 else "unchanged"
    return {"per_box_inr": per_box, "total_inr": total, "percent": percent, "direction": direction}


def candidate_view(item: dict[str, Any]) -> dict[str, Any]:
    record = item["record"]
    return {
        "material_id": record["material_id"],
        "material_name": record["material_name"],
        "material_category": record.get("material_category"),
        "found_in_dataset": record.get("found_in_dataset", True),
        "is_current": bool(record.get("is_current")),
        "data_status": record.get("data_status"),
        "configuration": {
            "ply": record.get("ply"),
            "board_gsm": record.get("board_gsm"),
            "board_thickness_mm": record.get("thickness_mm"),
            "outer_mm": item["carton"]["outer_mm"],
            "internal_mm": item["carton"]["internal_mm"],
            "sheet_area_m2": item["carton"]["sheet_area_m2"],
        },
        "unit_cost_inr": item["cost"].get("unit_cost_inr"),
        "order_cost_inr": item["cost"].get("order_cost_inr"),
        "cost": item["cost"],
        "compatibility": item["compatibility"],
        "source": record.get("source"),
        "source_url": record.get("source_url"),
    }


def market_benchmarks(evaluation: Evaluation, policy: dict[str, Any]) -> list[dict[str, Any]]:
    dataset = evaluation.dataset
    if dataset is None:
        return []
    inside = evaluation.context.internal
    inside_volume = inside.length * inside.width * inside.height
    quantity = evaluation.context.quantity
    sizes: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for row in dataset.benchmark_records():
        if row.get("box_style") != "rsc":
            continue
        length, width, height = row["length_mm"], row["width_mm"], row["height_mm"]
        fits_plan = (length >= inside.length and width >= inside.width) or (length >= inside.width and width >= inside.length)
        if not fits_plan or height < inside.height:
            continue
        ratio = (length * width * height) / inside_volume
        if ratio > policy["benchmarks"]["max_volume_ratio"]:
            continue
        sizes.setdefault((row["material_id"], length, width, height), []).append({**row, "volume_ratio": ratio})
    chosen = []
    for rows in sizes.values():
        affordable = [row for row in rows if row["pack_quantity"] <= quantity]
        row = max(affordable, key=lambda item: item["pack_quantity"]) if affordable else min(rows, key=lambda item: item["pack_quantity"])
        chosen.append(row)
    chosen.sort(key=lambda row: (row["volume_ratio"], row["price_per_box_inr"], row["benchmark_id"]))
    return [
        {
            "product_name": row["product_name"],
            "ply": None if row.get("ply") is None else int(row["ply"]),
            "size_mm": {"length": row["length_mm"], "width": row["width_mm"], "height": row["height_mm"]},
            "dimension_basis": row["dimension_basis"],
            "price_per_box_inr": row["price_per_box_inr"],
            "pack_quantity": int(row["pack_quantity"]),
            "price_note": row.get("price_note"),
            "extra_space_percent": round((row["volume_ratio"] - 1) * 100, 1),
            "source": row.get("source"),
            "source_url": row.get("source_url"),
            "status": "market_benchmark",
            "note": "A ready-made box listed online. Its strength is not listed and its size may be an outside size, so treat it as a price reference and check the fit.",
        }
        for row in chosen[: policy["benchmarks"]["max_results"]]
    ]


def _baseline(evaluation: Evaluation, by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    current = evaluation.current.get("cost_per_box_inr")
    if current is not None:
        return {"type": "current_supplier_cost", "cost_per_box_inr": float(current), "label": "What you pay now per box"}
    selected = evaluation.selected_record
    if selected:
        item = by_id.get(selected["material_id"])
        if item and item["cost"].get("unit_cost_inr") is not None and item["compatibility"]["status"] != "ineligible":
            return {
                "type": "estimated_selected_material",
                "cost_per_box_inr": item["cost"]["unit_cost_inr"],
                "label": f"Estimated cost of {selected['material_name']} from the dataset. This is an estimate, not your supplier price.",
            }
    return None


def summarize(evaluation: Evaluation, policy: dict[str, Any]) -> dict[str, Any]:
    context = evaluation.context
    by_id = {item["record"]["material_id"]: item for item in evaluation.items}
    priced = [item for item in evaluation.items if item["cost"].get("unit_cost_inr") is not None]
    eligible = sorted(
        (item for item in priced if item["compatibility"]["status"] == ELIGIBLE),
        key=lambda item: (item["cost"]["unit_cost_inr"], str(item["record"]["material_id"])),
    )
    unverified = sorted(
        (item for item in evaluation.items if item["compatibility"]["status"] == UNVERIFIED),
        key=lambda item: (item["cost"].get("unit_cost_inr") is None, item["cost"].get("unit_cost_inr") or 0, str(item["record"]["material_id"])),
    )
    ineligible = [item for item in evaluation.items if item["compatibility"]["status"] == "ineligible"]
    baseline = _baseline(evaluation, by_id)
    best = eligible[0] if eligible else None
    saving = savings(baseline["cost_per_box_inr"], best["cost"]["unit_cost_inr"], context.quantity) if baseline and best else None
    cheaper_unsuitable = [
        item
        for item in ineligible
        if best and item["cost"].get("unit_cost_inr") is not None and item["cost"]["unit_cost_inr"] < best["cost"]["unit_cost_inr"]
    ]
    missing: list[str] = []
    if baseline is None:
        missing.append("Your current price per box, to calculate savings.")
    if not priced:
        missing.append("A supplier price (board GSM, price per kg and conversion cost, or a price per box).")
    missing.extend(evaluation.requirement["notes"])
    if best:
        name = best["record"]["material_name"]
        if saving and saving["direction"] == "increase":
            # Current pack is already cheaper — do not present the board as a cost optimisation win.
            status = "already_lowest_cost"
            message = (
                f"Your current packaging already costs less than every suitable board option. "
                f"The lowest suitable board estimate is {name} at ₹{best['cost']['unit_cost_inr']:.2f} per box "
                f"(₹{abs(saving['per_box_inr']):.2f} more than you pay now). No cost saving was found."
            )
        elif saving and saving["direction"] == "decrease":
            status = "success"
            message = f"{name} is the lowest-cost suitable material. It could save ₹{saving['per_box_inr']:.2f} per box."
        else:
            status = "success"
            message = f"{name} is the lowest-cost suitable material."
    elif any(item["compatibility"]["status"] == ELIGIBLE for item in evaluation.items) or not evaluation.items:
        status = "needs_price"
        message = "We need a supplier price to estimate the cost. Similar ready-made boxes are shown as a guide."
    elif unverified:
        status = "needs_confirmation"
        message = "No material can be confirmed as suitable yet. Ask your supplier for strength details and a price."
    else:
        status = "no_eligible_material"
        message = "None of the available materials meets the requirements for this product."
    explanation = None
    if best:
        parts = [f"It has the lowest estimated cost ({best['cost']['pricing_basis'].lower()}) among materials that meet the recorded requirements."]
        if cheaper_unsuitable:
            parts.append(f"{cheaper_unsuitable[0]['record']['material_name']} is cheaper but was not suitable: {cheaper_unsuitable[0]['compatibility']['reasons'][0]}")
        explanation = " ".join(parts)
    return {
        "status": status,
        "message": message,
        "packaging": None,
        "requirements": evaluation.requirement,
        "current_material": evaluation.current,
        "baseline": baseline,
        "recommendation": None if best is None else {**candidate_view(best), "explanation": explanation},
        "savings": saving,
        "alternatives": [candidate_view(item) for item in eligible[1:]],
        "needs_price": [
            candidate_view(item)
            for item in evaluation.items
            if item["compatibility"]["status"] == ELIGIBLE and item["cost"].get("unit_cost_inr") is None
        ],
        "needs_confirmation": [candidate_view(item) for item in unverified],
        "not_suitable": [candidate_view(item) for item in ineligible],
        "market_benchmarks": market_benchmarks(evaluation, policy),
        "missing_information": missing,
        "pricing_note": TAX_NOTE,
    }
