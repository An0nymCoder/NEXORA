#!/usr/bin/env python3
"""Read-only readiness check for NEXORA Lot 1 (Awa + Moussa + core development trio).

Never mutates PostgreSQL, never modifies roster.json, and never calls any LLM or `agy -p`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.modules.runtime.sandbox_profile import probe_host_sandbox_capabilities  # noqa: E402
from app.modules.storage.drive_storage import LocalRcloneDriveStorage  # noqa: E402


def main() -> int:
    manifest_path = REPO_ROOT / "infrastructure" / "activation" / "lot1_development.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    roster = json.loads((REPO_ROOT / "agents" / "roster.json").read_text(encoding="utf-8"))

    by_id: dict[str, dict[str, object]] = {}
    for entry in roster["phase_1_active_leads"] + roster["phase_2_planned_specialists"]:
        by_id[str(entry["id"])] = entry

    print(f"=== NEXORA Lot 1 Readiness Check ({manifest['wave']}) ===")
    ok = True
    for agent in manifest["agents"]:
        slug = str(agent["slug"])
        entry = by_id.get(slug)
        if entry is None:
            print(f"[FAIL] {slug}: missing from agents/roster.json")
            ok = False
            continue
        cfg_path = REPO_ROOT / str(entry["config_file"])
        if not cfg_path.is_file():
            print(f"[FAIL] {slug}: missing YAML {cfg_path}")
            ok = False
            continue
        parsed = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        has_mission = bool(parsed.get("mission"))
        has_resps = bool(parsed.get("responsibilities"))
        state = f"enabled={entry['enabled']} executable={entry['executable']}"
        marker = "OK" if (has_mission and has_resps) else "FAIL"
        if marker == "FAIL":
            ok = False
        print(f"[{marker}] {slug:<20} dept={entry['department']:<12} {state}")

    settings = get_settings()
    sandbox_caps = probe_host_sandbox_capabilities(
        docker_image=settings.RUNTIME_DOCKER_IMAGE,
        seccomp_profile_path=settings.resolved_seccomp_profile_path,
    )
    print("\n--- Sandbox ---")
    for key in (
        "cgroup_v2_available",
        "docker_available",
        "sandbox_image_present",
        "seccomp_profile_present",
    ):
        print(f"  {key}: {sandbox_caps[key]}")
    print(f"  sandbox_mode: {settings.RUNTIME_SANDBOX_MODE}")
    print(f"  docker_image: {settings.RUNTIME_DOCKER_IMAGE}")
    print(f"  sandbox_network_mode: {settings.RUNTIME_SANDBOX_NETWORK_MODE}")

    print("\n--- Security Locks ---")
    print(f"  ANTIGRAVITY_PLANNING_ENABLED: {settings.ANTIGRAVITY_PLANNING_ENABLED}")
    print(f"  ANTIGRAVITY_RUNTIME_ENABLED: {settings.ANTIGRAVITY_RUNTIME_ENABLED}")
    print(f"  SKILLS_ALLOW_SCRIPT_EXECUTION: {settings.SKILLS_ALLOW_SCRIPT_EXECUTION}")
    print(f"  AI_MONTHLY_BUDGET_USD: {settings.AI_MONTHLY_BUDGET_USD}")
    print(f"  AI_MONTHLY_TOKEN_LIMIT: {settings.AI_MONTHLY_TOKEN_LIMIT}")

    print("\n--- Drive Storage (local + rclone) ---")
    storage = LocalRcloneDriveStorage.from_settings(settings)
    for k, v in storage.get_read_only_status().items():
        print(f"  {k}: {v}")

    if not sandbox_caps["sandbox_image_present"] or not sandbox_caps["seccomp_profile_present"]:
        ok = False
    print(f"\nLot 1 dry-run result: {'READY (locked)' if ok else 'INCOMPLETE'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
