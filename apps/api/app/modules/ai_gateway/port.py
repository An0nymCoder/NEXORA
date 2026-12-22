from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


class GatewayError(RuntimeError):
    """Normalized AI Gateway error preserving governance & HTTP status semantics."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "AI_GATEWAY_ERROR",
        status_code: int = 502,
        retryable: bool = False,
        usage: GatewayUsage | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.status_code = status_code
        self.retryable = retryable
        self.usage = usage


class GatewayUnavailableError(GatewayError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "PROVIDER_UNAVAILABLE",
        usage: GatewayUsage | None = None,
    ) -> None:
        super().__init__(
            message, error_code=error_code, status_code=503, retryable=False, usage=usage
        )


class GatewayTimeoutError(GatewayError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "GATEWAY_TIMEOUT",
        usage: GatewayUsage | None = None,
    ) -> None:
        super().__init__(
            message, error_code=error_code, status_code=504, retryable=True, usage=usage
        )


class GatewayNetworkError(GatewayError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "GATEWAY_NETWORK_ERROR",
        usage: GatewayUsage | None = None,
    ) -> None:
        super().__init__(
            message, error_code=error_code, status_code=502, retryable=True, usage=usage
        )


class GatewayTokenLimitError(GatewayError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "TOKEN_LIMIT_EXCEEDED",
        usage: GatewayUsage | None = None,
    ) -> None:
        super().__init__(
            message, error_code=error_code, status_code=502, retryable=False, usage=usage
        )


class GatewayPromptTooLargeError(GatewayError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "PROMPT_TOO_LARGE",
        usage: GatewayUsage | None = None,
    ) -> None:
        super().__init__(
            message, error_code=error_code, status_code=413, retryable=False, usage=usage
        )


class GatewayInvalidOutputError(GatewayError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "INVALID_LLM_JSON",
        usage: GatewayUsage | None = None,
    ) -> None:
        super().__init__(
            message, error_code=error_code, status_code=502, retryable=True, usage=usage
        )


class GatewayMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(..., min_length=1, max_length=24000)


class GatewayUsage(BaseModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    thinking_tokens: int = Field(default=0, ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cost_status: Literal["known", "estimated", "local_free", "unavailable"] = "unavailable"
    estimated_cost_usd: float | None = Field(default=None, ge=0.0)


class GatewayRequest(BaseModel):
    provider: str = Field(..., min_length=2, max_length=64)
    model: str = Field(..., min_length=2, max_length=120)
    system_prompt: str = Field(..., min_length=1, max_length=16000)
    messages: list[GatewayMessage] = Field(..., min_length=1)
    json_schema: dict[str, Any] | None = None
    workspace_path: Path | None = None
    timeout_seconds: int = Field(default=60, ge=5, le=300)
    max_output_bytes: int = Field(default=524_288, ge=4096, le=10_485_760)
    retry_attempts: int = Field(default=2, ge=0, le=3)
    effort: Literal["none", "low", "medium", "high", "xhigh", "max"] | None = "low"
    external_conversation_id: str | None = None
    allowed_skill_slugs: list[str] = Field(default_factory=list)


class GatewayResponse(BaseModel):
    provider: str
    model: str
    is_simulated: bool = False
    response_origin: Literal["real", "simulated", "test"] = "real"
    raw_text: str = ""
    structured_output: dict[str, Any]
    external_conversation_id: str | None = None
    usage: GatewayUsage = Field(default_factory=GatewayUsage)
    duration_ms: int = Field(default=0, ge=0)
    attempts_used: int = Field(default=1, ge=1)


class LlmGatewayPort(ABC):
    """Provider-agnostic AI Gateway port used by Awa's planning engine."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Identifier of the backing LLM provider."""

    @abstractmethod
    async def generate_structured(self, request: GatewayRequest) -> GatewayResponse:
        """Execute a structured reasoning call and return validated JSON output."""
