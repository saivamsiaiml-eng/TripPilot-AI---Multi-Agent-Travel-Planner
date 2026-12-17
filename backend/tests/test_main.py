import asyncio
from decimal import Decimal

import httpx
import pytest

from app.agents import graph as graph_module
from app import main as main_module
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


def test_plan_reports_no_results_without_claiming_live_inventory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    destinations: list[str] = []

    def search_destination(destination: str) -> dict[str, object]:
        destinations.append(destination)
        return {
            "destination": destination,
            "latitude": 35.68,
            "longitude": 139.69,
            "activities": [],
            "accommodations": [],
        }

    monkeypatch.setattr(
        graph_module.place_search,
        "search",
        search_destination,
    )
    monkeypatch.setattr(
        graph_module.wikipedia_place_search,
        "search",
        lambda *_: [],
    )

    response = api_request("POST", "/api/v1/trips/plan", json=VALID_TRIP)

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "partial"
    assert result["flight"]["status"] == "not_configured"
    assert result["flight"]["results_count"] == 0
    assert result["accommodation"]["provider"] == "OpenStreetMap"
    assert result["activity"]["provider"] == "Wikipedia"
    assert result["accommodation"]["status"] == "no_results"
    assert result["activity"]["status"] == "no_results"
    assert result["accommodation"]["results_count"] == 0
    assert result["activity"]["results_count"] == 0
    assert result["budget"]["status"] == "allowance_only"
    assert result["budget"]["currency"] == "USD"
    assert Decimal(result["budget"]["budget_amount"]) == Decimal("2500")
    assert result["budget"]["trip_days"] == 11
    assert result["budget"]["nights"] == 10
    assert result["budget"]["travelers"] == 2
    assert Decimal(result["budget"]["per_traveler_budget"]) == Decimal("1250")
    assert Decimal(result["budget"]["daily_allowance"]) == Decimal("227.27")
    assert Decimal(
        result["budget"]["daily_allowance_per_traveler"]
    ) == Decimal("113.63")
    assert result["budget"]["estimated_total"] is None
    assert result["budget"]["remaining_budget"] is None
    assert result["itinerary"]["status"] == "empty"
    assert len(result["itinerary"]["days"]) == 11
    assert result["itinerary"]["days"][0]["date"] == "2027-05-10"
    assert result["itinerary"]["days"][-1]["date"] == "2027-05-20"
    assert all(not day["stops"] for day in result["itinerary"]["days"])
    assert destinations == ["Tokyo"]


def test_plan_returns_real_open_map_listing_shapes_without_inventory_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        graph_module.place_search,
        "search",
        lambda destination: {
            "destination": destination,
            "latitude": 35.68,
            "longitude": 139.69,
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
    assert result["activity"]["license_name"] == "Open Database License"
    assert result["activity"]["license_url"] == (
        "https://www.openstreetmap.org/copyright"
    )
    assert result["itinerary"]["status"] == "draft"
    assert result["itinerary"]["days"][0]["stops"][0]["name"] == "City Museum"
    assert "not route-" in result["itinerary"]["message"]


def test_plan_uses_wikipedia_references_when_overpass_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_search(_: str) -> dict[str, object]:
        from app.providers.openstreetmap import PlaceSearchError

        raise PlaceSearchError(
            "OpenStreetMap search timed out.",
            coordinates=(35.68, 139.69),
        )

    monkeypatch.setattr(graph_module.place_search, "search", fail_search)
    monkeypatch.setattr(
        graph_module.wikipedia_place_search,
        "search",
        lambda *_: [
            {
                "name": "Tokyo Station",
                "category": "Nearby Wikipedia article",
                "kind": "activity",
                "latitude": 35.6808,
                "longitude": 139.7669,
                "page_id": 364805,
                "source_url": "https://en.wikipedia.org/?curid=364805",
            }
        ],
    )

    response = api_request("POST", "/api/v1/trips/plan", json=VALID_TRIP)

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "partial"
    assert result["accommodation"]["status"] == "unavailable"
    assert result["accommodation"]["provider"] == "OpenStreetMap"
    assert result["activity"]["status"] == "available"
    assert result["activity"]["provider"] == "Wikipedia"
    assert result["activity"]["listings"][0]["page_id"] == 364805
    assert result["activity"]["listings"][0]["source_url"] == (
        "https://en.wikipedia.org/?curid=364805"
    )
    assert result["activity"]["attribution"] == "Wikipedia contributors"
    assert result["activity"]["license_name"] == "CC BY-SA"
    assert "not verified attractions" in result["activity"]["message"]
    assert result["itinerary"]["status"] == "empty"
    assert all(not day["stops"] for day in result["itinerary"]["days"])


def test_itinerary_prioritizes_osm_categories_matching_preferences(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        graph_module.place_search,
        "search",
        lambda destination: {
            "destination": destination,
            "latitude": 35.68,
            "longitude": 139.69,
            "activities": [
                {
                    "name": "City Cafe",
                    "category": "Cafe",
                    "kind": "activity",
                    "latitude": 35.6,
                    "longitude": 139.7,
                    "osm_type": "node",
                    "osm_id": 321,
                    "source_url": "https://www.openstreetmap.org/node/321",
                },
                {
                    "name": "City Museum",
                    "category": "Museum",
                    "kind": "activity",
                    "latitude": 35.7,
                    "longitude": 139.8,
                    "osm_type": "node",
                    "osm_id": 654,
                    "source_url": "https://www.openstreetmap.org/node/654",
                },
            ],
            "accommodations": [],
        },
    )

    response = api_request(
        "POST",
        "/api/v1/trips/plan",
        json={**VALID_TRIP, "preferences": ["Culture"]},
    )

    assert response.status_code == 200
    days = response.json()["itinerary"]["days"]
    assert days[0]["stops"][0]["name"] == "City Museum"
    assert days[1]["stops"][0]["name"] == "City Cafe"


def test_long_trip_keeps_budget_math_but_omits_large_itinerary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        graph_module.place_search,
        "search",
        lambda destination: {
            "destination": destination,
            "latitude": None,
            "longitude": None,
            "activities": [],
            "accommodations": [],
        },
    )

    response = api_request(
        "POST",
        "/api/v1/trips/plan",
        json={
            **VALID_TRIP,
            "departure_date": "2027-01-01",
            "return_date": "2027-04-01",
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["budget"]["trip_days"] == 91
    assert result["itinerary"]["status"] == "unavailable"
    assert result["itinerary"]["days"] == []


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


def test_test_checkout_requires_explicit_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checkout_calls: list[bool] = []
    monkeypatch.setattr(
        main_module,
        "create_test_checkout_session",
        lambda: checkout_calls.append(True),
    )

    response = api_request(
        "POST",
        "/api/v1/payments/test-checkout",
        json={"user_approved": False},
    )

    assert response.status_code == 422
    assert checkout_calls == []


def test_test_checkout_response_is_explicitly_a_test_not_a_booking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        main_module,
        "create_test_checkout_session",
        lambda: {
            "session_id": "cs_test_abc123",
            "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_abc123",
            "amount_total": 100,
            "currency": "usd",
        },
    )

    response = api_request(
        "POST",
        "/api/v1/payments/test-checkout",
        json={"user_approved": True},
    )

    assert response.status_code == 200
    assert response.json() == {
        "session_id": "cs_test_abc123",
        "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_abc123",
        "amount_total": 100,
        "currency": "usd",
        "mode": "test",
        "trip_booking_created": False,
    }


def test_test_checkout_reports_missing_test_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable() -> dict[str, str | int]:
        raise main_module.StripeCheckoutUnavailable(
            "Stripe test mode is not configured."
        )

    monkeypatch.setattr(main_module, "create_test_checkout_session", unavailable)

    response = api_request(
        "POST",
        "/api/v1/payments/test-checkout",
        json={"user_approved": True},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Stripe test mode is not configured."


def test_checkout_status_endpoint_uses_verified_stripe_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        main_module,
        "verify_test_checkout_session",
        lambda _: {
            "status": "paid",
            "amount_total": 100,
            "currency": "usd",
            "trip_booking_created": False,
            "message": (
                "Stripe verified the $1.00 test-mode transaction. No trip "
                "payment or booking was created."
            ),
        },
    )

    response = api_request(
        "GET",
        "/api/v1/payments/test-checkout/cs_test_abc123",
    )

    assert response.status_code == 200
    assert response.json()["status"] == "paid"
    assert response.json()["mode"] == "test"
    assert response.json()["trip_booking_created"] is False
