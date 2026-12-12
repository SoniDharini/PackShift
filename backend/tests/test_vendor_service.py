"""Vendor search tests. Every Google response here is mocked; no network call is made."""

from __future__ import annotations

import logging
from typing import Any

import pytest
import requests

from services import geocoding_service, google_places_service, vendor_service

KEY = "test-google-key-0123456789"
AHMEDABAD = {"lat": 23.0225, "lng": 72.5714}


class FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def place(place_id: str, name: str, lat: float, lng: float, **extra: Any) -> dict[str, Any]:
    return {
        "id": place_id,
        "displayName": {"text": name},
        "formattedAddress": f"{name} Road, Ahmedabad, Gujarat",
        "location": {"latitude": lat, "longitude": lng},
        "businessStatus": "OPERATIONAL",
        "googleMapsUri": f"https://maps.google.com/?cid={place_id}",
        "types": ["manufacturer", "establishment"],
        **extra,
    }


def geocode_ok(*labels: str) -> dict[str, Any]:
    labels = labels or ("Ahmedabad, Gujarat, India",)
    return {
        "status": "OK",
        "results": [
            {"formatted_address": label, "types": ["locality", "political"], "geometry": {"location": {"lat": AHMEDABAD["lat"] + index, "lng": AHMEDABAD["lng"]}}}
            for index, label in enumerate(labels)
        ],
    }


class Google:
    """Stands in for `requests`, recording every outgoing call."""

    def __init__(self) -> None:
        self.geocode: Any = geocode_ok()
        self.places: Any = {"places": []}
        self.details: Any = {}
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"method": "GET", "url": url, **kwargs})
        return self._reply(self.geocode)

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        return self._reply(self.places if method == "POST" else self.details)

    @staticmethod
    def _reply(value: Any) -> FakeResponse:
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, FakeResponse) else FakeResponse(value)


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> Google:
    fake = Google()
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", KEY)
    monkeypatch.setenv("GOOGLE_PLACES_ENABLED", "true")
    monkeypatch.delenv("GOOGLE_PLACES_MAX_RESULTS", raising=False)
    monkeypatch.setattr(geocoding_service.requests, "get", fake.get)
    monkeypatch.setattr(google_places_service.requests, "request", fake.request)
    vendor_service.reset_limits()
    return fake


def search(client, **body: Any) -> dict[str, Any]:
    payload = {"location_text": "Ahmedabad", "material": "Standard corrugated board", **body}
    response = client.post("/api/vendors/search", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    ("material", "expected"),
    [
        ("Standard corrugated board", "Corrugated box manufacturers"),
        ("Corrugated cardboard", "Corrugated box manufacturers"),
        ("Recycled-content corrugated board", "Recycled corrugated packaging manufacturers"),
        ("3-ply corrugated board", "3-ply corrugated carton manufacturers"),
        ("5 ply corrugated board", "Heavy-duty corrugated box manufacturers"),
        ("Kraft paper", "Kraft paper packaging manufacturers"),
        ("Corrugated book mailer", "Corrugated book mailer manufacturers"),
        ("Honeycomb paperboard", "Honeycomb paperboard packaging manufacturers"),
        ("Molded pulp tray", "Molded fibre packaging manufacturers"),
        ("Bagasse", "Bagasse packaging manufacturers"),
        ("", "Packaging box manufacturers"),
    ],
)
def test_search_query_follows_the_recommended_material(material: str, expected: str) -> None:
    assert vendor_service.search_query(material) == expected


def test_search_returns_nearest_relevant_vendors(client, google: Google) -> None:
    google.places = {
        "places": [
            place("ChIJfar0000001", "Far Cartons", 23.20, 72.60),
            place("ChIJnear000001", "Near Corrugators", 23.03, 72.58, attributions=[{"provider": "Listing Co", "providerUri": "https://example.com/l"}]),
        ]
    }
    body = search(client, radius_km=25, language="hi")

    assert body["status"] == "success"
    assert [item["name"] for item in body["vendors"]] == ["Near Corrugators", "Far Cartons"]
    first = body["vendors"][0]
    assert first["match"] == "potential"
    assert first["distance_type"] == "straight_line" and 0 < first["distance_km"] < 3
    assert first["maps_url"].startswith("https://")
    assert "destination_place_id=ChIJnear000001" in first["directions_url"]
    assert first["attributions"] == [{"provider": "Listing Co", "url": "https://example.com/l"}]
    assert "phone" not in first and "rating" not in first and "score" not in first
    assert body["attribution"] == "Google Maps"
    assert body["search_query"] == "Corrugated box manufacturers"
    assert body["resolved_location"]["label"] == "Ahmedabad, Gujarat, India"
    assert body["fallback_url"].startswith("https://www.google.com/maps/search/?api=1&query=Corrugated%20box%20manufacturers%20near%20Ahmedabad")

    geocode_call, places_call = google.calls
    assert geocode_call["params"]["address"] == "Ahmedabad" and geocode_call["params"]["components"] == "country:IN"
    assert places_call["url"] == google_places_service.TEXT_SEARCH_URL
    assert places_call["headers"]["X-Goog-Api-Key"] == KEY
    mask = places_call["headers"]["X-Goog-FieldMask"]
    assert "*" not in mask and "Phone" not in mask and "rating" not in mask
    sent = places_call["json"]
    assert sent["textQuery"] == "Corrugated box manufacturers" and sent["languageCode"] == "hi"
    assert sent["locationBias"]["circle"]["radius"] == 25000


def test_only_the_supplier_phrase_is_sent_to_google(client, google: Google) -> None:
    google.places = {"places": [place("ChIJnear000001", "Near Corrugators", 23.03, 72.58)]}
    search(client, material="Recycled-content corrugated board", packaging_type="Regular slotted carton")
    sent = google.calls[-1]["json"]
    assert set(sent) == {"textQuery", "languageCode", "regionCode", "pageSize", "rankPreference", "locationBias"}
    assert sent["textQuery"] == "Recycled corrugated packaging manufacturers"


def test_private_packaging_fields_are_rejected(client, google: Google) -> None:
    response = client.post("/api/vendors/search", json={"location_text": "Ahmedabad", "unit_cost_inr": 12.5, "product_name": "Mug"})
    assert response.status_code == 422
    assert google.calls == []


def test_closed_unrelated_duplicate_and_distant_places_are_removed(client, google: Google) -> None:
    google.places = {
        "places": [
            place("ChIJgood000001", "Good Box Works", 23.03, 72.58),
            place("ChIJgood000001", "Good Box Works", 23.03, 72.58),
            place("ChIJclosed0001", "Closed Cartons", 23.03, 72.58, businessStatus="CLOSED_PERMANENTLY"),
            place("ChIJmovers0001", "Sharma Packers and Movers", 23.03, 72.58, types=["moving_company"]),
            place("ChIJfood000001", "Paradise Biryani", 23.03, 72.58, types=["restaurant"], primaryType="restaurant"),
            place("ChIJmumbai0001", "Mumbai Corrugators", 19.07, 72.87),
            place("ChIJtemp000001", "Paused Packaging", 23.04, 72.59, businessStatus="CLOSED_TEMPORARILY"),
            {"id": "ChIJnoloc00001", "displayName": {"text": "No Location Boxes"}},
        ]
    }
    body = search(client, radius_km=10)
    assert [item["name"] for item in body["vendors"]] == ["Good Box Works", "Paused Packaging"]
    assert body["vendors"][1]["business_status"] == "CLOSED_TEMPORARILY"


def test_at_most_five_vendors_are_returned(client, google: Google, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_PLACES_MAX_RESULTS", "50")
    google.places = {"places": [place(f"ChIJvendor{index:04d}", f"Box Maker {index}", 23.03 + index / 1000, 72.58) for index in range(12)]}
    assert len(search(client)["vendors"]) == 5


def test_no_vendors_offers_a_larger_area_without_applying_it(client, google: Google) -> None:
    body = search(client, radius_km=10)
    assert body["status"] == "no_results" and body["vendors"] == []
    assert body["radius_km"] == 10 and body["larger_radius_km"] == 25
    assert body["fallback_url"].startswith("https://www.google.com/maps/search/?api=1&query=")
    assert len([call for call in google.calls if call["method"] == "POST"]) == 1


def test_default_radius_is_25_km(client, google: Google) -> None:
    assert search(client)["radius_km"] == 25


def test_ambiguous_location_is_never_chosen_silently(client, google: Google) -> None:
    google.geocode = geocode_ok("Rampur, Uttar Pradesh, India", "Rampur, Himachal Pradesh, India")
    body = search(client, location_text="Rampur")
    assert body["status"] == "location_ambiguous"
    assert [item["label"] for item in body["location_matches"]] == ["Rampur, Uttar Pradesh, India", "Rampur, Himachal Pradesh, India"]
    assert body["vendors"] == []
    assert all(call["method"] == "GET" for call in google.calls)

    google.places = {"places": [place("ChIJnear000001", "Near Corrugators", 23.03, 72.58)]}
    chosen = body["location_matches"][0]
    picked = search(client, location_text=None, latitude=chosen["latitude"], longitude=chosen["longitude"], location_label=chosen["label"])
    assert picked["status"] == "success" and picked["resolved_location"]["label"] == chosen["label"]


@pytest.mark.parametrize(
    "geocode",
    [
        {"status": "ZERO_RESULTS", "results": []},
        {"status": "OK", "results": [{"formatted_address": "India", "types": ["country", "political"], "geometry": {"location": {"lat": 20.6, "lng": 78.9}}}]},
    ],
)
def test_unknown_place_or_pin_is_reported(client, google: Google, geocode: dict[str, Any]) -> None:
    google.geocode = geocode
    body = search(client, location_text="000000")
    assert body["status"] == "location_not_found" and body["vendors"] == []
    assert len(google.calls) == 1


def test_device_coordinates_skip_geocoding(client, google: Google) -> None:
    google.places = {"places": [place("ChIJnear000001", "Near Corrugators", 23.03, 72.58)]}
    body = search(client, location_text=None, latitude=23.0225, longitude=72.5714)
    assert body["status"] == "success" and body["resolved_location"]["source"] == "device"
    assert [call["method"] for call in google.calls] == ["POST"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"location_text": " "},
        {"location_text": "x" * 121},
        {"latitude": 23.0},
        {"latitude": 123.0, "longitude": 72.0},
        {"location_text": "Ahmedabad", "radius_km": 500},
        {"location_text": "Ahmedabad", "language": "fr"},
    ],
)
def test_invalid_requests_never_reach_google(client, google: Google, body: dict[str, Any]) -> None:
    assert client.post("/api/vendors/search", json=body).status_code == 422
    assert google.calls == []


@pytest.mark.parametrize("enabled, key", [("true", ""), ("false", KEY)])
def test_missing_or_disabled_key_makes_no_request(client, google: Google, monkeypatch: pytest.MonkeyPatch, enabled: str, key: str) -> None:
    monkeypatch.setenv("GOOGLE_PLACES_ENABLED", enabled)
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", key)
    body = search(client)
    assert body["status"] == "not_configured" and body["vendors"] == []
    assert "Ahmedabad" in body["fallback_url"]
    assert client.get("/api/vendors/details/ChIJnear000001").json()["status"] == "not_configured"
    assert google.calls == []


@pytest.mark.parametrize(
    ("places", "status"),
    [
        (FakeResponse({"error": {"status": "INVALID_ARGUMENT", "message": f"API key not valid: {KEY}"}}, 400), "request_denied"),
        (FakeResponse({"error": {"status": "PERMISSION_DENIED", "message": "Places API (New) has not been used in project"}}, 403), "request_denied"),
        (FakeResponse({"error": {"status": "RESOURCE_EXHAUSTED"}}, 429), "rate_limited"),
        (FakeResponse({"error": {"status": "UNAVAILABLE"}}, 503), "unavailable"),
        (FakeResponse(ValueError("not json")), "unavailable"),
        (requests.Timeout(f"timed out ?key={KEY}"), "timeout"),
        (requests.ConnectionError(f"failed ?key={KEY}"), "unavailable"),
    ],
)
def test_places_failures_give_a_status_and_never_leak_the_key(client, google: Google, caplog: pytest.LogCaptureFixture, places: Any, status: str) -> None:
    google.places = places
    with caplog.at_level(logging.DEBUG):
        response = client.post("/api/vendors/search", json={"location_text": "Ahmedabad"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == status and body["vendors"] == []
    assert body["fallback_url"].startswith("https://www.google.com/maps/search/")
    assert KEY not in response.text and KEY not in caplog.text


@pytest.mark.parametrize(
    ("geocode", "status"),
    [
        ({"status": "REQUEST_DENIED", "error_message": f"The provided API key is invalid. {KEY}"}, "request_denied"),
        ({"status": "OVER_QUERY_LIMIT"}, "rate_limited"),
        ({"status": "OVER_DAILY_LIMIT", "error_message": "Billing has not been enabled"}, "rate_limited"),
        ({"status": "UNKNOWN_ERROR"}, "unavailable"),
        ({"status": "INVALID_REQUEST"}, "location_not_found"),
        (FakeResponse({}, 403), "request_denied"),
        (requests.Timeout(f"https://maps.googleapis.com/?key={KEY}"), "timeout"),
        (requests.ConnectionError(f"https://maps.googleapis.com/?key={KEY}"), "unavailable"),
    ],
)
def test_geocoding_failures_give_a_status_and_never_leak_the_key(client, google: Google, caplog: pytest.LogCaptureFixture, geocode: Any, status: str) -> None:
    google.geocode = geocode
    with caplog.at_level(logging.DEBUG):
        response = client.post("/api/vendors/search", json={"location_text": "Ahmedabad"})
    assert response.json()["status"] == status
    assert KEY not in response.text and KEY not in caplog.text
    assert len(google.calls) == 1


def test_search_is_rate_limited_per_visitor(client, google: Google) -> None:
    google.places = {"places": [place("ChIJnear000001", "Near Corrugators", 23.03, 72.58)]}
    statuses = [search(client)["status"] for _ in range(vendor_service.SEARCH_LIMIT_PER_CLIENT + 1)]
    assert statuses[:-1] == ["success"] * vendor_service.SEARCH_LIMIT_PER_CLIENT
    assert statuses[-1] == "rate_limited"
    assert len(google.calls) == 2 * vendor_service.SEARCH_LIMIT_PER_CLIENT


def test_details_are_fetched_on_demand_with_a_narrow_field_mask(client, google: Google) -> None:
    google.details = {
        "nationalPhoneNumber": "079 1234 5678",
        "internationalPhoneNumber": "+91 79 1234 5678",
        "websiteUri": "https://nearcorrugators.example",
        "rating": 4.4,
        "userRatingCount": 31,
    }
    body = client.get("/api/vendors/details/ChIJnear000001?language=hi").json()
    assert body == {
        "status": "success",
        "place_id": "ChIJnear000001",
        "phone": "079 1234 5678",
        "phone_international": "+91 79 1234 5678",
        "website": "https://nearcorrugators.example",
        "rating": 4.4,
        "rating_count": 31,
        "attribution": "Google Maps",
        "attributions": [],
    }
    call = google.calls[0]
    assert call["method"] == "GET" and call["url"].endswith("/v1/places/ChIJnear000001")
    assert call["headers"]["X-Goog-FieldMask"] == google_places_service.DETAILS_FIELD_MASK
    assert "*" not in call["headers"]["X-Goog-FieldMask"]


def test_missing_contact_fields_stay_empty_and_unsafe_links_are_dropped(client, google: Google) -> None:
    google.details = {"websiteUri": "javascript:alert(1)"}
    body = client.get("/api/vendors/details/ChIJnear000001").json()
    assert body["status"] == "success"
    assert body["phone"] is None and body["website"] is None and body["rating"] is None


def test_details_reject_a_malformed_place_id(client, google: Google) -> None:
    assert client.get("/api/vendors/details/bad id!").status_code == 422
    assert google.calls == []


def test_health_check_and_optimisation_routes_do_not_call_google(client, google: Google) -> None:
    assert client.get("/health").json()["status"] == "ok"
    assert google.calls == []


def test_distance_is_straight_line() -> None:
    # Ahmedabad to Vadodara is roughly 100 km in a straight line.
    assert 95 < vendor_service.distance_km(23.0225, 72.5714, 22.3072, 73.1812) < 110
