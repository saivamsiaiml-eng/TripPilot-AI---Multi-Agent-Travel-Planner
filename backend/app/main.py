import os
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

from app.agents.graph import planner_graph
from app.providers.stripe_checkout import (
    StripeCheckoutError,
    StripeCheckoutNotFound,
    StripeCheckoutUnavailable,
    create_test_checkout_session,
    verify_test_checkout_session,
)


class TripRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    origin: str = Field(min_length=2, max_length=120)
    destination: str = Field(min_length=2, max_length=120)
    budget: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    departure_date: date
    return_date: date
    travelers: int = Field(ge=1, le=12)
    preferences: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(
        default_factory=list,
        max_length=10,
    )

    @model_validator(mode="after")
    def return_date_follows_departure(self) -> "TripRequest":
        if self.return_date <= self.departure_date:
            raise ValueError("Return date must be after departure date.")
        return self


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: Literal["trippilot-api"] = "trippilot-api"


class TripValidationResponse(BaseModel):
    status: Literal["validated"] = "validated"
    message: str = (
        "Trip details are valid. No live search, planning workflow, or save was "
        "performed."
    )


class SpecialistResponse(BaseModel):
    status: Literal["not_configured"]
    results_count: Literal[0]
    message: str


class PlaceListingResponse(BaseModel):
    name: str
    category: str
    kind: Literal["activity", "accommodation"]
    latitude: float
    longitude: float
    osm_type: Literal["node", "way", "relation"] | None = None
    osm_id: int | None = None
    page_id: int | None = None
    source_url: str


class PlaceSearchResponse(BaseModel):
    status: Literal["available", "no_results", "unavailable"]
    provider: Literal["OpenStreetMap", "Wikipedia"]
    results_count: int
    message: str
    listings: list[PlaceListingResponse]
    attribution: str
    license_url: str
    license_name: str


class BudgetResponse(BaseModel):
    status: Literal["allowance_only"]
    currency: str
    budget_amount: Decimal
    trip_days: int
    nights: int
    travelers: int
    per_traveler_budget: Decimal
    daily_allowance: Decimal
    daily_allowance_per_traveler: Decimal
    estimated_total: Decimal | None
    remaining_budget: Decimal | None
    message: str


class ItineraryDayResponse(BaseModel):
    day_number: int
    date: date
    stops: list[PlaceListingResponse]


class ItineraryResponse(BaseModel):
    status: Literal["draft", "empty", "unavailable"]
    days: list[ItineraryDayResponse]
    message: str


class TripPlanResponse(BaseModel):
    status: Literal["partial"]
    summary: str
    flight: SpecialistResponse
    accommodation: PlaceSearchResponse
    activity: PlaceSearchResponse
    budget: BudgetResponse
    itinerary: ItineraryResponse


class TestCheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_approved: Literal[True]


class TestCheckoutResponse(BaseModel):
    session_id: str
    checkout_url: AnyHttpUrl
    amount_total: Literal[100]
    currency: Literal["usd"]
    mode: Literal["test"]
    trip_booking_created: Literal[False]


class TestCheckoutStatusResponse(BaseModel):
    status: Literal["paid", "pending", "expired"]
    amount_total: Literal[100]
    currency: Literal["usd"]
    mode: Literal["test"]
    trip_booking_created: Literal[False]
    message: str


app = FastAPI(
    title="TripPilot AI API",
    description="Local API and LangGraph workflow for the TripPilot AI planner.",
    version="0.1.0",
)

cors_origins = [
    origin.strip()
    for origin in os.environ.get(
        "TRIPPILOT_CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    return HealthResponse()


@app.post(
    "/api/v1/trips/validate",
    response_model=TripValidationResponse,
    tags=["trips"],
)
def validate_trip(_: TripRequest) -> TripValidationResponse:
    return TripValidationResponse()


@app.post(
    "/api/v1/trips/plan",
    response_model=TripPlanResponse,
    tags=["trips"],
)
def plan_trip(request: TripRequest) -> TripPlanResponse:
    result = planner_graph.invoke({"trip": request.model_dump()})

    return TripPlanResponse(
        status=result["status"],
        summary=result["summary"],
        flight=result["flight"],
        accommodation=result["accommodation"],
        activity=result["activity"],
        budget=result["budget"],
        itinerary=result["itinerary"],
    )


@app.post(
    "/api/v1/payments/test-checkout",
    response_model=TestCheckoutResponse,
    tags=["payments"],
)
def create_test_checkout(
    request: TestCheckoutRequest,
) -> TestCheckoutResponse:
    if request.user_approved is not True:
        raise HTTPException(
            status_code=400,
            detail="Explicit user approval is required.",
        )

    try:
        session = create_test_checkout_session()
    except StripeCheckoutUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except StripeCheckoutError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return TestCheckoutResponse(
        session_id=session["session_id"],
        checkout_url=session["checkout_url"],
        amount_total=session["amount_total"],
        currency=session["currency"],
        mode="test",
        trip_booking_created=False,
    )


@app.get(
    "/api/v1/payments/test-checkout/{session_id}",
    response_model=TestCheckoutStatusResponse,
    tags=["payments"],
)
def get_test_checkout_status(session_id: str) -> TestCheckoutStatusResponse:
    try:
        status = verify_test_checkout_session(session_id)
    except StripeCheckoutUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except StripeCheckoutNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except StripeCheckoutError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return TestCheckoutStatusResponse(
        **status,
        mode="test",
    )
