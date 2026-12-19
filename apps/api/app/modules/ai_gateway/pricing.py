from __future__ import annotations

from typing import Literal

from app.core.config import Settings
from app.modules.ai_gateway.port import GatewayUsage

CostStatus = Literal["known", "estimated", "local_free", "unavailable"]


def lookup_model_pricing(
    settings: Settings,
    *,
    provider: str,
    model: str,
) -> dict[str, float] | None:
    """Return explicit per-1M token USD pricing if configured; never invent prices."""
    pricing = settings.AI_MODEL_PRICING_JSON or {}
    key_scoped = f"{provider.strip().lower()}:{model.strip()}"
    if key_scoped in pricing:
        return pricing[key_scoped]
    if model.strip() in pricing:
        return pricing[model.strip()]
    return None


def estimate_reservation_envelope(
    *,
    settings: Settings,
    provider: str,
    model: str,
) -> tuple[float | None, CostStatus, int]:
    """Return (reserved_usd_or_None, cost_status, reserved_tokens) for atomic budget locking."""
    reserved_tokens = settings.AI_DEFAULT_RESERVATION_TOKENS
    norm_provider = provider.strip().lower()
    rates = lookup_model_pricing(settings, provider=norm_provider, model=model)
    if rates is not None:
        max_rate = max(
            float(rates.get("input_per_1m_usd", 0.0)),
            float(rates.get("output_per_1m_usd", 0.0)),
        )
        envelope = round((reserved_tokens / 1_000_000.0) * max_rate, 6)
        return envelope, "estimated", reserved_tokens
    if norm_provider == "ollama":
        return 0.0, "local_free", reserved_tokens
    return None, "unavailable", reserved_tokens


def resolve_usage_cost(
    *,
    settings: Settings,
    provider: str,
    model: str,
    usage: GatewayUsage,
) -> GatewayUsage:
    """Distinguish known, estimated, local_free, and unavailable costs accurately."""
    norm_provider = provider.strip().lower()
    in_tok = max(0, int(usage.input_tokens))
    out_tok = max(0, int(usage.output_tokens))
    tot_tok = max(in_tok + out_tok, int(usage.total_tokens))

    if usage.cost_status == "known" and usage.estimated_cost_usd is not None:
        return usage.model_copy(
            update={
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "total_tokens": tot_tok,
                "cost_status": "known",
                "estimated_cost_usd": round(float(usage.estimated_cost_usd), 6),
            }
        )

    rates = lookup_model_pricing(settings, provider=norm_provider, model=model)
    if rates is not None:
        in_rate = float(rates.get("input_per_1m_usd", 0.0))
        out_rate = float(rates.get("output_per_1m_usd", 0.0))
        computed = round(((in_tok * in_rate) + (out_tok * out_rate)) / 1_000_000.0, 6)
        return usage.model_copy(
            update={
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "total_tokens": tot_tok,
                "cost_status": "estimated",
                "estimated_cost_usd": computed,
            }
        )

    if norm_provider == "ollama":
        return usage.model_copy(
            update={
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "total_tokens": tot_tok,
                "cost_status": "local_free",
                "estimated_cost_usd": 0.0,
            }
        )

    return usage.model_copy(
        update={
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": tot_tok,
            "cost_status": "unavailable",
            "estimated_cost_usd": None,
        }
    )
