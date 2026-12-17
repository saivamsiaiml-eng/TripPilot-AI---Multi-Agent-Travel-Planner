import httpx
import pytest

from app.providers.wikipedia import (
    WIKIPEDIA_API_URL,
    WikipediaPlaceSearch,
    WikipediaSearchError,
)


def sample_wikipedia_response() -> dict[str, object]:
    return {
        "query": {
            "geosearch": [
                {
                    "pageid": 364805,
                    "title": "Tokyo Station",
                    "lat": 35.68083333333333,
                    "lon": 139.76694444444445,
                    "dist": 47.7,
                },
                {
                    "pageid": 385031,
                    "title": "Marunouchi",
                    "lat": 35.6814,
                    "lon": 139.7658,
                    "dist": 121.1,
                },
            ]
        }
    }


def make_service(
    handler,
) -> tuple[WikipediaPlaceSearch, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def record_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    service = WikipediaPlaceSearch(
        user_agent="TripPilotAI-test/0.1 (https://example.test)",
        transport=httpx.MockTransport(record_request),
        request_interval_seconds=0,
    )
    return service, requests


def test_search_returns_nearby_article_links_and_uses_geosearch() -> None:
    service, requests = make_service(
        lambda _: httpx.Response(200, json=sample_wikipedia_response())
    )

    listings = service.search(35.681236, 139.767125)

    assert len(requests) == 1
    request = requests[0]
    assert request.url.host == "en.wikipedia.org"
    assert request.headers["User-Agent"] == (
        "TripPilotAI-test/0.1 (https://example.test)"
    )
    assert request.url.params["list"] == "geosearch"
    assert request.url.params["gscoord"] == "35.681236|139.767125"
    assert request.url.params["gsradius"] == "5000"
    assert [listing["name"] for listing in listings] == [
        "Tokyo Station",
        "Marunouchi",
    ]
    assert listings[0] == {
        "name": "Tokyo Station",
        "category": "Nearby Wikipedia article",
        "kind": "activity",
        "latitude": 35.68083333333333,
        "longitude": 139.76694444444445,
        "page_id": 364805,
        "source_url": "https://en.wikipedia.org/?curid=364805",
    }


def test_search_caches_results_for_the_same_rounded_coordinates() -> None:
    service, requests = make_service(
        lambda _: httpx.Response(200, json=sample_wikipedia_response())
    )

    first = service.search(35.6812361, 139.7671251)
    second = service.search(35.6812362, 139.7671252)

    assert first == second
    assert len(requests) == 1


def test_search_rejects_invalid_coordinates_before_requesting() -> None:
    service, requests = make_service(
        lambda _: httpx.Response(200, json=sample_wikipedia_response())
    )

    with pytest.raises(ValueError, match="valid latitude and longitude"):
        service.search(91, 0)

    assert requests == []


def test_search_reports_rate_limits_without_success_shaped_results() -> None:
    service, _ = make_service(
        lambda _: httpx.Response(429, json={"error": "rate limited"})
    )

    with pytest.raises(WikipediaSearchError, match="rate-limiting"):
        service.search(35.681236, 139.767125)


def test_search_rejects_unexpected_api_payload() -> None:
    service, _ = make_service(
        lambda _: httpx.Response(200, json={"query": {"pages": []}})
    )

    with pytest.raises(WikipediaSearchError, match="unexpected response"):
        service.search(35.681236, 139.767125)


def test_search_can_use_an_alternate_api_url() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"query": {"geosearch": []}})

    service = WikipediaPlaceSearch(
        user_agent="TripPilotAI-test/0.1",
        api_url="https://wikipedia.example/api",
        transport=httpx.MockTransport(handler),
        request_interval_seconds=0,
    )

    assert service.search(35.681236, 139.767125) == []
    assert requests[0].url.host == "wikipedia.example"
    assert requests[0].url != httpx.URL(WIKIPEDIA_API_URL)
