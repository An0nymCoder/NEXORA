from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.core.config import REPO_ROOT


@dataclass(slots=True)
class LoadedAgentSpec:
    slug: str
    display_name: str
    role_title: str
    department_slug: str
    phase: int
    is_lead: bool
    is_enabled: bool
    is_executable: bool
    reports_to_slug: str | None
    mission: str
    responsibilities: list[str]
    exclusions: list[str]
    governance_rules: dict[str, Any]
    ai_routing: dict[str, Any]
    coordinates: list[str] = field(default_factory=list)
    competencies: list[str] = field(default_factory=list)
    deliverables: list[str] = field(default_factory=list)
    recommended_skill_groups: list[str] = field(default_factory=list)


def _load_and_validate_yaml(
    entry: dict[str, Any],
    *,
    expected_phase: int,
    expected_enabled: bool,
) -> dict[str, Any]:
    slug = str(entry["id"])
    config_rel = entry.get("config_file")
    if not config_rel or not isinstance(config_rel, str):
        raise FileNotFoundError(
            f"Agent '{slug}' (phase {expected_phase}) is missing 'config_file' in roster.json."
        )

    repo_root = REPO_ROOT.resolve()
    config_path = (repo_root / config_rel).resolve(strict=False)
    if not config_path.is_relative_to(repo_root):
        raise ValueError(f"Agent config path escapes repository root: '{config_rel}'")
    if config_path.is_symlink() or not config_path.exists():
        raise FileNotFoundError(f"Agent YAML config missing or symlinked: {config_path}")

    with config_path.open("r", encoding="utf-8") as yhandle:
        loaded = yaml.safe_load(yhandle)
    if not isinstance(loaded, dict):
        raise ValueError(f"Agent YAML config must be a mapping: {config_path}")

    yaml_id = str(loaded.get("id", "")).strip()
    if yaml_id and yaml_id != slug:
        raise ValueError(
            f"Roster/YAML id mismatch for '{slug}': YAML declares '{yaml_id}'."
        )

    yaml_dept = str(loaded.get("department", "")).strip()
    roster_dept = str(entry.get("department", "")).strip()
    if yaml_dept and yaml_dept != roster_dept:
        raise ValueError(
            f"Roster/YAML department mismatch for '{slug}': "
            f"roster='{roster_dept}', yaml='{yaml_dept}'."
        )

    if "phase" in loaded and int(loaded["phase"]) != expected_phase:
        raise ValueError(
            f"Roster/YAML phase mismatch for '{slug}': "
            f"expected={expected_phase}, yaml={loaded['phase']}."
        )

    roster_enabled = bool(entry.get("enabled", expected_enabled))
    if "enabled" not in loaded:
        raise ValueError(f"Agent YAML '{config_rel}' must explicitly declare 'enabled'.")
    yaml_enabled = bool(loaded["enabled"])
    if roster_enabled != yaml_enabled:
        raise ValueError(
            f"Roster/YAML enabled mismatch for '{slug}': "
            f"roster={roster_enabled}, yaml={yaml_enabled}."
        )
    if expected_phase == 2 and (roster_enabled or yaml_enabled):
        raise ValueError(f"Phase 2 specialist '{slug}' must remain disabled (enabled=false).")

    if "executable" not in loaded:
        raise ValueError(f"Agent YAML '{config_rel}' must explicitly declare 'executable'.")
    roster_exec = bool(entry.get("executable", False))
    yaml_exec = bool(loaded["executable"])
    if roster_exec != yaml_exec:
        raise ValueError(
            f"Roster/YAML executable mismatch for '{slug}': "
            f"roster={roster_exec}, yaml={yaml_exec}."
        )
    if roster_exec or yaml_exec:
        raise ValueError(
            f"Security lock violation: agent '{slug}' must keep executable=false."
        )

    roster_reports_to = str(entry["reports_to"]) if entry.get("reports_to") else None
    yaml_reports_to = str(loaded["reports_to"]) if loaded.get("reports_to") else None
    if yaml_reports_to is not None and yaml_reports_to != roster_reports_to:
        raise ValueError(
            f"Roster/YAML reports_to mismatch for '{slug}': "
            f"roster='{roster_reports_to}', yaml='{yaml_reports_to}'."
        )

    return loaded


def load_agent_roster(roster_path: Path) -> list[LoadedAgentSpec]:
    """Load all 5 Phase 1 leads and all 18 Phase 2 specialists with strict YAML validation."""
    if not roster_path.exists():
        raise FileNotFoundError(f"Agent roster not found at {roster_path}")

    with roster_path.open("r", encoding="utf-8") as handle:
        roster = json.load(handle)

    specs: list[LoadedAgentSpec] = []
    seen_slugs: set[str] = set()

    for lead in roster.get("phase_1_active_leads", []):
        slug = str(lead["id"])
        if slug in seen_slugs:
            raise ValueError(f"Duplicate agent id in roster: '{slug}'")
        seen_slugs.add(slug)

        yaml_data = _load_and_validate_yaml(
            lead,
            expected_phase=1,
            expected_enabled=True,
        )
        specs.append(
            LoadedAgentSpec(
                slug=slug,
                display_name=str(yaml_data.get("name", lead["name"])),
                role_title=str(yaml_data.get("role", lead["role"])),
                department_slug=str(yaml_data.get("department", lead["department"])),
                phase=1,
                is_lead=True,
                is_enabled=bool(lead.get("enabled", True)),
                # Phase 1 & 2 locked state: agents are never directly executable.
                is_executable=False,
                reports_to_slug=str(lead.get("reports_to")) if lead.get("reports_to") else None,
                mission=str(yaml_data.get("mission", "")).strip(),
                responsibilities=[str(item) for item in yaml_data.get("responsibilities", [])],
                exclusions=[str(item) for item in yaml_data.get("exclusions", [])],
                governance_rules=dict(yaml_data.get("governance", {})),
                ai_routing=dict(yaml_data.get("ai_routing", {})),
                coordinates=[str(item) for item in yaml_data.get("coordinates", [])],
                competencies=[str(item) for item in yaml_data.get("competencies", [])],
                deliverables=[str(item) for item in yaml_data.get("deliverables", [])],
                recommended_skill_groups=[
                    str(item) for item in yaml_data.get("recommended_skill_groups", [])
                ],
            )
        )

    for specialist in roster.get("phase_2_planned_specialists", []):
        slug = str(specialist["id"])
        if slug in seen_slugs:
            raise ValueError(f"Duplicate agent id in roster: '{slug}'")
        seen_slugs.add(slug)

        yaml_data = _load_and_validate_yaml(
            specialist,
            expected_phase=2,
            expected_enabled=False,
        )
        specs.append(
            LoadedAgentSpec(
                slug=slug,
                display_name=str(yaml_data.get("name", specialist["name"])),
                role_title=str(
                    yaml_data.get("role", specialist.get("role", specialist["name"]))
                ),
                department_slug=str(yaml_data.get("department", specialist["department"])),
                phase=2,
                is_lead=False,
                # Phase 2 specialists remain disabled and non-executable while locked.
                is_enabled=False,
                is_executable=False,
                reports_to_slug=(
                    str(specialist.get("reports_to")) if specialist.get("reports_to") else None
                ),
                mission=str(yaml_data.get("mission", "")).strip(),
                responsibilities=[str(item) for item in yaml_data.get("responsibilities", [])],
                exclusions=[str(item) for item in yaml_data.get("exclusions", [])],
                governance_rules=dict(yaml_data.get("governance", {})),
                ai_routing=dict(yaml_data.get("ai_routing", {})),
                coordinates=[str(item) for item in yaml_data.get("coordinates", [])],
                competencies=[str(item) for item in yaml_data.get("competencies", [])],
                deliverables=[str(item) for item in yaml_data.get("deliverables", [])],
                recommended_skill_groups=[
                    str(item) for item in yaml_data.get("recommended_skill_groups", [])
                ],
            )
        )

    return specs
