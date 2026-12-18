from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import correlation_id_ctx
from app.database.models.rbac import Permission, Role, RolePermission, UserRole
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.dependencies import get_current_user
from app.repositories.audit_repository import AuditRepository

# Explicit baseline matrix for role names extensible to future human & AI roles.
AI_AGENT_ROLES = {"ai_agent", "agent", "service_agent"}


async def get_user_permissions(session: AsyncSession, user: User) -> set[str]:
    """Resolve effective permission codes from PostgreSQL RBAC tables."""
    if user.role.lower() in AI_AGENT_ROLES:
        # AI agents never receive organization/governance admin permissions.
        return set()

    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id)
    )
    rows = await session.execute(stmt)
    codes = {row[0] for row in rows.fetchall()}

    # If user_roles has not been explicitly populated yet for a standard role, check role name.
    if not codes and user.role:
        role_stmt = (
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .where(Role.name == user.role)
        )
        role_rows = await session.execute(role_stmt)
        codes = {row[0] for row in role_rows.fetchall()}

    return codes


def require_permission(permission_code: str) -> Callable[..., User]:
    """FastAPI dependency enforcing server-side RBAC permission and auditing denials."""

    async def _dependency(
        request: Request,
        user: Annotated[User, Depends(get_current_user)],
        session: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> User:
        permissions = await get_user_permissions(session, user)
        if permission_code not in permissions:
            audit = AuditRepository(session)
            await audit.record(
                actor_user_id=user.id,
                actor_type="user",
                action="auth.permission.denied",
                target_type="endpoint",
                target_id=request.url.path,
                status="denied",
                correlation_id=correlation_id_ctx.get(),
                ip_address=request.client.host if request.client else None,
                details={
                    "required_permission": permission_code,
                    "user_role": user.role,
                    "method": request.method,
                },
            )
            await session.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission required: {permission_code}.",
            )
        return user

    return _dependency
