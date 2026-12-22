from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.organization import Organization
from app.database.models.user import User


async def get_default_organization(session: AsyncSession) -> Organization:
    org = (
        await session.execute(select(Organization).where(Organization.slug == "nexora"))
    ).scalar_one_or_none()
    if org is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
        )
    return org


def is_ceo_user(user: User) -> bool:
    """True only for the global CEO / superuser principal."""
    return bool(user.is_superuser) or user.role.lower() == "ceo"


def _is_global_admin(user: User) -> bool:
    return is_ceo_user(user)


async def assert_org_access(
    session: AsyncSession, user: User, organization_id: uuid.UUID
) -> None:
    """Enforce strict organization isolation on Phase 5 resources.

    CEO/superuser can access every organization. Other users may only access organizations
    they own (explicit membership table is not needed for the current single-tenant model).
    """
    if _is_global_admin(user):
        org = (
            await session.execute(select(Organization).where(Organization.id == organization_id))
        ).scalar_one_or_none()
        if org is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
            )
        return

    owned = (
        await session.execute(
            select(Organization.id).where(
                Organization.id == organization_id,
                Organization.owner_user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if owned is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès refusé : cette ressource appartient à une autre organisation.",
        )


def accessible_organization_ids_subquery(user: User):
    """Sync helper used inside service queries (None means all organizations)."""
    if _is_global_admin(user):
        return None
    return select(Organization.id).where(Organization.owner_user_id == user.id)


async def accessible_organization_ids(
    session: AsyncSession, user: User
) -> set[uuid.UUID] | None:
    """Resolve accessible organization ids (None means global access across organizations)."""
    if _is_global_admin(user):
        return None
    rows = await session.execute(
        select(Organization.id).where(Organization.owner_user_id == user.id)
    )
    return set(rows.scalars().all())
