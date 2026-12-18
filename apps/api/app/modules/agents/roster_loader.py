from __future__ import annotations

import json
from dataclasses import dataclass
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


def load_agent_roster(roster_path: Path) -> list[LoadedAgentSpec]:
    """Load Phase 1 leads (with YAML specs) and Phase 2 catalog entries from roster.json."""
    if not roster_path.exists():
        raise FileNotFoundError(f"Agent roster not found at {roster_path}")

    with roster_path.open("r", encoding="utf-8") as handle:
        roster = json.load(handle)

    specs: list[LoadedAgentSpec] = []

    for lead in roster.get("phase_1_active_leads", []):
        config_rel = lead.get("config_file")
        yaml_data: dict[str, Any] = {}
        if config_rel:
            config_path = REPO_ROOT / config_rel
            if not config_path.exists():
                raise FileNotFoundError(f"Lead agent YAML config missing: {config_path}")
            with config_path.open("r", encoding="utf-8") as yhandle:
                yaml_data = yaml.safe_load(yhandle) or {}

        specs.append(
            LoadedAgentSpec(
                slug=str(lead["id"]),
                display_name=str(yaml_data.get("name", lead["name"])),
                role_title=str(yaml_data.get("role", lead["role"])),
                department_slug=str(yaml_data.get("department", lead["department"])),
                phase=1,
                is_lead=True,
                is_enabled=bool(lead.get("enabled", True)),
                # Phase 1: agents are configured metadata only, never executable yet.
                is_executable=False,
                reports_to_slug=str(lead.get("reports_to")) if lead.get("reports_to") else None,
                mission=str(yaml_data.get("mission", "")).strip(),
                responsibilities=[str(item) for item in yaml_data.get("responsibilities", [])],
                exclusions=[str(item) for item in yaml_data.get("exclusions", [])],
                governance_rules=dict(yaml_data.get("governance", {})),
                ai_routing=dict(yaml_data.get("ai_routing", {})),
            )
        )

    for specialist in roster.get("phase_2_planned_specialists", []):
        specs.append(
            LoadedAgentSpec(
                slug=str(specialist["id"]),
                display_name=str(specialist["name"]),
                role_title=str(specialist["name"]),
                department_slug=str(specialist["department"]),
                phase=2,
                is_lead=False,
                # Phase 2 specialists must remain disabled and non-executable in Phase 1.
                is_enabled=False,
                is_executable=False,
                reports_to_slug=(
                    str(specialist.get("reports_to")) if specialist.get("reports_to") else None
                ),
                mission="Rôle planifié pour la Phase 2 (inactif en Phase 1).",
                responsibilities=[],
                exclusions=[],
                governance_rules={},
                ai_routing={},
            )
        )

    return specs
