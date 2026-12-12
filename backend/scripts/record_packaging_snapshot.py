"""Record the existing packaging engine outputs used by tests/test_packaging_regression.py.

Run this only to establish a new baseline after an intentional change to the
existing calculation engine:

    python scripts/record_packaging_snapshot.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402
from services.blank_geometry import Axis, internal_size, outer_size, simplified_blank, unused_percent  # noqa: E402
from services.catalog import load_geometry_profiles  # noqa: E402

SNAPSHOT = ROOT / "tests" / "fixtures" / "packaging_regression_snapshot.json"

REDESIGN_CASES = {
    "laptop": {
        "product": {
            "name": "14-inch Laptop",
            "category": "electronics",
            "dimensions_mm": {"length": 325, "width": 225, "height": 20},
            "weight_kg": 1.5,
            "fragility": "high",
            "orientation_constraint": "flat_only",
            "quantity_per_package": 1,
        },
        "current_packaging": {
            "dimensions_mm": {"length": 500, "width": 400, "height": 150},
            "dimension_type": "internal",
            "material_id": "corrugated_standard",
            "cushioning_material_id": "foam_insert",
            "cost_per_unit_inr": 120,
        },
        "monthly_quantity": 500,
        "preferences": {"box_style": "fefco_0201", "dimension_increment_mm": 5},
    },
}

OPTIMISE_CASES = {
    "cookie": {
        "product": {
            "name": "Cookie Container",
            "category": "Food",
            "dimensions_mm": {"length": 200, "width": 150, "height": 70},
            "weight_g": 500,
            "fragility": "medium",
            "clearance_mm": {"length": 5, "width": 5, "height": 5},
        },
        "current_packaging": {
            "dimensions_mm": {"length": 200, "width": 150, "height": 70},
            "dimension_type": "external",
            "material_name": "PET plastic container",
            "cost_per_unit_inr": 12,
        },
        "quantity": 10000,
        "preference": "balanced",
    },
    "mug": {
        "product": {
            "name": "Ceramic Coffee Mug",
            "category": "Drinkware",
            "dimensions_mm": {"length": 120, "width": 90, "height": 100},
            "weight_g": 350,
            "fragility": "high",
            "clearance_mm": {"length": 15, "width": 15, "height": 15},
        },
        "current_packaging": {
            "dimensions_mm": {"length": 200, "width": 180, "height": 180},
            "dimension_type": "external",
            "board_thickness_mm": 6,
            "material_name": "Virgin kraft corrugated cardboard",
            "cost_per_unit_inr": 25,
        },
        "quantity": 10000,
        "preference": "lowest_cost",
    },
}

GEOMETRY_CASES = {
    "mug_4mm": {"product": [120, 90, 100], "clearance": 15, "thickness": 4},
    "mug_6mm": {"product": [120, 90, 100], "clearance": 15, "thickness": 6},
    "cookie_4mm": {"product": [200, 150, 70], "clearance": 5, "thickness": 4},
    "small_1_5mm": {"product": [100, 80, 40], "clearance": 9, "thickness": 1.5},
}


def geometry(case: dict[str, object]) -> dict[str, object]:
    length, width, height = case["product"]  # type: ignore[misc]
    clearance = float(case["clearance"])  # type: ignore[arg-type]
    product = Axis(float(length), float(width), float(height))
    internal = internal_size(product, Axis(clearance, clearance, clearance))
    outer = outer_size(internal, float(case["thickness"]))  # type: ignore[arg-type]
    blank = simplified_blank(internal, load_geometry_profiles()["simplified"])
    return {
        "internal": internal.as_dict(),
        "outer": outer.as_dict(),
        "blank": blank,
        "unused_percent": unused_percent(product, internal),
    }


def record() -> dict[str, object]:
    client = TestClient(app)
    snapshot: dict[str, object] = {"redesign": {}, "optimise": {}, "geometry": {}}
    for name, body in REDESIGN_CASES.items():
        response = client.post("/api/redesign", json=body)
        snapshot["redesign"][name] = {"request": body, "status_code": response.status_code, "response": response.json()}  # type: ignore[index]
    for name, body in OPTIMISE_CASES.items():
        response = client.post("/api/optimise", json=body)
        snapshot["optimise"][name] = {"request": body, "status_code": response.status_code, "response": response.json()}  # type: ignore[index]
    for name, case in GEOMETRY_CASES.items():
        snapshot["geometry"][name] = {"input": case, "output": geometry(case)}  # type: ignore[index]
    return snapshot


if __name__ == "__main__":
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(json.dumps(record(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {SNAPSHOT.relative_to(ROOT)}")
