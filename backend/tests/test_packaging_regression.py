"""The existing engine must return the outputs recorded before the optimisation modules were added."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.record_packaging_snapshot import geometry

SNAPSHOT = json.loads((Path(__file__).parent / "fixtures" / "packaging_regression_snapshot.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(SNAPSHOT["redesign"]))
def test_redesign_endpoint_is_unchanged(client, name: str) -> None:
    case = SNAPSHOT["redesign"][name]
    response = client.post("/api/redesign", json=case["request"])
    assert response.status_code == case["status_code"]
    assert response.json() == case["response"]


@pytest.mark.parametrize("name", sorted(SNAPSHOT["optimise"]))
def test_optimise_endpoint_is_unchanged(client, name: str) -> None:
    case = SNAPSHOT["optimise"][name]
    response = client.post("/api/optimise", json=case["request"])
    assert response.status_code == case["status_code"]
    assert response.json() == case["response"]


@pytest.mark.parametrize("name", sorted(SNAPSHOT["geometry"]))
def test_carton_geometry_is_unchanged(name: str) -> None:
    case = SNAPSHOT["geometry"][name]
    assert json.loads(json.dumps(geometry(case["input"]))) == case["output"]


def test_existing_materials_endpoint_is_unchanged(client) -> None:
    body = client.get("/api/materials").json()
    assert set(body) == {"status", "price_notice", "version", "boards", "cushioning", "configurations"}
