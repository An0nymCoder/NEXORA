from __future__ import annotations

import logging
import re
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging, correlation_id_ctx
from app.database.session import (
    close_db_engine,
    close_redis_client,
    get_session_factory,
    init_db_engine,
)
from app.services.bootstrap_service import bootstrap_initial_data

logger = logging.getLogger(__name__)
_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_MAX_REQUEST_BODY_BYTES = 2 * 1024 * 1024


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    init_db_engine(settings)

    if settings.APP_ENV != "test":
        factory = get_session_factory()
        async with factory() as session:
            await bootstrap_initial_data(session, settings)

    logger.info(
        "NEXORA API started",
        extra={"extra_data": {"env": settings.APP_ENV, "port": settings.API_PORT}},
    )
    try:
        yield
    finally:
        await close_redis_client()
        await close_db_engine()
        logger.info("NEXORA API stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    expose_docs = settings.APP_ENV not in {"staging", "production"}
    app = FastAPI(
        title=f"{settings.APP_NAME} API",
        version="0.1.0",
        docs_url="/api/docs" if expose_docs else None,
        redoc_url="/api/redoc" if expose_docs else None,
        openapi_url="/api/openapi.json" if expose_docs else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Correlation-ID"],
    )

    @app.middleware("http")
    async def request_size_guard_middleware(request: Request, call_next):
        raw_length = request.headers.get("Content-Length")
        if raw_length is not None:
            try:
                content_length = int(raw_length.strip())
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
            if content_length < 0:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
            if content_length > _MAX_REQUEST_BODY_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request body too large (max 2 MB)."},
                )
        return await call_next(request)

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        if settings.APP_ENV in {"staging", "production"}:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        raw_corr_id = (request.headers.get("X-Correlation-ID") or "").strip()
        corr_id = raw_corr_id if _CORRELATION_ID_RE.fullmatch(raw_corr_id) else str(uuid.uuid4())
        token = correlation_id_ctx.set(corr_id)
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = corr_id
            return response
        finally:
            correlation_id_ctx.reset(token)

    app.include_router(api_v1_router)
    return app


app = create_app()
