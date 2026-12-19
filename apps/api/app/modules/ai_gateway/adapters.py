from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings
from app.core.logging import redact_text
from app.modules.ai_gateway.port import (
    GatewayError,
    GatewayInvalidOutputError,
    GatewayNetworkError,
    GatewayRequest,
    GatewayResponse,
    GatewayTimeoutError,
    GatewayTokenLimitError,
    GatewayUnavailableError,
    GatewayUsage,
    LlmGatewayPort,
)
from app.modules.ai_gateway.pricing import resolve_usage_cost
from app.modules.runtime.antigravity_adapter import AntigravityRuntimeAdapter
from app.modules.runtime.port import AgentRuntimePort
from app.modules.runtime.security import RuntimeSecurityError
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.schemas.runtime import RuntimeInstructionRequest


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract and parse a JSON object from raw LLM output or fenced markdown."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise GatewayInvalidOutputError("Réponse LLM vide (aucun JSON retourné).")

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        try:
            parsed = json.loads(fenced.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        candidate = cleaned[start : end + 1]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            raise GatewayInvalidOutputError(
                f"JSON LLM malformé : {redact_text(str(exc))}"
            ) from exc

    raise GatewayInvalidOutputError("Aucun objet JSON valide trouvé dans la réponse du LLM.")


def _classify_runtime_failure(
    status_val: str, error_code: str | None, message: str | None
) -> GatewayError:
    code = (error_code or "").upper()
    msg = redact_text(message or "Erreur du moteur Antigravity.")
    lower = msg.lower()

    if status_val == "timed_out" or "TIMEOUT" in code:
        return GatewayTimeoutError(msg, error_code=code or "GATEWAY_TIMEOUT")
    if "OUTPUT_LIMIT" in code or (
        "token" in lower and ("limit" in lower or "exceed" in lower or "context" in lower)
    ):
        return GatewayTokenLimitError(msg, error_code=code or "TOKEN_LIMIT_EXCEEDED")
    if "UNAVAILABLE" in code or "SPAWN" in code or "NOT FOUND" in lower:
        return GatewayUnavailableError(msg, error_code=code or "PROVIDER_UNAVAILABLE")
    if any(
        marker in lower
        for marker in ("network", "connection", "dns", "429", "503", "quota", "rate limit")
    ):
        return GatewayNetworkError(msg, error_code=code or "GATEWAY_NETWORK_ERROR")
    return GatewayError(
        msg, error_code=code or "ANTIGRAVITY_ERROR", status_code=502, retryable=False
    )


class AntigravityGatewayAdapter(LlmGatewayPort):
    """AI Gateway adapter backed by AgentRuntimePort (Antigravity CLI, strict sandbox)."""

    def __init__(
        self,
        *,
        runtime: AgentRuntimePort,
        workspace_manager: MissionWorkspaceManager,
        allow_real_calls: bool = False,
        settings: Settings | None = None,
    ) -> None:
        self.runtime = runtime
        self.workspace_manager = workspace_manager
        self.allow_real_calls = allow_real_calls
        self.settings = settings

    @property
    def provider_id(self) -> str:
        return "antigravity"

    async def generate_structured(self, request: GatewayRequest) -> GatewayResponse:
        identity = self.runtime.identify()
        if not identity.is_simulated and not self.allow_real_calls:
            raise GatewayUnavailableError(
                "Planification LLM Antigravity désactivée (ANTIGRAVITY_PLANNING_ENABLED=false)."
            )

        ws_path = request.workspace_path
        ephemeral_ws_root: Path | None = None
        if ws_path is None:
            ws = self.workspace_manager.prepare_workspace(
                mission_id=uuid.uuid4(),
                agent_slug="awa",
                agent_instructions=request.system_prompt,
                mission_context={
                    "mode": "conversational_planning_only",
                    "provider": request.provider,
                    "model": request.model,
                    "allowed_skill_slugs": request.allowed_skill_slugs,
                },
                approved_skill_names=[],
            )
            ws_path = ws.root_dir
            ephemeral_ws_root = ws.root_dir

        max_attempts = 1 + max(0, request.retry_attempts)
        try:
            return await self._run_gateway_attempts(
                request=request,
                ws_path=ws_path,
                max_attempts=max_attempts,
                identity_simulated=identity.is_simulated,
            )
        finally:
            if ephemeral_ws_root is not None:
                shutil.rmtree(ephemeral_ws_root, ignore_errors=True)

    async def _run_gateway_attempts(
        self,
        *,
        request: GatewayRequest,
        ws_path: Path,
        max_attempts: int,
        identity_simulated: bool,
    ) -> GatewayResponse:
        last_error: GatewayError | None = None
        repair_hint = ""

        for attempt in range(1, max_attempts + 1):
            prompt_payload: dict[str, Any] = {
                "system": request.system_prompt,
                "messages": [m.model_dump() for m in request.messages],
                "allowed_skill_slugs": request.allowed_skill_slugs,
            }
            if repair_hint:
                prompt_payload["json_repair_instruction"] = repair_hint

            try:
                rt_req = RuntimeInstructionRequest(
                    prompt=json.dumps(prompt_payload, ensure_ascii=False),
                    agent_slug="awa",
                    workspace_path=ws_path,
                    sandbox_enabled=True,
                    tool_permission="strict",
                    disable_slash_commands=True,
                    no_server=True,
                    use_plan_mode=False,
                    timeout_seconds=request.timeout_seconds,
                    max_output_bytes=request.max_output_bytes,
                    json_schema=request.json_schema,
                    model_name=request.model,
                    effort=request.effort,
                    external_conversation_id=request.external_conversation_id,
                    allowed_skill_slugs=request.allowed_skill_slugs,
                )
            except (RuntimeSecurityError, ValueError) as exc:
                raise GatewayUnavailableError(redact_text(str(exc))) from exc

            t0 = time.monotonic()
            try:
                result = await self.runtime.run(rt_req)
            except TimeoutError as exc:
                last_error = GatewayTimeoutError(f"Délai d'attente dépassé : {exc}")
                if attempt < max_attempts:
                    continue
                raise last_error from exc
            except RuntimeSecurityError as exc:
                raise GatewayUnavailableError(redact_text(str(exc))) from exc
            except Exception as exc:
                last_error = GatewayNetworkError(
                    f"Erreur d'invocation Antigravity : {redact_text(str(exc))}"
                )
                if attempt < max_attempts:
                    continue
                raise last_error from exc

            duration_ms = int((time.monotonic() - t0) * 1000)
            if result.status != "completed":
                mapped = _classify_runtime_failure(
                    result.status, result.error_code, result.error_message
                )
                last_error = mapped
                if mapped.retryable and attempt < max_attempts:
                    continue
                raise mapped

            try:
                structured = (
                    dict(result.structured_output)
                    if isinstance(result.structured_output, dict)
                    else extract_json_object(result.response_text)
                )
            except GatewayInvalidOutputError as exc:
                last_error = exc
                repair_hint = (
                    f"Ta réponse précédente était invalide ({exc}). "
                    "Retourne UNIQUEMENT un objet JSON strictement conforme au schéma."
                )
                if attempt < max_attempts:
                    continue
                raise exc

            usage = GatewayUsage(
                input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens,
                thinking_tokens=result.usage.thinking_tokens,
                cache_read_tokens=result.usage.cache_read_tokens,
                total_tokens=result.usage.total_tokens,
                cost_status="unavailable",
                estimated_cost_usd=None,
            )
            if self.settings is not None:
                usage = resolve_usage_cost(
                    settings=self.settings,
                    provider=self.provider_id,
                    model=request.model,
                    usage=usage,
                )
            return GatewayResponse(
                provider=self.provider_id,
                model=request.model,
                is_simulated=result.is_simulated or identity_simulated,
                raw_text=result.response_text,
                structured_output=structured,
                external_conversation_id=result.external_session_id,
                usage=usage,
                duration_ms=result.duration_ms or duration_ms,
                attempts_used=attempt,
            )

        assert last_error is not None
        raise last_error


class OllamaGatewayAdapter(LlmGatewayPort):
    """HTTP AI Gateway adapter for local/private Ollama instances."""

    def __init__(self, *, base_url: str, settings: Settings | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.settings = settings

    @property
    def provider_id(self) -> str:
        return "ollama"

    async def generate_structured(self, request: GatewayRequest) -> GatewayResponse:
        messages_payload = [{"role": "system", "content": request.system_prompt}] + [
            {"role": m.role, "content": m.content} for m in request.messages
        ]
        body: dict[str, Any] = {
            "model": request.model,
            "messages": messages_payload,
            "stream": False,
            "format": request.json_schema if request.json_schema else "json",
        }
        t0 = time.monotonic()
        max_attempts = 1 + max(0, request.retry_attempts)
        last_err: GatewayError | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=float(request.timeout_seconds)) as client:
                    resp = await client.post(f"{self.base_url}/api/chat", json=body)
            except httpx.TimeoutException as exc:
                last_err = GatewayTimeoutError(
                    f"Timeout Ollama ({request.timeout_seconds}s) : {exc}"
                )
                if attempt < max_attempts:
                    continue
                raise last_err from exc
            except httpx.RequestError as exc:
                last_err = GatewayNetworkError(
                    f"Ollama inaccessible à '{self.base_url}' : {redact_text(str(exc))}"
                )
                if attempt < max_attempts:
                    continue
                raise last_err from exc

            if resp.status_code == 404:
                raise GatewayUnavailableError(
                    f"Modèle Ollama '{request.model}' non disponible."
                )
            if resp.status_code >= 500:
                last_err = GatewayUnavailableError(
                    f"Erreur serveur Ollama ({resp.status_code})."
                )
                if attempt < max_attempts:
                    continue
                raise last_err
            if resp.status_code >= 400:
                raise GatewayError(
                    f"Requête Ollama refusée ({resp.status_code}).",
                    status_code=502,
                )

            data = resp.json()
            raw_content = str(((data.get("message") or {}).get("content")) or "")
            try:
                structured = extract_json_object(raw_content)
            except GatewayInvalidOutputError as exc:
                last_err = exc
                if attempt < max_attempts:
                    continue
                raise exc

            in_tok = int(data.get("prompt_eval_count") or 0)
            out_tok = int(data.get("eval_count") or 0)
            usage = GatewayUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                cost_status="local_free",
                estimated_cost_usd=0.0,
            )
            if self.settings is not None:
                usage = resolve_usage_cost(
                    settings=self.settings,
                    provider=self.provider_id,
                    model=request.model,
                    usage=usage,
                )
            return GatewayResponse(
                provider=self.provider_id,
                model=request.model,
                is_simulated=False,
                raw_text=raw_content,
                structured_output=structured,
                usage=usage,
                duration_ms=int((time.monotonic() - t0) * 1000),
                attempts_used=attempt,
            )

        assert last_err is not None
        raise last_err


def build_planning_gateway(
    *,
    settings: Settings,
    provider_override: str | None = None,
    runtime: AgentRuntimePort | None = None,
) -> LlmGatewayPort:
    """Resolve the configured AI Gateway adapter without hardcoding a single model/provider."""
    provider = (provider_override or settings.AWA_PLANNER_PROVIDER).strip().lower()
    ws_manager = MissionWorkspaceManager(settings.resolved_workspaces_root)

    if provider == "antigravity":
        rt = runtime or AntigravityRuntimeAdapter(
            workspaces_root=settings.resolved_workspaces_root,
            binary_path=Path(settings.ANTIGRAVITY_BINARY_PATH),
            max_concurrent_sessions=settings.RUNTIME_MAX_CONCURRENT_SESSIONS,
            require_existing_binary=False,
        )
        return AntigravityGatewayAdapter(
            runtime=rt,
            workspace_manager=ws_manager,
            allow_real_calls=settings.ANTIGRAVITY_PLANNING_ENABLED,
            settings=settings,
        )

    if provider == "ollama":
        return OllamaGatewayAdapter(base_url=settings.OLLAMA_BASE_URL, settings=settings)

    raise GatewayUnavailableError(
        f"Fournisseur AI Gateway non supporté ou non configuré : '{provider}'."
    )
