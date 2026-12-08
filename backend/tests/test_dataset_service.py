from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pandas as pd

from services.dataset_service import PROCESSED_DIR, clear_dataset_cache, get_dataset, load_dataset, normalise_name
from optimization_fixtures import mug_materials, write_dataset


def test_fixture_dataset_loads_and_finds_exact_names_only(tmp_path: Path) -> None:
    dataset = load_dataset(write_dataset(tmp_path))
    assert dataset.available
    assert dataset.warnings == []
    assert len(dataset.material_records()) == 5
    assert dataset.find_by_name("5 ply  Recycled Corrugated Board")["material_id"] == "fixture_5ply_recycled"
    assert dataset.find_by_name("Recycled 5-ply")["material_id"] == "fixture_5ply_recycled"
    assert dataset.find_by_name("recycled board") is None
    assert [record["material_id"] for record in dataset.search("kraft")] == ["fixture_5ply_kraft", "fixture_virgin_kraft"]


def test_missing_values_stay_missing_not_zero(tmp_path: Path) -> None:
    current = load_dataset(write_dataset(tmp_path)).get("fixture_virgin_kraft")
    assert current["price_per_kg_inr"] is None
    assert current["board_gsm"] is None
    assert current["carbon_factor"] is None


def test_invalid_and_duplicate_rows_are_skipped_with_warnings(tmp_path: Path) -> None:
    materials = mug_materials()
    materials[1]["board_gsm"] = "heavy"
    materials[2]["recycled_content_pct"] = 140
    materials.append(dict(materials[3]))
    dataset = load_dataset(write_dataset(tmp_path, materials=materials))
    assert dataset.available
    assert {record["material_id"] for record in dataset.material_records()} == {"fixture_virgin_kraft", "fixture_5ply_mixed", "fixture_5ply_kraft"}
    assert any("2 row(s) with invalid values" in warning for warning in dataset.warnings)
    assert any("duplicate material_id" in warning for warning in dataset.warnings)


def test_missing_columns_make_the_dataset_unavailable(tmp_path: Path) -> None:
    write_dataset(tmp_path)
    pd.DataFrame([{"material_id": "x"}]).to_csv(tmp_path / "material_master.csv", index=False)
    dataset = load_dataset(tmp_path)
    assert not dataset.available
    assert dataset.warnings[0].startswith("The material dataset is unavailable")


def test_missing_folder_and_unreadable_file_fail_gracefully(tmp_path: Path) -> None:
    missing = load_dataset(tmp_path / "nowhere")
    assert not missing.available
    assert missing.material_records() == []
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "material_master.csv").write_bytes(b"\xff\xfe\x00broken\x00\"")
    assert not load_dataset(tmp_path / "bad").available


def test_dataset_is_cached_per_folder(tmp_path: Path) -> None:
    clear_dataset_cache()
    write_dataset(tmp_path)
    assert get_dataset(tmp_path) is get_dataset(tmp_path)
    clear_dataset_cache()


def test_normalise_name_spells_ply_consistently() -> None:
    assert normalise_name("5-Ply  Corrugated®") == normalise_name("5 ply corrugated") == "5 ply corrugated"


def test_processed_production_dataset_has_no_invented_values() -> None:
    dataset = load_dataset(PROCESSED_DIR)
    assert dataset.available
    records = dataset.material_records()
    assert records and all(record["data_status"] == "market_listing" for record in records)
    for record in records:
        for key in ("price_per_kg_inr", "board_gsm", "ect_value", "carbon_factor", "recycled_content_pct"):
            assert record[key] is None
    assert all(row["price_per_box_inr"] > 0 for row in dataset.benchmark_records())
    recycling = dataset.warm_factor("Corrugated Containers", "recycling")
    expected = Decimal(str(recycling["factor_mtco2e_per_short_ton"])) * 1000 / Decimal("907.18474")
    assert abs(float(expected) - recycling["factor_kg_co2e_per_kg"]) < 1e-6
    assert recycling["region"] == "United States"
