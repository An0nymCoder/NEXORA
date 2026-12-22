from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from app.schemas.runtime import RuntimeEvent, RuntimeUsageStats


class AntigravityNdjsonParser:
    """Strict decoder converting Antigravity stream-json lines into NEXORA RuntimeEvents."""

    def __init__(self, *, session_id: uuid.UUID, is_simulated: bool = False) -> None:
        self.session_id = session_id
        self.is_simulated = is_simulated
        self._seq = 0
        self.external_session_id: str | None = None

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def parse_line(self, raw_line: str) -> list[RuntimeEvent]:
        """Parse one NDJSON line into zero or more normalized RuntimeEvent objects."""
        line = raw_line.strip()
        if not line:
            return []

        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            return [
                RuntimeEvent(
                    event_type="runtime.error",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    error_code="MALFORMED_NDJSON",
                    error_message=f"Invalid JSON line from runtime stream: {exc.msg}",
                    raw_event_kind="invalid_json",
                )
            ]

        if not isinstance(payload, dict):
            return [
                RuntimeEvent(
                    event_type="runtime.error",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    error_code="INVALID_EVENT_SHAPE",
                    error_message="Runtime NDJSON event must be a JSON object.",
                    raw_event_kind="non_object",
                )
            ]

        event_kind = payload.get("event")
        conv_id = payload.get("conversation_id")
        if isinstance(conv_id, str) and conv_id:
            self.external_session_id = conv_id

        if event_kind == "init":
            return self._parse_init(payload)
        if event_kind == "step_update":
            return self._parse_step_update(payload)
        if event_kind == "result":
            return self._parse_result(payload)

        return [
            RuntimeEvent(
                event_type="runtime.error",
                session_id=self.session_id,
                external_session_id=self.external_session_id,
                is_simulated=self.is_simulated,
                sequence=self._next_seq(),
                error_code="UNKNOWN_RUNTIME_EVENT",
                error_message=f"Unsupported runtime event kind: {event_kind!r}",
                raw_event_kind=str(event_kind),
            )
        ]

    def _parse_init(self, payload: dict[str, Any]) -> list[RuntimeEvent]:
        init_data = payload.get("init")
        if not isinstance(init_data, dict):
            init_data = {}
        perm_mode = init_data.get("permission_mode")
        observed = str(perm_mode) if perm_mode is not None else None

        events: list[RuntimeEvent] = [
            RuntimeEvent(
                event_type="runtime.session_started",
                session_id=self.session_id,
                external_session_id=self.external_session_id,
                is_simulated=self.is_simulated,
                sequence=self._next_seq(),
                observed_permission_mode=observed,
                raw_event_kind="init",
            )
        ]
        # Hard security invariant: strict allowlist — reject anything except 'strict'.
        if observed is None or observed.strip().lower() != "strict":
            events.append(
                RuntimeEvent(
                    event_type="runtime.error",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    observed_permission_mode=observed,
                    error_code="PERMISSION_MODE_VIOLATION",
                    error_message=(
                        f"Runtime reported unauthorized permission_mode={observed!r}; "
                        "only 'strict' is permitted by NEXORA."
                    ),
                    raw_event_kind="init",
                )
            )
        return events

    def _parse_step_update(self, payload: dict[str, Any]) -> list[RuntimeEvent]:
        body = payload.get("step_update")
        if not isinstance(body, dict):
            body = payload
        conv_id = body.get("conversation_id")
        if isinstance(conv_id, str) and conv_id:
            self.external_session_id = conv_id

        step_type = str(body.get("step_type") or "unknown")
        data = body.get("data") if isinstance(body.get("data"), dict) else {}

        if step_type == "tool_use":
            return [
                RuntimeEvent(
                    event_type="runtime.tool_requested",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    step_type=step_type,
                    tool_name=str(data.get("name") or body.get("tool_name") or "unknown_tool"),
                    tool_call_id=str(
                        data.get("tool_call_id") or body.get("tool_call_id") or ""
                    )
                    or None,
                    raw_event_kind="step_update",
                )
            ]

        if step_type == "permission_request":
            return [
                RuntimeEvent(
                    event_type="runtime.permission_required",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    step_type=step_type,
                    permission_resource=str(
                        data.get("permission_resource") or body.get("permission_resource") or ""
                    )
                    or None,
                    permission_request_id=str(
                        data.get("request_id") or body.get("request_id") or ""
                    )
                    or None,
                    raw_event_kind="step_update",
                )
            ]

        if step_type == "error":
            return [
                RuntimeEvent(
                    event_type="runtime.error",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    step_type=step_type,
                    error_code=str(data.get("code") or "RUNTIME_STEP_ERROR"),
                    error_message=str(
                        data.get("message") or body.get("error") or "Runtime step failed."
                    ),
                    raw_event_kind="step_update",
                )
            ]

        usage = _parse_usage(body.get("usage"))
        text_delta = body.get("text_delta")
        return [
            RuntimeEvent(
                event_type="runtime.progress",
                session_id=self.session_id,
                external_session_id=self.external_session_id,
                is_simulated=self.is_simulated,
                sequence=self._next_seq(),
                step_type=step_type,
                text_delta=str(text_delta) if text_delta is not None else None,
                usage=usage,
                raw_event_kind="step_update",
            )
        ]

    def _parse_result(self, payload: dict[str, Any]) -> list[RuntimeEvent]:
        body = payload.get("result")
        if not isinstance(body, dict):
            body = payload
        conv_id = body.get("conversation_id")
        if isinstance(conv_id, str) and conv_id:
            self.external_session_id = conv_id

        status_raw = str(body.get("status") or "ERROR").upper()
        usage = _parse_usage(body.get("usage"))
        response_val = body.get("response")
        response_text = str(response_val) if response_val is not None else None

        if status_raw == "SUCCESS":
            return [
                RuntimeEvent(
                    event_type="runtime.session_completed",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    text_delta=response_text,
                    usage=usage,
                    raw_event_kind="result",
                )
            ]

        if status_raw in {"CANCELED", "CANCELLED", "INTERRUPTED"}:
            return [
                RuntimeEvent(
                    event_type="runtime.session_interrupted",
                    session_id=self.session_id,
                    external_session_id=self.external_session_id,
                    is_simulated=self.is_simulated,
                    sequence=self._next_seq(),
                    text_delta=response_text,
                    error_code=status_raw,
                    error_message=str(body.get("error") or "Session interrupted."),
                    usage=usage,
                    raw_event_kind="result",
                )
            ]

        return [
            RuntimeEvent(
                event_type="runtime.error",
                session_id=self.session_id,
                external_session_id=self.external_session_id,
                is_simulated=self.is_simulated,
                sequence=self._next_seq(),
                timestamp=datetime.now(UTC),
                error_code=str(body.get("error_code") or status_raw),
                error_message=str(body.get("error") or "Runtime execution returned error status."),
                usage=usage,
                raw_event_kind="result",
            )
        ]


def _safe_nonneg_int(value: object) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return max(0, int(value))  # type: ignore[arg-type]
    except (ValueError, TypeError):
        return 0


def _parse_usage(raw: object) -> RuntimeUsageStats | None:
    if not isinstance(raw, dict):
        return None
    return RuntimeUsageStats(
        input_tokens=_safe_nonneg_int(raw.get("input_tokens")),
        output_tokens=_safe_nonneg_int(raw.get("output_tokens")),
        thinking_tokens=_safe_nonneg_int(raw.get("thinking_tokens")),
        cache_read_tokens=_safe_nonneg_int(raw.get("cache_read_tokens")),
        total_tokens=_safe_nonneg_int(raw.get("total_tokens")),
    )
