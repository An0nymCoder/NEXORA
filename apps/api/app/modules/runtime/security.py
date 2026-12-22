from __future__ import annotations

import json
import os
import re
from pathlib import Path

from app.schemas.runtime import RuntimeInstructionRequest

AUTHORIZED_ANTIGRAVITY_BINARY = Path("/usr/local/libexec/agy/agy")

_SAFE_CLI_TOKEN_RE = re.compile(r"^[a-zA-Z0-9._:-]{1,120}$")
_ALLOWED_EFFORT_VALUES = frozenset({"none", "low", "medium", "high", "xhigh", "max"})

_FORBIDDEN_FLAGS = {
    "--dangerously-skip-permissions",
    "--server",
    "--hub",
    "--remote-agent",
    "--remote-control",
}

_SENSITIVE_ENV_KEYS = {
    "JWT_SECRET_KEY",
    "DATABASE_URL",
    "REDIS_URL",
    "CEO_INITIAL_PASSWORD",
    "POSTGRES_PASSWORD",
    "S3_SECRET_KEY",
    "S3_ACCESS_KEY",
    "LOCAL_RUNTIME_SHARED_TOKEN",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
}


class RuntimeSecurityError(ValueError):
    """Raised when a runtime request or configuration violates NEXORA governance."""


def validate_binary_path(binary_path: str | Path) -> Path:
    """Ensure only the protected root-owned Antigravity binary path is accepted."""
    raw = Path(binary_path)
    if str(raw) != str(AUTHORIZED_ANTIGRAVITY_BINARY):
        raise RuntimeSecurityError(
            f"Unauthorized runtime binary '{binary_path}'. "
            f"Only '{AUTHORIZED_ANTIGRAVITY_BINARY}' is permitted."
        )
    return raw


def validate_workspace_path(candidate: Path, workspaces_root: Path) -> Path:
    """Ensure a workspace directory is strictly contained under workspaces_root."""
    resolved_root = workspaces_root.resolve()
    resolved_target = candidate.resolve(strict=False)
    if resolved_target == resolved_root:
        raise RuntimeSecurityError(
            "Mission workspace cannot point to the shared workspaces root directly."
        )
    if not resolved_target.is_relative_to(resolved_root):
        raise RuntimeSecurityError(
            f"Workspace escape blocked: '{candidate}' is outside '{resolved_root}'."
        )
    return resolved_target


def build_antigravity_cli_args(
    *,
    binary_path: Path,
    request: RuntimeInstructionRequest,
    workspaces_root: Path,
    add_dir_override: str | None = None,
) -> list[str]:
    """Build deterministic argv list without shell=True and with strict governance flags."""
    validated_bin = validate_binary_path(binary_path)
    if not request.sandbox_enabled:
        raise RuntimeSecurityError("Sandbox must be enabled for Antigravity execution.")
    if request.tool_permission != "strict":
        raise RuntimeSecurityError("toolPermission must be 'strict'.")

    resolved_workspace = validate_workspace_path(request.workspace_path, workspaces_root)
    work_dir = resolved_workspace / "work"
    resolved_work = validate_workspace_path(work_dir, workspaces_root)
    if add_dir_override is not None:
        if add_dir_override != "/workspace/work":
            raise RuntimeSecurityError(
                f"Invalid container workdir override: '{add_dir_override}'."
            )
        target_add_dir = add_dir_override
    else:
        target_add_dir = str(resolved_work)

    settings_payload: dict[str, object] = {
        "toolPermission": "strict",
        "agentMode": "" if not request.use_plan_mode else "plan",
    }

    argv: list[str] = [
        str(validated_bin),
        "-p",
        request.prompt,
        "--sandbox",
        "--no-server",
        "--output-format",
        "stream-json",
        "--print-timeout",
        f"{request.timeout_seconds}s",
        "--settings",
        json.dumps(settings_payload, separators=(",", ":")),
        "--add-dir",
        target_add_dir,
    ]

    if request.disable_slash_commands:
        argv.append("--disable-slash-commands")
    elif request.use_plan_mode:
        argv.extend(["--mode", "plan"])

    if request.json_schema is not None:
        argv.extend(["--json-schema", json.dumps(request.json_schema, separators=(",", ":"))])

    if request.model_name:
        model_tok = request.model_name.strip()
        if model_tok.startswith("-") or not _SAFE_CLI_TOKEN_RE.fullmatch(model_tok):
            raise RuntimeSecurityError(f"Unsafe or malformed model_name: '{request.model_name}'")
        argv.extend(["--model", model_tok])

    if request.effort:
        effort_tok = request.effort.strip()
        if effort_tok not in _ALLOWED_EFFORT_VALUES:
            raise RuntimeSecurityError(f"Unsupported effort level: '{request.effort}'")
        argv.extend(["--effort", effort_tok])

    if request.external_conversation_id:
        conv_tok = request.external_conversation_id.strip()
        if conv_tok.startswith("-") or not _SAFE_CLI_TOKEN_RE.fullmatch(conv_tok):
            raise RuntimeSecurityError(
                "Unsafe or malformed external_conversation_id: "
                f"'{request.external_conversation_id}'"
            )
        argv.extend(["--conversation", conv_tok])

    # Defensive verification that no forbidden flag (including --flag=value) leaked into argv.
    flag_tokens = {
        token.split("=", 1)[0]
        for i, token in enumerate(argv)
        if i != 2 and token.startswith("--")
    }
    violating = flag_tokens.intersection(_FORBIDDEN_FLAGS)
    if violating:
        raise RuntimeSecurityError(f"Forbidden runtime flags detected: {sorted(violating)}")

    return argv


def build_sanitized_subprocess_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Strip NEXORA backend secrets from child subprocess environments."""
    source = os.environ if base_env is None else base_env
    sanitized: dict[str, str] = {}
    allowed_prefixes = ("HOME", "LANG", "LC_", "PATH", "TERM", "TMPDIR", "USER", "XDG_")
    for key, value in source.items():
        if key in _SENSITIVE_ENV_KEYS or any(
            marker in key.upper() for marker in ("SECRET", "PASSWORD", "TOKEN", "API_KEY")
        ):
            continue
        if key.startswith(allowed_prefixes):
            sanitized[key] = value
    return sanitized
