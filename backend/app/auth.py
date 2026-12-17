import hashlib
import hmac
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Generator, Literal
from uuid import UUID

from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import configured_database_url, session_factory_for_url
from app.models import AuthSession, User

SESSION_COOKIE_NAME = "trippilot_session"
SESSION_DURATION = timedelta(days=7)
COOKIE_SECURE = (
    os.environ.get("TRIPPILOT_SESSION_COOKIE_SECURE", "false").strip().lower()
    == "true"
)

OAuthProvider = Literal["google", "github"]
router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


class OAuthProviderStatus(BaseModel):
    provider: OAuthProvider
    enabled: bool


class AuthStatusResponse(BaseModel):
    authenticated: bool
    user_id: UUID | None = None
    provider: OAuthProvider | None = None
    email: str | None = None
    display_name: str | None = None
    csrf_token: str | None = None


@dataclass(frozen=True)
class AuthContext:
    user: User
    auth_session: AuthSession
    db: Session


def _secret_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _oauth_secret_configured() -> bool:
    secret = os.environ.get("TRIPPILOT_OAUTH_STATE_SECRET", "").strip()
    return len(secret) >= 32 and "replace_with" not in secret.lower()


def _provider_configured(provider: OAuthProvider) -> bool:
    if not configured_database_url_available() or not _oauth_secret_configured():
        return False
    if provider == "google":
        return bool(
            os.environ.get("GOOGLE_CLIENT_ID", "").strip()
            and os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
        )
    return bool(
        os.environ.get("GITHUB_CLIENT_ID", "").strip()
        and os.environ.get("GITHUB_CLIENT_SECRET", "").strip()
    )


def configured_database_url_available() -> bool:
    return bool(os.environ.get("DATABASE_URL", "").strip())


def oauth_provider_status() -> list[OAuthProviderStatus]:
    return [
        OAuthProviderStatus(
            provider=provider,
            enabled=_provider_configured(provider),
        )
        for provider in ("google", "github")
    ]


def _oauth_client(provider: OAuthProvider):
    if not _provider_configured(provider):
        raise HTTPException(
            status_code=503,
            detail=f"{provider.capitalize()} sign-in is not configured.",
        )

    client = OAuth()
    if provider == "google":
        client.register(
            name="google",
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
            server_metadata_url=(
                "https://accounts.google.com/.well-known/openid-configuration"
            ),
            client_kwargs={"scope": "openid email profile"},
        )
    else:
        client.register(
            name="github",
            client_id=os.environ["GITHUB_CLIENT_ID"],
            client_secret=os.environ["GITHUB_CLIENT_SECRET"],
            access_token_url="https://github.com/login/oauth/access_token",
            authorize_url="https://github.com/login/oauth/authorize",
            api_base_url="https://api.github.com/",
            client_kwargs={"scope": "read:user user:email"},
        )
    return getattr(client, provider)


def _callback_uri(provider: OAuthProvider) -> str:
    api_url = os.environ.get(
        "TRIPPILOT_PUBLIC_API_URL",
        "http://localhost:8000",
    ).rstrip("/")
    return f"{api_url}/api/v1/auth/{provider}/callback"


def _frontend_redirect(result: str) -> str:
    frontend_url = os.environ.get(
        "TRIPPILOT_FRONTEND_URL",
        "http://localhost:3000",
    ).rstrip("/")
    return f"{frontend_url}/?auth={result}"


def _upsert_user(
    db: Session,
    provider: OAuthProvider,
    subject: str,
    email: str | None,
    display_name: str | None,
) -> User:
    user = db.scalar(
        select(User).where(
            User.provider == provider,
            User.provider_subject == subject,
        )
    )
    if user is not None:
        user.email = email
        user.display_name = display_name
        db.commit()
        return user

    user = User(
        provider=provider,
        provider_subject=subject,
        email=email,
        display_name=display_name,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        user = db.scalar(
            select(User).where(
                User.provider == provider,
                User.provider_subject == subject,
            )
        )
        if user is None:
            raise
        user.email = email
        user.display_name = display_name
        db.commit()
    return user


def _create_session(
    db: Session,
    user: User,
    response: Response,
) -> str:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=_secret_hash(raw_token),
        csrf_token_hash=_secret_hash(csrf_token),
        created_at=now,
        expires_at=now + SESSION_DURATION,
    )
    db.add(auth_session)
    db.commit()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=int(SESSION_DURATION.total_seconds()),
        path="/",
    )
    response.set_cookie(
        key="trippilot_csrf",
        value=csrf_token,
        httponly=False,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=int(SESSION_DURATION.total_seconds()),
        path="/",
    )
    return csrf_token


def _auth_context(db: Session, raw_token: str) -> AuthContext | None:
    auth_session = db.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == _secret_hash(raw_token)
        )
    )
    if auth_session is None:
        return None
    expires_at = auth_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        db.delete(auth_session)
        db.commit()
        return None
    user = db.get(User, auth_session.user_id)
    if user is None:
        db.delete(auth_session)
        db.commit()
        return None
    return AuthContext(user=user, auth_session=auth_session, db=db)


def require_auth(request: Request) -> Generator[AuthContext, None, None]:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token or len(raw_token) > 128:
        raise HTTPException(status_code=401, detail="Sign-in is required.")
    db = session_factory_for_url(configured_database_url())()
    try:
        context = _auth_context(db, raw_token)
        if context is None:
            raise HTTPException(
                status_code=401,
                detail="Your session has expired. Sign in again.",
            )
        yield context
    finally:
        db.close()


def require_csrf(
    context: AuthContext,
    x_csrf_token: str | None,
    csrf_cookie: str | None,
) -> None:
    if (
        not x_csrf_token
        or not csrf_cookie
        or not hmac.compare_digest(x_csrf_token, csrf_cookie)
        or not hmac.compare_digest(
            context.auth_session.csrf_token_hash,
            _secret_hash(x_csrf_token),
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="A valid CSRF token is required for this request.",
        )


@router.get("/providers", response_model=list[OAuthProviderStatus])
def get_oauth_providers() -> list[OAuthProviderStatus]:
    return oauth_provider_status()


@router.get("/me", response_model=AuthStatusResponse)
def get_auth_status(request: Request) -> AuthStatusResponse:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token or len(raw_token) > 128:
        return AuthStatusResponse(authenticated=False)

    db_url = os.environ.get("DATABASE_URL", "").strip()
    if not db_url:
        raise HTTPException(
            status_code=503,
            detail="Sign-in status cannot be verified without a database.",
        )

    db = session_factory_for_url(db_url)()
    try:
        context = _auth_context(db, raw_token)
        if context is None:
            return AuthStatusResponse(authenticated=False)
        csrf_cookie = request.cookies.get("trippilot_csrf", "")
        csrf_token = None
        if csrf_cookie and hmac.compare_digest(
            context.auth_session.csrf_token_hash,
            _secret_hash(csrf_cookie),
        ):
            csrf_token = csrf_cookie
        return AuthStatusResponse(
            authenticated=True,
            user_id=context.user.id,
            provider=context.user.provider,
            email=context.user.email,
            display_name=context.user.display_name,
            csrf_token=csrf_token,
        )
    finally:
        db.close()


@router.get("/{provider}/login")
async def start_oauth_login(provider: OAuthProvider, request: Request) -> Response:
    oauth_provider = _oauth_client(provider)
    return await oauth_provider.authorize_redirect(
        request,
        redirect_uri=_callback_uri(provider),
    )


@router.get("/{provider}/callback")
async def finish_oauth_login(
    provider: OAuthProvider,
    request: Request,
    response: Response,
) -> Response:
    oauth_provider = _oauth_client(provider)
    try:
        token = await oauth_provider.authorize_access_token(request)
    except OAuthError:
        return Response(
            status_code=303,
            headers={"Location": _frontend_redirect("error")},
        )

    if provider == "google":
        userinfo = token.get("userinfo")
        if not isinstance(userinfo, Mapping):
            raise HTTPException(
                status_code=401,
                detail="Google did not return a valid identity.",
            )
        subject = userinfo.get("sub")
        if not isinstance(subject, str) or not subject:
            raise HTTPException(
                status_code=401,
                detail="Google did not return a valid identity.",
            )
        email_value = userinfo.get("email")
        email_verified = userinfo.get("email_verified") is True
        email = (
            email_value
            if email_verified and isinstance(email_value, str)
            else None
        )
        name_value = userinfo.get("name")
        display_name = name_value if isinstance(name_value, str) else None
    else:
        profile_response = await oauth_provider.get("user", token=token)
        profile_response.raise_for_status()
        profile = profile_response.json()
        if not isinstance(profile, Mapping):
            raise HTTPException(
                status_code=401,
                detail="GitHub did not return a valid identity.",
            )
        subject_value = profile.get("id")
        if not isinstance(subject_value, int):
            raise HTTPException(
                status_code=401,
                detail="GitHub did not return a valid identity.",
            )
        subject = str(subject_value)
        emails_response = await oauth_provider.get("user/emails", token=token)
        emails_response.raise_for_status()
        email_entries = emails_response.json()
        email = None
        if isinstance(email_entries, list):
            for entry in email_entries:
                if (
                    isinstance(entry, Mapping)
                    and entry.get("primary") is True
                    and entry.get("verified") is True
                    and isinstance(entry.get("email"), str)
                ):
                    email = entry["email"]
                    break
        name_value = profile.get("name") or profile.get("login")
        display_name = name_value if isinstance(name_value, str) else None

    db = session_factory_for_url(configured_database_url())()
    try:
        user = _upsert_user(db, provider, subject, email, display_name)
        _create_session(db, user, response)
    finally:
        db.close()
    response.status_code = 303
    response.headers["Location"] = _frontend_redirect("connected")
    return response


@router.post("/logout", status_code=204)
def logout(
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
    context.db.delete(context.auth_session)
    context.db.commit()
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        "trippilot_csrf",
        path="/",
        secure=COOKIE_SECURE,
        samesite="lax",
    )
    response.status_code = 204
    return response
