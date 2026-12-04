"""Helpers for API tests (not fixtures)."""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.security.passwords import hash_password

DEFAULT_PASSWORD = "a-long-enough-password"


async def prime_csrf(client: httpx.AsyncClient) -> str:
    """Fetch the CSRF cookie and send it as a header on every later request."""
    r = await client.get("/api/auth/csrf")
    token = r.json()["csrf"]
    client.headers["X-CSRF-Token"] = token
    return token


async def signup(
    client: httpx.AsyncClient,
    email: str = "alice@example.com",
    username: str = "alice",
    password: str = DEFAULT_PASSWORD,
) -> dict:
    await prime_csrf(client)
    r = await client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": password},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def make_user(
    db: AsyncSession,
    email: str,
    username: str,
    password: str = DEFAULT_PASSWORD,
    role: str = "user",
) -> User:
    user = User(email=email, username=username, password_hash=hash_password(password), role=role)
    db.add(user)
    await db.commit()
    return user


async def login(client: httpx.AsyncClient, identifier: str, password: str = DEFAULT_PASSWORD):
    await prime_csrf(client)
    r = await client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    return r.json()
