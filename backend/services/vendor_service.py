"""Local Ahmedabad packaging vendor recommendation.

Uses the on-disk vendor directory, Point-in-Polygon coverage from
`location_service`, and Haversine straight-line distance. No Google Places,
Geocoding, Groq or other external discovery calls.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from services import location_service

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "vendors"
VENDORS_PATH = DATA_DIR / "vendors_ahmedabad.json"
MAX_RESULTS = 5
EARTH_RADIUS_KM = 6371.0088

MATERIAL_ALIASES: dict[str, str] = {
    "corrugated cardboard": "corrugated_cardboard",
    "corrugated board": "corrugated_cardboard",
    "corrugated carton": "corrugated_cardboard",
    "corrugated paperboard": "corrugated_cardboard",
    "standard corrugated board": "corrugated_cardboard",
    "cardboard": "corrugated_cardboard",
    "cardboard with protective insert": "corrugated_cardboard",
    "corrugated board + protective insert": "corrugated_cardboard",
    "recycled cardboard": "recycled_corrugated_board",
    "recycled-content corrugated board": "recycled_corrugated_board",
    "recycled corrugated board": "recycled_corrugated_board",
    "kraft paper": "kraft_paperboard",
    "kraft paperboard": "kraft_paperboard",
    "kraft paper packaging": "kraft_paperboard",
    "paperboard": "paperboard",
    "duplex board": "paperboard",
    "honeycomb": "honeycomb_board",
    "honeycomb board": "honeycomb_board",
    "honeycomb paperboard": "honeycomb_board",
    "molded pulp": "molded_pulp",
    "moulded pulp": "molded_pulp",
    "molded fibre": "molded_pulp",
    "plastic": "plastic_packaging",
    "plastic packaging": "plastic_packaging",
    "protective insert": "protective_inserts",
    "molded fiber tray": "protective_inserts",
}

# Broader categories that may still be useful when a specific grade is requested.
GENERAL_FOR_SPECIFIC = {
    "recycled_corrugated_board": "corrugated_cardboard",
    "kraft_paperboard": "corrugated_cardboard",
}

PACKAGING_ALIASES: dict[str, str] = {
    "regular slotted carton": "rsc_box",
    "regular slotted container": "rsc_box",
    "rsc": "rsc_box",
    "fefco 0201": "rsc_box",
    "shipping box": "rsc_box",
    "corrugated box": "rsc_box",
    "carton": "rsc_box",
}

_vendors: list[dict[str, Any]] | None = None
_vendor_error: str | None = None
_loaded = False


def reset_cache() -> None:
    """Forget loaded vendors. Used by tests."""
    global _vendors, _vendor_error, _loaded
    _vendors = None
    _vendor_error = None
    _loaded = False


def haversine_distance(user_latitude: float, user_longitude: float, vendor_latitude: float, vendor_longitude: float) -> float:
    """Approximate great-circle distance in kilometres. Not road distance."""
    if not (
        location_service.validate_coordinates(user_latitude, user_longitude)
        and location_service.validate_coordinates(vendor_latitude, vendor_longitude)
    ):
        raise ValueError("invalid_coordinates")
    lat1, lon1 = math.radians(float(user_latitude)), math.radians(float(user_longitude))
    lat2, lon2 = math.radians(float(vendor_latitude)), math.radians(float(vendor_longitude))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    a = max(0.0, min(1.0, a))
    return EARTH_RADIUS_KM * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def normalize_material(name: str | None) -> str | None:
    text = re.sub(r"\s+", " ", (name or "").strip().lower())
    if not text:
        return None
    if text in MATERIAL_ALIASES:
        return MATERIAL_ALIASES[text]
    for key, value in MATERIAL_ALIASES.items():
        if key in text:
            return value
    if "corrugat" in text or "cardboard" in text:
        if "recycl" in text:
            return "recycled_corrugated_board"
        return "corrugated_cardboard"
    if "kraft" in text:
        return "kraft_paperboard"
    if "honeycomb" in text:
        return "honeycomb_board"
    if re.search(r"moul?ded|pulp", text):
        return "molded_pulp"
    if "plastic" in text or "pet" in text or "hdpe" in text:
        return "plastic_packaging"
    return None


def normalize_packaging_type(name: str | None) -> str:
    text = re.sub(r"\s+", " ", (name or "").strip().lower())
    if not text:
        return "rsc_box"
    return PACKAGING_ALIASES.get(text) or ("rsc_box" if "box" in text or "carton" in text or "fefco" in text else text.replace(" ", "_")[:40])


def _load_vendors() -> None:
    global _vendors, _vendor_error, _loaded
    if _loaded:
        return
    _loaded = True
    try:
        raw = json.loads(VENDORS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _vendor_error = "missing_directory"
        logger.error("Vendor directory file is missing")
        return
    except (OSError, json.JSONDecodeError) as exc:
        _vendor_error = "invalid_directory"
        logger.error("Vendor directory could not be read: %s", type(exc).__name__)
        return

    items = raw.get("vendors") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        _vendor_error = "invalid_directory"
        return

    seen: set[str] = set()
    clean: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        vendor_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not vendor_id or not name or vendor_id in seen:
            continue
        try:
            lat, lng = float(item["latitude"]), float(item["longitude"])
        except (KeyError, TypeError, ValueError):
            lat = lng = None
        if lat is not None and not location_service.validate_coordinates(lat, lng):  # type: ignore[arg-type]
            lat = lng = None
        if lat is not None and location_service.boundary_ready() and not location_service.point_in_region(lat, lng):  # type: ignore[arg-type]
            # Keep directory honest: skip vendors whose stored point is outside the pilot region.
            continue
        seen.add(vendor_id)
        clean.append(
            {
                **item,
                "id": vendor_id,
                "name": name,
                "address": str(item.get("address") or "").strip(),
                "latitude": lat,
                "longitude": lng,
                "materials": [str(value) for value in item.get("materials") or []],
                "packaging_types": [str(value) for value in item.get("packaging_types") or []],
                "capabilities": [str(value) for value in item.get("capabilities") or []],
                "active": bool(item.get("active", True)),
                "capability_status": str(item.get("capability_status") or "potential"),
                "coordinate_status": str(item.get("coordinate_status") or ("approximate" if lat is not None else "missing")),
                "phone": str(item["phone"]).strip() if item.get("phone") else None,
                "email": str(item["email"]).strip() if item.get("email") else None,
                "website": str(item["website"]).strip() if item.get("website") else None,
            }
        )
    _vendors = clean


def loaded_vendors() -> list[dict[str, Any]]:
    _load_vendors()
    return list(_vendors or [])


def directory_error() -> str | None:
    _load_vendors()
    return _vendor_error


def evaluate_compatibility(vendor: dict[str, Any], material_id: str | None, packaging_type: str) -> str:
    """Return confirmed, potential or incompatible."""
    materials = set(vendor.get("materials") or [])
    types = set(vendor.get("packaging_types") or [])
    status = str(vendor.get("capability_status") or "potential")

    if material_id:
        if material_id in materials:
            material_ok = "confirmed" if status == "confirmed" else "potential"
        elif GENERAL_FOR_SPECIFIC.get(material_id) in materials:
            # Generic corrugated listing does not confirm recycled / kraft grade.
            material_ok = "potential"
        elif materials and materials <= {"plastic_packaging"} and material_id != "plastic_packaging":
            return "incompatible"
        elif material_id == "plastic_packaging" and "plastic_packaging" not in materials:
            return "incompatible"
        elif material_id in {"molded_pulp", "honeycomb_board"} and not (materials & {material_id}):
            return "incompatible"
        elif materials and material_id not in materials and GENERAL_FOR_SPECIFIC.get(material_id) not in materials:
            return "incompatible"
        else:
            material_ok = "potential"
    else:
        material_ok = "potential" if materials else "incompatible"

    if packaging_type and types and packaging_type not in types and "rsc_box" not in types and packaging_type != "rsc_box":
        # RSC is the PackShift default carton; most box makers can quote it even when unpublished.
        if packaging_type == "rsc_box":
            type_ok = "potential"
        else:
            return "incompatible"
    else:
        type_ok = "confirmed" if (not packaging_type or packaging_type in types or "rsc_box" in types) and status == "confirmed" else "potential"

    if material_ok == "incompatible" or type_ok == "incompatible":
        return "incompatible"
    if material_ok == "confirmed" and type_ok == "confirmed":
        return "confirmed"
    return "potential"


def directions_url(vendor: dict[str, Any]) -> str:
    if vendor.get("latitude") is not None and vendor.get("longitude") is not None and vendor.get("coordinate_status") != "missing":
        destination = f"{vendor['latitude']},{vendor['longitude']}"
    else:
        parts = [vendor.get("name") or "", vendor.get("address") or "", "Ahmedabad, Gujarat, India"]
        destination = ", ".join(part for part in parts if part)
    return "https://www.google.com/maps/dir/?" + urlencode({"api": "1", "destination": destination, "travelmode": "driving"}, quote_via=quote)


def maps_search_url(material_name: str | None) -> str:
    query = f"{(material_name or 'packaging').strip() or 'packaging'} packaging manufacturers in Ahmedabad, India"
    return "https://www.google.com/maps/search/?" + urlencode({"api": "1", "query": query}, quote_via=quote)


def explanation(vendor: dict[str, Any], compatibility: str, material_name: str | None) -> str:
    materials = ", ".join(vendor.get("materials") or []) or "packaging materials"
    if compatibility == "confirmed":
        return f"Manufactures {materials.replace('_', ' ')}. Contact the manufacturer to confirm the required dimensions and specifications."
    if material_name and normalize_material(material_name) == "recycled_corrugated_board":
        return "Lists general corrugated packaging. Recycled-content board is not confirmed from published information — ask before ordering."
    return f"Listed for packaging ({materials.replace('_', ' ')}). Confirm material grade, dimensions and order quantity with the manufacturer."


def _rank_key(item: dict[str, Any]) -> tuple:
    compatibility = 0 if item["compatibility"] == "confirmed" else 1
    has_distance = 0 if item["distance_km"] is not None else 1
    distance = item["distance_km"] if item["distance_km"] is not None else float("inf")
    return (compatibility, has_distance, distance, item["vendor"]["id"])


def recommend_nearby_vendors(
    *,
    latitude: float,
    longitude: float,
    accuracy_m: float | None,
    material: str | None,
    packaging_type: str | None,
    quantity: int | None = None,
    product_name: str | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    material_name = re.sub(r"\s+", " ", (material or "").strip())[:80] or None
    material_id = normalize_material(material_name)
    pack_type = normalize_packaging_type(packaging_type)
    fallback = maps_search_url(material_name)
    meta = location_service.boundary_meta()

    base = {
        "region": meta.get("region") or location_service.REGION_NAME,
        "packaging_requirements": {
            "product_name": product_name,
            "material": material_name,
            "material_id": material_id,
            "packaging_type": pack_type,
            "quantity": quantity,
        },
        "vendors": [],
        "result_count": 0,
        "distance_type": "approximate_straight_line",
        "fallback_search_url": fallback,
        "boundary_attribution": meta.get("attribution"),
        "elapsed_ms": 0,
    }

    if not location_service.validate_coordinates(latitude, longitude):
        return {**base, "status": "invalid_location", "coverage": {"region": base["region"], "status": "invalid_coordinates"}, "message_code": "invalid_location"}

    if directory_error():
        return {**base, "status": "directory_unavailable", "coverage": {"region": base["region"], "status": "unknown"}, "message_code": directory_error()}

    coverage = location_service.coverage_status(latitude, longitude, accuracy_m)
    coverage_block = {"region": base["region"], "status": coverage}
    if coverage == "boundary_unavailable":
        return {**base, "status": "boundary_unavailable", "coverage": coverage_block, "message_code": "boundary_unavailable"}
    if coverage == "location_uncertain":
        return {**base, "status": "location_uncertain", "coverage": coverage_block, "message_code": "location_uncertain"}
    if coverage == "outside_supported_region":
        return {**base, "status": "outside_region", "coverage": coverage_block, "message_code": "outside_region"}
    if coverage != "inside_supported_region":
        return {**base, "status": "invalid_location", "coverage": coverage_block, "message_code": "invalid_location"}

    # A typed material that does not map to the local directory categories cannot be matched locally.
    if material_name and material_id is None:
        return {
            **base,
            "status": "no_results",
            "coverage": coverage_block,
            "message_code": "no_results",
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
        }

    ranked: list[dict[str, Any]] = []
    for vendor in loaded_vendors():
        if not vendor.get("active", True):
            continue
        compatibility = evaluate_compatibility(vendor, material_id, pack_type)
        if compatibility == "incompatible":
            continue
        distance = None
        if vendor.get("latitude") is not None and vendor.get("longitude") is not None:
            try:
                distance = haversine_distance(latitude, longitude, vendor["latitude"], vendor["longitude"])
            except ValueError:
                distance = None
        ranked.append({"vendor": vendor, "compatibility": compatibility, "distance_km": distance})

    ranked.sort(key=_rank_key)
    results = []
    for item in ranked[:MAX_RESULTS]:
        vendor = item["vendor"]
        distance = None if item["distance_km"] is None else round(float(item["distance_km"]), 1)
        results.append(
            {
                "id": vendor["id"],
                "name": vendor["name"],
                "address": vendor["address"],
                "industrial_area": vendor.get("industrial_area"),
                "materials": vendor.get("materials") or [],
                "packaging_types": vendor.get("packaging_types") or [],
                "capabilities": vendor.get("capabilities") or [],
                "compatibility": item["compatibility"],
                "capability_status": vendor.get("capability_status"),
                "distance_km": distance,
                "distance_type": "approximate_straight_line" if distance is not None else None,
                "coordinate_status": vendor.get("coordinate_status"),
                "phone": vendor.get("phone"),
                "email": vendor.get("email"),
                "website": vendor.get("website"),
                "directions_url": directions_url(vendor),
                "explanation": explanation(vendor, item["compatibility"], material_name),
            }
        )

    elapsed = int((time.perf_counter() - started) * 1000)
    if not results:
        return {
            **base,
            "status": "no_results",
            "coverage": coverage_block,
            "message_code": "no_results",
            "elapsed_ms": elapsed,
        }
    return {
        **base,
        "status": "success",
        "coverage": coverage_block,
        "vendors": results,
        "result_count": len(results),
        "message_code": None,
        "elapsed_ms": elapsed,
    }
