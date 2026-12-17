import asyncio

import httpx
import pytest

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
            "Trip details are valid. Planning, live searches, and booking are "
            "not implemented yet; no data was saved."
        ),
    }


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
