"""Application factory."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api import (
    admin,
    auth,
    chat,
    export,
    files,
    health,
    insights,
    library,
    molecules,
    usage,
    workspaces,
)
from .config import Settings, get_settings
from .connectors.http import close_http
from .db import make_engine, make_sessionmaker
from .errors import install_error_handlers
from .llm.factory import make_llm
from .log import configure_logging
from .middleware import RequestIdMiddleware
from .security.csrf import CSRFMiddleware
from .security.headers import SecurityHeadersMiddleware
from .security.ratelimit import IPRateLimitMiddleware
from .spa import mount_spa


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.check_production_ready()
    configure_logging()

    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await close_http()
        await engine.dispose()

    app = FastAPI(
        title="Clintra API",
        version="2.0.0",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.app_env != "production" else None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = make_sessionmaker(engine)
    app.state.llm = make_llm(settings)

    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(usage.router)
    app.include_router(chat.router)
    app.include_router(molecules.router)
    app.include_router(files.router)
    app.include_router(export.router)
    app.include_router(workspaces.router)
    app.include_router(insights.router)
    app.include_router(library.router)
    app.include_router(admin.router)
    mount_spa(app, settings.static_dir)  # last: catch-all for client routes

    # add_middleware wraps: the last added is outermost.
    # Order seen by a request: request id -> security headers -> IP limit -> CSRF -> app.
    app.add_middleware(CSRFMiddleware, settings=settings)
    app.add_middleware(IPRateLimitMiddleware, settings=settings)
    app.add_middleware(SecurityHeadersMiddleware, settings=settings)
    app.add_middleware(RequestIdMiddleware)
    return app
