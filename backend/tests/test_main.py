import asyncio

import httpx
import pytest

from app.agents import graph as graph_module
from app.main import app

VALID_TRIP = {
    "origin": "Seattle",
    "destination": "Tokyo",
    "budget": 2500,
    "currency": "USD",
    "departure_date": "2027-05-10",
    "return_date": "2027-05-20",
    "travelers": 2,
    "preferences": ["Food and cafes", "Culture"],
}


def api_request(
    method: str,
    path: str,
    json: dict[str, object] | None = None,
) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.request(method, path, json=json)

    return asyncio.run(send_request())


def test_health_check_reports_service_status() -> None:
    response = api_request("GET", "/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "trippilot-api"}


def test_trip_validation_is_explicit_about_unimplemented_planning() -> None:
    response = api_request("POST", "/api/v1/trips/validate", json=VALID_TRIP)

    assert response.status_code == 200
    assert response.json() == {
        "status": "validated",
        "message": (
            "Trip details are valid. No live search, planning workflow, or save "
            "was performed."
        ),
    }


def test_plan_runs_open_data_classification_without_claiming_live_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    destinations: list[str] = []

    def search_destination(destination: str) -> dict[str, object]:
        destinations.append(destination)
        return {
            "destination": destination,
            "activities": [],
            "accommodations": [],
        }

    monkeypatch.setattr(
        graph_module.place_search,
        "search",
        search_destination,
    )

    response = api_request("POST", "/api/v1/trips/plan", json=VALID_TRIP)

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "partial"
    assert result["flight"]["status"] == "not_configured"
    assert result["flight"]["results_count"] == 0
    assert result["accommodation"]["provider"] == "OpenStreetMap"
    assert result["activity"]["provider"] == "OpenStreetMap"
    assert result["accommodation"]["status"] == "no_results"
    assert result["activity"]["status"] == "no_results"
    assert result["accommodation"]["results_count"] == 0
    assert result["activity"]["results_count"] == 0
    assert result["budget"]["status"] == "unavailable"
    assert result["budget"]["currency"] == "USD"
    assert result["budget"]["estimated_total"] is None
    assert result["budget"]["remaining_budget"] is None
    assert destinations == ["Tokyo"]


def test_plan_returns_real_open_map_listing_shapes_without_inventory_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        graph_module.place_search,
        "search",
        lambda destination: {
            "destination": destination,
            "activities": [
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
            ],
            "accommodations": [
                {
                    "name": "Example Hotel",
                    "category": "Hotel",
                    "kind": "accommodation",
                    "latitude": 35.7,
                    "longitude": 139.8,
                    "osm_type": "way",
                    "osm_id": 456,
                    "source_url": "https://www.openstreetmap.org/way/456",
                }
            ],
        },
    )

    response = api_request("POST", "/api/v1/trips/plan", json=VALID_TRIP)

    assert response.status_code == 200
    result = response.json()
    assert result["accommodation"]["results_count"] == 1
    assert result["accommodation"]["listings"][0]["name"] == "Example Hotel"
    assert "availability" in result["accommodation"]["message"]
    assert result["activity"]["results_count"] == 1
    assert result["activity"]["listings"][0]["name"] == "City Museum"
    assert result["activity"]["attribution"] == "© OpenStreetMap contributors"
    assert result["activity"]["license_url"] == (
        "https://www.openstreetmap.org/copyright"
    )


def test_plan_returns_service_unavailable_when_open_map_search_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_search(_: str) -> dict[str, object]:
        from app.providers.openstreetmap import PlaceSearchError

        raise PlaceSearchError("OpenStreetMap search timed out.")

    monkeypatch.setattr(graph_module.place_search, "search", fail_search)

    response = api_request("POST", "/api/v1/trips/plan", json=VALID_TRIP)

    assert response.status_code == 503
    assert response.json()["detail"] == "OpenStreetMap search timed out."


@pytest.mark.parametrize("return_date", ["2027-05-10", "2027-05-09"])
def test_trip_validation_rejects_return_date_on_or_before_departure(
    return_date: str,
) -> None:
    trip = {**VALID_TRIP, "return_date": return_date}

    response = api_request("POST", "/api/v1/trips/validate", json=trip)

    assert response.status_code == 422
    assert "Return date must be after departure date." in str(response.json())


def test_trip_validation_rejects_invalid_budget_and_traveler_count() -> None:
    for invalid_values in ({"budget": 0}, {"travelers": 13}):
        response = api_request(
            "POST",
            "/api/v1/trips/validate",
            json={**VALID_TRIP, **invalid_values},
        )

        assert response.status_code == 422
