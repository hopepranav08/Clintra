"""Accounts and sessions."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..db import get_db
from ..errors import AppError, Conflict, Unauthorized
from ..models import User
from ..security.deps import client_ip, current_user, get_settings_dep
from ..security.passwords import DUMMY_HASH, hash_password, verify_password
from ..security.ratelimit import hit, peek
from ..security.tokens import (
    CSRF_COOKIE,
    REFRESH_COOKIE,
    clear_auth_cookies,
    create_access_token,
    issue_refresh,
    revoke_all,
    revoke_refresh,
    rotate_refresh,
    set_auth_cookies,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

Password = Annotated[str, Field(min_length=10, max_length=128)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_]{3,30}$")]

LOGIN_WINDOW = timedelta(minutes=15)
DAY = timedelta(days=1)


class RegisterIn(BaseModel):
    email: EmailStr
    username: Username
    password: Password
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = (
        None
    )


class LoginIn(BaseModel):
    identifier: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)
    ]
    password: Annotated[str, Field(min_length=1, max_length=128)]


class ChangePasswordIn(BaseModel):
    current_password: Annotated[str, Field(min_length=1, max_length=128)]
    new_password: Password


class DeleteAccountIn(BaseModel):
    password: Annotated[str, Field(min_length=1, max_length=128)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    username: str
    full_name: str | None
    role: str
    created_at: datetime


async def _start_session(db: AsyncSession, settings: Settings, user: User, response: Response):
    access = create_access_token(settings, user.id, user.role)
    refresh = await issue_refresh(db, settings, user)
    set_auth_cookies(response, settings, access, refresh)


@router.get("/csrf")
async def csrf(request: Request) -> dict:
    """Returns the CSRF token (also set as the `clintra_csrf` cookie by middleware)."""
    token = request.cookies.get(CSRF_COOKIE) or request.scope.get("state", {}).get("csrf_token")
    return {"csrf": token}


@router.post("/register", status_code=201, response_model=UserOut)
async def register(
    body: RegisterIn,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> User:
    await hit(db, f"signup:ip:{client_ip(request, settings)}", DAY, settings.signups_per_ip_per_day)
    email = body.email.lower()
    if (await db.execute(select(User.id).where(User.email == email))).first():
        raise Conflict("An account with this email already exists.", code="email_taken")
    username_taken = await db.execute(
        select(User.id).where(func.lower(User.username) == body.username.lower())
    )
    if username_taken.first():
        raise Conflict("That username is taken.", code="username_taken")

    user = User(
        email=email,
        username=body.username,
        full_name=body.full_name or None,
        password_hash=hash_password(body.password),
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    await db.commit()
    await _start_session(db, settings, user, response)
    return user


@router.post("/login", response_model=UserOut)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> User:
    ip = client_ip(request, settings)
    await hit(db, f"login:ip:{ip}", LOGIN_WINDOW, settings.logins_per_ip_per_15min)

    ident = body.identifier.lower()
    fail_key = f"login:fail:{ident}"
    limit = settings.login_failures_per_account_per_15min
    if await peek(db, fail_key, LOGIN_WINDOW) >= limit:
        raise AppError(
            "Too many failed attempts. Try again in 15 minutes.", code="rate_limited", status=429
        )

    user = (
        await db.execute(
            select(User).where((User.email == ident) | (func.lower(User.username) == ident))
        )
    ).scalar_one_or_none()
    # Verify against a dummy hash for unknown users so timing doesn't reveal who exists.
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not (user and ok):
        await hit(db, fail_key, LOGIN_WINDOW, limit + 1)
        raise AppError("Wrong email/username or password.", code="invalid_credentials", status=401)

    user.last_login_at = datetime.now(UTC)
    await db.commit()
    await _start_session(db, settings, user, response)
    return user


@router.post("/refresh", status_code=204)
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    raw = request.cookies.get(REFRESH_COOKIE)
    rotated = await rotate_refresh(db, settings, raw) if raw else None
    if rotated is None:
        clear_auth_cookies(response, settings)
        raise Unauthorized("Your session has ended. Please log in again.")
    user, new_raw = rotated
    set_auth_cookies(response, settings, create_access_token(settings, user.id, user.role), new_raw)
    response.status_code = 204
    return response


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        await revoke_refresh(db, raw)
    clear_auth_cookies(response, settings)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)) -> User:
    return user


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordIn,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    if not verify_password(body.current_password, user.password_hash):
        raise AppError("Current password is wrong.", code="invalid_credentials", status=401)
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    await revoke_all(db, user.id)
    await _start_session(db, settings, user, response)
    response.status_code = 204
    return response


@router.delete("/me", status_code=204)
async def delete_account(
    body: DeleteAccountIn,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    if not verify_password(body.password, user.password_hash):
        raise AppError("Password is wrong.", code="invalid_credentials", status=401)
    # Every user-owned table cascades from users.id, so one delete removes all their data.
    await db.execute(delete(User).where(User.id == user.id))
    await db.commit()
    clear_auth_cookies(response, settings)
    response.status_code = 204
    return response
