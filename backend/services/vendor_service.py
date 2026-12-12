"""Nearby packaging vendor search.

Independent of the packaging calculators and the cost and material optimisation.
Vendors come only from Google Places. Nothing is invented, scored or stored:
when Google returns nothing usable, the answer is an honest status code and an
external Google Maps search link.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections import deque
from typing import Any
from urllib.parse import quote, urlencode

from services import geocoding_service, google_places_service
from services.google_places_service import GoogleApiError

RADIUS_OPTIONS_KM = (10, 25, 50)
ATTRIBUTION = "Google Maps"
DEFAULT_QUERY = "Packaging box manufacturers"

# Searches cost money, so they are limited per visitor and for the whole service.
SEARCH_LIMIT_PER_CLIENT = 6
DETAILS_LIMIT_PER_CLIENT = 20
GLOBAL_LIMIT = 60
WINDOW_SECONDS = 60.0
MAX_CONCURRENT_GOOGLE_CALLS = 4
MAX_TRACKED_CLIENTS = 5000

_lock = threading.Lock()
_calls: dict[str, deque[float]] = {}
_slots = threading.BoundedSemaphore(MAX_CONCURRENT_GOOGLE_CALLS)

_PLACE_ID = re.compile(r"^[A-Za-z0-9_-]{10,300}$")
_PACKAGING_NAME = re.compile(r"packag|carton|corrugat|box|paper|kraft|pulp|fibre|fiber|honeycomb|mailer|board", re.I)
_MOVERS = re.compile(r"packers\s*(and|&|n)?\s*movers|movers\s*(and|&|n)?\s*packers|relocation", re.I)
_UNRELATED_TYPES = {
    "moving_company", "courier_service", "post_office", "restaurant", "cafe", "bakery", "meal_takeaway", "meal_delivery",
    "lodging", "hotel", "hospital", "doctor", "pharmacy", "school", "university", "bank", "atm", "gas_station",
    "travel_agency", "real_estate_agency", "place_of_worship", "hindu_temple", "mosque", "church", "gym", "beauty_salon",
    "supermarket", "grocery_store", "clothing_store", "shopping_mall", "tourist_attraction", "bus_station", "train_station",
}


def reset_limits() -> None:
    """Forget recorded calls. Used by tests."""
    with _lock:
        _calls.clear()


def _allowed(bucket: str, limit: int) -> bool:
    now = time.monotonic()
    with _lock:
        if len(_calls) > MAX_TRACKED_CLIENTS:
            for key in [key for key, stamps in _calls.items() if not stamps or now - stamps[-1] > WINDOW_SECONDS]:
                del _calls[key]
        for key, cap in ((bucket, limit), ("*", GLOBAL_LIMIT)):
            stamps = _calls.setdefault(key, deque())
            while stamps and now - stamps[0] > WINDOW_SECONDS:
                stamps.popleft()
            if len(stamps) >= cap:
                return False
        _calls[bucket].append(now)
        _calls["*"].append(now)
        return True


def clean_text(value: str | None, limit: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f<>]", " ", value or "")).strip()[:limit]


def search_query(material: str | None, packaging_type: str | None = None) -> str:
    """The supplier search phrase for a recommended material. Only this phrase is sent to Google."""
    name = clean_text(material, 80)
    text = f"{name} {clean_text(packaging_type, 60)}".lower()
    if not text.strip():
        return DEFAULT_QUERY
    if "book mailer" in text or "book wrap" in text:
        return "Corrugated book mailer manufacturers"
    if "honeycomb" in text:
        return "Honeycomb paperboard packaging manufacturers"
    if re.search(r"mou?lded\s+(pulp|fibre|fiber)|pulp\s+tray", text):
        return "Molded fibre packaging manufacturers"
    if re.search(r"\b(5|five)[\s-]*ply\b|double[\s-]*wall|heavy[\s-]*duty", text):
        return "Heavy-duty corrugated box manufacturers"
    if re.search(r"\b(3|three)[\s-]*ply\b", text):
        return "3-ply corrugated carton manufacturers"
    corrugated = bool(re.search(r"corrugat|cardboard|carton|fefco|\brsc\b", text))
    if "recycled" in text and corrugated:
        return "Recycled corrugated packaging manufacturers"
    if "kraft" in text:
        return "Kraft paper packaging manufacturers"
    if corrugated:
        return "Corrugated box manufacturers"
    return f"{name} packaging manufacturers" if name else DEFAULT_QUERY


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (great-circle) distance. It is not a road distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1.0, math.sqrt(a)))


def fallback_url(query: str, place: str | None) -> str:
    """An ordinary Google Maps search the user can open. It is not a vendor recommendation."""
    text = f"{query} near {place}" if place else query
    return "https://www.google.com/maps/search/?" + urlencode({"api": "1", "query": text}, quote_via=quote)


def _related(place: dict[str, Any]) -> bool:
    name = str((place.get("displayName") or {}).get("text") or "")
    if _MOVERS.search(name):
        return False
    types = {str(item) for item in place.get("types") or []} | {str(place.get("primaryType") or "")}
    return not (types & _UNRELATED_TYPES) or bool(_PACKAGING_NAME.search(name))


def _attributions(items: Any) -> list[dict[str, str]]:
    result = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("provider"):
            uri = str(item.get("providerUri") or "")
            result.append({"provider": str(item["provider"])[:120], "url": uri if uri.startswith("https://") else ""})
    return result


def _vendor(place: dict[str, Any], latitude: float, longitude: float, requirement: str) -> dict[str, Any] | None:
    place_id = str(place.get("id") or "")
    name = str((place.get("displayName") or {}).get("text") or "").strip()
    point = place.get("location") or {}
    try:
        lat, lng = float(point["latitude"]), float(point["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not _PLACE_ID.match(place_id) or not name:
        return None
    address = str(place.get("formattedAddress") or "").strip()
    maps_url = str(place.get("googleMapsUri") or "")
    destination = {"api": "1", "destination": f"{name}, {address}" if address else name, "destination_place_id": place_id}
    return {
        "place_id": place_id,
        "name": name,
        "address": address,
        "business_status": str(place.get("businessStatus") or "") or None,
        "maps_url": maps_url if maps_url.startswith("https://") else None,
        "directions_url": "https://www.google.com/maps/dir/?" + urlencode(destination, quote_via=quote),
        "distance_km": round(distance_km(latitude, longitude, lat, lng), 1),
        "distance_type": "straight_line",
        # Google lists the business; nothing shows it can make this packaging.
        "match": "potential",
        "requirement": requirement,
        "attributions": _attributions(place.get("attributions")),
    }


def select_vendors(places: list[dict[str, Any]], latitude: float, longitude: float, radius_km: float, requirement: str, limit: int) -> list[dict[str, Any]]:
    """Drop closed, unrelated, duplicate and out-of-area places; nearest first."""
    seen: set[str] = set()
    vendors: list[dict[str, Any]] = []
    for place in places:
        if place.get("businessStatus") == "CLOSED_PERMANENTLY" or not _related(place):
            continue
        vendor = _vendor(place, latitude, longitude, requirement)
        if not vendor or vendor["place_id"] in seen or vendor["distance_km"] > radius_km:
            continue
        seen.add(vendor["place_id"])
        vendors.append(vendor)
    vendors.sort(key=lambda item: item["distance_km"])
    return vendors[:limit]


def _result(status: str, *, query: str, material: str, packaging_type: str, radius_km: int, place: str | None, **extra: Any) -> dict[str, Any]:
    return {
        "status": status,
        "search_material": material or None,
        "packaging_type": packaging_type or None,
        "search_query": query,
        "radius_km": radius_km,
        "resolved_location": extra.pop("resolved_location", None),
        "vendors": extra.pop("vendors", []),
        "location_matches": extra.pop("location_matches", []),
        "attribution": ATTRIBUTION,
        "fallback_url": fallback_url(query, place),
        **extra,
    }


def search(
    *,
    client: str,
    location_text: str | None,
    latitude: float | None,
    longitude: float | None,
    location_label: str | None,
    radius_km: int | None,
    language: str,
    material: str | None,
    packaging_type: str | None,
) -> dict[str, Any]:
    config = google_places_service.settings()
    radius = radius_km if radius_km in RADIUS_OPTIONS_KM else config["default_radius_km"]
    material_name = clean_text(material, 80)
    kind = clean_text(packaging_type, 60)
    query = search_query(material_name, kind)
    typed = clean_text(location_text, 120)
    label = clean_text(location_label, 200) or None
    has_point = latitude is not None and longitude is not None
    place = label or typed or (f"{latitude:.4f},{longitude:.4f}" if has_point else None)
    base = {"query": query, "material": material_name, "packaging_type": kind, "radius_km": radius, "place": place}

    if not config["enabled"] or not config["key"]:
        return _result("not_configured", **base)
    if not _allowed(f"search:{client}", SEARCH_LIMIT_PER_CLIENT):
        return _result("rate_limited", **base)
    if not _slots.acquire(timeout=2):
        return _result("rate_limited", **base)
    try:
        if has_point:
            point = {"label": label, "latitude": float(latitude), "longitude": float(longitude), "source": "selected" if label else "device"}  # type: ignore[arg-type]
        else:
            matches = geocoding_service.geocode(typed, language)
            if not matches:
                return _result("location_not_found", **base)
            if len(matches) > 1:
                # Never choose for the user when the name fits more than one place.
                return _result("location_ambiguous", location_matches=matches, **base)
            point = {**matches[0], "source": "typed"}
            base["place"] = point["label"]
        places = google_places_service.text_search(query, point["latitude"], point["longitude"], radius, language)
    except GoogleApiError as exc:
        return _result(exc.code, **base)
    finally:
        _slots.release()

    vendors = select_vendors(places, point["latitude"], point["longitude"], radius, material_name or query, config["max_results"])
    larger = next((value for value in RADIUS_OPTIONS_KM if value > radius), None)
    return _result(
        "success" if vendors else "no_results",
        vendors=vendors,
        resolved_location=point,
        larger_radius_km=None if vendors else larger,
        **base,
    )


def details(*, client: str, place_id: str, language: str) -> dict[str, Any]:
    """Phone, website and rating for one vendor, fetched only when the user asks."""
    empty = {"place_id": place_id, "phone": None, "phone_international": None, "website": None, "rating": None, "rating_count": None, "attribution": ATTRIBUTION, "attributions": []}
    if not google_places_service.is_configured():
        return {**empty, "status": "not_configured"}
    if not _allowed(f"details:{client}", DETAILS_LIMIT_PER_CLIENT):
        return {**empty, "status": "rate_limited"}
    if not _slots.acquire(timeout=2):
        return {**empty, "status": "rate_limited"}
    try:
        data = google_places_service.place_details(place_id, language)
    except GoogleApiError as exc:
        return {**empty, "status": exc.code}
    finally:
        _slots.release()
    website = str(data.get("websiteUri") or "")
    rating, count = data.get("rating"), data.get("userRatingCount")
    return {
        **empty,
        "status": "success",
        "phone": str(data.get("nationalPhoneNumber") or "")[:40] or None,
        "phone_international": str(data.get("internationalPhoneNumber") or "")[:40] or None,
        "website": website if re.match(r"^https?://", website) else None,
        "rating": float(rating) if isinstance(rating, (int, float)) else None,
        "rating_count": int(count) if isinstance(count, (int, float)) else None,
        "attributions": _attributions(data.get("attributions")),
    }
