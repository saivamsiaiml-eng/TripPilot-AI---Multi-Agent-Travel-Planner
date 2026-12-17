import os
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, model_validator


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
        "Trip details are valid. Planning, live searches, and booking are not "
        "implemented yet; no data was saved."
    )


app = FastAPI(
    title="TripPilot AI API",
    description="Local API foundation for the TripPilot AI travel planner.",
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
