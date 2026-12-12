"""Google Places API (New) calls for the vendor search.

The key is read from the environment, sent only in a request header and never
logged, returned or placed in an error message. Nothing here runs at import
time, at startup or from the health check.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"

# Only the fields the vendor list shows. Contact fields are billed at a higher
# tier, so they are requested per vendor, on demand, with DETAILS_FIELD_MASK.
SEARCH_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.businessStatus",
        "places.googleMapsUri",
        "places.types",
        "places.primaryType",
        "places.attributions",
    ]
)
DETAILS_FIELD_MASK = "nationalPhoneNumber,internationalPhoneNumber,websiteUri,rating,userRatingCount,attributions"
MAX_BIAS_RADIUS_M = 50_000.0


class GoogleApiError(Exception):
    """A Google request failed. `code` is one of the public vendor status codes."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _load_local_env() -> None:
    if os.getenv("PYTEST_CURRENT_TEST"):
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(BACKEND_ROOT / ".env", override=False)


def _number(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def settings() -> dict[str, Any]:
    _load_local_env()
    radius = int(_number("VENDOR_DEFAULT_SEARCH_RADIUS_KM", 25))
    return {
        "enabled": os.getenv("GOOGLE_PLACES_ENABLED", "true").strip().lower() not in {"0", "false", "no"},
        "key": (os.getenv("GOOGLE_PLACES_API_KEY") or "").strip(),
        "timeout": min(max(_number("GOOGLE_PLACES_TIMEOUT_SECONDS", 10), 1), 30),
        "max_results": int(min(max(_number("GOOGLE_PLACES_MAX_RESULTS", 5), 1), 5)),
        "default_radius_km": radius if radius in (10, 25, 50) else 25,
    }


def is_configured() -> bool:
    config = settings()
    return bool(config["enabled"] and config["key"])


def _error_code(status: int) -> str:
    # 400 covers an invalid key, 403 covers a disabled API, missing billing and key restrictions.
    if status in (400, 401, 403):
        return "request_denied"
    if status == 429:
        return "rate_limited"
    return "unavailable"


def _send(method: str, url: str, *, field_mask: str, body: dict[str, Any] | None = None, params: dict[str, str] | None = None) -> dict[str, Any]:
    config = settings()
    if not config["enabled"] or not config["key"]:
        raise GoogleApiError("not_configured")
    headers = {"X-Goog-Api-Key": config["key"], "X-Goog-FieldMask": field_mask, "Content-Type": "application/json"}
    try:
        response = requests.request(method, url, headers=headers, json=body, params=params, timeout=config["timeout"])
    except requests.Timeout:
        logger.warning("Google Places request timed out")
        raise GoogleApiError("timeout") from None
    except requests.RequestException as exc:
        # The exception text can carry request details, so only its type is logged.
        logger.warning("Google Places request failed: %s", type(exc).__name__)
        raise GoogleApiError("unavailable") from None
    if response.status_code != 200:
        reason = ""
        try:
            reason = str((response.json().get("error") or {}).get("status") or "")[:40]
        except ValueError:
            pass
        logger.warning("Google Places returned HTTP %s %s", response.status_code, reason)
        raise GoogleApiError(_error_code(response.status_code))
    try:
        data = response.json()
    except ValueError:
        raise GoogleApiError("unavailable") from None
    return data if isinstance(data, dict) else {}


def text_search(query: str, latitude: float, longitude: float, radius_km: float, language: str) -> list[dict[str, Any]]:
    """One Text Search request. Results near the point are preferred, not guaranteed."""
    body = {
        "textQuery": query,
        "languageCode": language,
        "regionCode": "IN",
        "pageSize": 20,
        "rankPreference": "RELEVANCE",
        "locationBias": {
            "circle": {
                "center": {"latitude": latitude, "longitude": longitude},
                "radius": min(radius_km * 1000.0, MAX_BIAS_RADIUS_M),
            }
        },
    }
    places = _send("POST", TEXT_SEARCH_URL, field_mask=SEARCH_FIELD_MASK, body=body).get("places")
    return [item for item in places if isinstance(item, dict)] if isinstance(places, list) else []


def place_details(place_id: str, language: str) -> dict[str, Any]:
    """Contact fields for one place, requested only when the user asks for them."""
    return _send("GET", DETAILS_URL.format(place_id=place_id), field_mask=DETAILS_FIELD_MASK, params={"languageCode": language, "regionCode": "IN"})
