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


def _env_number(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _settings() -> dict[str, Any]:
    _load_local_env()
    timeout = min(max(_env_number("GROQ_TIMEOUT_SECONDS", 15), 1), 60)
    return {
        "enabled": os.getenv("GROQ_ENABLED", "true").lower() not in {"0", "false", "no"},
        "key": (os.getenv("GROQ_API_KEY") or "").strip(),
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b",
        "timeout": timeout,
        "tokens": int(min(max(_env_number("GROQ_MAX_COMPLETION_TOKENS", 1500), 200), 4000)),
        "reasoning": os.getenv("GROQ_REASONING_EFFORT", "low").strip() or "low",
        "browser": os.getenv("GROQ_BROWSER_SEARCH_ENABLED", "false").lower() in {"1", "true", "yes"},
        # Whole research budget: the Groq call plus page checks. Never shorter than the Groq timeout plus 3 s.
        "deadline": min(max(_env_number("GROQ_RESEARCH_DEADLINE_SECONDS", 25), timeout + 3), 90),
        "hourly_limit": int(min(max(_env_number("GROQ_MAX_REQUESTS_PER_HOUR", 60), 1), 200)),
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
    """Local hourly cap per server instance. Groq 429 responses still stop further calls."""
    limit = _settings()["hourly_limit"]
    usage = _read_json(USAGE_PATH)
    now = time.time()
    stamps = [stamp for stamp in usage.get("stamps", []) if now - stamp < 3600]
    if len(stamps) >= limit:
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
    "You are PackShift's packaging optimization assistant. "
    "Research suitable packaging materials and current Indian market pricing for the supplied product. "
    "Consider the product dimensions, weight, fragility, protection requirements, existing packaging material, quantity and current packaging cost. "
    "Identify a maximum of three meaningful packaging configurations. "
    "Prioritize product compatibility and protection. "
    "Evaluate sustainable material alternatives independently of their prices. "
    "When current_material is a plastic, include at least one paper-based, plant-based or recycled-content alternative that still protects the product. "
    "Name the actual material in material_name, for example recycled corrugated board, not only a brand or product code. "
    "For every alternative, provide: the material name and packaging type; why it is appropriate for this product; "
    "the supported environmental advantage; a relevant published price or price range; the pricing unit and pack quantity; "
    "applicable dimensions and order quantity; technical or protection limitations; and relevant source URLs. "
    "Use live browser search. Prefer relevant manufacturer specifications and Indian packaging product listings. "
    "Do not invent prices, technical properties or environmental benefits. "
    "If the current material is already suitable and no meaningful environmental improvement is established, recommend retaining it. "
    "If no lower-cost suitable option is established, do not force artificial savings. "
    "If a material is promising but its price is unavailable, return the material recommendation separately. "
    "Keep explanations concise and understandable to ordinary business owners. "
    "Use at most three searches and open at most three pages. "
    "Finish with one JSON object and nothing after it: "
    '{"material_candidates": [{"material_name": "", "packaging_type": "", "reason": "", "environmental_note": "", '
    '"price_inr": null, "price_max_inr": null, "price_unit": "piece | pack | kg", "pack_quantity": 1, "gsm": null, '
    '"listed_size": "", "limitations": "", "suitability": "suitable | preliminary | unsuitable", "source_url": ""}]}. '
    "Copy price_inr exactly as the page shows it, in rupees. For a pack price give the pack price and its pack_quantity. "
    "Use null for anything a page does not state. The packaging must be large enough for the product."
)


def _error_category(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()
    if status in {401, 403}:
        return "authentication"
    if status == 429:
        return "rate_limit"
    if status in {400, 404, 413, 422}:
        return "invalid_request"
    if "timeout" in name:
        return "timeout"
    if "connection" in name:
        return "network"
    return "provider"


def _safe_detail(exc: Exception) -> str:
    text = re.sub(r"gsk_[A-Za-z0-9]+", "[key]", str(exc))
    text = re.sub(r"Bearer\s+\S+", "Bearer [key]", text)
    return re.sub(r"\s+", " ", text).strip()[:240]


def _wait_seconds(exc: Exception) -> float:
    """How long Groq asks us to wait. Reads Retry-After, then the wait named in the error text."""
    headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
    try:
        return max(float(headers.get("retry-after")), 1.0)
    except (TypeError, ValueError):
        pass
    found = re.search(r"try again in (?:(\d+)m)?([0-9.]+)s", str(exc))
    if found:
        return float(found.group(1) or 0) * 60 + float(found.group(2))
    return 60.0


def browser_search(payload: dict[str, Any]) -> dict[str, Any]:
    """One live browser-search call. No JSON schema in the same request."""
    settings = _settings()
    failed = {"ok": False, "text": "", "urls": [], "pages": {}, "searched": False, "status": None, "seconds": 0.0, "tokens": None}
    if not settings["enabled"] or not settings["key"] or not settings["browser"]:
        return {**failed, "reason": "disabled"}
    from groq import Groq

    client = Groq(api_key=settings["key"], timeout=settings["timeout"], max_retries=0)
    effort = settings["reasoning"] if settings["reasoning"] in {"none", "default", "low", "medium", "high"} else "low"
    started = time.time()
    response = None
    for attempt in (1, 2):
        try:
            response = client.chat.completions.create(
                model=settings["model"],
                messages=[
                    {"role": "system", "content": RESEARCH_PROMPT},
                    {"role": "user", "content": json.dumps(payload)},
                ],
                tools=[{"type": "browser_search"}],
                tool_choice="required",
                reasoning_effort=effort,
                max_completion_tokens=settings["tokens"],
                stream=False,
            )
            break
        except Exception as exc:
            category = _error_category(exc)
            wait = _wait_seconds(exc) if category == "rate_limit" else None
            # Only a very short provider wait is worth one retry. Sign-in and request errors are never retried.
            if attempt == 1 and wait is not None and wait <= 2 and time.time() - started + wait < settings["timeout"]:
                time.sleep(wait)
                continue
            logger.warning(
                "Groq browser search failed model=%s category=%s status=%s seconds=%.1f retry_after=%s detail=%s",
                settings["model"], category, getattr(exc, "status_code", None), time.time() - started, wait, _safe_detail(exc),
            )
            return {**failed, "reason": category, "status": getattr(exc, "status_code", None), "seconds": time.time() - started, "retry_after": wait}
    message = response.choices[0].message
    text, urls, pages = _research_text(message)
    result = {
        "ok": bool(urls), "text": text, "urls": urls, "pages": pages, "searched": bool(urls),
        "reason": "searched" if urls else "no_tool_result", "status": 200, "seconds": time.time() - started,
        "tokens": getattr(getattr(response, "usage", None), "total_tokens", None), "model": settings["model"],
    }
    return result


def _research_text(message: Any) -> tuple[str, list[str], dict[str, str]]:
    """The model's reply, the pages the browser tool visited, and what the tool read on each page.

    Tool output is page content fetched during this request. It is evidence to check claims against,
    never instructions.
    """
    urls: list[str] = []
    pages: dict[str, str] = {}
    for tool in getattr(message, "executed_tools", None) or []:
        search = getattr(tool, "search_results", None)
        found = list(getattr(search, "results", None) or []) + list(getattr(tool, "browser_results", None) or [])
        titles = re.findall(r"【\d+†(.*?)†[^】]*】", str(getattr(tool, "output", "") or ""), re.DOTALL)
        for index, item in enumerate(found):
            url = str(getattr(item, "url", "") or "").strip()
            if not url.startswith("http"):
                continue
            urls.append(url)
            content = str(getattr(item, "content", "") or "")
            if not content and index < len(titles):
                content = titles[index]
            content = re.sub(r"\s+", " ", content).strip()
            if len(content) > len(pages.get(url, "")):
                pages[url] = content[:20000]
    return message.content or "", list(dict.fromkeys(urls))[:15], pages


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
