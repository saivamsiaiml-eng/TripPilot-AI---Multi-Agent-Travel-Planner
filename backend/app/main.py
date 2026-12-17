import os
import secrets

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.auth import COOKIE_SECURE, router as auth_router
from app.agents.graph import planner_graph
from app.schemas import (
    HealthResponse,
    TestCheckoutRequest,
    TestCheckoutResponse,
    TestCheckoutStatusResponse,
    TripPlanResponse,
    TripRequest,
    TripValidationResponse,
)
from app.saved_trips import router as saved_trips_router
from app.providers.stripe_checkout import (
    StripeCheckoutError,
    StripeCheckoutNotFound,
    StripeCheckoutUnavailable,
    create_test_checkout_session,
    verify_test_checkout_session,
)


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
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get(
        "TRIPPILOT_OAUTH_STATE_SECRET",
        secrets.token_urlsafe(32),
    ),
    session_cookie="trippilot_oauth_state",
    max_age=600,
    same_site="lax",
    https_only=COOKIE_SECURE,
)
app.include_router(auth_router)
app.include_router(saved_trips_router)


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
