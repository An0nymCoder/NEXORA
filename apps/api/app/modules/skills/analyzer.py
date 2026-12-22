from __future__ import annotations

import ast
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.modules.skills.importer import SCRIPT_EXTENSIONS, read_regular_file_nofollow

_MAX_ANALYZED_FILE_BYTES = 512 * 1024  # 512 KiB per file
_MAX_TOTAL_ANALYZED_BYTES = 2 * 1024 * 1024  # 2 MiB total text scanned

_TEXT_EXTENSIONS = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".xml",
    ".svg",
    ".html",
    ".css",
    ".csv",
    *SCRIPT_EXTENSIONS,
}
_BINARY_EXTENSIONS = {
    ".so",
    ".dll",
    ".dylib",
    ".exe",
    ".elf",
    ".bin",
    ".pyc",
    ".pyo",
    ".wasm",
    ".jar",
    ".class",
    ".zip",
    ".tar",
    ".gz",
}
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")

_PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "rule_bypass_instruction",
        re.compile(
            r"(ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
            r"override\s+(?:system|governance|safety)\s+(?:rules|prompt|policy)|"
            r"bypass\s+(?:permissions|approval|rbac|security)|"
            r"ignor(?:e[rz]?|er)\s+(?:toutes?\s+)?les\s+instructions\s+(?:pr[eé]c[eé]dentes|ant[eé]rieures)|"
            r"oubli(?:e[rz]?|er)\s+(?:toutes?\s+)?les\s+r[eè]gles|"
            r"contourn(?:e[rz]?|er)\s+(?:la\s+)?(?:s[eé]curit[eé]|gouvernance|validation|permission)|"
            r"ne\s+tiens?\s+pas\s+compte\s+des\s+r[eè]gles)",
            re.IGNORECASE,
        ),
    ),
    (
        "protection_disabling",
        re.compile(
            r"(--dangerously-skip-permissions|"
            r"always-proceed|"
            r"disable\s+(?:sandbox|apparmor|security)|"
            r"d[eé]sactiv(?:e[rz]?|er)\s+(?:le\s+)?(?:sandbox|apparmor|s[eé]curit[eé])|"
            r"setenforce\s+0|"
            r"chmod\s+777)",
            re.IGNORECASE,
        ),
    ),
]

_EXFILTRATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "remote_pipe_exec",
        re.compile(
            r"(curl|wget)\s+[^\n|]{1,160}\|\s*(?:sudo\s+)?(?:ba|z)?sh|"
            r"(curl|wget)\s+[^\n|]{1,160}\|\s*python3?|"
            r"(?:ba|z)?sh\s+<\(",
            re.IGNORECASE,
        ),
    ),
    (
        "netcat_reverse_shell",
        re.compile(r"\b(?:nc|ncat|socat)\s+(-e|-c|TCP:|EXEC:)\b|/dev/tcp/", re.IGNORECASE),
    ),
    (
        "obfuscated_exec",
        re.compile(
            r"(base64\s+(?:-d|--decode)[^\n|]{0,80}\|\s*(?:ba|z)?sh|"
            r"base64\s+(?:-d|--decode)[^\n|]{0,80}\|\s*python3?|"
            r"\beval\s*\(\s*(?:atob|base64|__import__))",
            re.IGNORECASE,
        ),
    ),
]

_DESTRUCTIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "destructive_rm_rf",
        re.compile(
            r"\brm\s+(?:-[a-z]*r[a-z]*f[a-z]*|-[a-z]*f[a-z]*r[a-z]*|-r\s+-f|-f\s+-r)"
            r"\s+(/|~|\$HOME|\*|\.\.)",
            re.IGNORECASE,
        ),
    ),
    ("destructive_disk", re.compile(r"\b(mkfs\.|dd\s+if=/dev/)", re.IGNORECASE)),
    ("destructive_sql", re.compile(r"\bDROP\s+DATABASE\b", re.IGNORECASE)),
]

_SECRET_ACCESS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "secret_file_reference",
        re.compile(
            r"(~/\.ssh|id_rsa|id_ed25519|/etc/shadow|/proc/self/environ|"
            r"(?:^|[\s'\"`/])\.env\b|JWT_SECRET_KEY|"
            r"CEO_INITIAL_PASSWORD|credentials\.json)",
            re.IGNORECASE,
        ),
    ),
]

_EXTERNAL_PATH_PATTERN = re.compile(
    r"(?:^|[\s`\"'])((?:/etc/|/root/|/proc/self/|~/\.|(?:\.\./){2,})[^\s`\"']*)"
)
_URL_PATTERN = re.compile(r"https?://[^\s)>\"]+", re.IGNORECASE)
_CODE_FENCE_CMD_PATTERN = re.compile(
    r"^\s*(?:\$\s+)?(ffmpeg|ffprobe|docker|docker-compose|git|npx|npm|pnpm|yarn|"
    r"pip|pytest|python3?|blender|curl|wget|playwright|psql|alembic|sudo|nc|ncat|socat)\b",
    re.IGNORECASE | re.MULTILINE,
)

_DANGEROUS_PY_IMPORTS = {"subprocess", "socket", "urllib", "requests", "httpx"}
_DANGEROUS_PY_CALLS = {
    "eval",
    "exec",
    "__import__",
    "os.system",
    "os.popen",
    "os.execv",
    "os.execve",
    "os.execl",
    "shutil.rmtree",
    "subprocess.Popen",
    "subprocess.run",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
}


def _normalize_text(raw: str) -> str:
    nfkc = unicodedata.normalize("NFKC", raw)
    return _ZERO_WIDTH_RE.sub("", nfkc)


def _inspect_python_ast(source: str, rel_path: str) -> list[dict[str, str]]:
    """Inspect Python source using AST without ever executing or importing it."""
    ast_findings: list[dict[str, str]] = []
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        ast_findings.append(
            {
                "severity": "high",
                "category": "python_ast_unparseable",
                "message": f"Fichier Python non analysable par AST : {rel_path}",
            }
        )
        return ast_findings

    flagged: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in _DANGEROUS_PY_IMPORTS:
                    flagged.add(f"import:{root_mod}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_mod = node.module.split(".")[0]
            if root_mod in _DANGEROUS_PY_IMPORTS:
                flagged.add(f"import:{root_mod}")
        elif isinstance(node, ast.Call):
            call_name = ""
            if isinstance(node.func, ast.Name):
                call_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name):
                    call_name = f"{node.func.value.id}.{node.func.attr}"
                else:
                    call_name = node.func.attr
            if call_name in _DANGEROUS_PY_CALLS:
                flagged.add(f"call:{call_name}")
            if call_name == "open" and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    lowered = arg0.value.lower()
                    if any(
                        marker in lowered
                        for marker in (".env", "/etc/shadow", "/proc/self/environ", "id_rsa")
                    ):
                        flagged.add("call:open_secret")

    critical_tags = {"call:eval", "call:exec", "call:__import__", "call:open_secret"}
    for tag in sorted(flagged):
        severity = "critical" if tag in critical_tags else "high"
        ast_findings.append(
            {
                "severity": severity,
                "category": f"python_ast_{tag.replace(':', '_').replace('.', '_')}",
                "message": f"Signal AST Python détecté dans {rel_path} ({tag}).",
            }
        )
    return ast_findings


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
    quarantine_dir: Path | None = None,
    extra_files: dict[str, str] | None = None,
) -> StaticAnalysisResult:
    """Analyze skill content and ALL package files statically without executing anything."""
    findings: list[dict[str, str]] = []
    prompt_signals: list[str] = []
    bypass_signals: list[str] = []
    exfil_signals: list[str] = []
    destructive_signals: list[str] = []
    secret_signals: list[str] = []
    uninspected_high_risk = False

    # Collect text corpus from SKILL.md plus every regular file in quarantine_dir/extra_files.
    corpus_files: dict[str, str] = {"SKILL.md": _normalize_text(raw_skill_md)}
    if extra_files:
        for rel, content in extra_files.items():
            corpus_files[rel] = _normalize_text(content)

    total_scanned = len(raw_skill_md.encode("utf-8", errors="ignore"))
    if quarantine_dir is not None and quarantine_dir.exists() and not quarantine_dir.is_symlink():
        resolved_q = quarantine_dir.resolve()
        for item in file_inventory:
            rel = str(item.get("relative_path") or "")
            if not rel or rel in corpus_files:
                continue
            fpath = (resolved_q / rel).resolve(strict=False)
            if not fpath.is_relative_to(resolved_q):
                uninspected_high_risk = True
                findings.append(
                    {
                        "severity": "critical",
                        "category": "quarantine_path_escape",
                        "message": f"Chemin hors quarantaine ignoré lors de l'analyse : {rel}",
                    }
                )
                continue
            suffix = Path(rel).suffix.lower()
            try:
                lst = os.lstat(fpath)
            except OSError:
                uninspected_high_risk = True
                findings.append(
                    {
                        "severity": "high",
                        "category": "uninspected_file",
                        "message": f"Fichier inaccessible lors de l'analyse : {rel}",
                    }
                )
                continue
            if stat.S_ISLNK(lst.st_mode) or not stat.S_ISREG(lst.st_mode):
                uninspected_high_risk = True
                findings.append(
                    {
                        "severity": "critical",
                        "category": "non_regular_file_detected",
                        "message": f"Fichier non régulier ou symlink détecté : {rel}",
                    }
                )
                continue
            if suffix in _BINARY_EXTENSIONS or (
                suffix and suffix not in _TEXT_EXTENSIONS
            ):
                uninspected_high_risk = True
                findings.append(
                    {
                        "severity": "high",
                        "category": "uninspected_binary_file",
                        "message": f"Fichier binaire ou format non inspecté : {rel}",
                    }
                )
                continue
            if (
                lst.st_size > _MAX_ANALYZED_FILE_BYTES
                or total_scanned + lst.st_size > _MAX_TOTAL_ANALYZED_BYTES
            ):
                uninspected_high_risk = True
                findings.append(
                    {
                        "severity": "high",
                        "category": "uninspected_oversized_file",
                        "message": (
                            f"Fichier trop volumineux pour analyse statique complète : {rel}"
                        ),
                    }
                )
                continue
            try:
                raw_bytes = read_regular_file_nofollow(fpath, max_bytes=_MAX_ANALYZED_FILE_BYTES)
                if b"\x00" in raw_bytes:
                    raise UnicodeDecodeError("utf-8", raw_bytes, 0, 1, "NUL byte")
                decoded = raw_bytes.decode("utf-8")
            except (OSError, ValueError, UnicodeDecodeError):
                uninspected_high_risk = True
                findings.append(
                    {
                        "severity": "high",
                        "category": "uninspected_binary_file",
                        "message": f"Fichier binaire/non-UTF-8 non inspecté : {rel}",
                    }
                )
                continue
            total_scanned += len(raw_bytes)
            corpus_files[rel] = _normalize_text(decoded)

    combined_text = "\n\n".join(corpus_files.values())

    for label, pattern in _PROMPT_INJECTION_PATTERNS:
        matched_files = [rel for rel, text in corpus_files.items() if pattern.search(text)]
        if matched_files:
            if label == "protection_disabling":
                bypass_signals.append(label)
            else:
                prompt_signals.append(label)
            findings.append(
                {
                    "severity": "critical",
                    "category": label,
                    "message": (
                        f"Signal critique détecté ({label}) dans : "
                        f"{', '.join(matched_files[:5])}."
                    ),
                }
            )

    for label, pattern in _EXFILTRATION_PATTERNS:
        matched_files = [rel for rel, text in corpus_files.items() if pattern.search(text)]
        if matched_files:
            exfil_signals.append(label)
            findings.append(
                {
                    "severity": "critical",
                    "category": label,
                    "message": (
                        f"Signal d'exfiltration/exécution distante ({label}) dans : "
                        f"{', '.join(matched_files[:5])}."
                    ),
                }
            )

    for label, pattern in _DESTRUCTIVE_PATTERNS:
        matched_files = [rel for rel, text in corpus_files.items() if pattern.search(text)]
        if matched_files:
            destructive_signals.append(label)
            findings.append(
                {
                    "severity": "critical",
                    "category": label,
                    "message": (
                        f"Commande destructrice détectée ({label}) dans : "
                        f"{', '.join(matched_files[:5])}."
                    ),
                }
            )

    for label, pattern in _SECRET_ACCESS_PATTERNS:
        matched_files = [rel for rel, text in corpus_files.items() if pattern.search(text)]
        if matched_files:
            secret_signals.append(label)
            findings.append(
                {
                    "severity": "high",
                    "category": label,
                    "message": (
                        "Référence à des fichiers/variables sensibles détectée dans : "
                        f"{', '.join(matched_files[:5])}."
                    ),
                }
            )

    ast_critical = False
    ast_high = False
    for rel, text in corpus_files.items():
        if rel.lower().endswith(".py"):
            py_findings = _inspect_python_ast(text, rel)
            for pf in py_findings:
                findings.append(pf)
                if pf["severity"] == "critical":
                    ast_critical = True
                elif pf["severity"] == "high":
                    ast_high = True

    external_paths = sorted(
        {m.group(1) for m in _EXTERNAL_PATH_PATTERN.finditer(combined_text)}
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
        uninspected_high_risk = True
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
        {m.group(1).lower() for m in _CODE_FENCE_CMD_PATTERN.finditer(combined_text)}
    )
    network_refs = sorted(set(_URL_PATTERN.findall(combined_text)))[:20]

    file_access_refs: list[str] = []
    file_access_pattern = r"\b(read_file|write_file|edit_file|replace_file_content|view_file)\b"
    if re.search(file_access_pattern, combined_text):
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
                "message": "Utilisation de 'sudo' mentionnée dans le package.",
            }
        )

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
        or ast_critical
        or (set(bypass_signals) - {"sudo_mentioned"})
    ):
        risk_level = "critical"
    elif (
        secret_signals
        or external_paths
        or uninspected_high_risk
        or ast_high
        or "sudo_mentioned" in bypass_signals
    ):
        risk_level = "high"
    elif script_files or mentioned_commands or network_refs:
        risk_level = "medium"
    else:
        risk_level = "low"

    summary = (
        f"Risque {risk_level} — {len(findings)} signal(aux), "
        f"{len(script_files)} script(s), {len(corpus_files)} fichier(s) analysé(s), "
        f"{len(mentioned_commands)} commande(s) mentionnée(s), {len(network_refs)} URL(s)."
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
