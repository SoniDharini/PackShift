"""Synthetic ceramic-mug dataset for the optimisation tests.

Every value here is invented for testing (data_status "test_fixture"). It is
written to a temporary folder and never mixed with data/processed.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pandas as pd

from services.dataset_service import BENCHMARK_COLUMNS, MATERIAL_COLUMNS, TIER_COLUMNS, WARM_COLUMNS

FIXTURE_SOURCE = "Synthetic test fixture"

BOARD = {
    "material_category": "corrugated_board",
    "box_style": "rsc",
    "wastage_fraction": 0.04,
    "wastage_convention": "additional_consumption",
    "adhesive_cost_per_box_inr": 0.30,
    "ect_unit": "kN/m",
    "recyclability_status": "widely_recyclable",
    "carbon_factor_unit": "kg CO2e/kg",
    "environmental_scenario": "production",
    "lifecycle_boundary": "cradle_to_gate",
    "warm_material": "Corrugated Containers",
    "supplier_name": "Fixture Mill",
    "data_status": "test_fixture",
    "source": FIXTURE_SOURCE,
    "region": "India",
    "last_updated": "2026-12-01",
}

MUG_MATERIALS: list[dict[str, Any]] = [
    {
        **BOARD,
        "material_id": "fixture_virgin_kraft",
        "material_name": "Virgin kraft corrugated cardboard",
        "aliases": "virgin kraft board",
        "ply": 5,
        "thickness_mm": 6.0,
        "ect_value": 6.0,
        "wastage_fraction": None,
        "wastage_convention": None,
        "adhesive_cost_per_box_inr": None,
        "carbon_factor_unit": None,
        "environmental_scenario": None,
        "lifecycle_boundary": None,
    },
    {
        **BOARD,
        "material_id": "fixture_thin_paperboard",
        "material_name": "Thin paperboard",
        "material_category": "paperboard",
        "ply": 1,
        "board_gsm": 350,
        "thickness_mm": 0.6,
        "price_per_kg_inr": 60,
        "conversion_cost_per_box_inr": 4.50,
        "setup_cost_inr": 605,
        "ect_value": 1.8,
        "recycled_content_pct": 50,
        "carbon_factor": 0.9,
    },
    {
        **BOARD,
        "material_id": "fixture_5ply_recycled",
        "material_name": "5-ply recycled corrugated board",
        "aliases": "recycled 5 ply",
        "ply": 5,
        "board_gsm": 1000,
        "thickness_mm": 6.5,
        "price_per_kg_inr": 40,
        "conversion_cost_per_box_inr": 8.00,
        "setup_cost_inr": 2200,
        "ect_value": 7.0,
        "recycled_content_pct": 100,
        "carbon_factor": 0.80,
    },
    {
        **BOARD,
        "material_id": "fixture_5ply_mixed",
        "material_name": "5-ply mixed-fibre corrugated board",
        "ply": 5,
        "board_gsm": 1000,
        "thickness_mm": 6.0,
        "price_per_kg_inr": 44,
        "conversion_cost_per_box_inr": 9.00,
        "setup_cost_inr": 1220,
        "ect_value": 7.5,
        "recycled_content_pct": 60,
        "carbon_factor": 0.55,
    },
    {
        **BOARD,
        "material_id": "fixture_5ply_kraft",
        "material_name": "5-ply kraft corrugated board",
        "ply": 5,
        "board_gsm": 1000,
        "thickness_mm": 6.0,
        "price_per_kg_inr": 52,
        "conversion_cost_per_box_inr": 10.40,
        "setup_cost_inr": 260,
        "ect_value": 8.0,
        "recycled_content_pct": 0,
        "carbon_factor": 1.10,
    },
]


def _benchmark(size_in: tuple[float, float, float], style: str, pack: int, price: float) -> dict[str, Any]:
    length, width, height = (round(value * 25.4, 3) for value in size_in)
    material = "fixture_market_rsc" if style == "rsc" else "fixture_market_mailer"
    return {
        "benchmark_id": f"{material}__{length}x{width}x{height}__{pack}",
        "material_id": material,
        "product_name": f"Fixture {style.upper()} {size_in[0]:g}x{size_in[1]:g}x{size_in[2]:g} in",
        "box_style": style,
        "ply": 5,
        "length_mm": length,
        "width_mm": width,
        "height_mm": height,
        "dimension_basis": "nominal size as sold; inside or outside not stated",
        "pack_quantity": pack,
        "pack_price_inr": round(price * pack, 2),
        "price_per_box_inr": price,
        "price_note": "INR + GST, delivery across India included",
        "source": FIXTURE_SOURCE,
        "source_url": "",
        "retrieved_date": "2026-12-01",
    }


BENCHMARKS = [
    _benchmark((6, 5, 6), "rsc", 25, 15.0),
    _benchmark((6, 5, 6), "rsc", 500, 11.0),
    _benchmark((8, 6, 6), "rsc", 25, 18.0),
    _benchmark((12, 10, 10), "rsc", 25, 30.0),
    _benchmark((5, 4, 4), "rsc", 25, 9.0),
    _benchmark((6, 5, 6), "mailer", 25, 12.0),
]

WARM = [
    {
        "warm_material": "Corrugated Containers",
        "pathway": pathway,
        "pathway_label": pathway,
        "factor_mtco2e_per_short_ton": short_ton,
        "factor_kg_co2e_per_kg": per_kg,
        "unit": "kg CO2e per kg of material managed",
        "lifecycle_boundary": "EPA WARM material management pathway",
        "region": "United States",
        "source": "US EPA WARM v16 (fixture copy)",
        "source_url": "",
        "version": "WARM v16",
    }
    for pathway, short_ton, per_kg in (("recycling", -3.1353369, -3.456117), ("landfilling_national_average", 0.1816298, 0.200213))
]

TIERS = [
    {
        "material_id": "fixture_5ply_recycled",
        "supplier_name": "Fixture Mill",
        "min_quantity": 20000,
        "max_quantity": None,
        "price_per_kg_inr": 36,
        "conversion_cost_per_box_inr": None,
        "discount_percent": None,
        "source_url": "",
        "last_verified_date": "2026-12-01",
    }
]


def mug_materials() -> list[dict[str, Any]]:
    return copy.deepcopy(MUG_MATERIALS)


def write_dataset(
    directory: Path,
    materials: list[dict[str, Any]] | None = None,
    benchmarks: list[dict[str, Any]] | None = None,
    warm: list[dict[str, Any]] | None = None,
    tiers: list[dict[str, Any]] | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for filename, rows, columns in (
        ("material_master.csv", mug_materials() if materials is None else materials, MATERIAL_COLUMNS),
        ("packaging_price_benchmarks.csv", BENCHMARKS if benchmarks is None else benchmarks, BENCHMARK_COLUMNS),
        ("warm_emission_factors.csv", WARM if warm is None else warm, WARM_COLUMNS),
        ("supplier_price_tiers.csv", TIERS if tiers is None else tiers, TIER_COLUMNS),
    ):
        pd.DataFrame([{column: row.get(column) for column in columns} for row in rows], columns=columns).to_csv(directory / filename, index=False)
    return directory


def mug_request(**overrides: Any) -> dict[str, Any]:
    request: dict[str, Any] = {
        "product": {
            "name": "Ceramic mug",
            "category": "Home & Kitchen",
            "dimensions_mm": {"length": 120, "width": 90, "height": 100},
            "weight_g": 350,
            "fragility": "high",
            "clearance_mm": {"length": 15, "width": 15, "height": 15},
        },
        "quantity": 10000,
        "current_packaging": {"material_name": "Virgin kraft corrugated cardboard", "cost_per_box_inr": 25},
        "selected_material": {"name": "Virgin kraft corrugated cardboard", "board_thickness_mm": 6},
        "preference": "balanced",
    }
    request.update(overrides)
    return request
