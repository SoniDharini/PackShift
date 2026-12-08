"""Optional Groq planning suggestions.

The model may only name a supported board profile. Prices, thickness, GSM and
carbon figures stay in the deterministic PackShift services. Importing this
module does not call Groq. A missing key, a disabled flag, a timeout or an
invalid reply falls back to the existing rules.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
CACHE_PATH = BACKEND_ROOT / ".groq_cache.json"
USAGE_PATH = BACKEND_ROOT / ".groq_usage.json"
ALLOWED_PROFILES = {
    "corrugated_standard",
    "corrugated_recycled",
    "corrugated_molded_fiber",
    "corrugated_paper_cushion",
}
FALLBACK_NOTE = "AI recommendations are temporarily unavailable. Your packaging design and available cost estimates are still ready."
SYSTEM_PROMPT = (
    "You are PackShift's packaging material planning assistant. "
    "Identify up to three supported packaging profiles for the product. "
    "Prioritize protection before cost or environmental claims. "
    "Do not replace plastic when liquid containment, moisture barriers or hygiene would be compromised. "
    "Use only these profile ids: corrugated_standard, corrugated_recycled, corrugated_molded_fiber, corrugated_paper_cushion. "
    "Do not invent thickness, GSM, strength, prices, carbon emissions or recycled-content percentages. "
    "Do not calculate prices or dimensions. Return preliminary planning suggestions only."
)
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["material_candidates", "current_material_assessment", "missing_information"],
    "properties": {
        "product_category": {"type": ["string", "null"]},
        "protection_requirements": {"type": "array", "items": {"type": "string"}},
        "material_candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["material_profile_id", "material_name", "reason", "suitability", "limitations"],
                "properties": {
                    "material_profile_id": {"type": "string"},
                    "material_name": {"type": "string"},
                    "reason": {"type": "string"},
                    "suitability": {"type": "string", "enum": ["preliminary", "unsupported"]},
                    "limitations": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "current_material_assessment": {"type": "string"},
        "missing_information": {"type": "array", "items": {"type": "string"}},
    },
}


def _settings() -> dict[str, Any]:
    _load_local_env()
    try:
        timeout = float(os.getenv("GROQ_TIMEOUT_SECONDS", "25"))
    except ValueError:
        timeout = 25.0
    try:
        tokens = int(os.getenv("GROQ_MAX_COMPLETION_TOKENS", "1500"))
    except ValueError:
        tokens = 1500
    return {
        "enabled": os.getenv("GROQ_ENABLED", "true").lower() not in {"0", "false", "no"},
        "key": (os.getenv("GROQ_API_KEY") or "").strip(),
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b",
        "timeout": min(max(timeout, 1), 90),
        "tokens": min(max(tokens, 200), 4000),
        "reasoning": os.getenv("GROQ_REASONING_EFFORT", "medium").strip() or "medium",
        "browser": os.getenv("GROQ_BROWSER_SEARCH_ENABLED", "false").lower() in {"1", "true", "yes"},
    }


def _load_local_env() -> None:
    if os.getenv("PYTEST_CURRENT_TEST"):
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(BACKEND_ROOT / ".env", override=False)


def _fallback(note: str = FALLBACK_NOTE) -> dict[str, Any]:
    return {"method": "rule_based", "accepted": [], "note": note, "browser_search": False}


def _fingerprint(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    temporary.replace(path)


def _cached(key: str) -> dict[str, Any] | None:
    entry = _read_json(CACHE_PATH).get(key)
    if not entry or entry.get("expires", 0) < time.time():
        return None
    return entry.get("value")


def _store(key: str, value: dict[str, Any]) -> None:
    cache = _read_json(CACHE_PATH)
    now = time.time()
    cache = {item_key: item for item_key, item in cache.items() if item.get("expires", 0) > now}
    cache[key] = {"expires": now + 900, "value": value}
    _write_json(CACHE_PATH, cache)


def _within_limit() -> bool:
    usage = _read_json(USAGE_PATH)
    now = time.time()
    stamps = [stamp for stamp in usage.get("stamps", []) if now - stamp < 3600]
    if len(stamps) >= 30:
        return False
    stamps.append(now)
    _write_json(USAGE_PATH, {"stamps": stamps})
    return True


def _payload_from(source: Any) -> dict[str, Any]:
    if isinstance(source, dict) and "product" in source:
        product = source.get("product") or {}
        current = source.get("current_packaging") or {}
        return {
            "name": str(product.get("name") or "")[:120],
            "category": str(product.get("category") or "")[:80],
            "dimensions_mm": product.get("dimensions_mm"),
            "weight_g": product.get("weight_g"),
            "fragility": product.get("fragility"),
            "clearance_mm": product.get("clearance_mm"),
            "quantity": source.get("quantity"),
            "current_material": str(current.get("material_name") or "")[:120],
            "current_cost_inr": current.get("cost_per_box_inr"),
            "supported_profiles": sorted(ALLOWED_PROFILES),
        }
    context = source.context
    return {
        "name": context.product_name[:120],
        "category": context.category[:80],
        "dimensions_mm": {"length": context.product.length, "width": context.product.width, "height": context.product.height},
        "weight_g": context.weight_g,
        "fragility": context.fragility,
        "quantity": context.quantity,
        "current_material": str(source.current.get("material_name") or "")[:120],
        "current_cost_inr": source.current.get("cost_per_box_inr"),
        "supported_profiles": sorted(ALLOWED_PROFILES),
    }


def _validate(payload: Any) -> list[dict[str, str]]:
    if not isinstance(payload, dict):
        return []
    accepted = []
    for item in payload.get("material_candidates") or []:
        if not isinstance(item, dict):
            continue
        profile = str(item.get("material_profile_id") or "")
        if profile not in ALLOWED_PROFILES or item.get("suitability") == "unsupported":
            continue
        reason = re.sub(r"\s+", " ", str(item.get("reason") or "")).strip()[:240]
        accepted.append({"material_profile_id": profile, "reason": reason, "suitability": "preliminary"})
        if len(accepted) == 3:
            break
    return accepted


def _retry_after(exc: Exception) -> float:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {}) or {}
    try:
        return float(headers.get("retry-after", 99))
    except (TypeError, ValueError):
        return 99


RESEARCH_PROMPT = (
    "You are PackShift's sustainable packaging research assistant. "
    "Use live browser search to analyze the supplied product and packaging information. "
    "Identify appropriate packaging materials that could provide the required protection while reducing material consumption, improving relevant environmental attributes or reducing packaging costs. "
    "Compare the user's existing packaging against up to three meaningful alternatives. "
    "Search for current Indian market prices, applicable packaging product listings, material technical information and relevant environmental evidence. "
    "Return concise findings supported by accessible source URLs. "
    "For each material candidate, identify the material name, packaging configuration, why it is suitable or potentially suitable, relevant protection requirements, published price or material rate, price unit, applicable dimensions and quantity, environmental benefits supported by evidence, source URLs, and important limitations. "
    "Do not invent prices, technical specifications, environmental metrics or source URLs. "
    "Do not assume cardboard is a suitable replacement for every plastic application. "
    "If the existing packaging is already environmentally preferable, do not recommend an unnecessary replacement. "
    "If the current packaging cost is already lower than the researched alternatives, do not claim that a more expensive option provides cost savings. "
    "Evaluate cost and sustainability independently. "
    "If evidence supports only a preliminary recommendation, identify it clearly. "
    "Use simple natural English that an ordinary business owner can understand. "
    "Do not provide irrelevant technical explanations or lengthy generic disclaimers. "
    "After the findings, add one JSON object with the key material_candidates. "
    "Each item uses material_name, price_inr, price_unit, pack_quantity, source_url, evidence, environmental_note, and suitability. "
    "suitability is suitable, preliminary, or unsuitable. Use null when a value was not found on a page."
)


def _error_category(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()
    if status == 401:
        return "authentication"
    if status == 429:
        return "rate_limit"
    if status in {400, 404, 422}:
        return "invalid_request"
    if "timeout" in name:
        return "timeout"
    if status is not None and status >= 500:
        return "provider"
    return "provider"


def _safe_detail(exc: Exception) -> str:
    text = re.sub(r"gsk_[A-Za-z0-9]+", "[key]", str(exc))
    text = re.sub(r"Bearer\s+\S+", "Bearer [key]", text)
    return re.sub(r"\s+", " ", text).strip()[:240]


def browser_search(payload: dict[str, Any]) -> dict[str, Any]:
    """One live browser-search call. No JSON schema in the same request."""
    settings = _settings()
    if not settings["enabled"] or not settings["key"] or not settings["browser"]:
        reason = "disabled" if settings["enabled"] else "disabled"
        if not settings["key"]:
            reason = "disabled"
        return {"ok": False, "text": "", "urls": [], "reason": reason, "searched": False}
    from groq import Groq

    started = time.time()
    try:
        client = Groq(api_key=settings["key"], timeout=settings["timeout"], max_retries=0)
        response = client.chat.completions.create(
            model=settings["model"],
            messages=[
                {"role": "system", "content": RESEARCH_PROMPT},
                {"role": "user", "content": json.dumps(payload)},
            ],
            tools=[{"type": "browser_search"}],
            tool_choice="required",
            reasoning_effort=settings["reasoning"] if settings["reasoning"] in {"none", "default", "low", "medium", "high"} else "medium",
            max_completion_tokens=settings["tokens"],
            stream=False,
        )
    except Exception as exc:
        category = _error_category(exc)
        logger.warning(
            "Groq browser search failed model=%s stage=browser_search category=%s status=%s duration=%.2f detail=%s",
            settings["model"],
            category,
            getattr(exc, "status_code", None),
            time.time() - started,
            _safe_detail(exc),
        )
        return {"ok": False, "text": "", "urls": [], "reason": category, "searched": False}
    message = response.choices[0].message
    text, urls = _research_text(message)
    logger.info(
        "Groq browser search model=%s stage=browser_search category=%s duration=%.2f urls=%s",
        settings["model"],
        "searched" if urls else "no_tool_result",
        time.time() - started,
        len(urls),
    )
    if not urls:
        return {"ok": False, "text": text, "urls": [], "reason": "no_tool_result", "searched": False}
    return {"ok": True, "text": text, "urls": urls, "reason": "searched", "searched": True}


def _research_text(message: Any) -> tuple[str, list[str]]:
    """Keep the model reply and the browser-tool payload. Prices are still checked on the page."""
    chunks = [message.content or ""]
    urls: list[str] = []
    listings = []
    for tool in getattr(message, "executed_tools", None) or []:
        if getattr(tool, "output", None):
            chunks.append(str(tool.output))
        found = list(getattr(tool, "browser_results", None) or [])
        search = getattr(tool, "search_results", None)
        found.extend(getattr(search, "results", None) or [])
        for item in found:
            url = str(getattr(item, "url", "") or "")
            content = str(getattr(item, "content", "") or "")
            title = str(getattr(item, "title", "") or "Packaging listing")
            if url.startswith("http"):
                urls.append(url)
                chunks.append(f"{title} {url} {content}")
                price = re.search(r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", content)
                if price:
                    listings.append({
                        "material_name": title[:120],
                        "price_inr": float(price.group(1).replace(",", "")),
                        "pack_quantity": 1,
                        "source_url": url,
                        "evidence": re.sub(r"\s+", " ", content).strip()[:240],
                        "suitability": "preliminary",
                    })
    urls.extend(re.findall(r"https://[^\s\]\)\"']+", "\n".join(chunks)))
    unique = list(dict.fromkeys(url.rstrip(".,)") for url in urls if url.startswith("http")))[:5]
    if listings and "{" not in (message.content or ""):
        chunks.append(json.dumps({"material_candidates": listings[:3]}))
    return "\n".join(chunks), unique


def _complete(settings: dict[str, Any], payload: dict[str, Any]) -> str:
    from groq import Groq

    client = Groq(api_key=settings["key"], timeout=settings["timeout"], max_retries=0)
    # Browser search is intentionally not combined with structured output.
    response = client.chat.completions.create(
        model=settings["model"],
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload)},
        ],
        response_format={"type": "json_schema", "json_schema": {"name": "packaging_plan", "strict": True, "schema": SCHEMA}},
        max_completion_tokens=settings["tokens"],
        temperature=0,
        stream=False,
    )
    return response.choices[0].message.content or ""


def planning_advice(source: Any) -> dict[str, Any]:
    settings = _settings()
    if not settings["enabled"] or not settings["key"]:
        return _fallback("AI planning is not configured. PackShift is using its built-in material rules and planning rates.")
    if settings["browser"]:
        from services.web_research_service import research_market

        research = research_market(source)
        return {
            "method": research["method"],
            "accepted": [],
            "note": research["note"],
            "browser_search": bool(research.get("available")),
            "research": research,
        }
    payload = _payload_from(source)
    key = _fingerprint(payload)
    cached = _cached(key)
    if cached:
        return cached
    if not _within_limit():
        return _fallback()
    try:
        try:
            raw = _complete(settings, payload)
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            retry_after = _retry_after(exc)
            if status == 429 and retry_after <= 2:
                time.sleep(retry_after)
                raw = _complete(settings, payload)
            else:
                raise
        accepted = _validate(json.loads(raw))
    except Exception:
        logger.warning("Groq planning suggestion was not used; falling back to built-in rules")
        return _fallback()
    result = {
        "method": "ai_assisted" if accepted else "rule_based",
        "accepted": accepted,
        "note": "AI-assisted planning. Dimensions and costs were calculated by PackShift, not by the model." if accepted else FALLBACK_NOTE,
        "browser_search": False,
    }
    _store(key, result)
    return result
