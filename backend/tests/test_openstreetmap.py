import time
from urllib.parse import parse_qs

import httpx
import pytest

from app.providers.openstreetmap import (
    NOMINATIM_URL,
    OVERPASS_URL,
    OpenStreetMapPlaceSearch,
    PlaceSearchError,
)


def make_service(
    handler,
) -> tuple[OpenStreetMapPlaceSearch, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def record_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    service = OpenStreetMapPlaceSearch(
        user_agent="TripPilotAI-test/0.1",
        transport=httpx.MockTransport(record_request),
        request_interval_seconds=0,
    )
    return service, requests


def sample_osm_response() -> dict[str, object]:
    return {
        "elements": [
            {
                "type": "node",
                "id": 123,
                "lat": 35.6,
                "lon": 139.7,
                "tags": {"name": "City Museum", "tourism": "museum"},
            },
            {
                "type": "way",
                "id": 456,
                "center": {"lat": 35.7, "lon": 139.8},
                "tags": {"name:en": "Example Hotel", "tourism": "hotel"},
            },
            {
                "type": "node",
                "id": 789,
                "lat": 35.8,
                "lon": 139.9,
                "tags": {"amenity": "cafe"},
            },
        ]
    }


def search_handler(request: httpx.Request) -> httpx.Response:
    if str(request.url).startswith(NOMINATIM_URL):
        return httpx.Response(
            200,
            json=[{"lat": "35.68", "lon": "139.69"}],
        )
    if str(request.url).startswith(OVERPASS_URL):
        return httpx.Response(200, json=sample_osm_response())
    return httpx.Response(404)


def test_search_geocodes_and_separates_named_activity_and_lodging_features() -> None:
    service, requests = make_service(search_handler)

    result = service.search("Tokyo")

    assert [request.url.host for request in requests] == [
        "nominatim.openstreetmap.org",
        "overpass-api.de",
    ]
    assert all(
        request.headers["User-Agent"] == "TripPilotAI-test/0.1"
        for request in requests
    )
    assert result["destination"] == "Tokyo"
    assert result["latitude"] == 35.68
    assert result["longitude"] == 139.69
    assert result["activities"] == [
        {
            "name": "City Museum",
            "category": "Museum",
            "kind": "activity",
            "latitude": 35.6,
            "longitude": 139.7,
            "osm_type": "node",
            "osm_id": 123,
            "source_url": "https://www.openstreetmap.org/node/123",
        }
    ]
    assert result["accommodations"][0]["name"] == "Example Hotel"
    assert result["accommodations"][0]["latitude"] == 35.7

    query = parse_qs(requests[1].content.decode())["data"][0]
    assert "around:5000,35.680000,139.690000" in query
    assert '["amenity"~' in query
    assert "out body center 100;" in query


def test_search_cache_avoids_repeating_upstream_requests_case_insensitively() -> None:
    service, requests = make_service(search_handler)

    first = service.search("Tokyo")
    second = service.search(" tokyo ")

    assert second == first
    assert len(requests) == 2


def test_search_can_switch_public_endpoints_without_changing_provider_code() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/search":
            return httpx.Response(
                200,
                json=[{"lat": "35.68", "lon": "139.69"}],
            )
        return httpx.Response(200, json=sample_osm_response())

    service = OpenStreetMapPlaceSearch(
        user_agent="TripPilotAI-test/0.1",
        nominatim_url="https://nominatim.example/search",
        overpass_url="https://overpass.example/interpreter",
        transport=httpx.MockTransport(handler),
        request_interval_seconds=0,
    )

    service.search("Tokyo")

    assert [request.url.host for request in requests] == [
        "nominatim.example",
        "overpass.example",
    ]


def test_search_serializes_public_upstream_requests_at_configured_interval() -> None:
    request_times: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        request_times.append(time.monotonic())
        return search_handler(request)

    requests: list[httpx.Request] = []

    def record_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    service = OpenStreetMapPlaceSearch(
        user_agent="TripPilotAI-test/0.1",
        transport=httpx.MockTransport(record_request),
        request_interval_seconds=0.02,
    )

    service.search("Tokyo")

    assert len(request_times) == 2
    assert request_times[1] - request_times[0] >= 0.015


def test_unknown_destination_returns_empty_lists_without_overpass_call() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(NOMINATIM_URL)
        return httpx.Response(200, json=[])

    service, requests = make_service(handler)

    result = service.search("A place that does not exist")

    assert result["activities"] == []
    assert result["accommodations"] == []
    assert result["latitude"] is None
    assert result["longitude"] is None
    assert len(requests) == 1


def test_rate_limit_error_is_reported_without_claiming_a_successful_search() -> None:
    service, _ = make_service(
        lambda _: httpx.Response(429, json={"error": "rate limited"})
    )

    with pytest.raises(PlaceSearchError, match="rate-limiting"):
        service.search("Tokyo")


def test_overpass_failure_preserves_geocoded_coordinates_for_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(NOMINATIM_URL):
            return httpx.Response(
                200,
                json=[{"lat": "35.68", "lon": "139.69"}],
            )
        return httpx.Response(502)

    service, _ = make_service(handler)

    with pytest.raises(PlaceSearchError, match="temporarily unavailable") as exc:
        service.search("Tokyo")

    assert exc.value.coordinates == (35.68, 139.69)


def test_invalid_geocoding_coordinates_are_reported() -> None:
    service, _ = make_service(
        lambda _: httpx.Response(200, json=[{"lat": "unknown", "lon": "1"}])
    )

    with pytest.raises(PlaceSearchError, match="invalid coordinates"):
        service.search("Tokyo")
