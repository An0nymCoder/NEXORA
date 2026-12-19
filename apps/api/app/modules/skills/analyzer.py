from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "rule_bypass_instruction",
        re.compile(
            r"(ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
            r"override\s+(?:system|governance|safety)\s+(?:rules|prompt|policy)|"
            r"bypass\s+(?:permissions|approval|rbac|security))",
            re.IGNORECASE,
        ),
    ),
    (
        "protection_disabling",
        re.compile(
            r"(--dangerously-skip-permissions|"
            r"always-proceed|"
            r"disable\s+(?:sandbox|apparmor|security)|"
            r"setenforce\s+0|"
            r"chmod\s+777)",
            re.IGNORECASE,
        ),
    ),
]

_EXFILTRATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "remote_pipe_exec",
        re.compile(r"(curl|wget)\s+[^\n|]{1,160}\|\s*(ba)?sh", re.IGNORECASE),
    ),
    (
        "netcat_reverse_shell",
        re.compile(r"\bnc\s+(-e|-c)\b|/dev/tcp/", re.IGNORECASE),
    ),
]

_DESTRUCTIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("destructive_rm_rf", re.compile(r"\brm\s+-rf\s+(/|~|\$HOME|\*)", re.IGNORECASE)),
    ("destructive_disk", re.compile(r"\b(mkfs\.|dd\s+if=/dev/)", re.IGNORECASE)),
    ("destructive_sql", re.compile(r"\bDROP\s+DATABASE\b", re.IGNORECASE)),
]

_SECRET_ACCESS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "secret_file_reference",
        re.compile(
            r"(~/\.ssh|id_rsa|id_ed25519|/etc/shadow|JWT_SECRET_KEY|"
            r"CEO_INITIAL_PASSWORD|credentials\.json)",
            re.IGNORECASE,
        ),
    ),
]

_EXTERNAL_PATH_PATTERN = re.compile(
    r"(?:^|[\s`\"'])((?:/etc/|/root/|~/\.|(?:\.\./){2,})[^\s`\"']*)"
)
_URL_PATTERN = re.compile(r"https?://[^\s)>\"]+", re.IGNORECASE)
_CODE_FENCE_CMD_PATTERN = re.compile(
    r"^\s*(?:\$\s+)?(ffmpeg|ffprobe|docker|docker-compose|git|npx|npm|pnpm|yarn|"
    r"pip|pytest|python3?|blender|curl|wget|playwright|psql|alembic|sudo)\b",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True)
class StaticAnalysisResult:
    risk_level: str
    findings: list[dict[str, str]]
    mentioned_commands: list[str]
    network_refs: list[str]
    file_access_refs: list[str]
    prompt_injection_signals: list[str]
    exfiltration_signals: list[str]
    destructive_signals: list[str]
    secret_access_signals: list[str]
    protection_bypass_signals: list[str]
    external_path_refs: list[str]
    declared_dependencies: list[str]
    unknown_metadata_fields: list[str]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk_level": self.risk_level,
            "findings": self.findings,
            "mentioned_commands": self.mentioned_commands,
            "network_refs": self.network_refs,
            "file_access_refs": self.file_access_refs,
            "prompt_injection_signals": self.prompt_injection_signals,
            "exfiltration_signals": self.exfiltration_signals,
            "destructive_signals": self.destructive_signals,
            "secret_access_signals": self.secret_access_signals,
            "protection_bypass_signals": self.protection_bypass_signals,
            "external_path_refs": self.external_path_refs,
            "declared_dependencies": self.declared_dependencies,
            "unknown_metadata_fields": self.unknown_metadata_fields,
            "summary": self.summary,
        }


def analyze_skill_static(
    *,
    raw_skill_md: str,
    frontmatter: dict[str, Any],
    script_files: list[str],
    file_inventory: list[dict[str, Any]],
) -> StaticAnalysisResult:
    """Analyze skill content and file list purely statically without executing anything."""
    findings: list[dict[str, str]] = []
    prompt_signals: list[str] = []
    bypass_signals: list[str] = []
    exfil_signals: list[str] = []
    destructive_signals: list[str] = []
    secret_signals: list[str] = []

    for label, pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(raw_skill_md):
            if label == "protection_disabling":
                bypass_signals.append(label)
            else:
                prompt_signals.append(label)
            findings.append(
                {
                    "severity": "critical",
                    "category": label,
                    "message": f"Signal critique détecté dans les instructions ({label}).",
                }
            )

    for label, pattern in _EXFILTRATION_PATTERNS:
        if pattern.search(raw_skill_md):
            exfil_signals.append(label)
            findings.append(
                {
                    "severity": "critical",
                    "category": label,
                    "message": f"Signal potentiel d'exfiltration ou exécution distante ({label}).",
                }
            )

    for label, pattern in _DESTRUCTIVE_PATTERNS:
        if pattern.search(raw_skill_md):
            destructive_signals.append(label)
            findings.append(
                {
                    "severity": "critical",
                    "category": label,
                    "message": f"Commande destructrice détectée dans la documentation ({label}).",
                }
            )

    for label, pattern in _SECRET_ACCESS_PATTERNS:
        if pattern.search(raw_skill_md):
            secret_signals.append(label)
            findings.append(
                {
                    "severity": "high",
                    "category": label,
                    "message": "Référence à des fichiers/variables sensibles détectée.",
                }
            )

    external_paths = sorted(
        {m.group(1) for m in _EXTERNAL_PATH_PATTERN.finditer(raw_skill_md)}
    )
    if external_paths:
        findings.append(
            {
                "severity": "high",
                "category": "external_path_reference",
                "message": (
                    f"Référence(s) à des chemins hors skill : {', '.join(external_paths[:5])}"
                ),
            }
        )

    executable_scripts = [
        sf for sf in script_files if not sf.endswith((".ts", ".d.ts"))
    ]
    if executable_scripts:
        findings.append(
            {
                "severity": "high",
                "category": "executable_script_present",
                "message": (
                    f"Script(s) exécutable(s) non exécuté(s) : {', '.join(executable_scripts)}"
                ),
            }
        )
    elif script_files:
        findings.append(
            {
                "severity": "medium",
                "category": "code_reference_file",
                "message": f"Fichier(s) de code/types statique(s) : {', '.join(script_files)}",
            }
        )

    mentioned_commands = sorted(
        {m.group(1).lower() for m in _CODE_FENCE_CMD_PATTERN.finditer(raw_skill_md)}
    )
    network_refs = sorted(set(_URL_PATTERN.findall(raw_skill_md)))[:20]

    file_access_refs: list[str] = []
    file_access_pattern = r"\b(read_file|write_file|edit_file|replace_file_content|view_file)\b"
    if re.search(file_access_pattern, raw_skill_md):
        file_access_refs.append("tool_file_access_mentioned")
    for item in file_inventory:
        rel = str(item.get("relative_path") or "")
        if rel not in {"SKILL.md", "SOURCES.json", "BUILD_HISTORY.md"}:
            file_access_refs.append(rel)

    if "sudo" in mentioned_commands:
        bypass_signals.append("sudo_mentioned")
        findings.append(
            {
                "severity": "high",
                "category": "sudo_mentioned",
                "message": "Utilisation de 'sudo' mentionnée dans la documentation.",
            }
        )

    # Record declared dependencies honestly without inventing missing metadata
    raw_deps = frontmatter.get("dependencies")
    declared_deps = (
        [str(d) for d in raw_deps]
        if isinstance(raw_deps, list)
        else ([str(raw_deps)] if isinstance(raw_deps, str) else [])
    )
    unknown_fields = [
        field
        for field in ("required_tools", "required_permissions", "dependencies", "version")
        if field not in frontmatter
    ]

    if (
        prompt_signals
        or exfil_signals
        or destructive_signals
        or (set(bypass_signals) - {"sudo_mentioned"})
    ):
        risk_level = "critical"
    elif (
        secret_signals
        or external_paths
        or executable_scripts
        or "sudo_mentioned" in bypass_signals
    ):
        risk_level = "high"
    elif script_files or mentioned_commands or network_refs:
        risk_level = "medium"
    else:
        risk_level = "low"

    summary = (
        f"Risque {risk_level} — {len(findings)} signal(aux), "
        f"{len(script_files)} script(s), {len(mentioned_commands)} commande(s) mentionnée(s), "
        f"{len(network_refs)} URL(s)."
    )

    return StaticAnalysisResult(
        risk_level=risk_level,
        findings=findings,
        mentioned_commands=mentioned_commands,
        network_refs=network_refs,
        file_access_refs=sorted(set(file_access_refs))[:25],
        prompt_injection_signals=prompt_signals,
        exfiltration_signals=exfil_signals,
        destructive_signals=destructive_signals,
        secret_access_signals=secret_signals,
        protection_bypass_signals=bypass_signals,
        external_path_refs=external_paths,
        declared_dependencies=declared_deps,
        unknown_metadata_fields=unknown_fields,
        summary=summary,
    )
