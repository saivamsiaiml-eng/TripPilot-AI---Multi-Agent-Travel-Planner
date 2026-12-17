import json
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.auth import AuthContext, require_auth, require_csrf
from app.models import SavedTrip, User
from app.schemas import TripPlanResponse, TripRequest

router = APIRouter(prefix="/api/v1/trips/saved", tags=["saved trips"])
MAX_SAVED_TRIP_BYTES = 1_000_000
MAX_SAVED_TRIPS_PER_USER = 50


class SavedTripCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    trip: TripRequest
    plan: TripPlanResponse


class SavedTripSummary(BaseModel):
    id: UUID
    title: str
    origin: str
    destination: str
    departure_date: str
    return_date: str
    budget: Decimal
    currency: str
    created_at: datetime


class SavedTripDetails(SavedTripSummary):
    trip: TripRequest
    plan: TripPlanResponse


def _summary(saved_trip: SavedTrip) -> SavedTripSummary:
    trip_data = saved_trip.trip_data
    return SavedTripSummary(
        id=saved_trip.id,
        title=saved_trip.title,
        origin=str(trip_data["origin"]),
        destination=str(trip_data["destination"]),
        departure_date=str(trip_data["departure_date"]),
        return_date=str(trip_data["return_date"]),
        budget=Decimal(str(trip_data["budget"])),
        currency=str(trip_data["currency"]),
        created_at=saved_trip.created_at,
    )


def _details(saved_trip: SavedTrip) -> SavedTripDetails:
    summary = _summary(saved_trip)
    return SavedTripDetails(
        **summary.model_dump(),
        trip=TripRequest.model_validate(saved_trip.trip_data),
        plan=TripPlanResponse.model_validate(saved_trip.plan_data),
    )


@router.get("", response_model=list[SavedTripSummary])
def list_saved_trips(
    context: AuthContext = Depends(require_auth),
) -> list[SavedTripSummary]:
    saved_trips = context.db.scalars(
        select(SavedTrip)
        .where(SavedTrip.user_id == context.user.id)
        .order_by(SavedTrip.created_at.desc())
        .limit(MAX_SAVED_TRIPS_PER_USER)
    )
    return [_summary(saved_trip) for saved_trip in saved_trips]


@router.post("", response_model=SavedTripDetails, status_code=201)
def create_saved_trip(
    payload: SavedTripCreate,
    request: Request,
    context: AuthContext = Depends(require_auth),
    x_csrf_token: str | None = Header(default=None),
) -> SavedTripDetails:
    require_csrf(
        context,
        x_csrf_token,
        request.cookies.get("trippilot_csrf"),
    )
    trip_data = payload.trip.model_dump(mode="json")
    plan_data = payload.plan.model_dump(mode="json")
    encoded_payload = json.dumps(
        {"trip": trip_data, "plan": plan_data},
        separators=(",", ":"),
    ).encode("utf-8")
    if len(encoded_payload) > MAX_SAVED_TRIP_BYTES:
        raise HTTPException(
            status_code=413,
            detail="This trip plan is too large to save.",
        )
    user_id = context.db.scalar(
        select(User.id)
        .where(User.id == context.user.id)
        .with_for_update()
    )
    if user_id is None:
        raise HTTPException(status_code=401, detail="Sign-in is required.")
    saved_trip_count = context.db.scalar(
        select(func.count())
        .select_from(SavedTrip)
        .where(SavedTrip.user_id == user_id)
    )
    if (
        saved_trip_count is not None
        and saved_trip_count >= MAX_SAVED_TRIPS_PER_USER
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                f"You can save up to {MAX_SAVED_TRIPS_PER_USER} trips. "
                "Delete an older trip before saving another."
            ),
        )

    saved_trip = SavedTrip(
        user_id=user_id,
        title=payload.title,
        trip_data=trip_data,
        plan_data=plan_data,
    )
    context.db.add(saved_trip)
    context.db.commit()
    context.db.refresh(saved_trip)
    return _details(saved_trip)


@router.get("/{trip_id}", response_model=SavedTripDetails)
def get_saved_trip(
    trip_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> SavedTripDetails:
    saved_trip = context.db.scalar(
        select(SavedTrip).where(
            SavedTrip.id == trip_id,
            SavedTrip.user_id == context.user.id,
        )
    )
    if saved_trip is None:
        raise HTTPException(status_code=404, detail="Saved trip not found.")
    return _details(saved_trip)


@router.delete("/{trip_id}", status_code=204)
def delete_saved_trip(
    trip_id: UUID,
    request: Request,
    response: Response,
    context: AuthContext = Depends(require_auth),
    x_csrf_token: str | None = Header(default=None),
) -> Response:
    require_csrf(
        context,
        x_csrf_token,
        request.cookies.get("trippilot_csrf"),
    )
    saved_trip = context.db.scalar(
        select(SavedTrip).where(
            SavedTrip.id == trip_id,
            SavedTrip.user_id == context.user.id,
        )
    )
    if saved_trip is None:
        raise HTTPException(status_code=404, detail="Saved trip not found.")
    context.db.delete(saved_trip)
    context.db.commit()
    response.status_code = 204
    return response
