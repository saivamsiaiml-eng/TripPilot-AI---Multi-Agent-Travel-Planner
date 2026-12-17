from datetime import date
from decimal import Decimal
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send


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


class BudgetReport(TypedDict):
    status: Literal["unavailable"]
    currency: str
    estimated_total: None
    remaining_budget: None
    message: str


class PlannerState(TypedDict, total=False):
    trip: TripCriteria
    flight: SpecialistReport
    accommodation: SpecialistReport
    activity: SpecialistReport
    budget: BudgetReport
    status: Literal["running", "incomplete"]
    summary: str


def supervisor_node(_: PlannerState) -> dict[str, Literal["running"]]:
    return {"status": "running"}


def dispatch_specialists(state: PlannerState) -> list[Send]:
    trip = state["trip"]
    return [
        Send("flight_agent", {"trip": trip}),
        Send("accommodation_agent", {"trip": trip}),
        Send("activity_agent", {"trip": trip}),
    ]


def flight_agent(_: PlannerState) -> dict[str, SpecialistReport]:
    return {
        "flight": {
            "status": "not_configured",
            "results_count": 0,
            "message": "No flight provider is configured; no live search was performed.",
        }
    }


def accommodation_agent(_: PlannerState) -> dict[str, SpecialistReport]:
    return {
        "accommodation": {
            "status": "not_configured",
            "results_count": 0,
            "message": (
                "No accommodation provider is configured; no live search was "
                "performed."
            ),
        }
    }


def activity_agent(_: PlannerState) -> dict[str, SpecialistReport]:
    return {
        "activity": {
            "status": "not_configured",
            "results_count": 0,
            "message": (
                "No activities provider is configured; no live search was "
                "performed."
            ),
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
    return {
        "status": "incomplete",
        "summary": (
            "The workflow completed its local checks, but travel providers are "
            "not configured. No live options or budget estimate are available."
        ),
    }


def build_planner_graph():
    builder = StateGraph(PlannerState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("flight_agent", flight_agent)
    builder.add_node("accommodation_agent", accommodation_agent)
    builder.add_node("activity_agent", activity_agent)
    builder.add_node("budget_agent", budget_agent)
    builder.add_node("supervisor_finalize", supervisor_finalize)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges("supervisor", dispatch_specialists)
    builder.add_edge(
        ["flight_agent", "accommodation_agent", "activity_agent"],
        "budget_agent",
    )
    builder.add_edge("budget_agent", "supervisor_finalize")
    builder.add_edge("supervisor_finalize", END)
    return builder.compile()


planner_graph = build_planner_graph()
