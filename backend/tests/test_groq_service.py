"""Groq is mocked. These tests do not call the live API."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from main import app
from services import groq_service
from services.cost_optimizer import savings


class Boom(Exception):
    def __init__(self, status_code: int, retry_after: str = "99") -> None:
        super().__init__(f"provider failed {status_code}")
        self.status_code = status_code
        self.response = type("Response", (), {"headers": {"retry-after": retry_after}})()


@pytest.fixture(autouse=True)
def isolated_groq(monkeypatch: pytest.MonkeyPatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GROQ_ENABLED", "true")
    monkeypatch.setenv("GROQ_BROWSER_SEARCH_ENABLED", "false")
    monkeypatch.setattr(groq_service, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setattr(groq_service, "USAGE_PATH", tmp_path / "usage.json")
    yield


def test_missing_key_uses_rules_and_does_not_call_groq(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args, **_kwargs):
        raise AssertionError("Groq was called")

    monkeypatch.setattr(groq_service, "_complete", fail)
    advice = groq_service.planning_advice({"product": {"name": "Book", "category": "General"}, "quantity": 10})
    assert advice["method"] == "rule_based"
    assert advice["accepted"] == []


def test_supported_profile_is_kept_and_prices_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    calls = {"count": 0}

    def fake(_settings, _payload):
        calls["count"] += 1
        return json.dumps({
            "material_candidates": [
                {"material_profile_id": "corrugated_recycled", "material_name": "Recycled board", "reason": "Paper outer pack", "suitability": "preliminary", "limitations": []},
                {"material_profile_id": "invented_board", "material_name": "Magic board", "reason": "no", "suitability": "preliminary", "limitations": [], "price": 1},
            ],
            "current_material_assessment": "comparison_required",
            "missing_information": [],
        })

    monkeypatch.setattr(groq_service, "_complete", fake)
    advice = groq_service.planning_advice({"product": {"name": "Book", "category": "General", "dimensions_mm": {"length": 200, "width": 140, "height": 30}, "weight_g": 400, "fragility": "low"}, "quantity": 1000, "current_packaging": {"material_name": "Virgin plastic", "cost_per_box_inr": 23}})
    assert advice["method"] == "ai_assisted"
    assert advice["accepted"] == [{"material_profile_id": "corrugated_recycled", "reason": "Paper outer pack", "suitability": "preliminary"}]
    assert "price" not in advice["accepted"][0]
    groq_service.planning_advice({"product": {"name": "Book", "category": "General", "dimensions_mm": {"length": 200, "width": 140, "height": 30}, "weight_g": 400, "fragility": "low"}, "quantity": 1000, "current_packaging": {"material_name": "Virgin plastic", "cost_per_box_inr": 23}})
    assert calls["count"] == 1


def test_rate_limit_and_invalid_json_fall_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    def limited(_settings, _payload):
        raise Boom(429, "30")

    monkeypatch.setattr(groq_service, "_complete", limited)
    assert groq_service.planning_advice({"product": {"name": "Mug"}, "quantity": 1})["method"] == "rule_based"

    def broken(_settings, _payload):
        return "not-json"

    monkeypatch.setattr(groq_service, "_complete", broken)
    advice = groq_service.planning_advice({"product": {"name": "Plate"}, "quantity": 1})
    assert advice["method"] == "rule_based"
    assert "test-key" not in advice["note"]


def test_auth_failure_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "secret-value")
    calls = {"count": 0}

    def denied(_settings, _payload):
        calls["count"] += 1
        raise Boom(401)

    monkeypatch.setattr(groq_service, "_complete", denied)
    advice = groq_service.planning_advice({"product": {"name": "Box"}, "quantity": 2})
    assert calls["count"] == 1
    assert advice["method"] == "rule_based"
    assert "secret-value" not in json.dumps(advice)


def test_health_does_not_call_groq(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args, **_kwargs):
        raise AssertionError("Groq was called")

    monkeypatch.setattr(groq_service, "_complete", fail)
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert "secret" not in response.text


def test_savings_from_23_to_10() -> None:
    change = savings(23, 10, 1000)
    assert change["per_box_inr"] == 13
    assert change["total_inr"] == 13000
    assert change["percent"] == 56.52
