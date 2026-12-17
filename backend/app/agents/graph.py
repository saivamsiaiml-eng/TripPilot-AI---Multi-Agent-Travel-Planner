from datetime import date
from decimal import Decimal
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from app.providers.openstreetmap import (
    OSM_ATTRIBUTION,
    OSM_LICENSE_URL,
    PlaceListing,
    PlaceSearchResult,
    place_search,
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
    status: Literal["available", "no_results"]
    provider: Literal["OpenStreetMap"]
    results_count: int
    message: str
    listings: list[PlaceListing]
    attribution: str
    license_url: str


class BudgetReport(TypedDict):
    status: Literal["unavailable"]
    currency: str
    estimated_total: None
    remaining_budget: None
    message: str


class PlannerState(TypedDict, total=False):
    trip: TripCriteria
    flight: SpecialistReport
    open_data_places: PlaceSearchResult
    accommodation: PlaceSearchReport
    activity: PlaceSearchReport
    budget: BudgetReport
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


def open_data_lookup(state: PlannerState) -> dict[str, PlaceSearchResult]:
    places = place_search.search(state["trip"]["destination"])
    return {"open_data_places": places}


def dispatch_place_agents(state: PlannerState) -> list[Send]:
    places = state["open_data_places"]
    return [
        Send("accommodation_agent", {"open_data_places": places}),
        Send("activity_agent", {"open_data_places": places}),
    ]


def accommodation_agent(
    state: PlannerState,
) -> dict[str, PlaceSearchReport]:
    result = state["open_data_places"]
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
        }
    }


def activity_agent(state: PlannerState) -> dict[str, PlaceSearchReport]:
    result = state["open_data_places"]
    listings = result["activities"]
    count = len(listings)
    return {
        "activity": {
            "status": "available" if count else "no_results",
            "provider": "OpenStreetMap",
            "results_count": count,
            "message": (
                f"Found {count} mapped attraction, park, or dining "
                f"location(s) near {result['destination']}. Listings are "
                "not ratings, reservations, or availability."
                if count
                else (
                    "No mapped attractions, parks, or dining locations were "
                    "found near this destination."
                )
            ),
            "listings": listings,
            "attribution": OSM_ATTRIBUTION,
            "license_url": OSM_LICENSE_URL,
        }
    }


def budget_agent(state: PlannerState) -> dict[str, BudgetReport]:
    return {
        "budget": {
            "status": "unavailable",
            "currency": state["trip"]["currency"],
            "estimated_total": None,
            "remaining_budget": None,
            "message": (
                "A budget estimate cannot be calculated until providers return "
                "real prices."
            ),
        }
    }


def supervisor_finalize(state: PlannerState) -> dict[str, str]:
    accommodation_count = state["accommodation"]["results_count"]
    activity_count = state["activity"]["results_count"]
    return {
        "status": "partial",
        "summary": (
            "OpenStreetMap returned "
            f"{activity_count} activity and {accommodation_count} lodging "
            "map listing(s). No flight fares, accommodation availability, "
            "prices, or budget estimate are available."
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
    builder.add_edge("budget_agent", "supervisor_finalize")
    builder.add_edge("supervisor_finalize", END)
    return builder.compile()


planner_graph = build_planner_graph()
