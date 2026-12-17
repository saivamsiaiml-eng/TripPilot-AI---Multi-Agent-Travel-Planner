import asyncio
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import delete, select
from starlette.requests import Request

from app import auth as auth_module
from app.auth import SESSION_COOKIE_NAME
from app.database import engine_for_url, session_factory_for_url
from app.main import app
from app.models import AuthSession, Base, SavedTrip, User
from app.saved_trips import MAX_SAVED_TRIPS_PER_USER

DATABASE_URL = "sqlite://"
VALID_TRIP = {
    "origin": "Seattle",
    "destination": "Tokyo",
    "budget": "2500.00",
    "currency": "USD",
    "departure_date": "2027-05-10",
    "return_date": "2027-05-20",
    "travelers": 2,
    "preferences": ["Culture"],
}
VALID_PLAN = {
    "status": "partial",
    "summary": "A draft based on open map data and arithmetic allowances.",
    "flight": {
        "status": "not_configured",
        "results_count": 0,
        "message": "No flight provider is configured.",
    },
    "accommodation": {
        "status": "no_results",
        "provider": "OpenStreetMap",
        "results_count": 0,
        "message": "No lodging listings were found.",
        "listings": [],
        "attribution": "© OpenStreetMap contributors",
        "license_url": "https://www.openstreetmap.org/copyright",
        "license_name": "Open Database License",
    },
    "activity": {
        "status": "no_results",
        "provider": "Wikipedia",
        "results_count": 0,
        "message": "No nearby articles were found.",
        "listings": [],
        "attribution": "Wikipedia contributors",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "license_name": "CC BY-SA",
    },
    "budget": {
        "status": "allowance_only",
        "currency": "USD",
        "budget_amount": "2500.00",
        "trip_days": 11,
        "nights": 10,
        "travelers": 2,
        "per_traveler_budget": "1250.00",
        "daily_allowance": "227.27",
        "daily_allowance_per_traveler": "113.63",
        "estimated_total": None,
        "remaining_budget": None,
        "message": "This is an allowance only, not a quoted trip cost.",
    },
    "itinerary": {
        "status": "empty",
        "days": [],
        "message": "No stops are available.",
    },
}


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    engine = engine_for_url(DATABASE_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    with session_factory_for_url(DATABASE_URL)() as db:
        db.execute(delete(AuthSession))
        db.execute(delete(SavedTrip))
        db.execute(delete(User))
        db.commit()
    Base.metadata.drop_all(engine)


def api_request(
    method: str,
    path: str,
    json: dict[str, object] | None = None,
    cookies: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            cookies=cookies,
        ) as client:
            return await client.request(
                method,
                path,
                json=json,
                headers=headers,
            )

    return asyncio.run(send_request())


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_auth_cookies(
    *,
    provider_subject: str = "google-user-1",
    expires_at: datetime | None = None,
) -> tuple[dict[str, str], User]:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    with session_factory_for_url(DATABASE_URL)() as db:
        user = User(
            provider="google",
            provider_subject=provider_subject,
            email=f"{provider_subject}@example.test",
            display_name=provider_subject,
        )
        db.add(user)
        db.flush()
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash=_hash(raw_token),
                csrf_token_hash=_hash(csrf_token),
                created_at=datetime.now(timezone.utc),
                expires_at=expires_at
                or datetime.now(timezone.utc) + timedelta(days=1),
            )
        )
        db.commit()
        user_id = user.id
    with session_factory_for_url(DATABASE_URL)() as db:
        persisted_user = db.get(User, user_id)
        assert persisted_user is not None
        return {
            SESSION_COOKIE_NAME: raw_token,
            "trippilot_csrf": csrf_token,
        }, persisted_user


def test_auth_status_and_logout_require_valid_csrf(database) -> None:
    cookies, _ = create_auth_cookies()

    status = api_request("GET", "/api/v1/auth/me", cookies=cookies)
    assert status.status_code == 200
    assert status.json()["authenticated"] is True
    assert status.json()["csrf_token"] == cookies["trippilot_csrf"]

    rejected = api_request("POST", "/api/v1/auth/logout", cookies=cookies)
    assert rejected.status_code == 403
    mismatched = api_request(
        "POST",
        "/api/v1/auth/logout",
        cookies=cookies,
        headers={"X-CSRF-Token": "not-the-cookie-token"},
    )
    assert mismatched.status_code == 403

    logout = api_request(
        "POST",
        "/api/v1/auth/logout",
        cookies=cookies,
        headers={"X-CSRF-Token": cookies["trippilot_csrf"]},
    )
    assert logout.status_code == 204, logout.text
    assert SESSION_COOKIE_NAME in logout.headers["set-cookie"]
    with session_factory_for_url(DATABASE_URL)() as db:
        assert db.scalar(select(AuthSession)) is None


def test_auth_status_does_not_hide_missing_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    response = api_request(
        "GET",
        "/api/v1/auth/me",
        cookies={SESSION_COOKIE_NAME: secrets.token_urlsafe(32)},
    )
    assert response.status_code == 503
    assert "cannot be verified" in response.json()["detail"]


def test_expired_session_is_rejected_and_removed(database) -> None:
    cookies, _ = create_auth_cookies(
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)
    )

    status = api_request("GET", "/api/v1/auth/me", cookies=cookies)
    assert status.status_code == 200
    assert status.json()["authenticated"] is False

    response = api_request("GET", "/api/v1/trips/saved", cookies=cookies)
    assert response.status_code == 401
    with session_factory_for_url(DATABASE_URL)() as db:
        assert db.scalar(select(AuthSession)) is None


def test_saved_trips_are_private_and_csrf_protected(database) -> None:
    cookies, user = create_auth_cookies()
    other_cookies, _ = create_auth_cookies(provider_subject="other-google-user")
    payload = {
        "title": "Tokyo culture trip",
        "trip": VALID_TRIP,
        "plan": VALID_PLAN,
    }

    anonymous_response = api_request("GET", "/api/v1/trips/saved")
    assert anonymous_response.status_code == 401

    rejected = api_request(
        "POST",
        "/api/v1/trips/saved",
        json=payload,
        cookies=cookies,
    )
    assert rejected.status_code == 403
    unsafe_plan = {
        **VALID_PLAN,
        "activity": {
            **VALID_PLAN["activity"],
            "license_url": "javascript:alert(1)",
        },
    }
    unsafe = api_request(
        "POST",
        "/api/v1/trips/saved",
        json={**payload, "plan": unsafe_plan},
        cookies=cookies,
        headers={"X-CSRF-Token": cookies["trippilot_csrf"]},
    )
    assert unsafe.status_code == 422

    created = api_request(
        "POST",
        "/api/v1/trips/saved",
        json=payload,
        cookies=cookies,
        headers={"X-CSRF-Token": cookies["trippilot_csrf"]},
    )
    assert created.status_code == 201
    saved_trip = created.json()
    assert saved_trip["title"] == "Tokyo culture trip"
    assert saved_trip["trip"]["destination"] == "Tokyo"

    listing = api_request("GET", "/api/v1/trips/saved", cookies=cookies)
    assert listing.status_code == 200
    assert len(listing.json()) == 1
    saved_trip_id = saved_trip["id"]

    other_listing = api_request(
        "GET",
        "/api/v1/trips/saved",
        cookies=other_cookies,
    )
    assert other_listing.status_code == 200
    assert other_listing.json() == []
    other_detail = api_request(
        "GET",
        f"/api/v1/trips/saved/{saved_trip_id}",
        cookies=other_cookies,
    )
    assert other_detail.status_code == 404
    other_delete = api_request(
        "DELETE",
        f"/api/v1/trips/saved/{saved_trip_id}",
        cookies=other_cookies,
        headers={"X-CSRF-Token": other_cookies["trippilot_csrf"]},
    )
    assert other_delete.status_code == 404

    owned_delete = api_request(
        "DELETE",
        f"/api/v1/trips/saved/{saved_trip_id}",
        cookies=cookies,
        headers={"X-CSRF-Token": cookies["trippilot_csrf"]},
    )
    assert owned_delete.status_code == 204
    with session_factory_for_url(DATABASE_URL)() as db:
        assert db.scalar(select(SavedTrip).where(SavedTrip.user_id == user.id)) is None


def test_oauth_providers_require_database_and_strong_state_secret(
    database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("TRIPPILOT_OAUTH_STATE_SECRET", "short")

    response = api_request("GET", "/api/v1/auth/providers")
    assert response.status_code == 200
    assert response.json()[0] == {"provider": "google", "enabled": False}

    monkeypatch.setenv("TRIPPILOT_OAUTH_STATE_SECRET", secrets.token_urlsafe(32))
    response = api_request("GET", "/api/v1/auth/providers")
    assert response.json()[0] == {"provider": "google", "enabled": True}


def test_github_login_uses_signed_state_and_minimal_scope(
    database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_CLIENT_ID", "github-client-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "github-client-secret")
    monkeypatch.setenv("TRIPPILOT_OAUTH_STATE_SECRET", secrets.token_urlsafe(32))

    response = api_request("GET", "/api/v1/auth/github/login")
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    query = parse_qs(location.query)
    assert location.netloc == "github.com"
    assert query["redirect_uri"] == [
        "http://localhost:8000/api/v1/auth/github/callback"
    ]
    assert query["scope"] == ["read:user user:email"]
    assert "gmail" not in response.headers["location"].lower()
    assert "trippilot_oauth_state" in response.headers["set-cookie"]


def test_github_callback_rejects_mismatched_oauth_state(
    database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_CLIENT_ID", "github-client-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "github-client-secret")
    monkeypatch.setenv("TRIPPILOT_OAUTH_STATE_SECRET", secrets.token_urlsafe(32))

    response = api_request(
        "GET",
        "/api/v1/auth/github/callback?code=not-exchanged&state=invalid-state",
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith("/?auth=error")
    with session_factory_for_url(DATABASE_URL)() as db:
        assert db.scalar(select(User)) is None


def test_google_callback_creates_hashed_session_with_mocked_identity(
    database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class MockGoogleProvider:
        async def authorize_access_token(self, request: Request):
            return {
                "userinfo": {
                    "sub": "google-subject-123",
                    "email": "traveler@example.test",
                    "email_verified": True,
                    "name": "Traveler",
                }
            }

    monkeypatch.setattr(
        auth_module,
        "_oauth_client",
        lambda _: MockGoogleProvider(),
    )
    callback = api_request("GET", "/api/v1/auth/google/callback")
    assert callback.status_code == 303
    assert callback.headers["location"].endswith("/?auth=connected")
    raw_token = callback.cookies.get(SESSION_COOKIE_NAME)
    csrf_token = callback.cookies.get("trippilot_csrf")
    assert raw_token
    assert csrf_token

    status = api_request(
        "GET",
        "/api/v1/auth/me",
        cookies={
            SESSION_COOKIE_NAME: raw_token,
            "trippilot_csrf": csrf_token,
        },
    )
    assert status.status_code == 200
    assert status.json()["authenticated"] is True
    assert status.json()["email"] == "traveler@example.test"
    assert status.json()["provider"] == "google"

    with session_factory_for_url(DATABASE_URL)() as db:
        auth_session = db.scalar(select(AuthSession))
        user = db.scalar(select(User))
        assert auth_session is not None
        assert auth_session.token_hash == _hash(raw_token)
        assert auth_session.token_hash != raw_token
        assert user is not None
        assert user.provider_subject == "google-subject-123"


def test_github_callback_uses_primary_verified_email(
    database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class MockResponse:
        def __init__(self, value: object) -> None:
            self.value = value

        def raise_for_status(self) -> None:
            return None

        def json(self) -> object:
            return self.value

    class MockGitHubProvider:
        async def authorize_access_token(self, request: Request):
            return {"access_token": "mock-github-access-token"}

        async def get(self, path: str, token: dict[str, str]) -> MockResponse:
            assert token["access_token"] == "mock-github-access-token"
            if path == "user":
                return MockResponse({"id": 42, "login": "traveler"})
            return MockResponse(
                [
                    {
                        "email": "unverified@example.test",
                        "primary": True,
                        "verified": False,
                    },
                    {
                        "email": "traveler@example.test",
                        "primary": True,
                        "verified": True,
                    },
                ]
            )

    monkeypatch.setattr(
        auth_module,
        "_oauth_client",
        lambda _: MockGitHubProvider(),
    )
    callback = api_request("GET", "/api/v1/auth/github/callback")
    assert callback.status_code == 303
    raw_token = callback.cookies.get(SESSION_COOKIE_NAME)
    assert raw_token

    status = api_request(
        "GET",
        "/api/v1/auth/me",
        cookies={SESSION_COOKIE_NAME: raw_token},
    )
    assert status.status_code == 200
    assert status.json()["provider"] == "github"
    assert status.json()["email"] == "traveler@example.test"
    assert status.json()["display_name"] == "traveler"


def test_saved_trip_count_is_limited_per_account(database) -> None:
    cookies, user = create_auth_cookies()
    with session_factory_for_url(DATABASE_URL)() as db:
        db.add_all(
            [
                SavedTrip(
                    user_id=user.id,
                    title=f"Saved trip {index}",
                    trip_data=VALID_TRIP,
                    plan_data=VALID_PLAN,
                )
                for index in range(MAX_SAVED_TRIPS_PER_USER)
            ]
        )
        db.commit()

    response = api_request(
        "POST",
        "/api/v1/trips/saved",
        json={
            "title": "Another trip",
            "trip": VALID_TRIP,
            "plan": VALID_PLAN,
        },
        cookies=cookies,
        headers={"X-CSRF-Token": cookies["trippilot_csrf"]},
    )
    assert response.status_code == 409
    assert "up to 50 trips" in response.json()["detail"]
