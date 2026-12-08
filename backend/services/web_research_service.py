"""Turn a Groq browser-search reply into prices that also appear on the cited page.

A number that is only in the model reply is ignored. Static catalogue files are
not consulted.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import date
from typing import Any

from services.groq_service import _cached, _fingerprint, _payload_from, _store, _within_limit, browser_search
from services.web_scraper import fetch_public_text, is_public_http_url

UNAVAILABLE = "Live material research is currently unavailable. Your packaging design is ready, but a new material and price comparison could not be completed."
USER_NOTES = {
    "disabled": "Live material research is not configured on the server.",
    "authentication": "Live material research could not sign in. The server API key was rejected.",
    "invalid_request": "Live material research could not run this request.",
    "rate_limit": "Live material research is busy right now. Wait a moment and try again.",
    "timeout": "Live material research took too long. Your packaging design is ready. Try again.",
    "no_tool_result": "Live material research did not return source evidence for this product.",
    "provider": UNAVAILABLE,
}
_LOCK = threading.Lock()
_INFLIGHT: dict[str, threading.Event] = {}


def research_queries(payload: dict[str, Any]) -> list[str]:
    name = payload.get("name") or "product"
    category = payload.get("category") or ""
    material = payload.get("current_material") or "current packaging"
    quantity = payload.get("quantity") or ""
    text = f"{name} {category}".lower()
    if any(word in text for word in ("glass", "bottle", "mug", "ceramic")):
        focus = f"protective packaging and inserts for {name}"
    elif any(word in text for word in ("electronic", "circuit", "laptop", "phone")):
        focus = f"moisture impact and electrostatic packaging for {name}"
    else:
        focus = f"sustainable outer packaging for {name} {category}"
    return [
        f"{focus} India",
        f"{material} alternative packaging price INR",
        f"bulk packaging price India {quantity} pieces {category}",
    ]


def _price_in_text(price: float, text: str) -> bool:
    token = str(int(price)) if float(price).is_integer() else f"{price:.2f}".rstrip("0").rstrip(".")
    return re.search(rf"(?<!\d){re.escape(token)}(?!\d)", text.replace(",", "")) is not None


def _candidates_from_reply(text: str) -> list[dict[str, Any]]:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return []
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    rows = payload.get("material_candidates") if isinstance(payload, dict) else None
    return rows if isinstance(rows, list) else []


def _verify(row: dict[str, Any]) -> dict[str, Any] | None:
    url = str(row.get("source_url") or "")
    if not is_public_http_url(url):
        return None
    page = fetch_public_text(url)
    if page["ok"] != "true":
        return None
    text = page["text"].replace(",", "")
    try:
        price = float(row.get("price_inr"))
    except (TypeError, ValueError):
        return None
    pack = row.get("pack_quantity") or 1
    try:
        pack = int(pack)
    except (TypeError, ValueError):
        pack = 1
    if price <= 0 or pack <= 0 or not _price_in_text(price, text):
        return None
    if pack > 1 and str(pack) not in text:
        return None
    unit = price / pack
    suitability = str(row.get("suitability") or "preliminary")
    if suitability not in {"suitable", "preliminary", "unsuitable"}:
        suitability = "preliminary"
    return {
        "candidate_id": re.sub(r"[^a-z0-9]+", "-", str(row.get("material_name") or "material").lower()).strip("-")[:40],
        "material_name": str(row.get("material_name") or "Researched packaging")[:120],
        "material_category": None,
        "material_grade": None,
        "supported_geometry_profile": None,
        "thickness_mm": None,
        "effective_gsm": None,
        "material_price": round(unit, 2),
        "verified_unit_price_inr": round(unit, 2),
        "pricing_unit": "per_carton",
        "currency": "INR",
        "applicable_quantity": None,
        "manufacturing_cost": None,
        "quoted_carton_dimensions": None,
        "protection_requirements": None,
        "environmental_indicators": None,
        "price_basis": "verified_page_price" if pack == 1 else "verified_pack_price",
        "suitability_status": suitability,
        "suitability": suitability,
        "source_urls": [page["url"]],
        "source_url": page["url"],
        "source_evidence": str(row.get("evidence") or "")[:240],
        "evidence": str(row.get("evidence") or "")[:240],
        "retrieval_date": date.today().isoformat(),
        "limitations": ["Verified only for the price text found on the cited page. Not a supplier quotation for this exact carton."],
    }


def _empty(note: str, reason: str = "provider") -> dict[str, Any]:
    return {"available": False, "method": "live_unavailable", "candidates": [], "note": note, "sources": [], "reason": reason}


def research_market(source: Any) -> dict[str, Any]:
    payload = _payload_from(source)
    payload["queries"] = research_queries(payload)
    key = "research:" + _fingerprint(payload)
    cached = _cached(key)
    if cached:
        return cached
    with _LOCK:
        waiting = _INFLIGHT.get(key)
        if waiting is None:
            _INFLIGHT[key] = threading.Event()
            owner = True
        else:
            owner = False
    if not owner:
        waiting.wait(timeout=50)
        return _cached(key) or _empty(UNAVAILABLE)
    try:
        if not _within_limit():
            return _empty(USER_NOTES["rate_limit"], "rate_limit")
        try:
            searched = browser_search(payload)
        except Exception:
            return _empty(USER_NOTES["timeout"], "timeout")
        if not searched.get("ok"):
            reason = str(searched.get("reason") or "provider")
            return _empty(USER_NOTES.get(reason, UNAVAILABLE), reason)
        verified = []
        for row in _candidates_from_reply(searched.get("text") or "")[:3]:
            if isinstance(row, dict):
                item = _verify(row)
                if item:
                    verified.append(item)
        result = {
            "available": True,
            "method": "live_research",
            "candidates": verified,
            "note": "Prices below were found on the cited page." if verified else "No lower-cost suitable alternative could be established using available market information.",
            "sources": [item["source_url"] for item in verified],
        }
        _store(key, result)
        return result
    finally:
        with _LOCK:
            done = _INFLIGHT.pop(key, None)
        if done:
            done.set()
