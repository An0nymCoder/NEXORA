from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.models.agent import Agent
from app.database.models.ai_budget import AiBudgetAccount, AiBudgetReservation
from app.database.models.mission import Mission, MissionDeliverable, MissionLog
from app.database.models.organization import Organization
from app.database.models.runtime_session import RuntimeSession
from app.database.models.skill import MissionSkillSelection, Skill
from app.database.models.user import User
from app.modules.events.event_manager import persist_event
from app.modules.phase5.access import is_ceo_user
from app.modules.phase5.orchestrator import (
    build_deterministic_dag,
    collect_mission_subtree,
    load_dependency_edges,
)
from app.modules.runtime.runtime_manager import RuntimeManager
from app.modules.skills.importer import (
    SkillImportError,
    SkillSecurityError,
    compute_directory_sha256,
)
from app.modules.storage.drive_storage import DriveStorageError, LocalRcloneDriveStorage
from app.repositories.audit_repository import AuditRepository

logger = logging.getLogger(__name__)

_ALLOWED_URI_SCHEMES = {"http", "https", ""}
_FORBIDDEN_URI_PREFIXES = ("javascript:", "data:", "file:", "vbscript:")


class ExecutionEngineError(HTTPException):
    """Domain error raised during mission execution preparation or validation."""


def _validate_resource_uri(resource_uri: str | None) -> str | None:
    if resource_uri is None:
        return None
    stripped = resource_uri.strip()
    if not stripped:
        return None
    lowered = stripped.lower()
    if lowered.startswith(_FORBIDDEN_URI_PREFIXES):
        raise ExecutionEngineError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Schéma URI interdit pour resource_uri.",
        )
    parsed = urlparse(stripped)
    if parsed.scheme.lower() not in _ALLOWED_URI_SCHEMES:
        raise ExecutionEngineError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Schéma URI non autorisé : '{parsed.scheme}'.",
        )
    if parsed.scheme == "" and stripped.startswith("//"):
        raise ExecutionEngineError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL protocol-relative interdite pour resource_uri.",
        )
    if parsed.scheme == "" and (".." in Path(stripped).parts or stripped.startswith("/")):
        raise ExecutionEngineError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chemin local absolu ou traversal interdit pour resource_uri.",
        )
    return stripped


class ExecutionEngineService:
    """Transforms CEO-approved plans into validated, wave-ordered executable missions.

    Enforces CEO approval binding, plan version/checksum integrity, DAG cycle &
    dependency checks, skill hash verification, budget/token checks, and places
    missions into `awaiting_execution_auth` while runtime flags are disabled.
    """

    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)
        self.runtime_manager = RuntimeManager(session=session, settings=settings)

    async def compute_plan_checksum(self, mission: Mission) -> str:
        """Compute deterministic SHA-256 checksum binding mission fields, DAG edges, and skills."""
        subtree = await collect_mission_subtree(self.session, mission)
        subtree_ids = [m.id for m in subtree]
        edges = await load_dependency_edges(self.session, subtree_ids)
        skill_rows = list(
            (
                await self.session.execute(
                    select(MissionSkillSelection)
                    .where(
                        MissionSkillSelection.mission_id.in_(subtree_ids),
                        MissionSkillSelection.is_active.is_(True),
                    )
                    .order_by(MissionSkillSelection.skill_id.asc())
                )
            )
            .scalars()
            .all()
        )
        canonical = {
            "root_id": str(mission.id),
            "missions": [
                {
                    "id": str(m.id),
                    "title": m.title,
                    "objective": m.objective,
                    "assigned_agent_id": str(m.assigned_agent_id),
                    "expected_result": m.expected_result,
                    "expected_deliverables": list(m.expected_deliverables or []),
                    "acceptance_criteria": list(m.acceptance_criteria or []),
                    "priority": m.priority,
                    "requires_ceo_approval": bool(m.requires_ceo_approval),
                }
                for m in sorted(subtree, key=lambda x: str(x.id))
            ],
            "edges": sorted((str(e.mission_id), str(e.depends_on_mission_id)) for e in edges),
            "skills": [
                {
                    "mission_id": str(s.mission_id),
                    "skill_id": str(s.skill_id),
                    "sha256_verified": s.sha256_verified,
                }
                for s in skill_rows
            ],
        }
        encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    async def bind_ceo_approval(
        self,
        *,
        mission_id: uuid.UUID,
        actor: User,
        organization_id: uuid.UUID,
    ) -> Mission:
        """Bind a CEO approval to the current plan version and checksum."""
        if not is_ceo_user(actor):
            raise ExecutionEngineError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le CEO peut approuver l'exécution d'une mission.",
            )
        mission = await self._load_mission(mission_id, organization_id)
        mission.approved_by_user_id = actor.id
        mission.approved_at = datetime.now(UTC)
        mission.approval_invalidated_reason = None
        mission.requires_ceo_approval = False
        checksum = await self.compute_plan_checksum(mission)
        mission.plan_checksum = checksum

        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="execution.ceo_approval.bound",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            details={
                "organization_id": str(organization_id),
                "plan_version": mission.plan_version,
                "plan_checksum": checksum,
            },
        )
        await self.session.flush()
        return mission

    async def invalidate_approval(
        self,
        *,
        mission_id: uuid.UUID,
        organization_id: uuid.UUID,
        reason: str,
    ) -> Mission:
        """Invalidate previous CEO approval upon plan modification and bump version."""
        mission = await self._load_mission(mission_id, organization_id)
        mission.plan_version += 1
        mission.approved_by_user_id = None
        mission.approved_at = None
        mission.requires_ceo_approval = True
        mission.approval_invalidated_reason = reason
        mission.execution_readiness = "not_prepared"
        await self.session.flush()
        return mission

    async def _check_budget_and_tokens(
        self, *, organization_id: uuid.UUID, reasons: list[str]
    ) -> None:
        if (
            self.settings.AI_MONTHLY_BUDGET_USD <= 0.0
            and self.settings.AI_MONTHLY_TOKEN_LIMIT <= 0
        ):
            return
        now = datetime.now(UTC)
        month_key = now.strftime("%Y-%m")
        acct = (
            await self.session.execute(
                select(AiBudgetAccount).where(
                    AiBudgetAccount.organization_id == organization_id,
                    AiBudgetAccount.period_month == month_key,
                )
            )
        ).scalar_one_or_none()
        if acct is None:
            return

        active_res = (
            await self.session.execute(
                select(
                    func.coalesce(func.sum(AiBudgetReservation.reserved_usd), 0.0),
                    func.coalesce(func.sum(AiBudgetReservation.reserved_tokens), 0),
                ).where(
                    AiBudgetReservation.organization_id == organization_id,
                    AiBudgetReservation.period_month == month_key,
                    AiBudgetReservation.status == "RESERVED",
                    AiBudgetReservation.expires_at > now,
                )
            )
        ).one()
        active_reserved_usd = float(active_res[0] or 0.0)
        active_reserved_tokens = int(active_res[1] or 0)

        if (
            self.settings.AI_MONTHLY_BUDGET_USD > 0.0
            and (float(acct.spent_usd) + active_reserved_usd)
            >= self.settings.AI_MONTHLY_BUDGET_USD
        ):
            reasons.append("monthly_budget_exceeded")

        if (
            self.settings.AI_MONTHLY_TOKEN_LIMIT > 0
            and (int(acct.spent_tokens) + active_reserved_tokens)
            >= self.settings.AI_MONTHLY_TOKEN_LIMIT
        ):
            reasons.append("monthly_token_limit_exceeded")

    async def verify_ceo_approval(
        self,
        *,
        mission_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> tuple[bool, list[str], str]:
        """Verify approval binding, plan checksum, skill hashes on disk, agents, and budget."""
        mission = await self._load_mission(mission_id, organization_id)
        reasons: list[str] = []
        current_checksum = await self.compute_plan_checksum(mission)

        if mission.approved_by_user_id is None or mission.approved_at is None:
            reasons.append("missing_ceo_approval")
        else:
            approver = (
                await self.session.execute(
                    select(User).where(User.id == mission.approved_by_user_id)
                )
            ).scalar_one_or_none()
            if approver is None or not is_ceo_user(approver):
                reasons.append("invalid_approver_role")

        if not mission.plan_checksum or mission.plan_checksum != current_checksum:
            reasons.append("plan_modified_since_approval")
            if mission.approved_by_user_id is not None:
                mission.approval_invalidated_reason = "plan_checksum_mismatch"
                mission.approved_by_user_id = None
                mission.approved_at = None
                mission.requires_ceo_approval = True
                mission.plan_version += 1
                mission.execution_readiness = "not_prepared"

        subtree = await collect_mission_subtree(self.session, mission)
        subtree_ids = [m.id for m in subtree]

        for node in subtree:
            agent = (
                await self.session.execute(
                    select(Agent).where(
                        Agent.id == node.assigned_agent_id,
                        Agent.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if agent is None or not agent.is_enabled:
                reasons.append(f"inactive_or_missing_agent:{node.id}")

        selections = list(
            (
                await self.session.execute(
                    select(MissionSkillSelection).where(
                        MissionSkillSelection.mission_id.in_(subtree_ids),
                        MissionSkillSelection.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        quarantine_root = self.settings.resolved_skills_quarantine_root
        for sel in selections:
            skill = (
                await self.session.execute(
                    select(Skill).where(
                        Skill.id == sel.skill_id,
                        Skill.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if (
                skill is None
                or skill.status != "APPROVED"
                or skill.source_modified_detected
                or skill.sha256_digest != sel.sha256_verified
            ):
                reasons.append(f"skill_integrity_or_approval_failed:{sel.skill_id}")
                continue

            if not skill.quarantine_path or not Path(skill.quarantine_path).exists():
                reasons.append(f"skill_quarantine_missing:{sel.skill_id}")
                continue
            try:
                disk_hash, _inv, _has_scripts, _scripts = compute_directory_sha256(
                    Path(skill.quarantine_path),
                    root_boundary=quarantine_root,
                )
            except (SkillSecurityError, SkillImportError) as exc:
                logger.warning(
                    "Quarantine SHA-256 verification failed for skill '%s': %s",
                    skill.slug,
                    exc,
                )
                reasons.append(f"skill_quarantine_invalid:{sel.skill_id}")
                continue
            if disk_hash != skill.sha256_digest or disk_hash != sel.sha256_verified:
                skill.source_modified_detected = True
                skill.status = "QUARANTINED"
                reasons.append(f"skill_disk_hash_mismatch:{sel.skill_id}")

        await self._check_budget_and_tokens(organization_id=organization_id, reasons=reasons)
        await self.session.flush()
        return len(reasons) == 0, reasons, current_checksum

    async def prepare_mission_execution(
        self,
        *,
        mission_id: uuid.UUID,
        actor: User,
        organization_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Prepare DAG waves and isolated runtime sessions, stopping at awaiting_execution_auth."""
        mission = await self._load_mission(mission_id, organization_id)
        ok, reasons, checksum = await self.verify_ceo_approval(
            mission_id=mission_id, organization_id=organization_id
        )
        if not ok:
            raise ExecutionEngineError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Validation d'exécution refusée : {', '.join(reasons)}",
            )

        subtree = await collect_mission_subtree(self.session, mission)
        subtree_ids = [m.id for m in subtree]
        edges = await load_dependency_edges(self.session, subtree_ids)
        try:
            nodes = build_deterministic_dag(subtree, edges)
        except ValueError as exc:
            raise ExecutionEngineError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"DAG invalide : {exc}",
            ) from exc

        # Preload active approved skill slugs per mission so mission_context.json is accurate.
        sel_rows = (
            await self.session.execute(
                select(MissionSkillSelection.mission_id, Skill.slug)
                .join(Skill, Skill.id == MissionSkillSelection.skill_id)
                .where(
                    MissionSkillSelection.mission_id.in_(subtree_ids),
                    MissionSkillSelection.is_active.is_(True),
                    Skill.organization_id == organization_id,
                    Skill.status == "APPROVED",
                )
            )
        ).all()
        approved_skills_by_mission: dict[uuid.UUID, list[str]] = {}
        for m_id, s_slug in sel_rows:
            approved_skills_by_mission.setdefault(m_id, []).append(str(s_slug))

        failed_or_cancelled = {
            m.id for m in subtree if m.status in {"failed", "cancelled"}
        }
        blocked_missions: list[uuid.UUID] = []
        waves_map: dict[int, list[dict[str, Any]]] = {}
        prepared_session_ids: list[uuid.UUID] = []

        for node in nodes:
            node_mission = node.mission
            upstream_failed = any(
                uuid.UUID(dep) in failed_or_cancelled for dep in node.dependency_ids
            )
            if upstream_failed:
                blocked_missions.append(node_mission.id)
                failed_or_cancelled.add(node_mission.id)
                node_status = "blocked_by_upstream_failure"
            else:
                existing_session = (
                    await self.session.execute(
                        select(RuntimeSession)
                        .where(
                            RuntimeSession.organization_id == organization_id,
                            RuntimeSession.mission_id == node_mission.id,
                            RuntimeSession.lifecycle_state.in_(["CREATED", "VALIDATING", "READY"]),
                        )
                        .order_by(RuntimeSession.created_at.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if existing_session is not None:
                    if existing_session.lifecycle_state != "READY":
                        if existing_session.lifecycle_state == "VALIDATING":
                            existing_session.lifecycle_state = "READY"
                        else:
                            await self.runtime_manager.validate_session(
                                existing_session.id, organization_id=organization_id, actor=actor
                            )
                    prepared_session_ids.append(existing_session.id)
                else:
                    agent = (
                        await self.session.execute(
                            select(Agent).where(
                                Agent.id == node_mission.assigned_agent_id,
                                Agent.organization_id == organization_id,
                            )
                        )
                    ).scalar_one()
                    ctx = await self.runtime_manager.prepare_session(
                        organization_id=organization_id,
                        agent_slug=agent.slug,
                        mission_id=node_mission.id,
                        started_by_user_id=actor.id,
                        is_simulated=True,
                        approved_skill_names=sorted(
                            approved_skills_by_mission.get(node_mission.id, [])
                        ),
                    )
                    await self.runtime_manager.validate_session(
                        ctx.session_record.id, organization_id=organization_id, actor=actor
                    )
                    prepared_session_ids.append(ctx.session_record.id)
                node_mission.execution_readiness = "awaiting_execution_auth"
                node_status = "awaiting_execution_auth"

            waves_map.setdefault(node.wave, []).append(
                {
                    "mission_id": str(node_mission.id),
                    "title": node_mission.title,
                    "wave": node.wave,
                    "depends_on": list(node.dependency_ids),
                    "status": node_status,
                }
            )

        waves = [
            {"wave": w, "missions": waves_map[w]}
            for w in sorted(waves_map.keys())
        ]
        mission.execution_readiness = "awaiting_execution_auth"
        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="execution_prepared",
                from_status=mission.status,
                to_status=mission.status,
                actor_user_id=actor.id,
                message=(
                    f"Préparation Phase 6 terminée ({len(waves)} vague(s), "
                    f"{len(prepared_session_ids)} session(s) en attente d'autorisation)."
                ),
                details={
                    "plan_version": mission.plan_version,
                    "plan_checksum": checksum,
                    "runtime_enabled": self.settings.ANTIGRAVITY_RUNTIME_ENABLED,
                },
            )
        )
        await persist_event(
            self.session,
            event_type="mission.updated",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            organization_id=organization_id,
            actor_id=str(actor.id),
            payload={
                "mission_id": str(mission.id),
                "execution_readiness": "awaiting_execution_auth",
                "wave_count": len(waves),
            },
        )
        await self.session.flush()
        return {
            "mission_id": mission.id,
            "organization_id": organization_id,
            "plan_version": mission.plan_version,
            "plan_checksum": checksum,
            "execution_readiness": mission.execution_readiness,
            "runtime_enabled": self.settings.ANTIGRAVITY_RUNTIME_ENABLED,
            "auto_execution_enabled": False,
            "wave_count": len(waves),
            "waves": waves,
            "prepared_session_ids": prepared_session_ids,
            "blocked_missions": blocked_missions,
        }

    async def authorize_real_execution(
        self,
        *,
        mission_id: uuid.UUID,
        actor: User,
        organization_id: uuid.UUID,
    ) -> Mission:
        """Gatekeeper for real execution: hard-blocked while ANTIGRAVITY_RUNTIME_ENABLED=false."""
        if not self.settings.ANTIGRAVITY_RUNTIME_ENABLED:
            raise ExecutionEngineError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Exécution réelle désactivée (ANTIGRAVITY_RUNTIME_ENABLED=false).",
            )
        if not is_ceo_user(actor):
            raise ExecutionEngineError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le CEO peut autoriser l'exécution réelle.",
            )
        mission = await self._load_mission(mission_id, organization_id)
        if mission.execution_readiness != "awaiting_execution_auth":
            raise ExecutionEngineError(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "La mission doit être au statut 'awaiting_execution_auth' "
                    "avant autorisation d'exécution réelle."
                ),
            )
        ok, reasons, checksum = await self.verify_ceo_approval(
            mission_id=mission_id, organization_id=organization_id
        )
        if not ok:
            raise ExecutionEngineError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Autorisation refusée : {', '.join(reasons)}",
            )

        mission.execution_readiness = "authorized"
        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="execution_authorized",
                from_status=mission.status,
                to_status=mission.status,
                actor_user_id=actor.id,
                message="Exécution réelle explicitement autorisée par le CEO.",
                details={
                    "plan_version": mission.plan_version,
                    "plan_checksum": checksum,
                },
            )
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="execution.real_execution.authorized",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            details={
                "organization_id": str(organization_id),
                "plan_version": mission.plan_version,
                "plan_checksum": checksum,
            },
        )
        await persist_event(
            self.session,
            event_type="execution.authorized",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            organization_id=organization_id,
            actor_id=str(actor.id),
            payload={
                "mission_id": str(mission.id),
                "plan_version": mission.plan_version,
                "execution_readiness": "authorized",
            },
        )
        await self.session.flush()
        return mission

    async def cancel_preparation(
        self,
        *,
        mission_id: uuid.UUID,
        actor: User,
        organization_id: uuid.UUID,
    ) -> Mission:
        """Cancel prepared execution and cancel prepared RuntimeSession rows without launching."""
        mission = await self._load_mission(mission_id, organization_id)
        mission.execution_readiness = "cancelled"
        now = datetime.now(UTC)

        subtree = await collect_mission_subtree(self.session, mission)
        subtree_ids = [m.id for m in subtree]
        prepared_sessions = list(
            (
                await self.session.execute(
                    select(RuntimeSession).where(
                        RuntimeSession.organization_id == organization_id,
                        RuntimeSession.mission_id.in_(subtree_ids),
                        RuntimeSession.lifecycle_state.in_(["CREATED", "VALIDATING", "READY"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        for rs in prepared_sessions:
            rs.lifecycle_state = "CANCELLED"
            rs.status = "interrupted"
            rs.termination_reason = "preparation_cancelled_by_ceo"
            rs.completed_at = now

        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="execution_preparation_cancelled",
                from_status=mission.status,
                to_status=mission.status,
                actor_user_id=actor.id,
                message="Préparation d'exécution annulée par le CEO.",
                details={"cancelled_sessions_count": len(prepared_sessions)},
            )
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="execution.preparation.cancelled",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            details={
                "organization_id": str(organization_id),
                "cancelled_sessions_count": len(prepared_sessions),
            },
        )
        await persist_event(
            self.session,
            event_type="mission.cancelled",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            organization_id=organization_id,
            actor_id=str(actor.id),
            payload={
                "mission_id": str(mission.id),
                "execution_readiness": "cancelled",
                "cancelled_sessions_count": len(prepared_sessions),
            },
        )
        await self.session.flush()
        return mission

    async def register_deliverable(
        self,
        *,
        mission_id: uuid.UUID,
        organization_id: uuid.UUID,
        deliverable_type: str,
        title: str,
        content_summary: str = "",
        resource_uri: str | None = None,
        payload_json: dict[str, Any] | None = None,
        produced_by_agent_id: uuid.UUID | None = None,
    ) -> MissionDeliverable:
        """Persist a structured deliverable in `pending_validation` state."""
        await self._load_mission(mission_id, organization_id)
        safe_uri = _validate_resource_uri(resource_uri)
        if produced_by_agent_id is not None:
            agent = (
                await self.session.execute(
                    select(Agent).where(
                        Agent.id == produced_by_agent_id,
                        Agent.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if agent is None:
                raise ExecutionEngineError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Agent producteur introuvable dans cette organisation.",
                )
        body = json.dumps(payload_json or {}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(body + title.encode("utf-8")).hexdigest()
        item = MissionDeliverable(
            organization_id=organization_id,
            mission_id=mission_id,
            produced_by_agent_id=produced_by_agent_id,
            deliverable_type=deliverable_type,
            title=title,
            content_summary=content_summary,
            resource_uri=safe_uri,
            payload_json=payload_json or {},
            sha256_digest=digest,
            validation_status="pending_validation",
        )
        self.session.add(item)
        await self.session.flush()
        await self.session.refresh(item)
        return item

    async def validate_deliverable(
        self,
        *,
        deliverable_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor: User,
        decision: str,
    ) -> MissionDeliverable:
        if not is_ceo_user(actor):
            raise ExecutionEngineError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le CEO peut valider ou rejeter un livrable.",
            )
        item = (
            await self.session.execute(
                select(MissionDeliverable).where(
                    MissionDeliverable.id == deliverable_id,
                    MissionDeliverable.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if item is None:
            raise ExecutionEngineError(
                status_code=status.HTTP_404_NOT_FOUND, detail="Livrable introuvable."
            )
        if decision not in {"validated", "rejected"}:
            raise ExecutionEngineError(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Décision invalide."
            )
        item.validation_status = decision
        item.validated_by_user_id = actor.id
        item.validated_at = datetime.now(UTC)

        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action=f"deliverable.{decision}",
            target_type="mission_deliverable",
            target_id=str(item.id),
            status="success",
            details={
                "organization_id": str(organization_id),
                "mission_id": str(item.mission_id),
                "decision": decision,
            },
        )
        await persist_event(
            self.session,
            event_type=f"deliverable.{decision}",
            aggregate_type="mission_deliverable",
            aggregate_id=str(item.id),
            organization_id=organization_id,
            actor_id=str(actor.id),
            payload={
                "deliverable_id": str(item.id),
                "mission_id": str(item.mission_id),
                "validation_status": decision,
            },
        )
        await self.session.flush()
        return item

    async def store_deliverable_file(
        self,
        *,
        mission_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor: User,
        deliverable_type: str,
        title: str,
        filename: str,
        content_text: str | None = None,
        content_base64: str | None = None,
        content_type: str | None = None,
        content_summary: str = "",
        produced_by_agent_id: uuid.UUID | None = None,
        sync_now: bool = True,
        storage: LocalRcloneDriveStorage | None = None,
    ) -> MissionDeliverable:
        """Persist a deliverable artifact in local NexoraDoc + optional non-destructive rclone."""
        await self._load_mission(mission_id, organization_id)
        if produced_by_agent_id is not None:
            agent = (
                await self.session.execute(
                    select(Agent).where(
                        Agent.id == produced_by_agent_id,
                        Agent.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if agent is None:
                raise ExecutionEngineError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Agent producteur introuvable dans cette organisation.",
                )

        if content_text is not None:
            raw_bytes = content_text.encode("utf-8")
        elif content_base64 is not None:
            try:
                raw_bytes = base64.b64decode(content_base64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ExecutionEngineError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Contenu base64 invalide.",
                ) from exc
        else:
            raise ExecutionEngineError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Contenu du livrable manquant.",
            )

        if len(raw_bytes) > self.settings.DRIVE_API_UPLOAD_MAX_BYTES:
            raise ExecutionEngineError(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"Fichier trop volumineux ({len(raw_bytes)} octets > "
                    f"{self.settings.DRIVE_API_UPLOAD_MAX_BYTES} octets)."
                ),
            )

        org = (
            await self.session.execute(
                select(Organization).where(Organization.id == organization_id)
            )
        ).scalar_one_or_none()
        org_slug = org.slug if org is not None else "nexora"

        deliverable_id = uuid.uuid4()
        adapter = storage or LocalRcloneDriveStorage.from_settings(self.settings)
        try:
            stored = await adapter.store_bytes(
                organization_slug=org_slug,
                mission_id=mission_id,
                deliverable_id=deliverable_id,
                filename=filename,
                data=raw_bytes,
                title=title,
                deliverable_type=deliverable_type,
                content_type=content_type,
                sync_now=sync_now,
            )
        except DriveStorageError as exc:
            raise ExecutionEngineError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        storage_meta = {
            "backend": "local_rclone",
            "relative_path": stored.relative_path,
            "metadata_relative_path": stored.metadata_relative_path,
            "rclone_remote_path": stored.rclone_remote_path,
            "size_bytes": stored.size_bytes,
            "content_type": stored.content_type,
            "sync_status": stored.sync_status,
            "sync_error": stored.sync_error,
            "synced_at": stored.synced_at,
        }
        item = MissionDeliverable(
            id=deliverable_id,
            organization_id=organization_id,
            mission_id=mission_id,
            produced_by_agent_id=produced_by_agent_id,
            deliverable_type=deliverable_type,
            title=title,
            content_summary=content_summary,
            resource_uri=None,
            payload_json={"storage": storage_meta},
            sha256_digest=stored.sha256_digest,
            validation_status="pending_validation",
        )
        self.session.add(item)
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="deliverable.stored",
            target_type="mission_deliverable",
            target_id=str(item.id),
            status="success",
            details={
                "organization_id": str(organization_id),
                "mission_id": str(mission_id),
                "relative_path": stored.relative_path,
                "size_bytes": stored.size_bytes,
                "sync_status": stored.sync_status,
            },
        )
        await persist_event(
            self.session,
            event_type="deliverable.registered",
            aggregate_type="mission_deliverable",
            aggregate_id=str(item.id),
            organization_id=organization_id,
            actor_id=str(actor.id),
            payload={
                "deliverable_id": str(item.id),
                "mission_id": str(mission_id),
                "sync_status": stored.sync_status,
            },
        )
        await self.session.flush()
        await self.session.refresh(item)
        return item

    async def sync_deliverable_to_drive(
        self,
        *,
        deliverable_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor: User,
        storage: LocalRcloneDriveStorage | None = None,
    ) -> dict[str, Any]:
        item = (
            await self.session.execute(
                select(MissionDeliverable).where(
                    MissionDeliverable.id == deliverable_id,
                    MissionDeliverable.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if item is None:
            raise ExecutionEngineError(
                status_code=status.HTTP_404_NOT_FOUND, detail="Livrable introuvable."
            )
        payload = dict(item.payload_json or {})
        storage_meta = dict(payload.get("storage") or {})
        rel_path = storage_meta.get("relative_path")
        if not isinstance(rel_path, str) or not rel_path:
            raise ExecutionEngineError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ce livrable n'est pas associé à un fichier local NexoraDoc.",
            )
        adapter = storage or LocalRcloneDriveStorage.from_settings(self.settings)
        try:
            result = await adapter.sync_existing(
                relative_path=rel_path,
                metadata_relative_path=storage_meta.get("metadata_relative_path"),
            )
        except DriveStorageError as exc:
            raise ExecutionEngineError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        storage_meta.update(result)
        payload["storage"] = storage_meta
        item.payload_json = payload
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="deliverable.drive_synced",
            target_type="mission_deliverable",
            target_id=str(item.id),
            status="success" if result["sync_status"] == "synced" else "failure",
            details={
                "organization_id": str(organization_id),
                "sync_status": result["sync_status"],
            },
        )
        await self.session.flush()
        return {"deliverable_id": item.id, **result}

    async def _load_mission(
        self, mission_id: uuid.UUID, organization_id: uuid.UUID
    ) -> Mission:
        mission = (
            await self.session.execute(
                select(Mission).where(
                    Mission.id == mission_id,
                    Mission.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if mission is None:
            raise ExecutionEngineError(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        return mission
