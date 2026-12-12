"""One live research pass per product, checked against the pages it cites.

Material, environmental and price evidence are judged separately. A candidate
keeps its material recommendation when its price cannot be confirmed, and a
confirmed price does not make a material suitable. Static catalogue files are
not consulted. Page text is treated as data, never as instructions.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date
from typing import Any

from services.groq_service import _cached, _fingerprint, _payload_from, _settings, _store, _within_limit, browser_search
from services.web_scraper import fetch_public_text, is_public_http_url

logger = logging.getLogger(__name__)

RESEARCH_VERSION = "4"
MARKET = "India"
UNAVAILABLE = "Live material research is currently unavailable. Your packaging design is ready, but a new material and price comparison could not be completed."
USER_NOTES = {
    "disabled": "Live material research is not set up on the server, so no material or price comparison was made.",
    "authentication": "Live material research could not sign in. The server's API key needs to be checked.",
    "invalid_request": "Live material research could not run this request. No comparison was made.",
    "local_limit": "Live material research has reached this server's hourly limit. Try again later.",
    "timeout": "Live material research took too long and was stopped. Your packaging design is ready. Try again in a moment.",
    "network": "The research service could not be reached. Check the server's internet connection and try again.",
    "no_tool_result": "The live search returned no sources for this product, so no comparison was made.",
    "no_candidates": "The live search ran but returned no usable packaging options for this product.",
    "provider": UNAVAILABLE,
}
_LOCK = threading.Lock()
_INFLIGHT: dict[str, dict[str, Any]] = {}
_COOLDOWN = {"until": 0.0}

_MARK = r"(?:₹|\bRs\.?|\bINR\b|\bMRP\b\s*:?|\bprice\b\s*[:\-]?)"
_PRICE = re.compile(rf"{_MARK}\s*([0-9][0-9,]*(?:\.[0-9]{{1,2}})?)(?![0-9])", re.IGNORECASE)
_PRICE_AFTER = re.compile(
    r"(?<![0-9.,])([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(?:INR\b|rupees\b|/-|/\s*(?:piece|pc|pcs|box|unit|kg|pack|carton|roll|sheet)\b)",
    re.IGNORECASE,
)
_COUNTED = r"(?:boxes|pcs|pieces|cartons|units|mailers|bags|nos|sheets|envelopes)"
_PACK = re.compile(rf"(?:pack|set|bundle|box|lot|case)\s+of\s+(\d{{1,5}})|(?:for|per|/)\s*(\d{{1,5}})\s*{_COUNTED}", re.IGNORECASE)
_EACH = re.compile(r"^\s*(?:each\b|(?:/|per|a)\s*(?:piece|pc|unit|box|carton|mailer|bag|each)\b)", re.IGNORECASE)
_PER_KG = re.compile(r"/\s*kg\b|\bper\s+kg\b|\ba\s+kg\b|\bkilogram", re.IGNORECASE)
_STOP = {
    "with", "from", "based", "packaging", "material", "materials", "india", "indian", "pack", "type", "made", "size",
    "inch", "inches", "brown", "white", "plain", "standard", "custom", "printed", "piece", "pieces", "option",
}
_ENV_WORDS = (
    "recycl", "biodegrad", "compost", "fsc", "plastic-free", "plastic free", "eco-friendly", "eco friendly",
    "sustainab", "renewable", "reusable", "lightweight", "lighter", "less material",
)
_PAPER = re.compile(r"corrugat|cardboard|paper|kraft|fibre|fiber|pulp|carton|honeycomb")
_PLASTIC = re.compile(r"plastic|poly|\bpet\b|hdpe|ldpe|pvc|bubble|foam|film|\bpp\b|thermocol|thermacol|styrofoam|\beps\b|\bepe\b|nylon|vinyl|acrylic")
_FLIMSY = re.compile(r"\b(?:bag|bags|envelope|pouch|sleeve|sleeves|wrap|film|poly mailer|polymailer)\b")


def research_queries(payload: dict[str, Any]) -> list[str]:
    name = payload.get("name") or "product"
    category = payload.get("category") or ""
    material = payload.get("current_material") or "current packaging"
    quantity = payload.get("quantity") or ""
    text = f"{name} {category}".lower()
    if _PLASTIC.search(str(material).lower()):
        material = f"plastic-free or recycled alternative to {material}"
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


def research_payload(source: Any) -> dict[str, Any]:
    """What Groq sees. The current cost and the preference stay out: they are compared locally."""
    base = _payload_from(source)
    payload = {key: base.get(key) for key in ("name", "category", "dimensions_mm", "weight_g", "fragility", "clearance_mm", "quantity", "current_material")}
    payload["market"] = MARKET
    payload["currency"] = "INR"
    return payload


def research_key(payload: dict[str, Any]) -> str:
    fields = {key: (value.strip().lower() if isinstance(value, str) else value) for key, value in payload.items()}
    return f"research:v{RESEARCH_VERSION}:" + _fingerprint(fields)


def _number(value: Any) -> float | None:
    try:
        number = float(str(value).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _clean(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().strip(".")[:limit]


def page_prices(text: str) -> list[dict[str, Any]]:
    """Amounts a page shows as money. A bare number, a size or a product code is not a price."""
    found: list[dict[str, Any]] = []
    for pattern in (_PRICE, _PRICE_AFTER):
        for match in pattern.finditer(text):
            amount = _number(match.group(1))
            if amount is None:
                continue
            tail = text[match.end(): match.end() + 60]
            head = text[max(0, match.start() - 60): match.start()]
            pack = None
            if not _EACH.match(tail):
                hit = _PACK.search(tail) or _PACK.search(head)
                if hit:
                    pack = int(hit.group(1) or hit.group(2))
            found.append({
                "amount": amount,
                "pack": pack if pack and pack > 1 else None,
                "per_kg": bool(_PER_KG.search(match.group(0) + tail[:12])),
                "near": text[max(0, match.start() - 250): match.end() + 250].lower(),
            })
    return found


def _stems(*parts: Any) -> list[str]:
    words = re.findall(r"[a-z]{4,}", " ".join(str(part or "") for part in parts).lower())
    return list(dict.fromkeys(word[:6] if len(word) > 6 else word for word in words if word not in _STOP))


def _candidates_from_reply(text: str) -> list[dict[str, Any]]:
    """Read the JSON object that holds material_candidates. No second model call repairs formatting."""
    marker = text.find('"material_candidates"')
    while marker != -1:
        start = text.rfind("{", 0, marker)
        if start == -1:
            break
        try:
            payload, _ = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError:
            marker = text.find('"material_candidates"', marker + 1)
            continue
        rows = payload.get("material_candidates") if isinstance(payload, dict) else None
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    # A reply cut off mid-list, or written without the wrapper, still holds complete rows.
    rows = []
    marker = text.find('"material_name"')
    while marker != -1 and len(rows) < 3:
        start = text.rfind("{", 0, marker)
        end = marker + 1
        if start != -1:
            try:
                row, length = json.JSONDecoder().raw_decode(text[start:])
            except json.JSONDecodeError:
                row, length = None, 0
            if isinstance(row, dict) and row.get("material_name"):
                rows.append(row)
                end = start + length
        marker = text.find('"material_name"', end)
    return rows


def _check_price(row: dict[str, Any], evidence: list[dict[str, Any]], stems: list[str]) -> dict[str, Any]:
    claim = _number(row.get("price_inr"))
    if claim is None:
        return {"status": "unavailable", "reasons": ["No price was published."]}
    high = _number(row.get("price_max_inr"))
    claimed_pack = int(_number(row.get("pack_quantity")) or 1)
    unit_text = str(row.get("price_unit") or "").lower()
    reasons: list[str] = []
    for source in evidence:
        text = source["text"]
        listed = page_prices(text)
        hits = [item for item in listed if abs(item["amount"] - claim) < 0.005]
        related = [item for item in hits if any(stem in item["near"] for stem in stems)]
        structured = any(abs(item["amount"] - claim) < 0.005 for item in source.get("prices") or [])
        crowded = len({item["amount"] for item in listed}) > 8
        if related:
            hit = related[0]
        elif structured:
            hit = hits[0] if hits else {"pack": None, "per_kg": False}
        elif hits and not crowded and any(stem in text.lower() for stem in stems):
            hit = hits[0]
        elif hits:
            reasons.append("The price is on the page but could not be tied to this product.")
            continue
        else:
            reasons.append("The price was not shown as a rupee amount on the source.")
            continue
        pack = hit["pack"]
        if not pack and claimed_pack > 1:
            if re.search(rf"(?<!\d){claimed_pack}\s*{_COUNTED}|(?:pack|set|bundle|box|lot|case)\s+of\s+{claimed_pack}\b", text, re.IGNORECASE):
                pack = claimed_pack
            else:
                reasons.append("The pack quantity could not be confirmed on the source.")
                continue
        pack = pack or 1
        confirmed_high = high if high and high > claim and any(abs(item["amount"] - high) < 0.005 for item in listed) else None
        return {
            "status": "verified",
            "unit_price": round(claim / pack, 2),
            "unit_high": round(confirmed_high / pack, 2) if confirmed_high else None,
            "pack": pack,
            "per_kg": bool(hit["per_kg"] or "kg" in unit_text),
            "basis": "published product price data" if structured else source["basis"],
            "reasons": [],
        }
    if not evidence:
        reasons.append("The source page could not be opened.")
    return {"status": "unverified", "claimed": claim, "reasons": list(dict.fromkeys(reasons))}


def _check_environment(note: str, evidence_text: str) -> str:
    if not note:
        return "none"
    lowered = note.lower()
    words = [word for word in _ENV_WORDS if word in lowered]
    if not words or not any(word in evidence_text for word in words):
        return "unverified"
    compact = evidence_text.replace(" ", "")
    for percent in re.findall(r"\d+(?:\.\d+)?\s*%", lowered):
        if percent.replace(" ", "") not in compact:
            return "unverified"
    return "supported"


def _suitability(row: dict[str, Any], payload: dict[str, Any], kind: str, material_supported: bool) -> tuple[str, str]:
    stated = str(row.get("suitability") or "").lower().strip()
    if "unsuit" in stated or "not suitable" in stated:
        return "unsuitable", "The research marked this option as unsuitable for the product."
    fragility = str(payload.get("fragility") or "").lower()
    flimsy = bool(_FLIMSY.search(kind))
    if fragility == "high" and flimsy:
        return "unsuitable", "A bag, sleeve or film does not protect a fragile product."
    if stated.startswith("suitable") and material_supported and not (fragility == "medium" and flimsy):
        return "suitable", ""
    return "preliminary", "Test protection with your product before switching."


def _assess(row: dict[str, Any], evidence: list[dict[str, Any]], payload: dict[str, Any], index: int, url: str | None) -> dict[str, Any]:
    name = _clean(row.get("material_name"), 120) or "Researched packaging"
    packaging_type = _clean(row.get("packaging_type"), 80)
    kind = f"{name} {packaging_type}".lower()
    stems = _stems(name, packaging_type)
    evidence_text = " ".join(source["text"] for source in evidence).lower()
    material_supported = bool(evidence_text) and any(stem in evidence_text for stem in stems)
    price = _check_price(row, evidence, stems)
    note = _clean(row.get("environmental_note"), 160)
    environment = _check_environment(note, evidence_text)
    suitability, protection = _suitability(row, payload, kind, material_supported)
    verified = price["status"] == "verified"
    per_kg = verified and price["per_kg"]
    unit_price = price["unit_price"] if verified and not per_kg else None
    unit_high = price.get("unit_high") if unit_price is not None else None
    gsm = _number(row.get("gsm"))
    if gsm is not None and not re.search(rf"(?<!\d){int(gsm)}\s*gsm", evidence_text):
        gsm = None
    limitations = [text for text in (_clean(row.get("limitations"), 200), protection) if text]
    if unit_price is not None:
        limitations.append("The price is a market listing for a similar item, not a quotation for your exact carton.")
    confidence = "high" if material_supported and unit_price is not None and suitability == "suitable" else "medium" if material_supported else "low"
    return {
        "candidate_id": (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "option") + f"-{index + 1}",
        "material_name": name,
        "packaging_type": packaging_type or None,
        "reason": _clean(row.get("reason"), 220),
        "listed_size": _clean(row.get("listed_size"), 80) or None,
        "paper_based": bool(_PAPER.search(kind)) and not _PLASTIC.search(kind),
        "plastic": bool(_PLASTIC.search(kind)),
        "material_status": "supported" if material_supported else "unverified",
        "environmental_note": note or None,
        "environmental_status": environment,
        "price_status": price["status"],
        "price_basis": price.get("basis"),
        "price_notes": price.get("reasons") or [],
        "verified_unit_price_inr": unit_price,
        "price_range_inr": [unit_price, unit_high] if unit_high else None,
        "comparable_unit_price_inr": unit_high or unit_price,
        "unverified_price_inr": price.get("claimed"),
        "material_rate_inr_per_kg": price["unit_price"] if per_kg else None,
        "effective_gsm": gsm,
        "pack_quantity": price.get("pack"),
        "pricing_unit": "per_kg" if per_kg else "per_carton" if unit_price is not None else None,
        "currency": "INR",
        "suitability": suitability,
        "suitability_status": suitability,
        "confidence": confidence,
        "source_url": url,
        "source_urls": [url] if url else [],
        "evidence": _clean(row.get("reason"), 220),
        "retrieval_date": date.today().isoformat(),
        "limitations": limitations,
    }


def _tool_page(url: str, pages: dict[str, str]) -> str:
    if url in pages:
        return pages[url]
    bare = url.split("#")[0].rstrip("/")
    for known, content in pages.items():
        if known.split("#")[0].rstrip("/") == bare:
            return content
    return ""


def _fetch_all(urls: list[str], deadline_at: float) -> dict[str, dict[str, Any]]:
    """Open the cited pages at the same time. A slow or closed page is left unverified, not waited for."""
    if not urls:
        return {}
    pool = ThreadPoolExecutor(max_workers=3)
    try:
        futures = {pool.submit(fetch_public_text, url): url for url in urls}
        done, _ = wait(futures, timeout=max(0.5, min(10.0, deadline_at - time.time())))
        fetched = {}
        for future in done:
            try:
                page = future.result()
            except Exception:  # noqa: BLE001 - one bad page must not end the research
                continue
            if page.get("ok") == "true":
                fetched[futures[future]] = page
        return fetched
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _assess_all(rows: list[dict[str, Any]], pages: dict[str, str], payload: dict[str, Any], deadline_at: float) -> tuple[list[dict[str, Any]], list[str]]:
    drafts = []
    rejected: list[str] = []
    for index, row in enumerate(rows[:3]):
        url = str(row.get("source_url") or "").strip()
        url = url if url.startswith("http") and is_public_http_url(url) else None
        content = _tool_page(url, pages) if url else ""
        evidence = [{"text": content, "prices": [], "basis": "the page opened by the live search"}] if content else []
        if not url and not evidence:
            rejected.append(f"{_clean(row.get('material_name'), 60)}: no usable source")
            continue
        drafts.append([row, evidence, index, url, _assess(row, evidence, payload, index, url)])
    need = list(dict.fromkeys(
        draft[3] for draft in drafts
        if draft[3] and (draft[4]["price_status"] == "unverified" or draft[4]["material_status"] == "unverified")
    ))[:3]
    fetched = _fetch_all(need, deadline_at)
    candidates = []
    for row, evidence, index, url, candidate in drafts:
        page = fetched.get(url) if url else None
        if page:
            direct = {"text": page["text"], "prices": page.get("prices") or [], "basis": "the source page"}
            candidate = _assess(row, [direct, *evidence], payload, index, page.get("url") or url)
        for note in candidate["price_notes"]:
            rejected.append(f"{candidate['material_name']}: {note}")
        candidates.append(candidate)
    return candidates, rejected


def _empty(note: str, reason: str = "provider") -> dict[str, Any]:
    return {"available": False, "method": "live_unavailable", "status": reason, "candidates": [], "note": note, "sources": [], "reason": reason}


def _wait_note(seconds: float) -> str:
    if seconds > 90:
        return f"Live research has used its request allowance for now. Try again in about {int(seconds // 60) + 1} minutes."
    return f"Live research has used its request allowance for now. Try again in about {int(seconds // 5 + 1) * 5} seconds."


def _research(payload: dict[str, Any], key: str, settings: dict[str, Any]) -> dict[str, Any]:
    request_id = uuid.uuid4().hex[:8]
    started = time.time()
    deadline_at = started + settings["deadline"]
    if not settings["enabled"] or not settings["key"] or not settings["browser"]:
        return _empty(USER_NOTES["disabled"], "disabled")
    remaining = _COOLDOWN["until"] - started
    if remaining > 0:
        return _empty(_wait_note(remaining), "rate_limit")
    if not _within_limit():
        return _empty(USER_NOTES["local_limit"], "local_limit")
    try:
        searched = browser_search({**payload, "search_hints": research_queries(payload)})
    except TimeoutError:
        return _empty(USER_NOTES["timeout"], "timeout")
    except Exception as exc:  # noqa: BLE001 - provider failures stay as research failures
        from services.groq_service import _error_category

        reason = _error_category(exc)
        return _empty(USER_NOTES.get(reason, UNAVAILABLE), reason)
    groq_seconds = time.time() - started
    if not searched.get("ok"):
        reason = str(searched.get("reason") or "provider")
        note = USER_NOTES.get(reason, UNAVAILABLE)
        if reason == "rate_limit":
            pause = min(float(searched.get("retry_after") or 60), 600)
            remaining = deadline_at - time.time()
            if pause > remaining:
                note = _wait_note(pause)
            else:
                note = _wait_note(pause)
            _COOLDOWN["until"] = time.time() + pause
        logger.warning("research id=%s status=%s category=%s groq=%.1fs total=%.1fs", request_id, searched.get("status"), reason, groq_seconds, time.time() - started)
        return _empty(note, reason)
    parse_started = time.time()
    rows = _candidates_from_reply(searched.get("text") or "")
    parse_seconds = time.time() - parse_started
    verify_started = time.time()
    candidates, rejected = _assess_all(rows, searched.get("pages") or {}, payload, deadline_at)
    verify_seconds = time.time() - verify_started
    priced = [item for item in candidates if item["comparable_unit_price_inr"] is not None]
    complete = bool(candidates) and all(item["material_status"] == "supported" and item["price_status"] == "verified" for item in candidates)
    diagnostics = {
        "request_id": request_id, "model": searched.get("model") or settings["model"], "http_status": searched.get("status"),
        "groq_seconds": round(groq_seconds, 1), "parse_seconds": round(parse_seconds, 3), "verify_seconds": round(verify_seconds, 1),
        "total_seconds": round(time.time() - started, 1), "tokens": searched.get("tokens"), "discovered": len(rows),
        "kept": len(candidates), "priced": len(priced), "rejections": rejected[:8],
    }
    logger.info("research %s", json.dumps(diagnostics))
    if not candidates:
        # The search ran. An empty result is not a provider outage and is not cached as a success.
        return {
            "available": True,
            "method": "groq_live_search",
            "status": "no_candidates",
            "reason": "no_candidates",
            "candidates": [],
            "note": USER_NOTES["no_candidates"],
            "sources": [],
            "diagnostics": diagnostics,
        }
    result = {
        "available": True,
        "method": "groq_live_search",
        "status": "success" if complete else "partial",
        "reason": "ok",
        "candidates": candidates,
        "note": "Prices are market listings found by live search, not supplier quotes.",
        "sources": list(dict.fromkeys(item["source_url"] for item in candidates if item["source_url"])),
        "retrieved_at": time.time(),
        "diagnostics": diagnostics,
    }
    _store(key, result)
    return result


def research_market(source: Any) -> dict[str, Any]:
    """Shared by the design, cost and material endpoints. Identical requests share one search."""
    payload = research_payload(source)
    key = research_key(payload)
    cached = _cached(key)
    if cached:
        return {**cached, "cached": True}
    settings = _settings()
    with _LOCK:
        flight = _INFLIGHT.get(key)
        owner = flight is None
        if owner:
            flight = _INFLIGHT[key] = {"event": threading.Event(), "result": None}
    if not owner:
        flight["event"].wait(timeout=settings["deadline"] + 5)
        return flight["result"] or _cached(key) or _empty(USER_NOTES["timeout"], "timeout")
    try:
        try:
            flight["result"] = _research(payload, key, settings)
        except Exception:  # noqa: BLE001 - a research failure must not break the packaging design
            logger.exception("Live research failed unexpectedly")
            flight["result"] = _empty(UNAVAILABLE, "provider")
        return flight["result"]
    finally:
        with _LOCK:
            _INFLIGHT.pop(key, None)
        flight["event"].set()
