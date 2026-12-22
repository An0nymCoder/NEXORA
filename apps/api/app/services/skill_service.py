from __future__ import annotations

import logging
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx, redact_sensitive
from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.mission import Mission, MissionLog
from app.database.models.skill import (
    MissionSkillSelection,
    Skill,
    SkillImportLog,
    SkillReviewHistory,
)
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.phase5.access import (
    accessible_organization_ids,
    assert_org_access,
    is_ceo_user,
)
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.modules.skills.analyzer import analyze_skill_static
from app.modules.skills.importer import (
    SkillImportError,
    SkillSecurityError,
    _load_allowlist_policy,
    _validate_contained_regular_path,
    compute_directory_sha256,
    copy_and_hash_regular_file_nofollow,
    discover_allowlisted_skills,
    import_skill_to_quarantine,
    load_allowlist_entries,
    parse_skill_markdown,
    read_regular_file_nofollow,
)
from app.modules.skills.scoring import score_skill
from app.modules.skills.workflow import CEO_ONLY_TARGET_STATUSES, validate_skill_transition
from app.repositories.audit_repository import AuditRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.skill_repository import SkillRepository
from app.schemas.events import EventEnvelope
from app.schemas.skills import (
    MissionSkillSelectionItem,
    SkillDetailResponse,
    SkillDiscoveredItem,
    SkillDiscoveryResponse,
    SkillImportLogItem,
    SkillImportResponse,
    SkillListResponse,
    SkillReviewHistoryItem,
    SkillSummary,
)

logger = logging.getLogger(__name__)

_DOMAIN_DEPARTMENT_MAP: dict[str, list[str]] = {
    "development": ["development"],
    "audiovisual": ["audiovisual"],
    "social-media": ["social-media"],
    "opportunities": ["opportunities"],
    "transverse": ["management", "development", "audiovisual", "social-media", "opportunities"],
}


class SkillService:
    """Governed Skill Manager service handling discovery, quarantine, analysis & projection."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        external_root: Path | None = None,
        allowlist_path: Path | None = None,
        quarantine_root: Path | None = None,
        workspaces_root: Path | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.external_root = (external_root or settings.resolved_external_skills_root).resolve()
        self.allowlist_path = (allowlist_path or settings.resolved_skills_allowlist_path).resolve()
        self.quarantine_root = (
            quarantine_root or settings.resolved_skills_quarantine_root
        ).resolve()
        self.workspaces = MissionWorkspaceManager(
            (workspaces_root or settings.resolved_workspaces_root).resolve()
        )
        self.repo = SkillRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.audit = AuditRepository(session)

    async def _require_org_id(self, actor: User | None = None) -> uuid.UUID:
        if actor is not None:
            allowed = await accessible_organization_ids(self.session, actor)
            if allowed is not None:
                if not allowed:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Aucune organisation accessible pour cet utilisateur.",
                    )
                return next(iter(allowed))
        org = await self.org_repo.get_organization_by_slug("nexora")
        if org is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
            )
        return org.id

    async def discover_skills(self, *, actor: User) -> SkillDiscoveryResponse:
        """Scan only the 77 allowlisted external _agy skills (read-only, zero script exec)."""
        org_id = await self._require_org_id(actor)
        existing_rows = {
            s.slug: s
            for s in await self.repo.list_skills(organization_id=org_id, limit=500)
        }
        try:
            _data, forbidden_paths, _manifests = _load_allowlist_policy(self.allowlist_path)
            scanned = discover_allowlisted_skills(
                external_root=self.external_root,
                allowlist_path=self.allowlist_path,
            )
        except (SkillSecurityError, SkillImportError) as exc:
            logger.warning("Skill discovery failed: %s", exc)
            await self.audit.record(
                action="skill.discover",
                target_type="skill_registry",
                target_id="allowlist",
                actor_user_id=actor.id,
                status="failure",
                correlation_id=correlation_id_ctx.get(),
                details={"error": str(exc)},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Découverte des skills refusée par la politique de sécurité.",
            ) from exc

        items: list[SkillDiscoveredItem] = []
        for entry, resolved_dir, digest, _inv, has_scripts, script_files, parsed in scanned:
            existing = existing_rows.get(entry.slug)
            modified = bool(existing is not None and existing.sha256_digest != digest)
            items.append(
                SkillDiscoveredItem(
                    slug=entry.slug,
                    name=parsed.name,
                    description=parsed.description,
                    domain=entry.domain,
                    category=entry.category,
                    source_group=entry.group_path,
                    source_relative_path=entry.relative_path,
                    canonical_source_path=str(resolved_dir),
                    sha256_digest=digest,
                    has_scripts=has_scripts,
                    script_files=script_files,
                    already_imported=existing is not None,
                    current_status=existing.status if existing else None,  # type: ignore[arg-type]
                    source_modified_detected=modified,
                )
            )

        env = await persist_event(
            self.session,
            event_type="skill.discovered",
            aggregate_type="skill_registry",
            aggregate_id="allowlist",
            actor_id=str(actor.id),
            payload={"discovered_count": len(items)},
        )
        await self.audit.record(
            action="skill.discover",
            target_type="skill_registry",
            target_id="allowlist",
            actor_user_id=actor.id,
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={"discovered_count": len(items)},
        )
        await self.session.commit()
        await publish_event_to_redis(env, self.settings)

        return SkillDiscoveryResponse(
            external_root=str(self.external_root),
            allowlist_count=len(scanned),
            discovered_count=len(items),
            excluded_patterns=forbidden_paths or [".skill-hunter/**", "**/*_ai/**"],
            items=items,
        )

    async def import_skills(
        self,
        *,
        actor: User,
        slugs: list[str] | None = None,
        auto_analyze: bool = True,
    ) -> SkillImportResponse:
        """Import allowlisted skills into QUARANTINED (and optionally analyze to PENDING_REVIEW)."""
        org_id = await self._require_org_id(actor)
        try:
            _data, forbidden_paths, _manifests = _load_allowlist_policy(self.allowlist_path)
            entries = load_allowlist_entries(
                external_root=self.external_root,
                allowlist_path=self.allowlist_path,
            )
        except (SkillSecurityError, SkillImportError) as exc:
            logger.warning("Skill allowlist load failed during import: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Allowlist de skills invalide ou refusée.",
            ) from exc
        entries_by_slug = {e.slug: e for e in entries}

        target_slugs = list(entries_by_slug.keys()) if slugs is None else list(slugs)
        imported_count = 0
        updated_count = 0
        rejected_count = 0
        logs: list[SkillImportLog] = []
        events_to_publish: list[EventEnvelope] = []

        for slug in target_slugs:
            if slug not in entries_by_slug:
                rejected_count += 1
                rej_log = SkillImportLog(
                    organization_id=org_id,
                    skill_id=None,
                    skill_slug=slug,
                    action="rejected_unlisted",
                    status_after=None,
                    sha256_digest=None,
                    source_path=str(self.external_root),
                    actor_user_id=actor.id,
                    details={"reason": "Skill non présent dans la liste blanche autorisée."},
                )
                self.session.add(rej_log)
                await self.session.flush()
                logs.append(rej_log)
                await self.audit.record(
                    action="skill.import_rejected",
                    target_type="skill",
                    target_id=slug,
                    actor_user_id=actor.id,
                    status="failure",
                    correlation_id=correlation_id_ctx.get(),
                    details={"reason": "unlisted_or_excluded"},
                )
                continue

            entry = entries_by_slug[slug]
            try:
                pkg = import_skill_to_quarantine(
                    entry=entry,
                    external_root=self.external_root,
                    quarantine_root=self.quarantine_root,
                    forbidden_patterns=forbidden_paths,
                )
            except (SkillSecurityError, SkillImportError) as exc:
                logger.warning("Skill import rejected for '%s': %s", slug, exc)
                rejected_count += 1
                action = (
                    "rejected_symlink"
                    if "Symlink" in str(exc) or "symbolique" in str(exc)
                    else (
                        "rejected_traversal"
                        if "Évasion" in str(exc) or "interdit" in str(exc)
                        else "rejected_malformed"
                    )
                )
                err_log = SkillImportLog(
                    organization_id=org_id,
                    skill_id=None,
                    skill_slug=slug,
                    action=action,
                    status_after=None,
                    sha256_digest=None,
                    source_path=str(self.external_root / entry.relative_path),
                    actor_user_id=actor.id,
                    details={"error": str(exc)},
                )
                self.session.add(err_log)
                await self.session.flush()
                logs.append(err_log)
                await self.audit.record(
                    action="skill.import_rejected",
                    target_type="skill",
                    target_id=slug,
                    actor_user_id=actor.id,
                    status="failure",
                    correlation_id=correlation_id_ctx.get(),
                    details={"action": action, "error": str(exc)},
                )
                continue

            now = datetime.now(UTC)
            existing = await self.repo.get_by_slug(org_id, entry.slug)
            compat_depts = list(_DOMAIN_DEPARTMENT_MAP.get(entry.domain, [entry.domain]))

            if existing is None:
                skill = Skill(
                    organization_id=org_id,
                    slug=entry.slug,
                    name=pkg.frontmatter.name,
                    description=pkg.frontmatter.description,
                    domain=entry.domain,
                    category=entry.category,
                    tags=[entry.domain, entry.category],
                    source_group=entry.group_path,
                    source_relative_path=entry.relative_path,
                    canonical_source_path=str(pkg.canonical_source_path),
                    quarantine_path=str(pkg.quarantine_path),
                    status="QUARANTINED",
                    risk_level="medium",
                    sha256_digest=pkg.sha256_digest,
                    source_modified_detected=False,
                    file_inventory=pkg.file_inventory,
                    has_scripts=pkg.has_scripts,
                    script_files=pkg.script_files,
                    declared_metadata={
                        "frontmatter": pkg.frontmatter.raw_frontmatter,
                        "sources": pkg.sources_json,
                    },
                    unknown_metadata_fields=[],
                    static_analysis={},
                    score_total=0.0,
                    score_breakdown={},
                    compatible_departments=compat_depts,
                    instructions_markdown=pkg.raw_skill_md,
                    imported_at=now,
                )
                self.session.add(skill)
                await self.session.flush()
                imported_count += 1
                self.session.add(
                    SkillReviewHistory(
                        skill_id=skill.id,
                        from_status="DISCOVERED",
                        to_status="QUARANTINED",
                        actor_user_id=actor.id,
                        reason="Import sécurisé initial en quarantaine (aucun script exécuté).",
                        sha256_at_review=pkg.sha256_digest,
                        risk_level_at_review="medium",
                    )
                )
                log_action = "imported"
            else:
                hash_changed = existing.sha256_digest != pkg.sha256_digest
                prev_status = existing.status
                existing.name = pkg.frontmatter.name
                existing.description = pkg.frontmatter.description
                existing.canonical_source_path = str(pkg.canonical_source_path)
                existing.quarantine_path = str(pkg.quarantine_path)
                existing.sha256_digest = pkg.sha256_digest
                existing.file_inventory = pkg.file_inventory
                existing.has_scripts = pkg.has_scripts
                existing.script_files = pkg.script_files
                existing.declared_metadata = {
                    "frontmatter": pkg.frontmatter.raw_frontmatter,
                    "sources": pkg.sources_json,
                }
                existing.instructions_markdown = pkg.raw_skill_md
                existing.imported_at = now
                if hash_changed:
                    existing.source_modified_detected = True
                    # Integrity rule: any source modification forces re-quarantine & re-approval
                    if existing.status in {"APPROVED", "PENDING_REVIEW", "DISABLED"}:
                        existing.status = "QUARANTINED"
                        self.session.add(
                            SkillReviewHistory(
                                skill_id=existing.id,
                                from_status=prev_status,
                                to_status="QUARANTINED",
                                actor_user_id=actor.id,
                                reason=(
                                    "Modification SHA-256 détectée sur la source : "
                                    "retour forcé en quarantaine."
                                ),
                                sha256_at_review=pkg.sha256_digest,
                                risk_level_at_review=existing.risk_level,
                            )
                        )
                updated_count += 1
                skill = existing
                log_action = "reimported_modified" if hash_changed else "imported"

            if auto_analyze:
                await self._run_static_analysis_and_scoring(
                    skill=skill, actor=actor, pkg_sources=pkg.sources_json
                )

            imp_log = SkillImportLog(
                organization_id=org_id,
                skill_id=skill.id,
                skill_slug=skill.slug,
                action=log_action,
                status_after=skill.status,
                sha256_digest=skill.sha256_digest,
                source_path=skill.canonical_source_path,
                actor_user_id=actor.id,
                details={
                    "has_scripts": skill.has_scripts,
                    "risk_level": skill.risk_level,
                    "score_total": skill.score_total,
                },
            )
            self.session.add(imp_log)
            await self.session.flush()
            logs.append(imp_log)

            events_to_publish.append(
                await persist_event(
                    self.session,
                    event_type="skill.imported",
                    aggregate_type="skill",
                    aggregate_id=str(skill.id),
                    actor_id=str(actor.id),
                    payload={
                        "slug": skill.slug,
                        "status": skill.status,
                        "risk_level": skill.risk_level,
                        "sha256": skill.sha256_digest,
                    },
                )
            )

        await self.audit.record(
            action="skill.import_batch",
            target_type="skill_registry",
            target_id="allowlist",
            actor_user_id=actor.id,
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={
                "imported_count": imported_count,
                "updated_count": updated_count,
                "rejected_count": rejected_count,
            },
        )
        await self.session.commit()

        for env in events_to_publish:
            await publish_event_to_redis(env, self.settings)

        return SkillImportResponse(
            imported_count=imported_count,
            updated_count=updated_count,
            rejected_count=rejected_count,
            logs=[SkillImportLogItem.model_validate(item) for item in logs],
        )

    async def _run_static_analysis_and_scoring(
        self,
        *,
        skill: Skill,
        actor: User,
        pkg_sources: list[dict[str, Any]] | None = None,
    ) -> None:
        sources_list = (
            pkg_sources
            if pkg_sources is not None
            else list((skill.declared_metadata or {}).get("sources") or [])
        )
        frontmatter = dict((skill.declared_metadata or {}).get("frontmatter") or {})
        q_dir = Path(skill.quarantine_path) if skill.quarantine_path else None
        analysis = analyze_skill_static(
            raw_skill_md=skill.instructions_markdown,
            frontmatter=frontmatter,
            script_files=list(skill.script_files or []),
            file_inventory=list(skill.file_inventory or []),
            quarantine_dir=q_dir,
        )
        score = score_skill(
            slug=skill.slug,
            domain=skill.domain,
            description=skill.description,
            raw_skill_md=skill.instructions_markdown,
            sources_json=sources_list,
            analysis=analysis,
            compatible_departments=list(skill.compatible_departments or []),
        )

        skill.risk_level = analysis.risk_level
        skill.unknown_metadata_fields = analysis.unknown_metadata_fields
        skill.static_analysis = analysis.to_dict()
        skill.score_total = score.total
        skill.score_breakdown = score.breakdown
        skill.last_analyzed_at = datetime.now(UTC)

        # Keep tampered skills strictly in QUARANTINED; never auto-promote them.
        if skill.status == "QUARANTINED" and not skill.source_modified_detected:
            skill.status = "PENDING_REVIEW"
            self.session.add(
                SkillReviewHistory(
                    skill_id=skill.id,
                    from_status="QUARANTINED",
                    to_status="PENDING_REVIEW",
                    actor_user_id=actor.id,
                    reason=(
                        f"Analyse statique & scoring terminés : {analysis.summary} "
                        "(En attente de validation CEO)."
                    ),
                    sha256_at_review=skill.sha256_digest,
                    risk_level_at_review=skill.risk_level,
                )
            )

    async def list_skills(
        self,
        *,
        status_filter: str | None = None,
        domain: str | None = None,
        risk_level: str | None = None,
        search: str | None = None,
    ) -> SkillListResponse:
        org_id = await self._require_org_id()
        rows = await self.repo.list_skills(
            organization_id=org_id,
            status=status_filter,
            domain=domain,
            risk_level=risk_level,
            search=search,
        )
        counts_status = await self.repo.count_by_field(org_id, "status")
        counts_risk = await self.repo.count_by_field(org_id, "risk_level")
        return SkillListResponse(
            items=[SkillSummary.model_validate(r) for r in rows],
            total=len(rows),
            counts_by_status=counts_status,
            counts_by_risk=counts_risk,
        )

    async def get_skill_detail(self, *, skill_id: uuid.UUID) -> SkillDetailResponse:
        org_id = await self._require_org_id()
        skill = await self.repo.get_by_id(skill_id)
        if skill is None or skill.organization_id != org_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill introuvable.")
        history = await self.repo.list_review_history(skill.id)
        import_logs = await self.repo.list_import_logs(organization_id=org_id, skill_id=skill.id)
        excerpt = skill.instructions_markdown[:4000]
        return SkillDetailResponse(
            skill=SkillSummary.model_validate(skill),
            declared_metadata=dict(skill.declared_metadata or {}),
            file_inventory=list(skill.file_inventory or []),
            static_analysis=dict(skill.static_analysis or {}),
            instructions_excerpt=excerpt,
            review_history=[SkillReviewHistoryItem.model_validate(h) for h in history],
            import_logs=[SkillImportLogItem.model_validate(i) for i in import_logs],
        )

    async def analyze_skill(self, *, skill_id: uuid.UUID, actor: User) -> SkillDetailResponse:
        org_id = await self._require_org_id(actor)
        skill = await self.repo.get_by_id(skill_id)
        if skill is None or skill.organization_id != org_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill introuvable.")

        # Verify quarantine copy integrity before analyzing
        if skill.quarantine_path and Path(skill.quarantine_path).exists():
            q_path = Path(skill.quarantine_path)
            try:
                digest, _inv, _has_scripts, _scripts = compute_directory_sha256(
                    q_path, root_boundary=self.quarantine_root
                )
            except (SkillSecurityError, SkillImportError) as exc:
                logger.warning("Quarantine integrity check failed for '%s': %s", skill.slug, exc)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Intégrité du répertoire de quarantaine invalide.",
                ) from exc
            if digest != skill.sha256_digest:
                skill.source_modified_detected = True
                if skill.status != "QUARANTINED":
                    prev_status = skill.status
                    skill.status = "QUARANTINED"
                    self.session.add(
                        SkillReviewHistory(
                            skill_id=skill.id,
                            from_status=prev_status,
                            to_status="QUARANTINED",
                            actor_user_id=actor.id,
                            reason=(
                                "Altération SHA-256 détectée en quarantaine : "
                                "retour forcé en QUARANTINED."
                            ),
                            sha256_at_review=digest,
                            risk_level_at_review=skill.risk_level,
                        )
                    )

        await self._run_static_analysis_and_scoring(skill=skill, actor=actor)
        env = await persist_event(
            self.session,
            event_type="skill.analyzed",
            aggregate_type="skill",
            aggregate_id=str(skill.id),
            actor_id=str(actor.id),
            payload={
                "slug": skill.slug,
                "status": skill.status,
                "risk_level": skill.risk_level,
                "score_total": skill.score_total,
            },
        )
        await self.audit.record(
            action="skill.analyze",
            target_type="skill",
            target_id=str(skill.id),
            actor_user_id=actor.id,
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={"slug": skill.slug, "risk_level": skill.risk_level},
        )
        await self.session.commit()
        await publish_event_to_redis(env, self.settings)
        return await self.get_skill_detail(skill_id=skill.id)

    async def transition_status(
        self,
        *,
        skill_id: uuid.UUID,
        target_status: str,
        reason: str,
        actor: User,
    ) -> SkillDetailResponse:
        org_id = await self._require_org_id(actor)
        skill = await self.repo.get_by_id(skill_id)
        if skill is None or skill.organization_id != org_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill introuvable.")

        if target_status in CEO_ONLY_TARGET_STATUSES and not is_ceo_user(actor):
            await self.audit.record(
                action="skill.transition_denied",
                target_type="skill",
                target_id=str(skill.id),
                actor_user_id=actor.id,
                status="denied",
                correlation_id=correlation_id_ctx.get(),
                details={"target_status": target_status, "actor_role": actor.role},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le CEO peut approuver ou rejeter un skill.",
            )

        ok, err = validate_skill_transition(
            current_status=skill.status,
            target_status=target_status,
        )
        if not ok:
            await self.audit.record(
                action="skill.transition_rejected",
                target_type="skill",
                target_id=str(skill.id),
                actor_user_id=actor.id,
                status="failure",
                correlation_id=correlation_id_ctx.get(),
                details={
                    "from_status": skill.status,
                    "target_status": target_status,
                    "error": err,
                },
            )
            await self.session.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=err)

        # Before approving or reactivating to APPROVED, verify SHA-256 integrity on quarantine copy
        if target_status == "APPROVED":
            await self._verify_skill_integrity_for_approval(skill=skill, actor=actor)

        prev_status = skill.status
        skill.status = target_status
        skill.review_reason = reason.strip()
        skill.reviewed_by_user_id = actor.id
        skill.reviewed_at = datetime.now(UTC)
        if target_status == "APPROVED":
            skill.source_modified_detected = False

        self.session.add(
            SkillReviewHistory(
                skill_id=skill.id,
                from_status=prev_status,
                to_status=target_status,
                actor_user_id=actor.id,
                reason=reason.strip(),
                sha256_at_review=skill.sha256_digest,
                risk_level_at_review=skill.risk_level,
            )
        )
        env = await persist_event(
            self.session,
            event_type="skill.status_changed",
            aggregate_type="skill",
            aggregate_id=str(skill.id),
            actor_id=str(actor.id),
            payload={
                "slug": skill.slug,
                "from_status": prev_status,
                "to_status": target_status,
                "risk_level": skill.risk_level,
            },
        )
        await self.audit.record(
            action=f"skill.{target_status.lower()}",
            target_type="skill",
            target_id=str(skill.id),
            actor_user_id=actor.id,
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={
                "slug": skill.slug,
                "from_status": prev_status,
                "to_status": target_status,
                "reason": reason.strip(),
            },
        )
        await self.session.commit()
        await publish_event_to_redis(env, self.settings)
        return await self.get_skill_detail(skill_id=skill.id)

    async def _verify_skill_integrity_for_approval(self, *, skill: Skill, actor: User) -> None:
        if not skill.quarantine_path or not Path(skill.quarantine_path).exists():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Copie de quarantaine manquante : réimportation requise avant approbation.",
            )
        q_path = Path(skill.quarantine_path)
        try:
            q_digest, _inv, _has, _scripts = compute_directory_sha256(
                q_path, root_boundary=self.quarantine_root
            )
            skill_md_path = _validate_contained_regular_path(
                q_path / "SKILL.md", self.quarantine_root
            )
            skill_md = read_regular_file_nofollow(skill_md_path).decode("utf-8")
            parse_skill_markdown(skill_md, expected_slug=skill.slug)
        except (SkillSecurityError, SkillImportError, UnicodeDecodeError) as exc:
            logger.warning("Approval integrity check failed for '%s': %s", skill.slug, exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Intégrité de la copie de quarantaine invalide.",
            ) from exc

        if q_digest != skill.sha256_digest:
            skill.source_modified_detected = True
            prev_status = skill.status
            skill.status = "QUARANTINED"
            self.session.add(
                SkillReviewHistory(
                    skill_id=skill.id,
                    from_status=prev_status,
                    to_status="QUARANTINED",
                    actor_user_id=actor.id,
                    reason=(
                        "Altération SHA-256 détectée avant approbation : "
                        "maintien forcé en QUARANTINED."
                    ),
                    sha256_at_review=q_digest,
                    risk_level_at_review=skill.risk_level,
                )
            )
            await self.audit.record(
                action="skill.integrity_mismatch",
                target_type="skill",
                target_id=str(skill.id),
                actor_user_id=actor.id,
                status="failure",
                correlation_id=correlation_id_ctx.get(),
                details={
                    "expected_sha256": skill.sha256_digest,
                    "actual_sha256": q_digest,
                },
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Modification SHA-256 détectée : approbation bloquée, réanalyse requise.",
            )

    async def list_mission_skills(
        self,
        *,
        mission_id: uuid.UUID,
        actor: User | None = None,
    ) -> list[MissionSkillSelectionItem]:
        mission = (
            await self.session.execute(select(Mission).where(Mission.id == mission_id))
        ).scalar_one_or_none()
        if mission is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        if actor is not None:
            await assert_org_access(self.session, actor, mission.organization_id)
        rows = await self.repo.list_mission_selections(mission_id)
        return [
            MissionSkillSelectionItem(
                id=sel.id,
                mission_id=sel.mission_id,
                skill_id=sel.skill_id,
                skill_slug=skill.slug,
                skill_name=skill.name,
                skill_status=skill.status,
                risk_level=skill.risk_level,
                sha256_verified=sel.sha256_verified,
                workspace_projection_path=sel.workspace_projection_path,
                selection_rationale=sel.selection_rationale,
                score_snapshot=sel.score_snapshot,
                is_active=sel.is_active and skill.status == "APPROVED",
                created_at=sel.created_at,
            )
            for sel, skill in rows
        ]

    async def distribute_to_mission(
        self,
        *,
        mission_id: uuid.UUID,
        skill_ids: list[uuid.UUID],
        rationale: str,
        actor: User,
        commit: bool = True,
    ) -> list[MissionSkillSelectionItem]:
        """Verify APPROVED + SHA-256 and project only selected skills into mission workspace."""
        mission = (
            await self.session.execute(select(Mission).where(Mission.id == mission_id))
        ).scalar_one_or_none()
        if mission is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        await assert_org_access(self.session, actor, mission.organization_id)
        org_id = mission.organization_id
        agent = (
            await self.session.execute(
                select(Agent).where(
                    Agent.id == mission.assigned_agent_id,
                    Agent.organization_id == org_id,
                )
            )
        ).scalar_one_or_none()
        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Agent assigné introuvable."
            )
        dept = (
            await self.session.execute(
                select(Department).where(Department.id == agent.department_id)
            )
        ).scalar_one_or_none()

        selected_skills: list[Skill] = []
        for sid in skill_ids:
            skill = await self.repo.get_by_id(sid)
            if skill is None or skill.organization_id != org_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Skill '{sid}' introuvable.",
                )
            if skill.status != "APPROVED":
                await self.audit.record(
                    action="skill.distribution_denied",
                    target_type="mission",
                    target_id=str(mission.id),
                    actor_user_id=actor.id,
                    status="denied",
                    correlation_id=correlation_id_ctx.get(),
                    details={"skill_slug": skill.slug, "skill_status": skill.status},
                )
                if commit:
                    await self.session.commit()
                else:
                    await self.session.flush()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Le skill '{skill.slug}' est au statut '{skill.status}' : "
                        "seuls les skills APPROVED peuvent être distribués."
                    ),
                )
            if skill.source_modified_detected:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Le skill '{skill.slug}' est marqué comme modifié (réaudit requis).",
                )
            if skill.compatible_departments:
                if dept is None or dept.slug not in skill.compatible_departments:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=(
                            f"Le skill '{skill.slug}' n'est pas compatible avec "
                            "le département de l'agent assigné."
                        ),
                    )

            # Re-verify quarantine SHA-256 integrity before projecting into mission workspace
            if not skill.quarantine_path or not Path(skill.quarantine_path).exists():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Copie de quarantaine manquante pour '{skill.slug}'.",
                )
            try:
                q_digest, _inv, _has, _scripts = compute_directory_sha256(
                    Path(skill.quarantine_path),
                    root_boundary=self.quarantine_root,
                )
            except (SkillSecurityError, SkillImportError) as exc:
                logger.warning("Distribution integrity check failed for '%s': %s", skill.slug, exc)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Copie de quarantaine invalide pour '{skill.slug}'.",
                ) from exc
            if q_digest != skill.sha256_digest:
                skill.source_modified_detected = True
                prev = skill.status
                skill.status = "QUARANTINED"
                self.session.add(
                    SkillReviewHistory(
                        skill_id=skill.id,
                        from_status=prev,
                        to_status="QUARANTINED",
                        actor_user_id=actor.id,
                        reason=(
                            "Discordance SHA-256 détectée lors de la distribution : "
                            "retour forcé en QUARANTINED."
                        ),
                        sha256_at_review=q_digest,
                        risk_level_at_review=skill.risk_level,
                    )
                )
                await self.audit.record(
                    action="skill.integrity_failed_on_distribute",
                    target_type="skill",
                    target_id=str(skill.id),
                    actor_user_id=actor.id,
                    status="failure",
                    correlation_id=correlation_id_ctx.get(),
                    details={"expected": skill.sha256_digest, "actual": q_digest},
                )
                if commit:
                    await self.session.commit()
                else:
                    await self.session.flush()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Intégrité SHA-256 invalide pour '{skill.slug}'; "
                        "skill rétrogradé en QUARANTINED."
                    ),
                )
            selected_skills.append(skill)

        # Build isolated mission workspace and project ONLY the approved selected skills
        ws = self.workspaces.prepare_workspace(
            mission_id=mission.id,
            agent_slug=agent.slug,
            agent_instructions=f"# {agent.display_name}\n\n{agent.mission}",
            mission_context={
                "title": mission.title,
                "objective": mission.objective,
                "priority": mission.priority,
            },
            approved_skill_names=[s.slug for s in selected_skills],
        )

        # Clear any previously projected skills in workspace so disabled/removed skills disappear
        if ws.skills_dir.exists():
            for child in ws.skills_dir.iterdir():
                if child.is_symlink() or child.is_file():
                    child.unlink()
                elif child.is_dir():
                    shutil.rmtree(child)

        existing_selections = {
            sel.skill_id: sel
            for sel, _sk in await self.repo.list_mission_selections(mission.id)
        }
        selected_id_set = {s.id for s in selected_skills}
        for sid, sel in existing_selections.items():
            if sid not in selected_id_set:
                sel.is_active = False

        for skill in selected_skills:
            src_q = _validate_contained_regular_path(
                Path(skill.quarantine_path or ""), self.quarantine_root
            )
            dst_skill_dir = (ws.skills_dir / skill.slug).resolve(strict=False)
            if not dst_skill_dir.is_relative_to(ws.skills_dir):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Chemin de projection invalide.",
                )
            dst_skill_dir.mkdir(parents=True, exist_ok=True)
            for item in skill.file_inventory or []:
                rel = str(item["relative_path"])
                try:
                    src_file = _validate_contained_regular_path(src_q / rel, src_q)
                except SkillSecurityError as exc:
                    logger.warning(
                        "Blocked unsafe source file '%s' in skill '%s': %s",
                        rel,
                        skill.slug,
                        exc,
                    )
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Fichier de quarantaine invalide ou symlink bloqué.",
                    ) from exc
                dst_file = (dst_skill_dir / rel).resolve(strict=False)
                if not dst_file.is_relative_to(dst_skill_dir):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Évasion bloquée pour '{rel}'.",
                    )
                try:
                    copied_hash, _size = copy_and_hash_regular_file_nofollow(
                        src_file, dst_file, file_mode=0o444
                    )
                except (SkillSecurityError, SkillImportError) as exc:
                    logger.warning(
                        "Failed projecting '%s' for skill '%s': %s", rel, skill.slug, exc
                    )
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Copie sécurisée du skill refusée.",
                    ) from exc
                expected_file_hash = item.get("sha256")
                if expected_file_hash and copied_hash != str(expected_file_hash):
                    dst_file.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Altération détectée lors de la projection du skill '{skill.slug}'."
                        ),
                    )

            sel_row = existing_selections.get(skill.id)
            if sel_row is None:
                self.session.add(
                    MissionSkillSelection(
                        mission_id=mission.id,
                        skill_id=skill.id,
                        selected_by_user_id=actor.id,
                        sha256_verified=skill.sha256_digest,
                        workspace_projection_path=str(dst_skill_dir),
                        selection_rationale=rationale.strip(),
                        score_snapshot=skill.score_total,
                        is_active=True,
                    )
                )
            else:
                sel_row.sha256_verified = skill.sha256_digest
                sel_row.workspace_projection_path = str(dst_skill_dir)
                sel_row.selection_rationale = rationale.strip()
                sel_row.score_snapshot = skill.score_total
                sel_row.is_active = True

        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="skills_projected",
                actor_user_id=actor.id,
                message=(
                    f"{len(selected_skills)} skill(s) approuvé(s) projeté(s) "
                    "dans le workspace isolé."
                ),
                details=redact_sensitive(
                    {
                        "skill_slugs": [s.slug for s in selected_skills],
                        "workspace_skills_dir": str(ws.skills_dir),
                    }
                ),
            )
        )
        env = await persist_event(
            self.session,
            event_type="skill.distributed",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            actor_id=str(actor.id),
            payload={
                "mission_id": str(mission.id),
                "skill_slugs": [s.slug for s in selected_skills],
            },
        )
        await self.audit.record(
            action="skill.distribute",
            target_type="mission",
            target_id=str(mission.id),
            actor_user_id=actor.id,
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={"skill_slugs": [s.slug for s in selected_skills]},
        )
        if commit:
            await self.session.commit()
            await publish_event_to_redis(env, self.settings)
        else:
            await self.session.flush()
        return await self.list_mission_skills(mission_id=mission.id, actor=actor)
