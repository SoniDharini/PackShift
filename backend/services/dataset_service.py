"""Load, validate, cache and search the processed material datasets.

The datasets are read once per directory and kept in memory. A missing or
invalid file never raises into a route: the dataset reports itself as
unavailable and carries a warning instead.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
PROCESSED_DIR = DATA_DIR / "processed"
POLICY_FILE = DATA_DIR / "optimization_policy.json"
DATA_DIR_ENV = "PACKSHIFT_MATERIAL_DATA_DIR"

MATERIAL_COLUMNS = [
    "material_id",
    "material_name",
    "aliases",
    "material_category",
    "board_type",
    "box_style",
    "ply",
    "board_gsm",
    "thickness_mm",
    "price_per_kg_inr",
    "market_price_per_box_inr",
    "conversion_cost_per_box_inr",
    "printing_cost_per_box_inr",
    "adhesive_cost_per_box_inr",
    "setup_cost_inr",
    "minimum_order_qty",
    "wastage_fraction",
    "wastage_convention",
    "ect_value",
    "ect_unit",
    "bct_value",
    "bct_unit",
    "moisture_resistance",
    "recycled_content_pct",
    "recyclability_status",
    "carbon_factor",
    "carbon_factor_unit",
    "environmental_scenario",
    "lifecycle_boundary",
    "warm_material",
    "food_contact_approved",
    "supplier_name",
    "data_status",
    "source",
    "source_url",
    "region",
    "last_updated",
]
MATERIAL_NUMERIC = {
    "ply": (1, 9),
    "board_gsm": (50, 5000),
    "thickness_mm": (0.1, 30),
    "price_per_kg_inr": (0, 10_000),
    "market_price_per_box_inr": (0, 100_000),
    "conversion_cost_per_box_inr": (0, 100_000),
    "printing_cost_per_box_inr": (0, 100_000),
    "adhesive_cost_per_box_inr": (0, 100_000),
    "setup_cost_inr": (0, 10_000_000),
    "minimum_order_qty": (1, 100_000_000),
    "wastage_fraction": (0, 0.95),
    "ect_value": (0, 100_000),
    "bct_value": (0, 1_000_000),
    "recycled_content_pct": (0, 100),
    "carbon_factor": (-1_000, 1_000),
}
BENCHMARK_COLUMNS = [
    "benchmark_id",
    "material_id",
    "product_name",
    "box_style",
    "ply",
    "length_mm",
    "width_mm",
    "height_mm",
    "dimension_basis",
    "pack_quantity",
    "pack_price_inr",
    "price_per_box_inr",
    "price_note",
    "source",
    "source_url",
    "retrieved_date",
]
BENCHMARK_NUMERIC = {
    "ply": (1, 9),
    "length_mm": (1, 5000),
    "width_mm": (1, 5000),
    "height_mm": (1, 5000),
    "pack_quantity": (1, 1_000_000),
    "pack_price_inr": (0, 10_000_000),
    "price_per_box_inr": (0, 100_000),
}
WARM_COLUMNS = [
    "warm_material",
    "pathway",
    "pathway_label",
    "factor_mtco2e_per_short_ton",
    "factor_kg_co2e_per_kg",
    "unit",
    "lifecycle_boundary",
    "region",
    "source",
    "source_url",
    "version",
]
WARM_NUMERIC = {"factor_mtco2e_per_short_ton": (-1_000, 1_000), "factor_kg_co2e_per_kg": (-1_000, 1_000)}
TIER_COLUMNS = [
    "material_id",
    "supplier_name",
    "min_quantity",
    "max_quantity",
    "price_per_kg_inr",
    "conversion_cost_per_box_inr",
    "discount_percent",
    "source_url",
    "last_verified_date",
]
TIER_NUMERIC = {
    "min_quantity": (1, 100_000_000),
    "max_quantity": (1, 100_000_000),
    "price_per_kg_inr": (0, 10_000),
    "conversion_cost_per_box_inr": (0, 100_000),
    "discount_percent": (0, 90),
}

FILES = {
    "materials": ("material_master.csv", MATERIAL_COLUMNS, MATERIAL_NUMERIC),
    "benchmarks": ("packaging_price_benchmarks.csv", BENCHMARK_COLUMNS, BENCHMARK_NUMERIC),
    "warm": ("warm_emission_factors.csv", WARM_COLUMNS, WARM_NUMERIC),
    "tiers": ("supplier_price_tiers.csv", TIER_COLUMNS, TIER_NUMERIC),
}
REQUIRED_FILES = {"materials"}


def normalise_name(value: str) -> str:
    """Lower-case, drop punctuation and trademark signs, and spell ply consistently."""
    text = str(value or "").lower().replace("®", " ").replace("™", " ")
    text = re.sub(r"(\d)\s*-?\s*ply", r"\1 ply", text)
    text = re.sub(r"[^a-z0-9.]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if value is pd.NA or value is pd.NaT:
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


def _boolean(value: Any) -> bool | None:
    value = _clean(value)
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "yes", "y", "1"}:
        return True
    if text in {"false", "no", "n", "0"}:
        return False
    return None


@dataclass
class MaterialDataset:
    directory: Path
    materials: pd.DataFrame
    benchmarks: pd.DataFrame
    warm: pd.DataFrame
    tiers: pd.DataFrame
    available: bool
    warnings: list[str] = field(default_factory=list)
    manifest: dict[str, Any] = field(default_factory=dict)

    def _records(self, frame: pd.DataFrame) -> list[dict[str, Any]]:
        records = []
        for row in frame.to_dict(orient="records"):
            record = {key: _clean(value) for key, value in row.items()}
            if "food_contact_approved" in record:
                record["food_contact_approved"] = _boolean(record["food_contact_approved"])
            records.append(record)
        return records

    def material_records(self) -> list[dict[str, Any]]:
        return self._records(self.materials)

    def get(self, material_id: str) -> dict[str, Any] | None:
        match = self.materials[self.materials["material_id"] == material_id]
        return self._records(match)[0] if len(match) else None

    def find_by_name(self, name: str) -> dict[str, Any] | None:
        """Exact match on the normalised name or a listed alias. Never a nearest guess."""
        wanted = normalise_name(name)
        if not wanted:
            return None
        for record in self.material_records():
            names = [record.get("material_name") or "", *str(record.get("aliases") or "").split(";")]
            if any(normalise_name(item) == wanted for item in names if item):
                return record
        return None

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        tokens = set(normalise_name(query).split())
        records = self.material_records()
        if not tokens:
            return records[:limit]
        scored = []
        for record in records:
            haystack = set(normalise_name(f"{record.get('material_name')} {record.get('aliases') or ''} {record.get('material_category') or ''}").split())
            overlap = len(tokens & haystack)
            if overlap == len(tokens):
                scored.append((-overlap, str(record["material_id"]), record))
        scored.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in scored[:limit]]

    def price_tiers(self, material_id: str) -> list[dict[str, Any]]:
        return self._records(self.tiers[self.tiers["material_id"] == material_id])

    def benchmark_records(self) -> list[dict[str, Any]]:
        return self._records(self.benchmarks)

    def warm_factor(self, warm_material: str, pathway: str) -> dict[str, Any] | None:
        frame = self.warm[(self.warm["warm_material"] == warm_material) & (self.warm["pathway"] == pathway)]
        return self._records(frame)[0] if len(frame) else None

    def sources(self) -> list[dict[str, Any]]:
        return list(self.manifest.get("sources") or [])


def _empty(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame({column: pd.Series(dtype="object") for column in columns})


def _load_table(path: Path, columns: list[str], numeric: dict[str, tuple[float, float]], label: str) -> tuple[pd.DataFrame | None, list[str]]:
    warnings: list[str] = []
    if not path.exists():
        return None, [f"{label} file {path.name} was not found."]
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8")
    except Exception as error:  # noqa: BLE001 - any parser failure makes the file unusable
        return None, [f"{label} file {path.name} could not be read ({type(error).__name__})."]
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        return None, [f"{label} file {path.name} is missing columns: {', '.join(missing)}."]
    frame = frame[columns].copy()
    invalid_rows: set[int] = set()
    for column, (low, high) in numeric.items():
        raw = frame[column]
        parsed = pd.to_numeric(raw, errors="coerce")
        bad = raw.notna() & (parsed.isna() | (parsed < low) | (parsed > high))
        invalid_rows.update(int(index) for index in frame.index[bad])
        frame[column] = parsed.astype("float64")
    key = columns[0]
    blank_keys = frame[key].isna()
    invalid_rows.update(int(index) for index in frame.index[blank_keys])
    if invalid_rows:
        warnings.append(f"{label}: {len(invalid_rows)} row(s) with invalid values were skipped.")
        frame = frame.drop(index=sorted(invalid_rows))
    if key in ("material_id", "benchmark_id"):
        duplicated = frame[key].duplicated(keep="first")
        if duplicated.any():
            warnings.append(f"{label}: {int(duplicated.sum())} duplicate {key} row(s) were skipped.")
            frame = frame[~duplicated]
    return frame.reset_index(drop=True), warnings


def load_dataset(directory: Path) -> MaterialDataset:
    tables: dict[str, pd.DataFrame] = {}
    warnings: list[str] = []
    available = True
    for name, (filename, columns, numeric) in FILES.items():
        frame, notes = _load_table(directory / filename, columns, numeric, name.capitalize())
        warnings.extend(notes)
        if frame is None:
            frame = _empty(columns)
            if name in REQUIRED_FILES:
                available = False
        tables[name] = frame
    manifest: dict[str, Any] = {}
    manifest_path = directory / "dataset_manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            warnings.append("The dataset manifest could not be read, so source details are incomplete.")
    if not available:
        warnings.insert(0, "The material dataset is unavailable. Only materials you enter can be compared.")
    return MaterialDataset(directory=directory, available=available, warnings=warnings, manifest=manifest, **tables)


@lru_cache(maxsize=8)
def _cached(directory: str) -> MaterialDataset:
    return load_dataset(Path(directory))


def get_dataset(directory: Path | None = None) -> MaterialDataset:
    """Return the cached dataset for a directory. Defaults to data/processed or $PACKSHIFT_MATERIAL_DATA_DIR."""
    target = directory or Path(os.getenv(DATA_DIR_ENV) or PROCESSED_DIR)
    return _cached(str(Path(target).resolve()))


def clear_dataset_cache() -> None:
    _cached.cache_clear()
    load_policy.cache_clear()


@lru_cache(maxsize=1)
def load_policy() -> dict[str, Any]:
    with POLICY_FILE.open(encoding="utf-8") as handle:
        return json.load(handle)
