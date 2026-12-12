"""Google Geocoding API: turn a typed city, area or PIN code into coordinates.

The Geocoding API takes the key as a query parameter, so request URLs and
exception text are never logged or returned.
"""

from __future__ import annotations

import logging
from typing import Any

import requests

from services.google_places_service import GoogleApiError, settings

logger = logging.getLogger(__name__)

GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
MAX_MATCHES = 5
_TOO_BROAD = {"country"}


def geocode(text: str, language: str) -> list[dict[str, Any]]:
    """Places in India matching the text. Empty when nothing matches; several when it is ambiguous."""
    config = settings()
    if not config["enabled"] or not config["key"]:
        raise GoogleApiError("not_configured")
    params = {"address": text, "region": "in", "components": "country:IN", "language": language, "key": config["key"]}
    try:
        response = requests.get(GEOCODE_URL, params=params, timeout=config["timeout"])
    except requests.Timeout:
        logger.warning("Google Geocoding request timed out")
        raise GoogleApiError("timeout") from None
    except requests.RequestException as exc:
        logger.warning("Google Geocoding request failed: %s", type(exc).__name__)
        raise GoogleApiError("unavailable") from None
    if response.status_code != 200:
        logger.warning("Google Geocoding returned HTTP %s", response.status_code)
        raise GoogleApiError("rate_limited" if response.status_code == 429 else "request_denied" if response.status_code in (400, 401, 403) else "unavailable")
    try:
        data = response.json()
    except ValueError:
        raise GoogleApiError("unavailable") from None
    status = str(data.get("status") or "") if isinstance(data, dict) else ""
    if status == "ZERO_RESULTS":
        return []
    if status != "OK":
        logger.warning("Google Geocoding status %s", status[:40])
        if status in ("OVER_QUERY_LIMIT", "OVER_DAILY_LIMIT"):
            raise GoogleApiError("rate_limited")
        if status == "REQUEST_DENIED":
            raise GoogleApiError("request_denied")
        if status == "INVALID_REQUEST":
            return []
        raise GoogleApiError("unavailable")

    matches: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        types = set(item.get("types") or [])
        # With the country filter, an unknown place comes back as "India" itself.
        if types and types <= _TOO_BROAD | {"political"}:
            continue
        point = (item.get("geometry") or {}).get("location") or {}
        label = str(item.get("formatted_address") or "").strip()
        try:
            latitude, longitude = float(point["lat"]), float(point["lng"])
        except (KeyError, TypeError, ValueError):
            continue
        if not label or label in seen:
            continue
        seen.add(label)
        matches.append({"label": label, "latitude": latitude, "longitude": longitude})
        if len(matches) == MAX_MATCHES:
            break
    return matches
