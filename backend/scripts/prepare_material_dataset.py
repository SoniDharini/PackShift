"""Build data/processed/* from the raw datasets in data/raw/.

    python scripts/prepare_material_dataset.py

Reads:
    raw/secureship_box_sizes.csv   SecureShip finished-box listings (CC BY 4.0)
    raw/epa_warm_v16.xls           EPA WARM v16 workbook, "Summary Data" sheet
    raw/supplier_materials.csv     Verified supplier specifications (template)
    raw/supplier_price_tiers.csv   Verified supplier quantity tiers (template)

Writes:
    processed/material_master.csv
    processed/packaging_price_benchmarks.csv
    processed/warm_emission_factors.csv
    processed/supplier_price_tiers.csv
    processed/dataset_manifest.json

Missing values stay empty. Nothing is filled with zero or borrowed from another material.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.dataset_service import (  # noqa: E402
    BENCHMARK_COLUMNS,
    MATERIAL_COLUMNS,
    MATERIAL_NUMERIC,
    TIER_COLUMNS,
    TIER_NUMERIC,
    WARM_COLUMNS,
)

RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

SECURESHIP_FILE = "secureship_box_sizes.csv"
SECURESHIP_URL = "https://secureship.in/packaging-box-size-dataset/"
SECURESHIP_COLUMNS = [
    "product",
    "type",
    "length_in",
    "width_in",
    "height_in",
    "smallest_pack_pcs",
    "smallest_pack_price_inr",
    "biggest_pack_pcs",
    "biggest_pack_price_inr",
    "price_note",
    "url",
]
WARM_FILE = "epa_warm_v16.xls"
WARM_URL = "https://www.epa.gov/waste-reduction-model/versions-waste-reduction-model"
WARM_SHEET = "Summary Data"
WARM_UNIT_MARKER = "All Units in MTCO2E/ton"
SHORT_TON_KG = Decimal("907.18474")
WARM_PATHWAYS = {
    "Source Reduction": ("source_reduction", "Source reduction (current mix), avoided production"),
    "Recycling of Post-Consumer Material": ("recycling", "Recycling of post-consumer material"),
    "Landfilling, National Average": ("landfilling_national_average", "Landfilling, US national average"),
    "Combustion": ("combustion", "Combustion"),
    "Composting": ("composting", "Composting"),
}
SUPPLIER_FILE = "supplier_materials.csv"
TIER_FILE = "supplier_price_tiers.csv"

CATEGORY_ALIASES = {
    "corrugated": "corrugated_board",
    "corrugated board": "corrugated_board",
    "corrugated cardboard": "corrugated_board",
    "corrugated_board": "corrugated_board",
    "paperboard": "paperboard",
    "kraft paperboard": "paperboard",
    "folding boxboard": "paperboard",
    "duplex board": "paperboard",
    "plastic": "plastic",
    "pet": "plastic",
    "moulded fibre": "moulded_fibre",
    "molded fiber": "moulded_fibre",
    "moulded_fibre": "moulded_fibre",
    "bagasse": "moulded_fibre",
}
RECYCLABILITY = {"widely_recyclable", "recyclable_where_facilities_exist", "not_recyclable"}
WASTAGE_CONVENTIONS = {"additional_consumption", "yield_loss"}


def _text(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def _number(value: Any) -> float | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _inches_to_mm(value: Any) -> float | None:
    number = _number(value)
    return None if number is None else float((Decimal(str(number)) * Decimal("25.4")).quantize(Decimal("0.1")))


def _category(value: Any) -> str:
    text = (_text(value) or "").lower()
    return CATEGORY_ALIASES.get(text, "other" if text else "unknown")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _secureship_grade(box_type: str) -> dict[str, Any]:
    """One material row per listed board grade and box style. Brown and white, RSC and mailer stay separate."""
    text = box_type.lower()
    ply_match = re.search(r"(\d+)\s*ply", text)
    ply = int(ply_match.group(1)) if ply_match else None
    style = "rsc" if "rsc" in text else "mailer" if "mailer" in text else "unknown"
    colour = "white" if "white" in text else "brown" if "brown" in text or style == "rsc" else None
    style_label = "regular slotted carton (RSC)" if style == "rsc" else "die-cut mailer box" if style == "mailer" else "box"
    name = f"{ply}-ply {colour + ' ' if colour else ''}corrugated board, {style_label}"
    material_id = f"secureship_{ply}ply_{colour or 'unspecified'}_{style}"
    aliases = [f"{ply} ply corrugated box"] if style == "rsc" and colour == "brown" else []
    return {"material_id": material_id, "material_name": name, "ply": ply, "box_style": style, "aliases": ";".join(aliases)}


def build_secureship(retrieved: str) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    path = RAW / SECURESHIP_FILE
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    missing = [column for column in SECURESHIP_COLUMNS if column not in frame.columns]
    if missing:
        raise SystemExit(f"{SECURESHIP_FILE} is missing expected columns: {', '.join(missing)}")
    original_rows = len(frame)
    frame = frame.drop_duplicates()
    exact_duplicates = original_rows - len(frame)
    materials: dict[str, dict[str, Any]] = {}
    benchmarks: list[dict[str, Any]] = []
    skipped = 0
    for _, row in frame.iterrows():
        box_type = _text(row["type"]) or ""
        grade = _secureship_grade(box_type)
        dims = [_inches_to_mm(row[column]) for column in ("length_in", "width_in", "height_in")]
        if grade["ply"] is None or any(value is None or value <= 0 for value in dims):
            skipped += 1
            continue
        materials.setdefault(
            grade["material_id"],
            {
                **{column: None for column in MATERIAL_COLUMNS},
                "material_id": grade["material_id"],
                "material_name": grade["material_name"],
                "aliases": grade["aliases"] or None,
                "material_category": "corrugated_board",
                "board_type": box_type,
                "box_style": grade["box_style"],
                "ply": grade["ply"],
                "warm_material": "Corrugated Containers",
                "data_status": "market_listing",
                "source": "SecureShip box size dataset (secureship.in), CC BY 4.0",
                "source_url": SECURESHIP_URL,
                "region": "India",
                "last_updated": retrieved,
            },
        )
        product = re.sub(r"\s+", " ", (_text(row["product"]) or "").replace("®", "")).strip()
        for tier in ("smallest", "biggest"):
            pieces = _number(row[f"{tier}_pack_pcs"])
            price = _number(row[f"{tier}_pack_price_inr"])
            if pieces is None or price is None or pieces <= 0 or price < 0:
                continue
            benchmarks.append(
                {
                    "benchmark_id": f"{grade['material_id']}__{int(dims[0] * 10)}x{int(dims[1] * 10)}x{int(dims[2] * 10)}__{int(pieces)}",
                    "material_id": grade["material_id"],
                    "product_name": product,
                    "box_style": grade["box_style"],
                    "ply": grade["ply"],
                    "length_mm": dims[0],
                    "width_mm": dims[1],
                    "height_mm": dims[2],
                    "dimension_basis": "nominal size as sold; inside or outside not stated",
                    "pack_quantity": int(pieces),
                    "pack_price_inr": price,
                    "price_per_box_inr": float((Decimal(str(price)) / Decimal(str(pieces))).quantize(Decimal("0.01"))),
                    "price_note": _text(row["price_note"]),
                    "source": "SecureShip box size dataset (secureship.in), CC BY 4.0",
                    "source_url": _text(row["url"]) or SECURESHIP_URL,
                    "retrieved_date": retrieved,
                }
            )
    bench = pd.DataFrame(benchmarks, columns=BENCHMARK_COLUMNS)
    duplicate_ids = int(bench["benchmark_id"].duplicated().sum())
    bench = bench.drop_duplicates(subset="benchmark_id", keep="first")
    report = {
        "rows_read": original_rows,
        "exact_duplicates_removed": exact_duplicates,
        "rows_skipped_invalid": skipped,
        "duplicate_price_points_removed": duplicate_ids,
        "board_grades": len(materials),
        "price_points": len(bench),
    }
    return pd.DataFrame(list(materials.values()), columns=MATERIAL_COLUMNS), bench, report


def build_warm() -> tuple[pd.DataFrame, dict[str, Any]]:
    path = RAW / WARM_FILE
    sheet = pd.read_excel(path, sheet_name=WARM_SHEET, header=None, engine="calamine")
    header = [str(value) for value in sheet.iloc[0].tolist()]
    if header[0].strip() != "Material":
        raise SystemExit(f"{WARM_FILE}: expected 'Material' in the first cell of '{WARM_SHEET}'.")
    first_column = sheet.iloc[:, 0].astype(str).str.strip()
    marker_rows = first_column[first_column == WARM_UNIT_MARKER].index
    if len(marker_rows) != 1:
        raise SystemExit(f"{WARM_FILE}: the unit note '{WARM_UNIT_MARKER}' was not found, so units cannot be confirmed.")
    body = sheet.iloc[1 : marker_rows[0]]
    columns: dict[int, tuple[str, str, str]] = {}
    for index, title in enumerate(header):
        for prefix, (pathway, label) in WARM_PATHWAYS.items():
            if title.startswith(prefix) and pathway not in {item[0] for item in columns.values()}:
                columns[index] = (pathway, label, title)
    if len(columns) != len(WARM_PATHWAYS):
        raise SystemExit(f"{WARM_FILE}: expected pathway columns were not all found in '{WARM_SHEET}'.")
    rows: list[dict[str, Any]] = []
    for _, line in body.iterrows():
        material = _text(line.iloc[0])
        if not material:
            continue
        for index, (pathway, label, title) in columns.items():
            value = _number(line.iloc[index])
            if value is None:
                continue
            per_kg = Decimal(str(value)) * Decimal(1000) / SHORT_TON_KG
            rows.append(
                {
                    "warm_material": material,
                    "pathway": pathway,
                    "pathway_label": label,
                    "factor_mtco2e_per_short_ton": value,
                    "factor_kg_co2e_per_kg": float(per_kg.quantize(Decimal("0.000001"))),
                    "unit": "kg CO2e per kg of material managed",
                    "lifecycle_boundary": f"EPA WARM material management pathway: {title}",
                    "region": "United States",
                    "source": "US EPA Waste Reduction Model (WARM) v16, Summary Data sheet",
                    "source_url": WARM_URL,
                    "version": "WARM v16",
                }
            )
    frame = pd.DataFrame(rows, columns=WARM_COLUMNS).drop_duplicates()
    return frame, {"materials": int(frame["warm_material"].nunique()), "factors": len(frame), "unit_check": WARM_UNIT_MARKER}


def build_supplier() -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    path = RAW / SUPPLIER_FILE
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    frame = frame.drop_duplicates()
    rejected: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for number, row in frame.iterrows():
        problems: list[str] = []
        material_id = _text(row.get("material_id"))
        for column in ("material_id", "material_name", "supplier_name", "source_url", "last_verified_date"):
            if not _text(row.get(column)):
                problems.append(f"{column} is required")
        verified = _text(row.get("last_verified_date"))
        if verified:
            try:
                date.fromisoformat(verified)
            except ValueError:
                problems.append("last_verified_date must be YYYY-MM-DD")
        if material_id and material_id in seen:
            problems.append("duplicate material_id with different values")
        record = {column: None for column in MATERIAL_COLUMNS}
        for column in MATERIAL_COLUMNS:
            if column in row and column not in MATERIAL_NUMERIC:
                record[column] = _text(row[column])
        record["material_category"] = _category(row.get("material_category"))
        for column in MATERIAL_NUMERIC:
            if column in ("wastage_fraction", "market_price_per_box_inr"):
                continue
            raw = _text(row.get(column))
            value = _number(raw)
            if raw is not None and value is None:
                problems.append(f"{column} is not a number")
            record[column] = value
        wastage = _number(row.get("wastage_percent"))
        if wastage is not None:
            if not 0 <= wastage < 95:
                problems.append("wastage_percent must be from 0 to below 95")
            record["wastage_fraction"] = wastage / 100
            if (_text(row.get("wastage_convention")) or "") not in WASTAGE_CONVENTIONS:
                problems.append("wastage_convention must be additional_consumption or yield_loss when wastage is given")
        status = _text(row.get("recyclability_status"))
        if status and status not in RECYCLABILITY:
            problems.append(f"recyclability_status must be one of {', '.join(sorted(RECYCLABILITY))}")
        if record.get("carbon_factor") is not None and not (record.get("carbon_factor_unit") and record.get("lifecycle_boundary")):
            problems.append("carbon_factor needs carbon_factor_unit and lifecycle_boundary")
        for column, (low, high) in MATERIAL_NUMERIC.items():
            value = record.get(column)
            if isinstance(value, float) and not low <= value <= high:
                problems.append(f"{column} is outside {low}–{high}")
        if problems:
            rejected.append({"row": int(number) + 2, "material_id": material_id, "problems": problems})
            continue
        seen.add(str(material_id))
        record["data_status"] = "verified_supplier"
        record["source"] = _text(row.get("environmental_source")) or f"Supplier quotation: {record['supplier_name']}"
        record["last_updated"] = verified
        rows.append(record)
    return pd.DataFrame(rows, columns=MATERIAL_COLUMNS), rejected


def build_tiers(material_ids: set[str]) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    frame = pd.read_csv(RAW / TIER_FILE, dtype=str, keep_default_na=False, na_values=[""]).drop_duplicates()
    rows: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for number, row in frame.iterrows():
        problems = []
        record = {column: _text(row.get(column)) for column in TIER_COLUMNS}
        if record["material_id"] not in material_ids:
            problems.append("material_id is not a verified supplier material")
        for column, (low, high) in TIER_NUMERIC.items():
            value = _number(record[column])
            if record[column] is not None and (value is None or not low <= value <= high):
                problems.append(f"{column} is invalid")
            record[column] = value
        if record["min_quantity"] is None:
            problems.append("min_quantity is required")
        if not record["source_url"] or not record["last_verified_date"]:
            problems.append("source_url and last_verified_date are required")
        if problems:
            rejected.append({"row": int(number) + 2, "material_id": record["material_id"], "problems": problems})
        else:
            rows.append(record)
    return pd.DataFrame(rows, columns=TIER_COLUMNS), rejected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--retrieved", default=date.today().isoformat(), help="Date the raw files were downloaded (YYYY-MM-DD).")
    args = parser.parse_args()
    PROCESSED.mkdir(parents=True, exist_ok=True)
    market, benchmarks, secureship_report = build_secureship(args.retrieved)
    warm, warm_report = build_warm()
    supplier, rejected_supplier = build_supplier()
    tiers, rejected_tiers = build_tiers(set(supplier["material_id"].dropna()))
    conflicts = sorted(set(market["material_id"]) & set(supplier["material_id"]))
    if conflicts:
        raise SystemExit(f"Supplier material ids clash with market listings: {', '.join(conflicts)}")
    materials = pd.concat([frame for frame in (supplier, market) if len(frame)], ignore_index=True) if len(supplier) else market
    materials = materials[MATERIAL_COLUMNS]
    materials.to_csv(PROCESSED / "material_master.csv", index=False)
    benchmarks.to_csv(PROCESSED / "packaging_price_benchmarks.csv", index=False)
    warm.to_csv(PROCESSED / "warm_emission_factors.csv", index=False)
    tiers.to_csv(PROCESSED / "supplier_price_tiers.csv", index=False)
    manifest = {
        "generated": date.today().isoformat(),
        "script": "scripts/prepare_material_dataset.py",
        "sources": [
            {
                "name": "SecureShip box size dataset",
                "url": SECURESHIP_URL,
                "file": f"raw/{SECURESHIP_FILE}",
                "sha256": _sha256(RAW / SECURESHIP_FILE),
                "retrieved": args.retrieved,
                "licence": "CC BY 4.0. Credit: Source: SecureShip box size dataset (secureship.in).",
                "use": "Finished-box market prices in India (INR + GST, delivery included). Not raw material prices.",
            },
            {
                "name": "US EPA Waste Reduction Model (WARM) v16",
                "url": WARM_URL,
                "file": f"raw/{WARM_FILE}",
                "sha256": _sha256(RAW / WARM_FILE),
                "retrieved": args.retrieved,
                "licence": "US federal government work; public domain in the United States.",
                "use": "US end-of-life and source-reduction factors. Not manufacturing or India-specific footprints.",
            },
            {
                "name": "Supplier material specifications",
                "file": f"raw/{SUPPLIER_FILE}",
                "rows_accepted": len(supplier),
                "use": "Verified supplier GSM, prices, strength and environmental declarations.",
            },
        ],
        "reports": {
            "secureship": secureship_report,
            "warm": warm_report,
            "supplier_rejected_rows": rejected_supplier,
            "tier_rejected_rows": rejected_tiers,
        },
        "row_counts": {
            "material_master": len(materials),
            "packaging_price_benchmarks": len(benchmarks),
            "warm_emission_factors": len(warm),
            "supplier_price_tiers": len(tiers),
        },
    }
    (PROCESSED / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest["row_counts"], indent=2))
    if rejected_supplier or rejected_tiers:
        print(f"Rejected rows: {len(rejected_supplier)} supplier, {len(rejected_tiers)} tier. See dataset_manifest.json.")


if __name__ == "__main__":
    main()
