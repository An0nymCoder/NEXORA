from __future__ import annotations

import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import Settings
from app.core.logging import redact_text
from app.modules.ai_gateway.port import (
    GatewayError,
    GatewayInvalidOutputError,
    GatewayNetworkError,
    GatewayPromptTooLargeError,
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
from app.modules.runtime.lifecycle import ResourceLimits
from app.modules.runtime.port import AgentRuntimePort
from app.modules.runtime.security import RuntimeSecurityError
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.schemas.runtime import RuntimeInstructionRequest

_SHARED_RUNTIME_LOCK = threading.Lock()
_SHARED_RUNTIME_ADAPTERS: dict[
    tuple[str, str, int, int, int, int, int, int, bool, str, str, str, str],
    AntigravityRuntimeAdapter,
] = {}


def get_shared_planning_runtime_adapter(settings: Settings) -> AntigravityRuntimeAdapter:
    """Return a process-wide AntigravityRuntimeAdapter sharing its concurrency semaphore."""
    ws_root = settings.resolved_workspaces_root
    binary_path = Path(settings.ANTIGRAVITY_BINARY_PATH)
    seccomp_path = settings.resolved_seccomp_profile_path
    key = (
        str(ws_root),
        str(binary_path),
        int(settings.RUNTIME_MAX_CONCURRENT_SESSIONS),
        int(settings.RUNTIME_MAX_MEMORY_MB),
        int(settings.RUNTIME_MAX_PROCESSES),
        int(settings.RUNTIME_MAX_OUTPUT_BYTES),
        int(settings.AI_PLANNER_TIMEOUT_SECONDS),
        int(settings.RUNTIME_MAX_IDLE_SECONDS),
        bool(settings.ANTIGRAVITY_PLANNING_ENABLED),
        settings.RUNTIME_SANDBOX_MODE,
        settings.RUNTIME_DOCKER_IMAGE,
        str(seccomp_path),
        settings.RUNTIME_DOCKER_USER,
    )
    with _SHARED_RUNTIME_LOCK:
        adapter = _SHARED_RUNTIME_ADAPTERS.get(key)
        if adapter is None:
            limits = ResourceLimits(
                max_duration_seconds=settings.AI_PLANNER_TIMEOUT_SECONDS,
                max_memory_mb=settings.RUNTIME_MAX_MEMORY_MB,
                max_processes=settings.RUNTIME_MAX_PROCESSES,
                max_output_bytes=settings.RUNTIME_MAX_OUTPUT_BYTES,
                max_retries=settings.AI_PLANNER_RETRY_ATTEMPTS,
                max_idle_seconds=settings.RUNTIME_MAX_IDLE_SECONDS,
            )
            adapter = AntigravityRuntimeAdapter(
                workspaces_root=ws_root,
                binary_path=binary_path,
                max_concurrent_sessions=settings.RUNTIME_MAX_CONCURRENT_SESSIONS,
                require_existing_binary=settings.ANTIGRAVITY_PLANNING_ENABLED,
                resource_limits=limits,
                sandbox_mode=settings.RUNTIME_SANDBOX_MODE,
                docker_image=settings.RUNTIME_DOCKER_IMAGE,
                seccomp_profile_path=seccomp_path,
                container_user=settings.RUNTIME_DOCKER_USER,
            )
            _SHARED_RUNTIME_ADAPTERS[key] = adapter
        return adapter


def merge_gateway_usage(acc: GatewayUsage | None, delta: GatewayUsage | None) -> GatewayUsage:
    """Accumulate token and cost usage across initial and retry attempts."""
    if delta is None:
        return acc or GatewayUsage()
    if acc is None:
        return delta.model_copy(deep=True)
    in_tok = acc.input_tokens + delta.input_tokens
    out_tok = acc.output_tokens + delta.output_tokens
    think_tok = acc.thinking_tokens + delta.thinking_tokens
    cache_tok = acc.cache_read_tokens + delta.cache_read_tokens
    tot_tok = max(in_tok + out_tok + think_tok + cache_tok, acc.total_tokens + delta.total_tokens)
    est_cost: float | None
    if acc.estimated_cost_usd is not None and delta.estimated_cost_usd is not None:
        est_cost = round(acc.estimated_cost_usd + delta.estimated_cost_usd, 6)
    elif acc.estimated_cost_usd is not None:
        est_cost = acc.estimated_cost_usd
    else:
        est_cost = delta.estimated_cost_usd
    cost_status = delta.cost_status if delta.cost_status != "unavailable" else acc.cost_status
    return GatewayUsage(
        input_tokens=in_tok,
        output_tokens=out_tok,
        thinking_tokens=think_tok,
        cache_read_tokens=cache_tok,
        total_tokens=tot_tok,
        cost_status=cost_status,
        estimated_cost_usd=est_cost,
    )


def _iter_balanced_json_objects(text: str) -> list[str]:
    """Scan balanced top-level ``{...}`` spans respecting JSON strings and escapes."""
    candidates: list[str] = []
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False

    for idx, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            if depth > 0:
                in_string = True
        elif ch == "{":
            if depth == 0:
                start = idx
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start is not None:
                candidates.append(text[start : idx + 1])
                start = None

    return candidates


def _validate_http_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            f"URL Ollama invalide '{redact_text(base_url)}' (schéma http/https requis)."
        )
    return cleaned


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract and parse a JSON object using direct parse, balanced-brace scan, then fences."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise GatewayInvalidOutputError("Réponse LLM vide (aucun JSON retourné).")

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    last_decode_err: json.JSONDecodeError | None = None
    for candidate in _iter_balanced_json_objects(cleaned):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            last_decode_err = exc

    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        try:
            parsed = json.loads(fenced.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            last_decode_err = exc

    if last_decode_err is not None:
        raise GatewayInvalidOutputError(
            f"JSON LLM malformé : {redact_text(str(last_decode_err))}"
        ) from last_decode_err
    raise GatewayInvalidOutputError("Aucun objet JSON valide trouvé dans la réponse du LLM.")


def _classify_runtime_failure(
    status_val: str,
    error_code: str | None,
    message: str | None,
    *,
    usage: GatewayUsage | None = None,
) -> GatewayError:
    code = (error_code or "").upper()
    msg = redact_text(message or "Erreur du moteur Antigravity.")
    lower = msg.lower()

    if status_val == "timed_out" or "TIMEOUT" in code:
        return GatewayTimeoutError(msg, error_code=code or "GATEWAY_TIMEOUT", usage=usage)
    if "OUTPUT_LIMIT" in code or (
        "token" in lower and ("limit" in lower or "exceed" in lower or "context" in lower)
    ):
        return GatewayTokenLimitError(msg, error_code=code or "TOKEN_LIMIT_EXCEEDED", usage=usage)
    if "UNAVAILABLE" in code or "SPAWN" in code or "NOT FOUND" in lower:
        return GatewayUnavailableError(msg, error_code=code or "PROVIDER_UNAVAILABLE", usage=usage)
    if any(
        marker in lower
        for marker in ("network", "connection", "dns", "429", "503", "quota", "rate limit")
    ):
        return GatewayNetworkError(msg, error_code=code or "GATEWAY_NETWORK_ERROR", usage=usage)
    return GatewayError(
        msg,
        error_code=code or "ANTIGRAVITY_ERROR",
        status_code=502,
        retryable=False,
        usage=usage,
    )


def _is_prompt_too_large_error(exc: ValueError) -> bool:
    lower = str(exc).lower()
    return "prompt" in lower and (
        "at most" in lower or "max_length" in lower or "string_too_long" in lower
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

    async def generate_structured(
        self,
        request: GatewayRequest,
        *,
        max_attempts_override: int | None = None,
    ) -> GatewayResponse:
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

        if max_attempts_override is not None:
            max_attempts = max(1, int(max_attempts_override))
        else:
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
        accumulated_usage: GatewayUsage | None = None

        for attempt in range(1, max_attempts + 1):
            prompt_payload: dict[str, Any] = {
                "system": request.system_prompt,
                "messages": [m.model_dump() for m in request.messages],
                "allowed_skill_slugs": request.allowed_skill_slugs,
            }
            if repair_hint:
                prompt_payload["json_repair_instruction"] = repair_hint

            prompt_text = json.dumps(prompt_payload, ensure_ascii=False)
            try:
                rt_req = RuntimeInstructionRequest(
                    prompt=prompt_text,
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
            except RuntimeSecurityError as exc:
                raise GatewayUnavailableError(
                    redact_text(str(exc)), usage=accumulated_usage
                ) from exc
            except ValueError as exc:
                if _is_prompt_too_large_error(exc):
                    raise GatewayPromptTooLargeError(
                        f"Prompt trop volumineux pour le moteur LLM : {redact_text(str(exc))}",
                        usage=accumulated_usage,
                    ) from exc
                raise GatewayUnavailableError(
                    redact_text(str(exc)), usage=accumulated_usage
                ) from exc

            t0 = time.monotonic()
            try:
                result = await self.runtime.run(rt_req)
            except TimeoutError as exc:
                last_error = GatewayTimeoutError(
                    f"Délai d'attente dépassé : {exc}", usage=accumulated_usage
                )
                if attempt < max_attempts:
                    continue
                raise last_error from exc
            except RuntimeSecurityError as exc:
                raise GatewayUnavailableError(
                    redact_text(str(exc)), usage=accumulated_usage
                ) from exc
            except Exception as exc:
                last_error = GatewayNetworkError(
                    f"Erreur d'invocation Antigravity : {redact_text(str(exc))}",
                    usage=accumulated_usage,
                )
                if attempt < max_attempts:
                    continue
                raise last_error from exc

            duration_ms = int((time.monotonic() - t0) * 1000)
            attempt_usage = GatewayUsage(
                input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens,
                thinking_tokens=result.usage.thinking_tokens,
                cache_read_tokens=result.usage.cache_read_tokens,
                total_tokens=result.usage.total_tokens,
                cost_status="unavailable",
                estimated_cost_usd=None,
            )
            if self.settings is not None:
                attempt_usage = resolve_usage_cost(
                    settings=self.settings,
                    provider=self.provider_id,
                    model=request.model,
                    usage=attempt_usage,
                )
            if attempt_usage.total_tokens > 0 or (
                attempt_usage.input_tokens
                + attempt_usage.output_tokens
                + attempt_usage.thinking_tokens
                + attempt_usage.cache_read_tokens
                > 0
            ):
                accumulated_usage = merge_gateway_usage(accumulated_usage, attempt_usage)

            if result.status != "completed":
                mapped = _classify_runtime_failure(
                    result.status,
                    result.error_code,
                    result.error_message,
                    usage=accumulated_usage,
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
                exc.usage = accumulated_usage
                last_error = exc
                repair_hint = (
                    f"Ta réponse précédente était invalide ({exc}). "
                    "Retourne UNIQUEMENT un objet JSON strictement conforme au schéma."
                )
                if attempt < max_attempts:
                    continue
                raise exc

            final_usage = accumulated_usage or attempt_usage
            is_sim = result.is_simulated or identity_simulated
            return GatewayResponse(
                provider=self.provider_id,
                model=request.model,
                is_simulated=is_sim,
                response_origin="simulated" if is_sim else "real",
                raw_text=result.response_text,
                structured_output=structured,
                external_conversation_id=result.external_session_id,
                usage=final_usage,
                duration_ms=result.duration_ms or duration_ms,
                attempts_used=attempt,
            )

        assert last_error is not None
        last_error.usage = accumulated_usage
        raise last_error


class OllamaGatewayAdapter(LlmGatewayPort):
    """HTTP AI Gateway adapter for local/private Ollama instances."""

    def __init__(self, *, base_url: str, settings: Settings | None = None) -> None:
        self.base_url = _validate_http_url(base_url)
        self.settings = settings

    @property
    def provider_id(self) -> str:
        return "ollama"

    async def generate_structured(
        self,
        request: GatewayRequest,
        *,
        max_attempts_override: int | None = None,
    ) -> GatewayResponse:
        if self.settings is None or not self.settings.OLLAMA_PLANNING_ENABLED:
            raise GatewayUnavailableError(
                "Planification LLM Ollama désactivée (OLLAMA_PLANNING_ENABLED=false)."
            )

        base_messages = [{"role": "system", "content": request.system_prompt}] + [
            {"role": m.role, "content": m.content} for m in request.messages
        ]
        t0 = time.monotonic()
        if max_attempts_override is not None:
            max_attempts = max(1, int(max_attempts_override))
        else:
            max_attempts = 1 + max(0, request.retry_attempts)
        last_err: GatewayError | None = None
        repair_hint = ""
        accumulated_usage: GatewayUsage | None = None

        for attempt in range(1, max_attempts + 1):
            messages_payload = list(base_messages)
            if repair_hint:
                messages_payload.append({"role": "user", "content": repair_hint})
            body: dict[str, Any] = {
                "model": request.model,
                "messages": messages_payload,
                "stream": False,
                "format": request.json_schema if request.json_schema else "json",
            }
            try:
                async with httpx.AsyncClient(timeout=float(request.timeout_seconds)) as client:
                    resp = await client.post(f"{self.base_url}/api/chat", json=body)
            except httpx.TimeoutException as exc:
                last_err = GatewayTimeoutError(
                    f"Timeout Ollama ({request.timeout_seconds}s) : {exc}",
                    usage=accumulated_usage,
                )
                if attempt < max_attempts:
                    continue
                raise last_err from exc
            except httpx.RequestError as exc:
                last_err = GatewayNetworkError(
                    f"Ollama inaccessible à '{self.base_url}' : {redact_text(str(exc))}",
                    usage=accumulated_usage,
                )
                if attempt < max_attempts:
                    continue
                raise last_err from exc

            if resp.status_code == 404:
                raise GatewayUnavailableError(
                    f"Modèle Ollama '{request.model}' non disponible.",
                    usage=accumulated_usage,
                )
            if resp.status_code >= 500:
                last_err = GatewayUnavailableError(
                    f"Erreur serveur Ollama ({resp.status_code}).",
                    usage=accumulated_usage,
                )
                if attempt < max_attempts:
                    continue
                raise last_err
            if resp.status_code >= 400:
                raise GatewayError(
                    f"Requête Ollama refusée ({resp.status_code}).",
                    status_code=502,
                    usage=accumulated_usage,
                )

            try:
                data = resp.json()
            except ValueError as exc:
                inv_err = GatewayInvalidOutputError(
                    f"Réponse HTTP Ollama non-JSON : {redact_text(str(exc))}",
                    usage=accumulated_usage,
                )
                last_err = inv_err
                repair_hint = (
                    f"Ta réponse précédente était invalide ({inv_err}). "
                    "Retourne UNIQUEMENT un objet JSON strictement conforme au schéma."
                )
                if attempt < max_attempts:
                    continue
                raise inv_err from exc

            if not isinstance(data, dict):
                inv_err = GatewayInvalidOutputError(
                    "Réponse HTTP Ollama inattendue (objet JSON requis).",
                    usage=accumulated_usage,
                )
                last_err = inv_err
                repair_hint = (
                    "Retourne UNIQUEMENT un objet JSON strictement conforme au schéma."
                )
                if attempt < max_attempts:
                    continue
                raise inv_err

            in_tok = max(0, int(data.get("prompt_eval_count") or 0))
            out_tok = max(0, int(data.get("eval_count") or 0))
            attempt_usage = resolve_usage_cost(
                settings=self.settings,
                provider=self.provider_id,
                model=request.model,
                usage=GatewayUsage(
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    total_tokens=in_tok + out_tok,
                    cost_status="local_free",
                    estimated_cost_usd=0.0,
                ),
            )
            if attempt_usage.total_tokens > 0:
                accumulated_usage = merge_gateway_usage(accumulated_usage, attempt_usage)

            raw_content = str(((data.get("message") or {}).get("content")) or "")
            try:
                structured = extract_json_object(raw_content)
            except GatewayInvalidOutputError as exc:
                exc.usage = accumulated_usage
                last_err = exc
                repair_hint = (
                    f"Ta réponse précédente était invalide ({exc}). "
                    "Retourne UNIQUEMENT un objet JSON strictement conforme au schéma."
                )
                if attempt < max_attempts:
                    continue
                raise exc

            return GatewayResponse(
                provider=self.provider_id,
                model=request.model,
                is_simulated=False,
                raw_text=raw_content,
                structured_output=structured,
                usage=accumulated_usage or attempt_usage,
                duration_ms=int((time.monotonic() - t0) * 1000),
                attempts_used=attempt,
            )

        assert last_err is not None
        last_err.usage = accumulated_usage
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
        rt = runtime or get_shared_planning_runtime_adapter(settings)
        return AntigravityGatewayAdapter(
            runtime=rt,
            workspace_manager=ws_manager,
            allow_real_calls=settings.ANTIGRAVITY_PLANNING_ENABLED,
            settings=settings,
        )

    if provider == "ollama":
        if not settings.OLLAMA_PLANNING_ENABLED:
            raise GatewayUnavailableError(
                "Planification LLM Ollama désactivée (OLLAMA_PLANNING_ENABLED=false)."
            )
        try:
            return OllamaGatewayAdapter(base_url=settings.OLLAMA_BASE_URL, settings=settings)
        except ValueError as exc:
            raise GatewayUnavailableError(redact_text(str(exc))) from exc

    raise GatewayUnavailableError(
        f"Fournisseur AI Gateway non supporté ou non configuré : '{provider}'."
    )
