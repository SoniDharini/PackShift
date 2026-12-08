"""Rebuild the generated carton on the server with the existing engine.

The optimisers never trust carton numbers sent by the browser. They recalculate
the studio carton through services.blank_geometry (the same formulas the studio
uses) and only compare any reported values against it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from services.blank_geometry import Axis, internal_size, outer_size, simplified_blank
from services.catalog import load_geometry_profiles
from services.units import millimetres

CARTON_TYPE = "Regular slotted carton (FEFCO 0201)"
REPORT_TOLERANCE_MM = 0.05
REPORT_TOLERANCE_M2 = 0.0001


@dataclass(frozen=True)
class PackagingContext:
    product_name: str
    category: str
    product: Axis
    weight_g: float
    fragility: str
    clearance: Axis
    quantity: int
    internal: Axis
    blank: dict[str, Any]
    selected_material_name: str | None
    selected_thickness_mm: float | None

    @property
    def sheet_area_m2(self) -> float:
        return float(self.blank["area_m2"])


def _axis(payload: dict[str, Any]) -> Axis:
    return Axis(millimetres(float(payload["length"])), millimetres(float(payload["width"])), millimetres(float(payload["height"])))


def build_context(request: dict[str, Any]) -> PackagingContext:
    product = request["product"]
    selected = request.get("selected_material") or {}
    internal = internal_size(_axis(product["dimensions_mm"]), _axis(product["clearance_mm"]))
    thickness = selected.get("board_thickness_mm")
    return PackagingContext(
        product_name=str(product["name"]).strip(),
        category=str(product["category"]).strip(),
        product=_axis(product["dimensions_mm"]),
        weight_g=float(product["weight_g"]),
        fragility=str(product["fragility"]),
        clearance=_axis(product["clearance_mm"]),
        quantity=int(request["quantity"]),
        internal=internal,
        blank=simplified_blank(internal, load_geometry_profiles()["simplified"]),
        selected_material_name=(str(selected.get("name")).strip() or None) if selected.get("name") else None,
        selected_thickness_mm=None if thickness is None else float(thickness),
    )


def carton_for(context: PackagingContext, thickness_mm: float | None) -> dict[str, Any]:
    """The candidate carton keeps the generated inside size. Only the outside size depends on the board."""
    outer = None if thickness_mm is None else outer_size(context.internal, float(thickness_mm))
    blank = simplified_blank(context.internal, load_geometry_profiles()["simplified"])
    return {
        "internal_mm": context.internal.as_dict(),
        "outer_mm": None if outer is None else outer.as_dict(),
        "outer_volume_litres": None if outer is None else outer.volume_litres(),
        "board_thickness_mm": thickness_mm,
        "blank_mm": {"length": blank["length_mm"], "width": blank["width_mm"]},
        "sheet_area_m2": blank["area_m2"],
    }


def packaging_summary(context: PackagingContext) -> dict[str, Any]:
    selected = carton_for(context, context.selected_thickness_mm)
    return {
        "product_name": context.product_name,
        "category": context.category,
        "product_mm": context.product.as_dict(),
        "weight_g": context.weight_g,
        "fragility": context.fragility,
        "clearance_mm": context.clearance.as_dict(),
        "quantity": context.quantity,
        "carton_type": CARTON_TYPE,
        "selected_material": context.selected_material_name,
        **selected,
    }


def check_reported(context: PackagingContext, reported: dict[str, Any] | None) -> list[str]:
    """Compare the browser's carton with the server's. The server values are always the ones used."""
    if not reported:
        return []
    mismatches: list[str] = []
    internal = reported.get("internal_mm")
    if internal and any(abs(float(internal[key]) - getattr(context.internal, key)) > REPORT_TOLERANCE_MM for key in ("length", "width", "height")):
        mismatches.append("inside size")
    outer = reported.get("outer_mm")
    if outer and context.selected_thickness_mm is not None:
        expected = outer_size(context.internal, context.selected_thickness_mm)
        if any(abs(float(outer[key]) - getattr(expected, key)) > REPORT_TOLERANCE_MM for key in ("length", "width", "height")):
            mismatches.append("outside size")
    area = reported.get("sheet_area_m2")
    if area is not None and abs(float(area) - context.sheet_area_m2) > REPORT_TOLERANCE_M2:
        mismatches.append("sheet area")
    if not mismatches:
        return []
    return [f"The {', '.join(mismatches)} sent with the request did not match the recalculated carton. The recalculated values are used."]
