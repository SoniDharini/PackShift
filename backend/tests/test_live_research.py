"""Live research is mocked. Rupee amounts here are fixtures, not market prices."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from optimization_fixtures import mug_request, write_dataset
from services import groq_service
from services.dataset_service import load_dataset, load_policy
from services.packaging_optimizer import optimize_packaging, overlay_market_result
from services.web_research_service import research_market
from services.web_scraper import is_public_http_url


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_ENABLED", "true")
    monkeypatch.setenv("GROQ_BROWSER_SEARCH_ENABLED", "true")
    monkeypatch.setattr(groq_service, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setattr(groq_service, "USAGE_PATH", tmp_path / "usage.json")
    monkeypatch.setattr("services.web_research_service.is_public_http_url", lambda url: str(url).startswith("https://example.com/"))


def _reply(price: float, pack: int, url: str, suitability: str = "suitable", name: str = "Recycled corrugated mailer") -> dict:
    body = {
        "material_candidates": [
            {
                "material_name": name,
                "price_inr": price,
                "pack_quantity": pack,
                "source_url": url,
                "evidence": "The page lists this finished carton price.",
                "suitability": suitability,
            }
        ]
    }
    return {"ok": True, "text": json.dumps(body), "urls": [url]}


def _request(**overrides):
    base = mug_request(
        quantity=1000,
        product={
            "name": "Paperback book",
            "category": "Books",
            "dimensions_mm": {"length": 211, "width": 149, "height": 23},
            "weight_g": 280,
            "fragility": "low",
            "clearance_mm": {"length": 5, "width": 5, "height": 5},
        },
        current_packaging={"material_name": "Virgin plastic mailer", "cost_per_box_inr": 12},
        candidate_materials=[],
    )
    base.update(overrides)
    return base


def _optimize(monkeypatch, request, reply, page, tmp_path: Path):
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: reply)
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: page)
    return optimize_packaging(request, load_dataset(write_dataset(tmp_path)), load_policy())


def test_blocks_private_and_metadata_addresses() -> None:
    assert is_public_http_url("http://127.0.0.1/secret") is False
    assert is_public_http_url("http://169.254.169.254/latest/meta-data") is False
    assert is_public_http_url("file:///c:/windows/win.ini") is False


def test_plastic_uses_a_verified_cheaper_cardboard_price(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/book-mailer", "text": "Recycled corrugated mailer Rs 8 each.", "error": ""}
    result = _optimize(monkeypatch, _request(), _reply(8, 1, "https://example.com/book-mailer"), page, tmp_path)
    assert result["decision"] == "change_material"
    assert result["recommended_material"]["unit_cost_inr"] == 8
    assert result["recommended_material"]["pricing_method"] == "verified_page_price"
    assert result["savings"]["per_box_inr"] == 4


def test_plastic_is_kept_when_cardboard_is_unsuitable(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/board", "text": "Board sample Rs 4.", "error": ""}
    result = _optimize(monkeypatch, _request(), _reply(4, 1, "https://example.com/board", "unsuitable"), page, tmp_path)
    assert result["decision"] == "keep_existing"
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert "No lower-cost suitable alternative" in result["message"]


def test_recycled_cardboard_is_retained_without_a_better_option(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Recycled corrugated cardboard", "cost_per_box_inr": 9})
    page = {"ok": "true", "url": "https://example.com/none", "text": "No numeric price is published.", "error": ""}
    result = _optimize(monkeypatch, request, _reply(3, 1, "https://example.com/missing"), page, tmp_path)
    assert result["decision"] == "keep_existing"
    assert "already a suitable sustainable option" in result["material_reason"]


def test_lighter_verified_board_replaces_heavier_cardboard(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Standard corrugated cardboard", "cost_per_box_inr": 15})
    page = {"ok": "true", "url": "https://example.com/light", "text": "Lighter board Rs 6.", "error": ""}
    result = _optimize(monkeypatch, request, _reply(6, 1, "https://example.com/light", name="Lighter recycled board"), page, tmp_path)
    assert result["recommended_material"]["material_name"] == "Lighter recycled board"
    assert result["recommended_material"]["unit_cost_inr"] == 6


def test_current_cheaper_price_is_retained(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Recycled corrugated cardboard", "cost_per_box_inr": 5})
    page = {"ok": "true", "url": "https://example.com/dear", "text": "Carton Rs 14.", "error": ""}
    result = _optimize(monkeypatch, request, _reply(14, 1, "https://example.com/dear"), page, tmp_path)
    assert result["decision"] == "keep_existing"
    assert result["recommended_material"]["unit_cost_inr"] == 5
    assert result["savings"] is None


def test_dearer_paper_option_is_not_a_saving(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Virgin plastic mailer", "cost_per_box_inr": 5})
    page = {"ok": "true", "url": "https://example.com/paper", "text": "Paper carton Rs 14.", "error": ""}
    result = _optimize(monkeypatch, request, _reply(14, 1, "https://example.com/paper", name="Paper carton"), page, tmp_path)
    assert result["savings"] is None
    assert result["environmental_alternative"]["unit_cost_inr"] == 14
    assert "not a cost saving" in result["planning_note"]


def test_unsuitable_cheaper_option_is_excluded(monkeypatch, tmp_path: Path) -> None:
    body = {
        "material_candidates": [
            {"material_name": "Weak board", "price_inr": 1, "pack_quantity": 1, "source_url": "https://example.com/weak", "evidence": "Fails protection.", "suitability": "unsuitable"},
            {"material_name": "Strong board", "price_inr": 9, "pack_quantity": 1, "source_url": "https://example.com/strong", "evidence": "Meets the listed use.", "suitability": "suitable"},
        ]
    }
    page = {"ok": "true", "url": "https://example.com/strong", "text": "Weak board 1 and strong board 9.", "error": ""}
    result = _optimize(monkeypatch, _request(), {"ok": True, "text": json.dumps(body), "urls": []}, page, tmp_path)
    assert result["recommended_material"]["material_name"] == "Strong board"
    assert result["recommended_material"]["unit_cost_inr"] == 9


def test_pack_price_is_divided_by_pack_quantity(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/pack", "text": "Price 500 for a pack of 100 cartons.", "error": ""}
    result = _optimize(monkeypatch, _request(), _reply(500, 100, "https://example.com/pack"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 5


def test_fabricated_price_is_rejected(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/pack", "text": "Catalogue page with no rupee amount.", "error": ""}
    result = _optimize(monkeypatch, _request(), _reply(99, 1, "https://example.com/pack"), page, tmp_path)
    assert result["decision"] == "keep_existing"
    assert result["recommended_material"]["unit_cost_inr"] == 12


def test_finished_price_does_not_add_a_manufacturing_charge(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/finished", "text": "Finished carton 7.", "error": ""}
    result = _optimize(monkeypatch, _request(), _reply(7, 1, "https://example.com/finished"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 7
    assert result["recommended_material"]["conversion_cost_per_box_inr"] is None


def test_inaccessible_source_is_not_used(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "false", "url": "https://example.com/closed", "text": "", "error": "unreachable"}
    result = _optimize(monkeypatch, _request(), _reply(4, 1, "https://example.com/closed"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 12


def test_timeout_keeps_the_current_price(monkeypatch, tmp_path: Path) -> None:
    def explode(_payload):
        raise TimeoutError("timed out")

    monkeypatch.setattr("services.web_research_service.browser_search", explode)
    result = optimize_packaging(_request(), load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["status"] == "live_unavailable"
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert "took too long" in result["message"]


def test_rate_limit_does_not_invent_a_price(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("services.web_research_service._within_limit", lambda: False)
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: (_ for _ in ()).throw(AssertionError("called")))
    result = optimize_packaging(_request(), load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["status"] == "live_unavailable"


def test_missing_key_does_not_call_the_provider(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "")
    searched = groq_service.browser_search({"name": "Book"})
    assert searched["ok"] is False
    assert searched["reason"] == "disabled"


def test_duplicate_research_uses_the_first_result(monkeypatch, tmp_path: Path) -> None:
    calls = {"count": 0}

    def once(_payload):
        calls["count"] += 1
        return _reply(8, 1, "https://example.com/book-mailer")

    monkeypatch.setattr("services.web_research_service.browser_search", once)
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: {"ok": "true", "url": "https://example.com/book-mailer", "text": "Rs 8 each.", "error": ""})
    first = research_market(_request())
    second = research_market(_request())
    assert calls["count"] == 1
    assert first["candidates"][0]["verified_unit_price_inr"] == second["candidates"][0]["verified_unit_price_inr"] == 8


def test_cost_and_material_results_share_one_verified_price(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/book-mailer", "text": "Rs 8 each.", "error": ""}
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: _reply(8, 1, "https://example.com/book-mailer"))
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: page)
    request = _request()
    policy = load_policy()
    research_market(request)
    cost = overlay_market_result({"market_benchmarks": [{"price_per_box_inr": 99}], "recommendation": None, "alternatives": [], "needs_price": [], "savings": None, "pricing_note": "", "message": "", "status": ""}, request, policy)
    material = overlay_market_result({"options": [{"unit_cost_inr": 99}], "cost": {"market_benchmarks": [{}], "recommendation": None, "alternatives": [], "needs_price": [], "savings": None, "message": ""}, "message": "", "status": ""}, request, policy)
    assert cost["market_benchmarks"] == []
    assert cost["recommendation"]["unit_cost_inr"] == 8
    assert material["options"][0]["unit_cost_inr"] == 8


def test_preferences_reuse_one_search_and_do_not_call_a_dearer_option_a_saving(monkeypatch, tmp_path: Path) -> None:
    calls = {"count": 0}

    def once(_payload):
        calls["count"] += 1
        return _reply(14, 1, "https://example.com/paper", name="Paper carton")

    monkeypatch.setattr("services.web_research_service.browser_search", once)
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: {"ok": "true", "url": "https://example.com/paper", "text": "Paper carton Rs 14.", "error": ""})
    request = _request(current_packaging={"material_name": "Virgin plastic mailer", "cost_per_box_inr": 5})
    policy = load_policy()

    def shell():
        return {"options": [], "cost": {"market_benchmarks": [], "recommendation": None, "alternatives": [], "needs_price": [], "savings": None, "message": ""}, "message": "", "status": ""}

    lowest = overlay_market_result(shell(), {**request, "preference": "lowest_cost"}, policy)
    sustainable = overlay_market_result(shell(), {**request, "preference": "most_sustainable"}, policy)
    assert calls["count"] == 1
    assert lowest["options"] == []
    assert "No lower-cost" in lowest["message"]
    assert sustainable["options"][0]["unit_cost_inr"] == 14
    assert "not a cost saving" in sustainable["message"]


def test_queries_change_with_the_product() -> None:
    from services.web_research_service import research_queries

    book = " ".join(research_queries({"name": "Paperback book", "category": "Books", "current_material": "plastic", "quantity": 100}))
    glass = " ".join(research_queries({"name": "Glass tumbler", "category": "Glassware", "current_material": "plastic", "quantity": 100}))
    assert "Paperback book" in book
    assert "inserts" in glass
    assert book != glass


def test_custom_size_does_not_require_a_catalogue_row(monkeypatch, tmp_path: Path) -> None:
    request = _request()
    request["product"]["dimensions_mm"] = {"length": 337, "width": 191, "height": 47}
    page = {"ok": "true", "url": "https://example.com/custom", "text": "Custom carton 11.", "error": ""}
    result = _optimize(monkeypatch, request, _reply(11, 1, "https://example.com/custom"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 11
    assert result["recommended_material"]["thickness_mm"] is None
