from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from app.providers.openstreetmap import (
    OSM_ATTRIBUTION,
    OSM_LICENSE_URL,
    PlaceListing,
    PlaceSearchError,
    PlaceSearchResult,
    place_search,
)
from app.providers.wikipedia import (
    WIKIPEDIA_ATTRIBUTION,
    WIKIPEDIA_LICENSE_NAME,
    WIKIPEDIA_LICENSE_URL,
    WikipediaListing,
    WikipediaSearchError,
    wikipedia_place_search,
)


class TripCriteria(TypedDict):
    origin: str
    destination: str
    budget: Decimal
    currency: str
    departure_date: date
    return_date: date
    travelers: int
    preferences: list[str]


class SpecialistReport(TypedDict):
    status: Literal["not_configured"]
    results_count: Literal[0]
    message: str


class PlaceSearchReport(TypedDict):
    status: Literal["available", "no_results", "unavailable"]
    provider: Literal["OpenStreetMap", "Wikipedia"]
    results_count: int
    message: str
    listings: list[PlaceListing | WikipediaListing]
    attribution: str
    license_url: str
    license_name: str


class BudgetReport(TypedDict):
    status: Literal["allowance_only"]
    currency: str
    budget_amount: Decimal
    trip_days: int
    nights: int
    travelers: int
    per_traveler_budget: Decimal
    daily_allowance: Decimal
    daily_allowance_per_traveler: Decimal
    estimated_total: None
    remaining_budget: None
    message: str


class ItineraryDay(TypedDict):
    day_number: int
    date: date
    stops: list[PlaceListing | WikipediaListing]


class ItineraryReport(TypedDict):
    status: Literal["draft", "empty", "unavailable"]
    days: list[ItineraryDay]
    message: str


class PlannerState(TypedDict, total=False):
    trip: TripCriteria
    flight: SpecialistReport
    open_data_places: PlaceSearchResult
    open_data_error: str
    destination_coordinates: tuple[float, float] | None
    accommodation: PlaceSearchReport
    activity: PlaceSearchReport
    budget: BudgetReport
    itinerary: ItineraryReport
    status: Literal["running", "partial"]
    summary: str


def supervisor_node(_: PlannerState) -> dict[str, Literal["running"]]:
    return {"status": "running"}


def dispatch_specialists(state: PlannerState) -> list[Send]:
    trip = state["trip"]
    return [
        Send("flight_agent", {"trip": trip}),
        Send("open_data_lookup", {"trip": trip}),
    ]


def flight_agent(_: PlannerState) -> dict[str, SpecialistReport]:
    return {
        "flight": {
            "status": "not_configured",
            "results_count": 0,
            "message": "No flight provider is configured; no live search was performed.",
        }
    }


def open_data_lookup(state: PlannerState) -> dict[str, object]:
    try:
        places = place_search.search(state["trip"]["destination"])
    except PlaceSearchError as exc:
        return {
            "open_data_error": str(exc),
            "destination_coordinates": exc.coordinates,
        }
    return {
        "open_data_places": places,
        "destination_coordinates": (
            (places["latitude"], places["longitude"])
            if places["latitude"] is not None
            and places["longitude"] is not None
            else None
        ),
    }


def dispatch_place_agents(state: PlannerState) -> list[Send]:
    agent_state = {
        "trip": state["trip"],
        "open_data_places": state.get("open_data_places"),
        "open_data_error": state.get("open_data_error"),
        "destination_coordinates": state.get("destination_coordinates"),
    }
    return [
        Send("accommodation_agent", agent_state),
        Send("activity_agent", agent_state),
    ]


def accommodation_agent(
    state: PlannerState,
) -> dict[str, PlaceSearchReport]:
    result = state.get("open_data_places")
    if result is None:
        message = state.get("open_data_error") or (
            "OpenStreetMap lodging data is unavailable because the destination "
            "could not be geocoded."
        )
        return {
            "accommodation": {
                "status": "unavailable",
                "provider": "OpenStreetMap",
                "results_count": 0,
                "message": message,
                "listings": [],
                "attribution": OSM_ATTRIBUTION,
                "license_url": OSM_LICENSE_URL,
                "license_name": "Open Database License",
            }
        }

    listings = result["accommodations"]
    count = len(listings)
    return {
        "accommodation": {
            "status": "available" if count else "no_results",
            "provider": "OpenStreetMap",
            "results_count": count,
            "message": (
                f"Found {count} mapped lodging location(s) near "
                f"{result['destination']}. Room availability, prices, and "
                "ratings are not provided."
                if count
                else (
                    "No mapped lodging locations were found near this "
                    "destination. Room availability and prices are not "
                    "provided by OpenStreetMap."
                )
            ),
            "listings": listings,
            "attribution": OSM_ATTRIBUTION,
            "license_url": OSM_LICENSE_URL,
            "license_name": "Open Database License",
        }
    }


def activity_agent(state: PlannerState) -> dict[str, PlaceSearchReport]:
    result = state.get("open_data_places")
    osm_listings = result["activities"] if result is not None else []
    if osm_listings:
        return {
            "activity": {
                "status": "available",
                "provider": "OpenStreetMap",
                "results_count": len(osm_listings),
                "message": (
                    f"Found {len(osm_listings)} mapped attraction, park, or "
                    f"dining location(s) near {result['destination']}. "
                    "Listings are not ratings, reservations, or availability."
                ),
                "listings": osm_listings,
                "attribution": OSM_ATTRIBUTION,
                "license_url": OSM_LICENSE_URL,
                "license_name": "Open Database License",
            }
        }

    coordinates = state.get("destination_coordinates")
    if coordinates is None:
        message = state.get("open_data_error") or (
            "Nearby activity references are unavailable because the "
            "destination could not be geocoded."
        )
        return {
            "activity": {
                "status": "unavailable",
                "provider": "Wikipedia",
                "results_count": 0,
                "message": message,
                "listings": [],
                "attribution": WIKIPEDIA_ATTRIBUTION,
                "license_url": WIKIPEDIA_LICENSE_URL,
                "license_name": WIKIPEDIA_LICENSE_NAME,
            }
        }

    try:
        wikipedia_listings = wikipedia_place_search.search(*coordinates)
    except WikipediaSearchError as exc:
        return {
            "activity": {
                "status": "unavailable",
                "provider": "Wikipedia",
                "results_count": 0,
                "message": str(exc),
                "listings": [],
                "attribution": WIKIPEDIA_ATTRIBUTION,
                "license_url": WIKIPEDIA_LICENSE_URL,
                "license_name": WIKIPEDIA_LICENSE_NAME,
            }
        }

    count = len(wikipedia_listings)
    destination = (
        result["destination"]
        if result is not None
        else state["trip"]["destination"]
    )
    return {
        "activity": {
            "status": "available" if count else "no_results",
            "provider": "Wikipedia",
            "results_count": count,
            "message": (
                f"Found {count} nearby English Wikipedia article(s) around "
                f"{destination}. These are informational references, not "
                "verified attractions, activities, services, opening hours, "
                "ratings, or bookings."
                if count
                else (
                    f"No nearby English Wikipedia articles with coordinates "
                    f"were found around {destination}."
                )
            ),
            "listings": wikipedia_listings,
            "attribution": WIKIPEDIA_ATTRIBUTION,
            "license_url": WIKIPEDIA_LICENSE_URL,
            "license_name": WIKIPEDIA_LICENSE_NAME,
        }
    }


def budget_agent(state: PlannerState) -> dict[str, BudgetReport]:
    trip = state["trip"]
    nights = (trip["return_date"] - trip["departure_date"]).days
    trip_days = nights + 1
    budget = trip["budget"]
    cents = Decimal("0.01")
    per_traveler_budget = (budget / trip["travelers"]).quantize(
        cents,
        rounding=ROUND_DOWN,
    )
    daily_allowance = (budget / trip_days).quantize(
        cents,
        rounding=ROUND_DOWN,
    )
    daily_allowance_per_traveler = (
        budget / (trip["travelers"] * trip_days)
    ).quantize(cents, rounding=ROUND_DOWN)

    return {
        "budget": {
            "status": "allowance_only",
            "currency": trip["currency"],
            "budget_amount": budget,
            "trip_days": trip_days,
            "nights": nights,
            "travelers": trip["travelers"],
            "per_traveler_budget": per_traveler_budget,
            "daily_allowance": daily_allowance,
            "daily_allowance_per_traveler": daily_allowance_per_traveler,
            "estimated_total": None,
            "remaining_budget": None,
            "message": (
                "Daily and per-traveler amounts are arithmetic budget "
                "allowances, not price estimates. No provider prices are "
                "available, so total cost, remaining budget, and affordability "
                "are unknown."
            ),
        }
    }


MAX_ITINERARY_DAYS = 90
PREFERENCE_CATEGORIES = {
    "Food and cafes": {"cafe", "restaurant"},
    "Culture": {
        "attraction",
        "museum",
        "gallery",
        "monument",
        "memorial",
        "castle",
        "ruins",
        "archaeological site",
        "fort",
        "city gate",
        "city walls",
    },
    "Nature": {"viewpoint", "park", "garden"},
    "Relaxation": {"park", "garden"},
    "Adventure": {"theme park", "zoo", "aquarium"},
}


def _prioritize_activities(
    listings: list[PlaceListing | WikipediaListing],
    preferences: list[str],
) -> list[PlaceListing | WikipediaListing]:
    preferred_categories = set().union(
        *(PREFERENCE_CATEGORIES.get(preference, set()) for preference in preferences)
    )
    return [
        listing
        for _, listing in sorted(
            enumerate(listings),
            key=lambda item: (
                item[1]["category"].casefold() not in preferred_categories,
                item[0],
            ),
        )
    ]


def itinerary_agent(state: PlannerState) -> dict[str, ItineraryReport]:
    trip = state["trip"]
    trip_days = (trip["return_date"] - trip["departure_date"]).days + 1
    if trip_days > MAX_ITINERARY_DAYS:
        return {
            "itinerary": {
                "status": "unavailable",
                "days": [],
                "message": (
                    "A day-by-day draft is limited to 90 calendar days in this "
                    "prototype. Budget allowances are still calculated for the "
                    "full date range."
                ),
            }
        }

    activity = state["activity"]
    if (
        activity["provider"] == "OpenStreetMap"
        and activity["status"] == "available"
    ):
        stops = _prioritize_activities(
            activity["listings"],
            trip["preferences"],
        )
    else:
        stops = []

    day_stops: list[list[PlaceListing | WikipediaListing]] = [
        [] for _ in range(trip_days)
    ]
    for index, stop in enumerate(stops):
        day_stops[index % trip_days].append(stop)

    days = [
        {
            "day_number": index + 1,
            "date": trip["departure_date"] + timedelta(days=index),
            "stops": stops_for_day,
        }
        for index, stops_for_day in enumerate(day_stops)
    ]
    if not stops:
        return {
            "itinerary": {
                "status": "empty",
                "days": days,
                "message": (
                    "No OpenStreetMap activity listings are available. Each "
                    "date is shown with no stops; Wikipedia references are not "
                    "used as itinerary activities."
                ),
            }
        }

    return {
        "itinerary": {
            "status": "draft",
            "days": days,
            "message": (
                "Mapped activities are prioritized by selected preferences "
                "when their categories match, then distributed across the "
                "trip dates. This draft is not route-, time-, opening-hours-, "
                "availability-, or price-optimized."
            ),
        }
    }


def supervisor_finalize(state: PlannerState) -> dict[str, str]:
    return {
        "status": "partial",
        "summary": (
            f"{state['budget']['message']} {state['itinerary']['message']} "
            "Flight fares and accommodation prices remain unavailable."
        ),
    }


def build_planner_graph():
    builder = StateGraph(PlannerState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("flight_agent", flight_agent)
    builder.add_node("open_data_lookup", open_data_lookup)
    builder.add_node("accommodation_agent", accommodation_agent)
    builder.add_node("activity_agent", activity_agent)
    builder.add_node("budget_agent", budget_agent)
    builder.add_node("itinerary_agent", itinerary_agent)
    builder.add_node("supervisor_finalize", supervisor_finalize)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges("supervisor", dispatch_specialists)
    builder.add_conditional_edges(
        "open_data_lookup",
        dispatch_place_agents,
    )
    builder.add_edge(
        ["flight_agent", "accommodation_agent", "activity_agent"],
        "budget_agent",
    )
    builder.add_edge("budget_agent", "itinerary_agent")
    builder.add_edge("itinerary_agent", "supervisor_finalize")
    builder.add_edge("supervisor_finalize", END)
    return builder.compile()


planner_graph = build_planner_graph()
