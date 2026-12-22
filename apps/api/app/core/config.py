from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import EmailStr, Field, SecretStr, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    NoDecode,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_ENV_FILE = REPO_ROOT / ".env"
_ENV_FILE_DISABLED_ENVS = {"staging", "production", "test"}


def _is_default_env_file(configured: object) -> bool:
    if configured is None or isinstance(configured, (list, tuple)):
        return False
    try:
        return Path(str(configured)).resolve() == DEFAULT_ENV_FILE.resolve()
    except OSError:
        return False

_FORBIDDEN_JWT_PLACEHOLDERS = {
    "dev-only-replace-with-32-plus-char-random-secret",
    "changeme",
    "secret",
}
_FORBIDDEN_PASSWORD_PLACEHOLDERS = {
    "Replace-With-Strong-Local-Password-123!",
    "changeme",
    "password",
    "admin",
}
_SAFE_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{1,127}$")
_SAFE_DOCKER_IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{0,127}$")
_SAFE_DOCKER_USER_RE = re.compile(r"^(\d+):(\d+)$")
_SAFE_RCLONE_REMOTE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9_./ -]*$")
_SAFE_RCLONE_BINARY_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
_SUPPORTED_PLANNER_PROVIDERS = {"antigravity", "ollama"}


class Settings(BaseSettings):
    """Centralized validated configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE) if DEFAULT_ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        explicit_env_file = os.getenv("ENV_FILE")
        app_env = os.getenv("APP_ENV")
        dotenv_source: PydanticBaseSettingsSource | None = dotenv_settings
        if explicit_env_file:
            dotenv_source = DotEnvSettingsSource(
                settings_cls,
                env_file=explicit_env_file,
                env_file_encoding="utf-8",
                case_sensitive=True,
            )
        elif app_env in _ENV_FILE_DISABLED_ENVS:
            # Never auto-load repo `.env` in staging/production/test; keep explicit `_env_file=...`
            configured = getattr(dotenv_settings, "env_file", None)
            if _is_default_env_file(configured):
                dotenv_source = None
        if dotenv_source is None:
            return (init_settings, env_settings, file_secret_settings)
        return (init_settings, env_settings, dotenv_source, file_secret_settings)

    APP_ENV: Literal["local", "test", "staging", "production"] = "local"
    APP_NAME: str = "NEXORA"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8100

    DATABASE_URL: str = Field(..., min_length=10)
    REDIS_URL: str = Field(..., min_length=8)

    JWT_SECRET_KEY: SecretStr
    JWT_ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, ge=1, le=1440)

    CEO_EMAIL: EmailStr
    CEO_FULL_NAME: str = "Founder & CEO"
    CEO_INITIAL_PASSWORD: SecretStr

    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3200", "http://127.0.0.1:3200"]
    )
    AGENTS_ROSTER_PATH: str = "agents/roster.json"

    ANTIGRAVITY_BINARY_PATH: str = "/usr/local/libexec/agy/agy"
    ANTIGRAVITY_RUNTIME_ENABLED: bool = False
    ANTIGRAVITY_PLANNING_ENABLED: bool = False
    NEXORA_WORKSPACES_ROOT: str = "var/workspaces"
    RUNTIME_MAX_CONCURRENT_SESSIONS: int = Field(default=2, ge=1, le=8)
    RUNTIME_DEFAULT_TIMEOUT_SECONDS: int = Field(default=60, ge=5, le=600)
    RUNTIME_MAX_OUTPUT_BYTES: int = Field(default=524_288, ge=4096, le=10_485_760)
    RUNTIME_MAX_MEMORY_MB: int = Field(default=512, ge=64, le=8192)
    RUNTIME_MAX_PROCESSES: int = Field(default=8, ge=1, le=64)
    RUNTIME_MAX_RETRIES: int = Field(default=2, ge=0, le=5)
    RUNTIME_MAX_IDLE_SECONDS: int = Field(default=30, ge=5, le=600)
    RUNTIME_REQUIRED_TOOL_PERMISSION: Literal["strict"] = "strict"
    RUNTIME_SANDBOX_MODE: Literal["docker", "host"] = "docker"
    RUNTIME_DOCKER_IMAGE: str = "nexora-runtime-sandbox:local"
    RUNTIME_SECCOMP_PROFILE_PATH: str = "infrastructure/docker/seccomp-nexora-runtime.json"
    RUNTIME_DOCKER_USER: str = "10001:10001"
    RUNTIME_SANDBOX_NETWORK_MODE: Literal["none"] = "none"

    AI_DEFAULT_PROVIDER: str = "antigravity"
    AI_DEFAULT_MODEL: str = "gemini-4-hydrogen-low"
    AWA_PLANNER_PROVIDER: str = "antigravity"
    AWA_PLANNER_MODEL: str = "gemini-4-hydrogen-low"
    AWA_PLANNER_EFFORT: Literal["none", "low", "medium", "high", "xhigh", "max"] = "low"
    AI_PLANNER_TIMEOUT_SECONDS: int = Field(default=60, ge=10, le=300)
    AI_PLANNER_RETRY_ATTEMPTS: int = Field(default=2, ge=0, le=3)
    AI_MAX_CONVERSATION_TURNS: int = Field(default=12, ge=2, le=40)
    AI_MONTHLY_BUDGET_USD: float = Field(default=0.0, ge=0.0)
    AI_MONTHLY_TOKEN_LIMIT: int = Field(default=0, ge=0)
    AI_RESERVATION_TTL_SECONDS: int = Field(default=180, ge=30, le=3600)
    AI_DEFAULT_RESERVATION_TOKENS: int = Field(default=4096, ge=256, le=200_000)
    AI_MODEL_PRICING_JSON: dict[str, dict[str, Any]] = Field(default_factory=dict)
    AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE: bool = False
    OLLAMA_PLANNING_ENABLED: bool = False
    AWA_ALLOWED_ANTIGRAVITY_MODELS: list[str] = Field(
        default_factory=lambda: [
            "gemini-4-hydrogen-low",
            "gemini-4-hydrogen-medium",
            "gemini-4-hydrogen-high",
            "gemini-4-hydrogen-xhigh",
            "gemini-4-neon-low",
            "gemini-4-neon-medium",
            "gemini-4-neon-high",
            "gemini-4-neon-xhigh",
            "gemini-4-carbon-low",
            "gemini-4-carbon-medium",
            "gemini-4-carbon-high",
            "gemini-helium-low",
            "gemini-helium-medium",
            "gemini-helium-high",
            "gemini-helium-xhigh",
            "claude-sonnet-5-5-low",
            "claude-sonnet-5-5-medium",
            "claude-sonnet-5-5-high",
            "claude-opus-5-5-low",
            "claude-opus-5-5-medium",
            "claude-opus-5-5-high",
        ]
    )
    AWA_ALLOWED_OLLAMA_MODELS: list[str] = Field(
        default_factory=lambda: ["llama3.2", "qwen2.5:3b", "qwen2.5:7b"]
    )
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_DEFAULT_MODEL: str = "llama3.2"
    ANTHROPIC_API_KEY: SecretStr | None = None
    OPENAI_API_KEY: SecretStr | None = None
    GEMINI_API_KEY: SecretStr | None = None

    EXTERNAL_SKILLS_ROOT: str = "/home/an0nymcoder/Documents/Skills_IA/Skills"
    SKILLS_ALLOWLIST_PATH: str = "skills/registry/allowlist.json"
    SKILLS_QUARANTINE_ROOT: str = "var/skills_quarantine"
    SKILLS_ALLOW_SCRIPT_EXECUTION: bool = False
    LOCAL_RUNTIME_ENABLED: bool = False

    DRIVE_STORAGE_BACKEND: Literal["disabled", "local_rclone"] = "disabled"
    DRIVE_LOCAL_ROOT: str = "/home/an0nymcoder/Documents/NexoraDoc"
    DRIVE_RCLONE_REMOTE: str = "gdrive:Documents/NexoraDoc"
    DRIVE_RCLONE_BINARY: str = "rclone"
    DRIVE_RCLONE_SYNC_ENABLED: bool = False
    DRIVE_RCLONE_TIMEOUT_SECONDS: int = Field(default=60, ge=5, le=300)
    DRIVE_MAX_FILE_BYTES: int = Field(default=26_214_400, ge=1024, le=104_857_600)
    DRIVE_API_UPLOAD_MAX_BYTES: int = Field(default=1_048_576, ge=1024, le=1_572_864)

    OUTBOX_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=20)
    OUTBOX_BASE_BACKOFF_SECONDS: float = Field(default=2.0, ge=0.1, le=60.0)
    OUTBOX_MAX_BACKOFF_SECONDS: float = Field(default=300.0, ge=1.0, le=3600.0)
    OUTBOX_BATCH_SIZE: int = Field(default=50, ge=1, le=500)
    OUTBOX_POLL_INTERVAL_SECONDS: float = Field(default=1.0, ge=0.1, le=60.0)
    OUTBOX_WORKER_HEARTBEAT_TTL_SECONDS: int = Field(default=30, ge=5, le=300)

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the 'postgresql+asyncpg://' async driver.")
        return value

    @field_validator("REDIS_URL")
    @classmethod
    def validate_redis_url(cls, value: str) -> str:
        if not (value.startswith("redis://") or value.startswith("rediss://")):
            raise ValueError("REDIS_URL must start with 'redis://' or 'rediss://'.")
        return value

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
                raw = raw[1:-1].strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in raw.split(",") if item.strip()]
        raise ValueError("CORS_ORIGINS must be a JSON array or comma-separated string.")

    @field_validator("AI_MODEL_PRICING_JSON", mode="before")
    @classmethod
    def parse_ai_model_pricing(cls, value: object) -> dict[str, dict[str, Any]]:
        if value is None or value == "":
            return {}
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return {}
            parsed = json.loads(raw)
        elif isinstance(value, dict):
            parsed = value
        else:
            raise ValueError("AI_MODEL_PRICING_JSON must be a JSON object mapping model keys.")
        if not isinstance(parsed, dict):
            raise ValueError("AI_MODEL_PRICING_JSON must be a JSON object.")
        cleaned: dict[str, dict[str, Any]] = {}
        for k, entry in parsed.items():
            if not isinstance(entry, dict):
                raise ValueError(f"Tarif invalide pour '{k}' dans AI_MODEL_PRICING_JSON.")
            is_free = entry.get("free") is True
            if not is_free and (
                "input_per_1m_usd" not in entry or "output_per_1m_usd" not in entry
            ):
                raise ValueError(
                    f"Tarif incomplet pour '{k}' dans AI_MODEL_PRICING_JSON : "
                    "'input_per_1m_usd' et 'output_per_1m_usd' requis sauf si 'free': true."
                )
            in_rate = float(entry.get("input_per_1m_usd", 0.0))
            out_rate = float(entry.get("output_per_1m_usd", 0.0))
            if in_rate < 0 or out_rate < 0:
                raise ValueError(f"Tarif négatif interdit pour '{k}'.")
            cleaned_entry: dict[str, Any] = {
                "input_per_1m_usd": in_rate,
                "output_per_1m_usd": out_rate,
            }
            if "thinking_per_1m_usd" in entry and entry["thinking_per_1m_usd"] is not None:
                thinking_rate = float(entry["thinking_per_1m_usd"])
                if thinking_rate < 0:
                    raise ValueError(f"Tarif négatif interdit pour '{k}'.")
                cleaned_entry["thinking_per_1m_usd"] = thinking_rate
            if "cache_read_per_1m_usd" in entry and entry["cache_read_per_1m_usd"] is not None:
                cache_read_rate = float(entry["cache_read_per_1m_usd"])
                if cache_read_rate < 0:
                    raise ValueError(f"Tarif négatif interdit pour '{k}'.")
                cleaned_entry["cache_read_per_1m_usd"] = cache_read_rate
            if is_free:
                cleaned_entry["free"] = True
            cleaned[str(k).strip()] = cleaned_entry
        return cleaned

    @field_validator("AWA_ALLOWED_ANTIGRAVITY_MODELS", "AWA_ALLOWED_OLLAMA_MODELS", mode="before")
    @classmethod
    def parse_allowed_models(cls, value: object) -> list[str]:
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(v).strip() for v in parsed if str(v).strip()]
            return [v.strip() for v in raw.split(",") if v.strip()]
        raise ValueError("Model allowlist must be a JSON array or comma-separated string.")

    @model_validator(mode="after")
    def validate_secrets(self) -> Settings:
        jwt_raw = self.JWT_SECRET_KEY.get_secret_value()
        if len(jwt_raw) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long.")
        if self.APP_ENV != "test" and (
            jwt_raw in _FORBIDDEN_JWT_PLACEHOLDERS or "change_me" in jwt_raw.lower()
        ):
            raise ValueError("JWT_SECRET_KEY must not use a default placeholder value.")

        ceo_pw = self.CEO_INITIAL_PASSWORD.get_secret_value()
        if len(ceo_pw) < 12:
            raise ValueError("CEO_INITIAL_PASSWORD must be at least 12 characters long.")
        if self.APP_ENV != "test" and (
            ceo_pw in _FORBIDDEN_PASSWORD_PLACEHOLDERS or "change_me" in ceo_pw.lower()
        ):
            raise ValueError("CEO_INITIAL_PASSWORD must not use a default placeholder value.")

        if not self.CORS_ORIGINS or "*" in self.CORS_ORIGINS:
            raise ValueError("CORS_ORIGINS must specify explicit origins (wildcard '*' forbidden).")

        return self

    @field_validator("ANTIGRAVITY_BINARY_PATH")
    @classmethod
    def validate_antigravity_binary_path(cls, value: str) -> str:
        if value != "/usr/local/libexec/agy/agy":
            raise ValueError(
                "ANTIGRAVITY_BINARY_PATH must point to the protected binary "
                "'/usr/local/libexec/agy/agy'."
            )
        return value

    @property
    def resolved_roster_path(self) -> Path:
        candidate = Path(self.AGENTS_ROSTER_PATH)
        if candidate.is_absolute():
            return candidate
        return REPO_ROOT / candidate

    @field_validator("SKILLS_ALLOW_SCRIPT_EXECUTION")
    @classmethod
    def enforce_no_skill_script_execution(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "SKILLS_ALLOW_SCRIPT_EXECUTION must remain False; skill scripts cannot execute."
            )
        return value

    @field_validator("LOCAL_RUNTIME_ENABLED")
    @classmethod
    def enforce_local_runtime_disabled(cls, value: bool) -> bool:
        if value:
            raise ValueError("LOCAL_RUNTIME_ENABLED must remain False.")
        return value

    @field_validator("AI_DEFAULT_PROVIDER", "AWA_PLANNER_PROVIDER")
    @classmethod
    def validate_planner_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in _SUPPORTED_PLANNER_PROVIDERS:
            raise ValueError(
                f"Planner provider '{value}' non supporté. "
                f"Valeurs autorisées : {sorted(_SUPPORTED_PLANNER_PROVIDERS)}."
            )
        return normalized

    @field_validator("AI_DEFAULT_MODEL", "AWA_PLANNER_MODEL")
    @classmethod
    def validate_planner_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not _SAFE_MODEL_NAME_RE.fullmatch(cleaned):
            raise ValueError(
                f"Identifiant de modèle invalide '{value}' "
                "(caractères autorisés : A-Z, a-z, 0-9, ., _, :, /, -)."
            )
        return cleaned

    @property
    def resolved_workspaces_root(self) -> Path:
        candidate = Path(self.NEXORA_WORKSPACES_ROOT)
        if candidate.is_absolute():
            return candidate.resolve()
        return (REPO_ROOT / candidate).resolve()

    @property
    def resolved_external_skills_root(self) -> Path:
        return Path(self.EXTERNAL_SKILLS_ROOT).resolve()

    @property
    def resolved_skills_allowlist_path(self) -> Path:
        candidate = Path(self.SKILLS_ALLOWLIST_PATH)
        if candidate.is_absolute():
            return candidate.resolve()
        return (REPO_ROOT / candidate).resolve()

    @field_validator("RUNTIME_DOCKER_IMAGE")
    @classmethod
    def validate_docker_image(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or cleaned.startswith("-") or not _SAFE_DOCKER_IMAGE_RE.fullmatch(cleaned):
            raise ValueError(f"Image Docker sandbox invalide : '{value}'.")
        return cleaned

    @field_validator("RUNTIME_DOCKER_USER")
    @classmethod
    def validate_docker_user(cls, value: str) -> str:
        cleaned = value.strip()
        match = _SAFE_DOCKER_USER_RE.fullmatch(cleaned)
        if not match:
            raise ValueError("RUNTIME_DOCKER_USER doit être au format numérique 'uid:gid'.")
        uid, gid = int(match.group(1)), int(match.group(2))
        if uid <= 0 or gid <= 0:
            raise ValueError("RUNTIME_DOCKER_USER ne peut pas utiliser root (uid/gid=0).")
        return f"{uid}:{gid}"

    @field_validator("DRIVE_RCLONE_REMOTE")
    @classmethod
    def validate_rclone_remote(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned:
            return ""
        if cleaned.startswith("-") or not _SAFE_RCLONE_REMOTE_RE.fullmatch(cleaned):
            raise ValueError(f"DRIVE_RCLONE_REMOTE invalide : '{value}'.")
        _, remote_path = cleaned.split(":", 1)
        if ".." in Path(remote_path).parts:
            raise ValueError("Traversal interdit dans DRIVE_RCLONE_REMOTE.")
        return cleaned

    @field_validator("DRIVE_RCLONE_BINARY")
    @classmethod
    def validate_rclone_binary(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or cleaned.startswith("-") or not _SAFE_RCLONE_BINARY_RE.fullmatch(cleaned):
            raise ValueError(f"DRIVE_RCLONE_BINARY invalide : '{value}'.")
        return cleaned

    @property
    def resolved_seccomp_profile_path(self) -> Path:
        candidate = Path(self.RUNTIME_SECCOMP_PROFILE_PATH)
        if candidate.is_absolute():
            return candidate.resolve()
        return (REPO_ROOT / candidate).resolve()

    @property
    def resolved_drive_local_root(self) -> Path:
        candidate = Path(self.DRIVE_LOCAL_ROOT)
        if candidate.is_absolute():
            return candidate.resolve()
        return (REPO_ROOT / candidate).resolve()

    @property
    def resolved_skills_quarantine_root(self) -> Path:
        candidate = Path(self.SKILLS_QUARANTINE_ROOT)
        if candidate.is_absolute():
            return candidate.resolve()
        return (REPO_ROOT / candidate).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return Settings()
