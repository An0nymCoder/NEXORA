from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.session import get_db_session
from app.modules.identity.dependencies import AuthenticatedContext, get_current_context
from app.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    UserProfile,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LoginResponse:
    """Authenticate CEO/user with email and password."""
    client_ip = request.client.host if request.client else None
    service = AuthService(session=session, settings=settings)
    return await service.authenticate_ceo(
        email=payload.email,
        password=payload.password,
        ip_address=client_ip,
    )


@router.get("/me", response_model=AuthSessionResponse)
async def read_me(
    ctx: Annotated[AuthenticatedContext, Depends(get_current_context)],
) -> AuthSessionResponse:
    """Return current authenticated user profile and session metadata."""
    return AuthSessionResponse(
        user=UserProfile.model_validate(ctx.user),
        token_expires_at=ctx.expires_at,
        token_jti=ctx.jti,
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    ctx: Annotated[AuthenticatedContext, Depends(get_current_context)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogoutResponse:
    """Revoke the current JWT in Redis and record logout in audit logs."""
    client_ip = request.client.host if request.client else None
    service = AuthService(session=session, settings=settings)
    await service.revoke_session(
        user=ctx.user,
        jti=ctx.jti,
        expires_at=ctx.expires_at,
        ip_address=client_ip,
    )
    return LogoutResponse(detail="Session revoked successfully.")
