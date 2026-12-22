from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

from app.core.config import Settings
from app.modules.ai_gateway.port import GatewayUsage

CostStatus = Literal["known", "estimated", "local_free", "unavailable"]

_USD_QUANT = Decimal("0.000001")
_ONE_MILLION = Decimal("1000000")
_ZERO = Decimal("0.000000")


def _parse_decimal_rate(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite() or dec < Decimal("0"):
        return None
    return dec


def _quantize_usd(value: Decimal) -> Decimal:
    return value.quantize(_USD_QUANT, rounding=ROUND_HALF_UP)


def lookup_model_pricing(
    settings: Settings,
    *,
    provider: str,
    model: str,
) -> dict[str, Any] | None:
    """Return explicit per-1M token USD pricing if configured; never invent prices."""
    pricing = settings.AI_MODEL_PRICING_JSON or {}
    key_scoped = f"{provider.strip().lower()}:{model.strip()}"
    if key_scoped in pricing:
        return pricing[key_scoped]
    if model.strip() in pricing:
        return pricing[model.strip()]
    return None


def _resolve_rates(
    rates: dict[str, Any] | None,
) -> tuple[bool, Decimal, Decimal, Decimal, Decimal] | None:
    """Parse (is_free, in_rate, out_rate, thinking_rate, cache_read_rate) safely.

    Returns None if pricing is missing, malformed, negative, or all-zero without
    explicit ``"free": true``.
    """
    if not isinstance(rates, dict):
        return None
    if rates.get("free") is True:
        return True, _ZERO, _ZERO, _ZERO, _ZERO

    if "input_per_1m_usd" not in rates or "output_per_1m_usd" not in rates:
        return None
    in_rate = _parse_decimal_rate(rates.get("input_per_1m_usd"))
    out_rate = _parse_decimal_rate(rates.get("output_per_1m_usd"))
    if in_rate is None or out_rate is None:
        return None
    if in_rate == Decimal("0") and out_rate == Decimal("0"):
        # Zero rates without explicit "free": true are treated as unavailable (typo guard).
        return None

    if "thinking_per_1m_usd" in rates and rates.get("thinking_per_1m_usd") is not None:
        think_rate = _parse_decimal_rate(rates.get("thinking_per_1m_usd"))
        if think_rate is None:
            return None
    else:
        think_rate = out_rate

    if "cache_read_per_1m_usd" in rates and rates.get("cache_read_per_1m_usd") is not None:
        cache_rate = _parse_decimal_rate(rates.get("cache_read_per_1m_usd"))
        if cache_rate is None:
            return None
    else:
        # Safe conservative default when cache_read_per_1m_usd is absent.
        cache_rate = in_rate

    return False, in_rate, out_rate, think_rate, cache_rate


def estimate_reservation_envelope_decimal(
    *,
    settings: Settings,
    provider: str,
    model: str,
    reserved_tokens: int | None = None,
    max_attempts: int = 1,
) -> tuple[Decimal | None, CostStatus, int]:
    """Return (reserved_usd_Decimal_or_None, cost_status, effective_tokens) with Decimal math."""
    base_tokens = (
        int(reserved_tokens)
        if reserved_tokens is not None
        else int(settings.AI_DEFAULT_RESERVATION_TOKENS)
    )
    effective_tokens = max(0, base_tokens) * max(1, int(max_attempts))
    norm_provider = provider.strip().lower()
    parsed = _resolve_rates(lookup_model_pricing(settings, provider=norm_provider, model=model))
    if parsed is not None:
        is_free, in_rate, out_rate, think_rate, cache_rate = parsed
        if is_free:
            return _ZERO, ("local_free" if norm_provider == "ollama" else "known"), effective_tokens
        max_rate = max(in_rate, out_rate, think_rate, cache_rate)
        envelope = _quantize_usd((Decimal(effective_tokens) / _ONE_MILLION) * max_rate)
        return envelope, "estimated", effective_tokens
    if norm_provider == "ollama":
        return _ZERO, "local_free", effective_tokens
    return None, "unavailable", effective_tokens


def estimate_reservation_envelope(
    *,
    settings: Settings,
    provider: str,
    model: str,
    reserved_tokens: int | None = None,
    max_attempts: int = 1,
) -> tuple[float | None, CostStatus, int]:
    """Return (reserved_usd_or_None, cost_status, reserved_tokens) for atomic budget locking."""
    envelope, cost_status, eff_tokens = estimate_reservation_envelope_decimal(
        settings=settings,
        provider=provider,
        model=model,
        reserved_tokens=reserved_tokens,
        max_attempts=max_attempts,
    )
    return (float(envelope) if envelope is not None else None), cost_status, eff_tokens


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
    think_tok = max(0, int(usage.thinking_tokens))
    cache_tok = max(0, int(usage.cache_read_tokens))
    tot_tok = max(in_tok + out_tok + think_tok + cache_tok, int(usage.total_tokens))

    if usage.cost_status == "known" and usage.estimated_cost_usd is not None:
        known_dec = _parse_decimal_rate(usage.estimated_cost_usd)
        if known_dec is not None:
            return usage.model_copy(
                update={
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "thinking_tokens": think_tok,
                    "cache_read_tokens": cache_tok,
                    "total_tokens": tot_tok,
                    "cost_status": "known",
                    "estimated_cost_usd": float(_quantize_usd(known_dec)),
                }
            )

    parsed = _resolve_rates(lookup_model_pricing(settings, provider=norm_provider, model=model))
    if parsed is not None:
        is_free, in_rate, out_rate, think_rate, cache_rate = parsed
        if is_free:
            return usage.model_copy(
                update={
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "thinking_tokens": think_tok,
                    "cache_read_tokens": cache_tok,
                    "total_tokens": tot_tok,
                    "cost_status": "local_free" if norm_provider == "ollama" else "known",
                    "estimated_cost_usd": 0.0,
                }
            )
        computed = _quantize_usd(
            (
                Decimal(in_tok) * in_rate
                + Decimal(out_tok) * out_rate
                + Decimal(think_tok) * think_rate
                + Decimal(cache_tok) * cache_rate
            )
            / _ONE_MILLION
        )
        return usage.model_copy(
            update={
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "thinking_tokens": think_tok,
                "cache_read_tokens": cache_tok,
                "total_tokens": tot_tok,
                "cost_status": "estimated",
                "estimated_cost_usd": float(computed),
            }
        )

    if norm_provider == "ollama":
        return usage.model_copy(
            update={
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "thinking_tokens": think_tok,
                "cache_read_tokens": cache_tok,
                "total_tokens": tot_tok,
                "cost_status": "local_free",
                "estimated_cost_usd": 0.0,
            }
        )

    return usage.model_copy(
        update={
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "thinking_tokens": think_tok,
            "cache_read_tokens": cache_tok,
            "total_tokens": tot_tok,
            "cost_status": "unavailable",
            "estimated_cost_usd": None,
        }
    )
