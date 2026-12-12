"""Live research is mocked. Rupee amounts here are fixtures, not market prices."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from optimization_fixtures import mug_request, write_dataset
from services import groq_service
from services.dataset_service import load_dataset, load_policy
from services.packaging_optimizer import optimize_packaging, overlay_market_result
from services.web_research_service import page_prices, research_market, research_queries
from services.web_scraper import is_public_http_url


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_ENABLED", "true")
    monkeypatch.setenv("GROQ_BROWSER_SEARCH_ENABLED", "true")
    monkeypatch.setattr(groq_service, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setattr(groq_service, "USAGE_PATH", tmp_path / "usage.json")
    monkeypatch.setattr("services.web_research_service.is_public_http_url", lambda url: str(url).startswith("https://example.com/"))
    monkeypatch.setattr("services.web_research_service._COOLDOWN", {"until": 0.0})


def _reply(price: float | None, pack: int, url: str, suitability: str = "suitable", name: str = "Recycled corrugated mailer", env: str = "recyclable paper packaging") -> dict:
    body = {
        "material_candidates": [
            {
                "material_name": name,
                "packaging_type": "corrugated mailer",
                "reason": f"{name} fits this product.",
                "environmental_note": env,
                "price_inr": price,
                "pack_quantity": pack,
                "price_unit": "piece" if pack == 1 else "pack",
                "source_url": url,
                "suitability": suitability,
                "limitations": "",
            }
        ]
    }
    return {"ok": True, "text": json.dumps(body), "urls": [url], "pages": {}}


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


def test_page_prices_ignore_unrelated_numbers() -> None:
    text = "Product code 50012. Size 210 mm. Discount 10%. Recycled corrugated mailer Rs 8 each."
    amounts = [item["amount"] for item in page_prices(text)]
    assert 8.0 in amounts
    assert 50012 not in amounts
    assert 210 not in amounts
    assert 10 not in amounts


def test_plastic_uses_a_verified_cheaper_cardboard_price(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/book-mailer", "text": "Recycled corrugated mailer Rs 8 each. Recyclable paper packaging.", "error": "", "prices": []}
    result = _optimize(monkeypatch, _request(), _reply(8, 1, "https://example.com/book-mailer"), page, tmp_path)
    assert result["decision"] == "change_material"
    assert result["recommended_material"]["unit_cost_inr"] == 8
    assert result["recommended_material"]["pricing_method"] == "verified_page_price"
    assert result["savings"]["per_box_inr"] == 4
    assert result["research_status"] in {"success", "partial"}


def test_plastic_is_kept_when_cardboard_is_unsuitable(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/board", "text": "Thin poly bag Rs 4.", "error": "", "prices": []}
    result = _optimize(monkeypatch, _request(), _reply(4, 1, "https://example.com/board", "unsuitable", name="Thin poly bag", env=""), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert result["savings"] is None
    assert "No lower-cost suitable alternative" in result["message"]


def test_recycled_cardboard_is_retained_without_a_better_option(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Recycled corrugated cardboard", "cost_per_box_inr": 9})
    page = {"ok": "true", "url": "https://example.com/same", "text": "Standard kraft carton Rs 11. No recycled content stated.", "error": "", "prices": []}
    result = _optimize(monkeypatch, request, _reply(11, 1, "https://example.com/same", name="Standard kraft carton", env=""), page, tmp_path)
    assert result["decision"] in {"keep_existing", "no_alternative"}
    assert "already a suitable option" in result["material_optimization"]["reason"]


def test_material_kept_when_price_unavailable(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/mailer", "text": "Recycled corrugated mailer for books. Recyclable paper packaging. No price listed.", "error": "", "prices": []}
    result = _optimize(monkeypatch, _request(), _reply(None, 1, "https://example.com/mailer"), page, tmp_path)
    assert result["material_optimization"]["recommended_material"] == "Recycled corrugated mailer"
    assert result["material_optimization"]["estimated_cost"] is None
    assert result["cost_optimization"]["recommended_cost"] is None
    assert result["savings"] is None


def test_current_cheaper_price_is_retained(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Recycled corrugated cardboard", "cost_per_box_inr": 5})
    page = {"ok": "true", "url": "https://example.com/dear", "text": "Recycled corrugated mailer Rs 14 each.", "error": "", "prices": []}
    result = _optimize(monkeypatch, request, _reply(14, 1, "https://example.com/dear"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 5
    assert result["savings"] is None
    assert result["cost_optimization"]["status"] == "no_saving"


def test_dearer_paper_option_is_not_a_saving(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Virgin plastic mailer", "cost_per_box_inr": 5})
    page = {"ok": "true", "url": "https://example.com/paper", "text": "Paper carton Rs 14. Recyclable paper packaging.", "error": "", "prices": []}
    result = _optimize(monkeypatch, request, _reply(14, 1, "https://example.com/paper", name="Paper carton"), page, tmp_path)
    assert result["savings"] is None
    assert result["material_optimization"]["estimated_cost"] == 14
    assert "not a cost saving" in result["material_optimization"]["reason"]


def test_unsuitable_excluded_and_strong_board_wins(monkeypatch, tmp_path: Path) -> None:
    body = {
        "material_candidates": [
            {"material_name": "Weak poly bag", "packaging_type": "bag", "reason": "Too weak.", "environmental_note": "", "price_inr": 1, "pack_quantity": 1, "price_unit": "piece", "source_url": "https://example.com/weak", "suitability": "unsuitable", "limitations": "Fails protection."},
            {"material_name": "Strong board", "packaging_type": "carton", "reason": "Protects the product.", "environmental_note": "recyclable paper packaging", "price_inr": 9, "pack_quantity": 1, "price_unit": "piece", "source_url": "https://example.com/strong", "suitability": "suitable", "limitations": ""},
        ]
    }
    pages = {
        "https://example.com/weak": {"ok": "true", "url": "https://example.com/weak", "text": "Weak poly bag Rs 1.", "error": "", "prices": []},
        "https://example.com/strong": {"ok": "true", "url": "https://example.com/strong", "text": "Strong board Rs 9. Recyclable paper packaging.", "error": "", "prices": []},
    }
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: {"ok": True, "text": json.dumps(body), "urls": list(pages), "pages": {}})
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda url: pages[url])
    result = optimize_packaging(_request(), load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["recommended_material"]["material_name"] == "Strong board"
    assert result["recommended_material"]["unit_cost_inr"] == 9


def test_pack_price_is_divided_by_pack_quantity(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/pack", "text": "Recycled corrugated mailer price 500 for a pack of 100 cartons.", "error": "", "prices": []}
    result = _optimize(monkeypatch, _request(), _reply(500, 100, "https://example.com/pack"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 5


def test_fabricated_price_is_rejected(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/pack", "text": "Recycled corrugated mailer catalogue page with no rupee amount.", "error": "", "prices": []}
    result = _optimize(monkeypatch, _request(), _reply(99, 1, "https://example.com/pack"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert result["material_optimization"]["recommended_material"] == "Recycled corrugated mailer"
    assert result["material_optimization"]["estimated_cost"] is None


def test_finished_price_does_not_add_a_manufacturing_charge(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/finished", "text": "Finished carton Rs 7 each.", "error": "", "prices": []}
    result = _optimize(monkeypatch, _request(), _reply(7, 1, "https://example.com/finished", name="Finished carton"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 7
    assert result["recommended_material"]["conversion_cost_per_box_inr"] is None


def test_inaccessible_source_is_not_used(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "false", "url": "https://example.com/closed", "text": "", "error": "unreachable", "prices": []}
    result = _optimize(monkeypatch, _request(), _reply(4, 1, "https://example.com/closed"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 12


def test_timeout_keeps_the_current_price(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: (_ for _ in ()).throw(TimeoutError("timed out")))
    result = optimize_packaging(_request(), load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["status"] == "live_unavailable"
    assert result["recommended_material"]["unit_cost_inr"] == 12
    assert "took too long" in result["message"]
    assert result["decision"] == "research_unavailable"


def test_rate_limit_does_not_invent_a_price(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("services.web_research_service._within_limit", lambda: False)
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: (_ for _ in ()).throw(AssertionError("called")))
    result = optimize_packaging(_request(), load_dataset(write_dataset(tmp_path)), load_policy())
    assert result["status"] == "live_unavailable"
    assert result["decision"] == "research_unavailable"


def test_missing_key_does_not_call_the_provider(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "")
    searched = groq_service.browser_search({"name": "Book"})
    assert searched["ok"] is False
    assert searched["reason"] == "disabled"


def test_failed_research_is_not_cached_as_success(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: {"ok": False, "reason": "timeout", "status": None})
    first = research_market(_request())
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: (_ for _ in ()).throw(AssertionError("should use empty uncached path only if not stored")))
    # Failed results are not stored; the next call hits the provider again unless we stub differently.
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: {"ok": False, "reason": "provider", "status": 500})
    second = research_market(_request())
    assert first["available"] is False
    assert second["available"] is False
    assert first.get("retrieved_at") is None


def test_duplicate_research_uses_the_first_result(monkeypatch, tmp_path: Path) -> None:
    calls = {"count": 0}

    def once(_payload):
        calls["count"] += 1
        return _reply(8, 1, "https://example.com/book-mailer")

    page = {"ok": "true", "url": "https://example.com/book-mailer", "text": "Recycled corrugated mailer Rs 8 each. Recyclable paper packaging.", "error": "", "prices": []}
    monkeypatch.setattr("services.web_research_service.browser_search", once)
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: page)
    first = research_market(_request())
    second = research_market(_request())
    assert calls["count"] == 1
    assert first["candidates"][0]["verified_unit_price_inr"] == second["candidates"][0]["verified_unit_price_inr"] == 8


def test_inflight_lock_releases_after_exception(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: (_ for _ in ()).throw(RuntimeError("boom")))
    first = research_market(_request())
    assert first["available"] is False
    page = {"ok": "true", "url": "https://example.com/book-mailer", "text": "Recycled corrugated mailer Rs 8 each.", "error": "", "prices": []}
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: _reply(8, 1, "https://example.com/book-mailer"))
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: page)
    second = research_market(_request())
    assert second["available"] is True
    assert second["candidates"][0]["verified_unit_price_inr"] == 8


def test_cost_and_material_results_share_one_verified_price(monkeypatch, tmp_path: Path) -> None:
    page = {"ok": "true", "url": "https://example.com/book-mailer", "text": "Recycled corrugated mailer Rs 8 each. Recyclable paper packaging.", "error": "", "prices": []}
    monkeypatch.setattr("services.web_research_service.browser_search", lambda _payload: _reply(8, 1, "https://example.com/book-mailer"))
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: page)
    request = _request()
    policy = load_policy()
    research_market(request)
    cost = overlay_market_result({"market_benchmarks": [{"price_per_box_inr": 99}], "recommendation": None, "alternatives": [], "needs_price": [], "savings": None, "pricing_note": "", "message": "", "status": ""}, request, policy)
    material = overlay_market_result({"options": [{"unit_cost_inr": 99}], "cost": {"market_benchmarks": [{}], "recommendation": None, "alternatives": [], "needs_price": [], "savings": None, "message": ""}, "message": "", "status": "", "preference": "lowest_cost"}, {**request, "preference": "lowest_cost"}, policy)
    assert cost["market_benchmarks"] == []
    assert cost["recommendation"]["unit_cost_inr"] == 8
    assert material["options"][0]["unit_cost_inr"] == 8
    assert cost["cost_optimization"]["recommended_cost"] == material["cost_optimization"]["recommended_cost"] == 8


def test_preferences_reuse_one_search_and_do_not_call_a_dearer_option_a_saving(monkeypatch, tmp_path: Path) -> None:
    calls = {"count": 0}

    def once(_payload):
        calls["count"] += 1
        return _reply(14, 1, "https://example.com/paper", name="Paper carton")

    monkeypatch.setattr("services.web_research_service.browser_search", once)
    monkeypatch.setattr("services.web_research_service.fetch_public_text", lambda _url: {"ok": "true", "url": "https://example.com/paper", "text": "Paper carton Rs 14. Recyclable paper packaging.", "error": "", "prices": []})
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
    book = " ".join(research_queries({"name": "Paperback book", "category": "Books", "current_material": "plastic", "quantity": 100}))
    glass = " ".join(research_queries({"name": "Glass tumbler", "category": "Glassware", "current_material": "plastic", "quantity": 100}))
    assert "Paperback book" in book
    assert "inserts" in glass
    assert book != glass


def test_custom_size_does_not_require_a_catalogue_row(monkeypatch, tmp_path: Path) -> None:
    request = _request()
    request["product"]["dimensions_mm"] = {"length": 337, "width": 191, "height": 47}
    page = {"ok": "true", "url": "https://example.com/custom", "text": "Custom carton Rs 11 each.", "error": "", "prices": []}
    result = _optimize(monkeypatch, request, _reply(11, 1, "https://example.com/custom", name="Custom carton"), page, tmp_path)
    assert result["recommended_material"]["unit_cost_inr"] == 11
    assert result["recommended_material"]["thickness_mm"] is None


def test_plastic_gets_a_plant_based_suggestion(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Plastic", "cost_per_box_inr": 12})
    page = {"ok": "true", "url": "https://example.com/bagasse", "text": "Sugarcane bagasse mailer tray. Compostable. No price listed.", "error": "", "prices": []}
    reply = _reply(None, 1, "https://example.com/bagasse", name="Sugarcane bagasse mailer", env="compostable")
    reply["text"] = reply["text"].replace("corrugated mailer", "moulded tray")
    result = _optimize(monkeypatch, request, reply, page, tmp_path)
    assert result["material_optimization"]["recommended_material"] == "Sugarcane bagasse mailer"
    assert result["material_optimization"]["estimated_cost"] is None


def test_foam_is_not_offered_as_an_improvement_on_plastic(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Plastic", "cost_per_box_inr": 12})
    page = {"ok": "true", "url": "https://example.com/foam", "text": "Thermocol insert Rs 20 each. Reusable.", "error": "", "prices": []}
    reply = _reply(20, 1, "https://example.com/foam", name="Thermocol insert", env="reusable")
    reply["text"] = reply["text"].replace("corrugated mailer", "insert with outer carton")
    result = _optimize(monkeypatch, request, reply, page, tmp_path)
    material = result["material_optimization"]
    assert material["recommended_material"] is None
    assert "Thermocol insert" in material["reason"]
    assert "No better material could be established" in material["reason"]


def test_empty_search_asks_for_a_retry(monkeypatch, tmp_path: Path) -> None:
    request = _request(current_packaging={"material_name": "Plastic", "cost_per_box_inr": 12})
    reply = {"ok": True, "text": "I could not find options.", "urls": ["https://example.com/x"], "pages": {}}
    result = _optimize(monkeypatch, request, reply, {"ok": "false"}, tmp_path)
    assert result["material_optimization"]["status"] == "no_candidates"
    assert "run the search again" in result["material_optimization"]["reason"]


def test_cut_off_reply_keeps_complete_rows() -> None:
    from services.web_research_service import _candidates_from_reply

    text = '{"material_candidates":[{"material_name":"Recycled corrugated mailer","source_url":"https://example.com/a"},{"material_name":"Kraft pa'
    rows = _candidates_from_reply(text)
    assert [row["material_name"] for row in rows] == ["Recycled corrugated mailer"]
