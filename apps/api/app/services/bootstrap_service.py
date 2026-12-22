from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import hash_password
from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.organization import Organization
from app.database.models.rbac import Permission, Role, RolePermission, UserRole
from app.modules.agents.roster_loader import load_agent_roster
from app.repositories.audit_repository import AuditRepository
from app.repositories.user_repository import UserRepository

logger = logging.getLogger(__name__)

_BOOTSTRAP_ADVISORY_LOCK_KEY = 720194810234561

_PERMISSION_DEFINITIONS: dict[str, str] = {
    "org:read": "Consulter l'organisation NEXORA",
    "org:write": "Modifier les informations autorisées de l'organisation",
    "department:read": "Consulter les départements et leurs agents",
    "department:write": "Modifier les informations autorisées d'un département",
    "department:delete": "Supprimer un département sans dépendances actives",
    "agent:read": "Consulter les fiches d'agents",
    "agent:write": "Modifier les métadonnées autorisées d'une fiche agent",
    "audit:read": "Consulter le journal d'audit de sécurité",
    "events:read": "Lire l'historique des événements temps réel",
    "events:stream": "Souscrire au flux Server-Sent Events",
    "conversation:read": "Consulter les conversations avec Awa",
    "conversation:write": "Créer des conversations et dialoguer avec Awa",
    "mission:read": "Consulter les missions, sous-tâches et rapports",
    "mission:write": "Créer et modifier des missions et livrables",
    "mission:delegate": "Déléguer une mission aux responsables de département",
    "mission:transition": "Faire évoluer le statut des missions et valider les transitions",
    "runtime:read": "Consulter l'état et l'historique du runtime Antigravity",
    "awa:read": "Consulter les analyses et brouillons de plans d'Awa",
    "awa:analyze": "Soumettre une demande d'analyse et de planification à Awa",
    "awa:approve": "Approuver ou refuser un brouillon de mission d'Awa (réservé CEO)",
    "skill:read": "Découvrir et consulter le catalogue des skills",
    "skill:import": "Importer des skills autorisés en quarantaine",
    "skill:analyze": "Exécuter l'analyse statique et le scoring des skills",
    "skill:submit_review": "Soumettre ou réactiver un skill pour validation CEO",
    "skill:approve": "Approuver ou rejeter un skill (réservé CEO)",
    "skill:disable": "Désactiver un skill existant",
    "skill:distribute": "Projeter des skills approuvés dans un workspace de mission",
    "orchestration:read": "Consulter les orchestrations et tâches préparées",
    "orchestration:write": "Initialiser et recalculer une orchestration",
    "delegation:read": "Consulter les attributions et leur historique",
    "delegation:write": "Attribuer, réattribuer ou annuler une attribution",
    "communication:read": "Consulter les messages et conversations inter-agents",
    "communication:write": "Envoyer des messages structurés inter-agents",
    "collaboration:request": "Créer une demande de collaboration inter-agents",
    "collaboration:respond": "Répondre à une demande de collaboration",
    "collaboration:approve": "Approuver ou refuser une collaboration (réservé CEO)",
    "workflow:read": "Consulter les workflows, étapes et transitions",
    "workflow:write": "Valider les transitions de préparation d'un workflow",
    "governance:read": "Consulter les demandes et décisions de gouvernance",
    "governance:approve": "Approuver, refuser, bloquer, débloquer ou annuler (réservé CEO)",
    "supervision:read": "Consulter la supervision consolidée et les activités agents",
    "execution:recover": "Lancer la réconciliation post-redémarrage (réservé CEO)",
}

_ROLE_PERMISSIONS_MAP: dict[str, list[str]] = {
    "ceo": list(_PERMISSION_DEFINITIONS.keys()),
    "member": [
        "org:read",
        "department:read",
        "agent:read",
        "events:read",
        "events:stream",
        "conversation:read",
        "mission:read",
        "runtime:read",
        "awa:read",
        "skill:read",
        "orchestration:read",
        "delegation:read",
        "communication:read",
        "communication:write",
        "workflow:read",
        "governance:read",
        "supervision:read",
    ],
    # AI agents never hold human/governance admin permissions
    "ai_agent": [],
}

_DEPARTMENT_DEFINITIONS: list[dict[str, Any]] = [
    {
        "slug": "management",
        "name": "Secrétariat Général",
        "mission": "Coordination transversale, synthèse, priorisation et interface CEO.",
        "color_hex": "#4fd1ff",
        "is_operational": False,
    },
    {
        "slug": "development",
        "name": "Development",
        "mission": (
            "Conception, développement, tests et livraison d'applications web, mobiles et API."
        ),
        "color_hex": "#8b7cf6",
        "is_operational": True,
    },
    {
        "slug": "audiovisual",
        "name": "Audiovisual",
        "mission": "Production audiovisuelle, montage vidéo, motion design et identité visuelle.",
        "color_hex": "#ff5fa2",
        "is_operational": True,
    },
    {
        "slug": "social-media",
        "name": "Social Media",
        "mission": "Stratégie éditoriale, présence numérique et pilotage des publications.",
        "color_hex": "#ffb347",
        "is_operational": True,
    },
    {
        "slug": "opportunities",
        "name": "Opportunities",
        "mission": (
            "Prospection, qualification d'opportunités, partenariats et pipeline commercial."
        ),
        "color_hex": "#3ddc97",
        "is_operational": True,
    },
]


async def _acquire_bootstrap_lock(session: AsyncSession) -> None:
    """Serialize concurrent bootstrap workers on PostgreSQL using a transaction advisory lock."""
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _BOOTSTRAP_ADVISORY_LOCK_KEY},
        )


async def _ensure_rbac_seed(session: AsyncSession) -> dict[str, Role]:
    existing_perms = {
        p.code: p for p in (await session.execute(select(Permission))).scalars().all()
    }
    for code, desc in _PERMISSION_DEFINITIONS.items():
        if code not in existing_perms:
            perm = Permission(code=code, description=desc)
            session.add(perm)
            await session.flush()
            existing_perms[code] = perm

    existing_roles = {r.name: r for r in (await session.execute(select(Role))).scalars().all()}
    for role_name, perm_codes in _ROLE_PERMISSIONS_MAP.items():
        role = existing_roles.get(role_name)
        if role is None:
            role = Role(
                name=role_name,
                description=f"Rôle système {role_name}",
                is_system=True,
            )
            session.add(role)
            await session.flush()
            existing_roles[role_name] = role

        existing_links = {
            row[0]
            for row in (
                await session.execute(
                    select(RolePermission.permission_id).where(
                        RolePermission.role_id == role.id
                    )
                )
            ).fetchall()
        }
        for code in perm_codes:
            perm = existing_perms[code]
            if perm.id not in existing_links:
                session.add(RolePermission(role_id=role.id, permission_id=perm.id))

        # Revoke collaboration:request from member if present from earlier seed versions.
        if role_name == "member" and "collaboration:request" in existing_perms:
            collab_perm_id = existing_perms["collaboration:request"].id
            if collab_perm_id in existing_links:
                await session.execute(
                    delete(RolePermission).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == collab_perm_id,
                    )
                )

    await session.flush()
    return existing_roles


async def sync_agent_metadata_from_roster(
    session: AsyncSession, settings: Settings, *, organization_id: Any
) -> int:
    """Explicitly sync non-lock agent metadata from YAML without altering governance locks."""
    roster_specs = load_agent_roster(settings.resolved_roster_path)
    existing_agents = {
        ag.slug: ag
        for ag in (
            await session.execute(select(Agent).where(Agent.organization_id == organization_id))
        )
        .scalars()
        .all()
    }
    updated = 0
    for spec in roster_specs:
        agent = existing_agents.get(spec.slug)
        if agent is None:
            continue
        changed = False
        for field_name, new_value in (
            ("display_name", spec.display_name),
            ("role_title", spec.role_title),
            ("mission", spec.mission),
            ("responsibilities", spec.responsibilities),
            ("exclusions", spec.exclusions),
            ("ai_routing", spec.ai_routing),
        ):
            if getattr(agent, field_name) != new_value:
                setattr(agent, field_name, new_value)
                changed = True
        if changed:
            updated += 1
    await session.flush()
    return updated


async def bootstrap_initial_data(
    session: AsyncSession,
    settings: Settings,
    *,
    sync_metadata: bool = False,
) -> dict[str, int]:
    """Idempotently seed RBAC roles/permissions, CEO user, org, departments, and agents."""
    await _acquire_bootstrap_lock(session)

    users = UserRepository(session)
    audit = AuditRepository(session)
    stats = {
        "ceo_created": 0,
        "departments_created": 0,
        "agents_created": 0,
        "agents_metadata_synced": 0,
    }

    roles_by_name = await _ensure_rbac_seed(session)

    ceo = await users.get_by_email(settings.CEO_EMAIL)
    if ceo is None:
        ceo = await users.create(
            email=settings.CEO_EMAIL,
            full_name=settings.CEO_FULL_NAME,
            password_hash=hash_password(settings.CEO_INITIAL_PASSWORD.get_secret_value()),
            role="ceo",
            is_superuser=True,
        )
        stats["ceo_created"] = 1
        await audit.record(
            actor_user_id=ceo.id,
            actor_type="system",
            action="bootstrap.ceo.created",
            target_type="user",
            target_id=str(ceo.id),
            details={"email": ceo.email, "role": ceo.role},
        )

    ceo_role = roles_by_name.get("ceo")
    if ceo_role is not None:
        link_exists = (
            await session.execute(
                select(UserRole).where(
                    UserRole.user_id == ceo.id,
                    UserRole.role_id == ceo_role.id,
                )
            )
        ).scalar_one_or_none()
        if link_exists is None:
            session.add(UserRole(user_id=ceo.id, role_id=ceo_role.id))

    org_result = await session.execute(select(Organization).where(Organization.slug == "nexora"))
    org = org_result.scalar_one_or_none()
    if org is None:
        org = Organization(
            slug="nexora",
            name=settings.APP_NAME,
            vision=(
                "Entreprise virtuelle pilotée par des agents IA spécialisés sous "
                "direction stratégique du Founder & CEO."
            ),
            owner_user_id=ceo.id,
            status="active",
        )
        session.add(org)
        await session.flush()

    dept_by_slug: dict[str, Department] = {}
    existing_depts = await session.execute(
        select(Department).where(Department.organization_id == org.id)
    )
    for dept in existing_depts.scalars().all():
        dept_by_slug[dept.slug] = dept

    for d_def in _DEPARTMENT_DEFINITIONS:
        if d_def["slug"] not in dept_by_slug:
            dept = Department(
                organization_id=org.id,
                slug=d_def["slug"],
                name=d_def["name"],
                mission=d_def["mission"],
                color_hex=d_def["color_hex"],
                is_operational=d_def["is_operational"],
            )
            session.add(dept)
            await session.flush()
            dept_by_slug[dept.slug] = dept
            stats["departments_created"] += 1

    existing_agents = await session.execute(select(Agent).where(Agent.organization_id == org.id))
    agent_slugs = {ag.slug for ag in existing_agents.scalars().all()}

    roster_specs = load_agent_roster(settings.resolved_roster_path)
    for spec in roster_specs:
        if spec.slug in agent_slugs:
            continue
        dept = dept_by_slug.get(spec.department_slug)
        if dept is None:
            raise ValueError(f"Unknown department slug in roster: {spec.department_slug}")

        agent = Agent(
            organization_id=org.id,
            department_id=dept.id,
            slug=spec.slug,
            display_name=spec.display_name,
            role_title=spec.role_title,
            mission=spec.mission,
            responsibilities=spec.responsibilities,
            exclusions=spec.exclusions,
            governance_rules=spec.governance_rules,
            ai_routing=spec.ai_routing,
            allowed_tools=[],
            phase=spec.phase,
            is_lead=spec.is_lead,
            is_enabled=spec.is_enabled,
            is_executable=spec.is_executable,
            status="configured" if spec.is_enabled else "disabled",
            reports_to_slug=spec.reports_to_slug,
        )
        session.add(agent)
        stats["agents_created"] += 1

    if sync_metadata:
        stats["agents_metadata_synced"] = await sync_agent_metadata_from_roster(
            session, settings, organization_id=org.id
        )

    await session.commit()
    logger.info("Initial bootstrap verified", extra={"extra_data": stats})
    return stats
