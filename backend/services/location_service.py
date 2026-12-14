"""Ahmedabad geofencing: Point-in-Polygon over the municipal boundary GeoJSON.

The boundary is loaded once. Runtime never calls an external geocoding service.
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.validation import make_valid

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "vendors"
BOUNDARY_PATH = DATA_DIR / "ahmedabad_boundary.geojson"
REGION_NAME = "Ahmedabad"

# Accuracy thresholds for browser geolocation (metres).
ACCURACY_OK_M = 2000.0
ACCURACY_REJECT_M = 10000.0

_boundary = None
_boundary_meta: dict[str, Any] = {}
_boundary_error: str | None = None
_loaded = False


def reset_cache() -> None:
    """Forget the cached geometry. Used by tests."""
    global _boundary, _boundary_meta, _boundary_error, _loaded
    _boundary = None
    _boundary_meta = {}
    _boundary_error = None
    _loaded = False


def _load() -> None:
    global _boundary, _boundary_meta, _boundary_error, _loaded
    if _loaded:
        return
    _loaded = True
    try:
        raw = json.loads(BOUNDARY_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _boundary_error = "missing_boundary"
        logger.error("Ahmedabad boundary file is missing")
        return
    except (OSError, json.JSONDecodeError) as exc:
        _boundary_error = "invalid_boundary"
        logger.error("Ahmedabad boundary could not be read: %s", type(exc).__name__)
        return

    try:
        if raw.get("type") == "FeatureCollection":
            geometries = [shape(feature["geometry"]) for feature in raw.get("features") or [] if feature.get("geometry")]
            props = (raw["features"][0].get("properties") if raw.get("features") else {}) or {}
        elif raw.get("type") == "Feature":
            geometries = [shape(raw["geometry"])]
            props = raw.get("properties") or {}
        else:
            geometries = [shape(raw)]
            props = {}
        if not geometries:
            raise ValueError("empty geometry")
        geometry = make_valid(unary_union(geometries))
        if geometry.is_empty:
            raise ValueError("empty after repair")
    except Exception as exc:  # noqa: BLE001 — any geometry failure must leave coverage unavailable
        _boundary_error = "invalid_boundary"
        logger.error("Ahmedabad boundary geometry is invalid: %s", type(exc).__name__)
        return

    _boundary = geometry
    _boundary_meta = {
        "region": str(props.get("region") or REGION_NAME),
        "source": str(props.get("source") or ""),
        "license": str(props.get("license") or ""),
        "attribution": "Maps provided by Spatial Data of Municipalities (Maps) Project by Data{Meet} (CC BY 4.0).",
    }


def boundary_ready() -> bool:
    _load()
    return _boundary is not None


def boundary_meta() -> dict[str, Any]:
    _load()
    return dict(_boundary_meta)


def validate_coordinates(latitude: float, longitude: float) -> bool:
    return (
        isinstance(latitude, (int, float))
        and isinstance(longitude, (int, float))
        and math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90 <= float(latitude) <= 90
        and -180 <= float(longitude) <= 180
    )


def coverage_status(latitude: float, longitude: float, accuracy_m: float | None = None) -> str:
    """Return inside_supported_region, outside_supported_region, location_uncertain, or boundary_unavailable."""
    _load()
    if _boundary is None:
        return "boundary_unavailable"
    if not validate_coordinates(latitude, longitude):
        return "invalid_coordinates"

    point = Point(float(longitude), float(latitude))
    inside = bool(_boundary.covers(point))

    accuracy = None if accuracy_m is None else float(accuracy_m)
    if accuracy is not None and (not math.isfinite(accuracy) or accuracy < 0):
        return "location_uncertain"
    if accuracy is not None and accuracy > ACCURACY_REJECT_M:
        return "location_uncertain"
    if accuracy is not None and accuracy > ACCURACY_OK_M:
        # Large uncertainty circle may cross the municipal edge either way.
        try:
            buffer_deg = (accuracy / 111_320.0) * 1.1
            touches_edge = point.buffer(buffer_deg).intersects(_boundary.boundary) or (
                inside and not _boundary.contains(point.buffer(buffer_deg))
            ) or (not inside and _boundary.intersects(point.buffer(buffer_deg)))
        except Exception:  # noqa: BLE001
            touches_edge = True
        if touches_edge or not inside:
            return "location_uncertain"

    if inside:
        return "inside_supported_region"
    return "outside_supported_region"


def point_in_region(latitude: float, longitude: float) -> bool:
    return coverage_status(latitude, longitude, accuracy_m=None) == "inside_supported_region"
