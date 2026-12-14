"""Bounded, observable extraction batches for property listing sources."""

from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from typing import Any, Callable

from src.util.timing import request_id_from_config

_provider_locks = {
    "groq": threading.BoundedSemaphore(1),
    "gemini": threading.BoundedSemaphore(1),
}
_pace_lock = threading.Lock()
_provider_next_slot = {"groq": 0.0, "gemini": 0.0}
_cooldown_lock = threading.Lock()
_groq_cooldown_until = 0.0


class _StructuredResponseError(ValueError):
    def __init__(self, reason: str, raw_response: Any = None):
        super().__init__(reason)
        self.raw_response = raw_response


def _float_setting(name: str, default: float, minimum: float = 0.0) -> float:
    try:
        return max(minimum, float(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def estimate_tokens(text: str) -> int:
    """Conservative token estimate used only for batching and telemetry."""
    return max(1, math.ceil(len(text.encode("utf-8")) / 3.5))


def _serialized_sources(sources: list[dict[str, Any]]) -> str:
    return json.dumps(sources, ensure_ascii=False, separators=(",", ":"))


def plan_extraction_batches(
    sources: list[dict[str, Any]],
    system_prompt: str,
    *,
    max_sources: int = 5,
    max_input_tokens: int = 6000,
    max_output_tokens: int = 4096,
    expected_output_tokens_per_source: int = 600,
) -> list[list[dict[str, Any]]]:
    """Greedily pack sources within input and expected structured-output budgets."""
    output_limited_sources = max(
        1, max_output_tokens // max(1, expected_output_tokens_per_source)
    )
    batch_limit = max(1, min(max_sources, output_limited_sources))
    prompt_tokens = estimate_tokens(system_prompt)
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    for source in sources:
        proposed = [*current, source]
        input_tokens = prompt_tokens + estimate_tokens(_serialized_sources(proposed))
        expected_output_tokens = len(proposed) * expected_output_tokens_per_source
        if current and (
            len(proposed) > batch_limit
            or input_tokens > max_input_tokens
            or expected_output_tokens > max_output_tokens
        ):
            batches.append(current)
            current = [source]
        else:
            current = proposed
    if current:
        batches.append(current)
    return batches


def _status_code(error: Exception) -> int | None:
    value = getattr(error, "status_code", None)
    if value is None:
        value = getattr(getattr(error, "response", None), "status_code", None)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _retry_after(error: Exception) -> float | None:
    candidates = [
        getattr(error, "headers", None),
        getattr(getattr(error, "response", None), "headers", None),
    ]
    for headers in candidates:
        if not headers:
            continue
        value = headers.get("retry-after") or headers.get("Retry-After")
        if value is None:
            continue
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            continue
    return None


def _is_truncated(error: Exception) -> bool:
    return type(error).__name__ == "LengthFinishReasonError"


def _response_usage(raw: Any) -> tuple[int | None, int | None, str | None]:
    if raw is None:
        return None, None, None
    usage = getattr(raw, "usage_metadata", None)
    if isinstance(usage, dict):
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
    else:
        input_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
    metadata = getattr(raw, "response_metadata", None)
    metadata = metadata if isinstance(metadata, dict) else {}
    token_usage = metadata.get("token_usage") or metadata.get("usage") or {}
    if isinstance(token_usage, dict):
        input_tokens = input_tokens or token_usage.get("prompt_tokens") or token_usage.get("input_tokens")
        output_tokens = output_tokens or token_usage.get("completion_tokens") or token_usage.get("output_tokens")
    finish_reason = metadata.get("finish_reason")
    if not finish_reason:
        additional = getattr(raw, "additional_kwargs", None)
        if isinstance(additional, dict):
            finish_reason = additional.get("finish_reason")
    try:
        input_tokens = int(input_tokens) if input_tokens is not None else None
    except (TypeError, ValueError):
        input_tokens = None
    try:
        output_tokens = int(output_tokens) if output_tokens is not None else None
    except (TypeError, ValueError):
        output_tokens = None
    return input_tokens, output_tokens, str(finish_reason).lower() if finish_reason else None


def _unpack_response(response: Any) -> tuple[list[Any], Any]:
    raw = None
    if isinstance(response, dict) and {"raw", "parsed", "parsing_error"}.issubset(response):
        raw = response.get("raw")
        _, _, finish_reason = _response_usage(raw)
        if finish_reason in {"length", "max_tokens", "max_output_tokens"}:
            raise _StructuredResponseError("structured_response_truncated", raw)
        if response.get("parsing_error") is not None:
            raise _StructuredResponseError("structured_response_parse_error", raw)
        parsed = response.get("parsed")
    else:
        parsed = response

    if hasattr(parsed, "listings"):
        listings = parsed.listings
    elif isinstance(parsed, dict):
        listings = parsed.get("listings", [])
    else:
        listings = []
    if not isinstance(listings, list):
        raise ValueError("structured_response_missing_listings")
    return listings, raw


def _current_groq_cooldown() -> bool:
    with _cooldown_lock:
        return time.monotonic() < _groq_cooldown_until


def _start_groq_cooldown(seconds: float) -> None:
    global _groq_cooldown_until
    with _cooldown_lock:
        _groq_cooldown_until = max(_groq_cooldown_until, time.monotonic() + seconds)


def reset_property_extraction_state() -> None:
    """Reset process-wide provider pacing state; exposed for deterministic tests."""
    global _groq_cooldown_until
    with _cooldown_lock:
        _groq_cooldown_until = 0.0
    with _pace_lock:
        _provider_next_slot.update({"groq": 0.0, "gemini": 0.0})


def _wait_for_provider_slot(provider: str, interval: float, sleep_fn: Callable[[float], None]) -> None:
    if interval <= 0:
        return
    now = time.monotonic()
    with _pace_lock:
        slot = max(now, _provider_next_slot[provider])
        _provider_next_slot[provider] = slot + interval
    if slot > now:
        sleep_fn(slot - now)


def _log_attempt(
    logger: logging.Logger,
    request_id: str,
    batch_id: str,
    provider: str,
    source_count: int,
    input_tokens_est: int,
    actual_input_tokens: int | None,
    output_tokens: int | None,
    latency_ms: float,
    status: str,
    reason: str | None,
) -> None:
    logger.info(
        "Property extraction batch | request=%s | batch=%s | sources=%s | provider=%s | input_tokens_est=%s | input_tokens_actual=%s | output_tokens_actual=%s | latency_ms=%.1f | status=%s | failure_reason=%s",
        request_id,
        batch_id,
        source_count,
        provider,
        input_tokens_est,
        actual_input_tokens if actual_input_tokens is not None else "unknown",
        output_tokens if output_tokens is not None else "unknown",
        latency_ms,
        status,
        reason or "none",
    )


def _invoke_provider(
    *,
    provider: str,
    runnable: Any,
    batch: list[dict[str, Any]],
    system_prompt: str,
    config: Any,
    batch_id: str,
    logger: logging.Logger,
    request_id: str,
    sleep_fn: Callable[[float], None],
    max_attempts: int,
    backoff_base_seconds: float,
    primary_min_interval_seconds: float,
    fallback_min_interval_seconds: float,
) -> tuple[str, list[Any], dict[str, int]]:
    if runnable is None:
        return "unavailable", [], {
            "calls": 0,
            "retries": 0,
            "input_tokens_actual": 0,
            "output_tokens_actual": 0,
            "output_token_batches": 0,
        }

    serialized = _serialized_sources(batch)
    input_tokens_est = estimate_tokens(system_prompt) + estimate_tokens(serialized)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": serialized},
    ]
    retries = 0
    counters = {
        "calls": 0,
        "retries": 0,
        "input_tokens_actual": 0,
        "output_tokens_actual": 0,
        "output_token_batches": 0,
    }
    for attempt in range(max_attempts):
        if provider == "groq" and _current_groq_cooldown():
            return "cooldown", [], counters
        started = time.perf_counter()
        try:
            semaphore = _provider_locks[provider]
            interval = (
                primary_min_interval_seconds
                if provider == "groq"
                else fallback_min_interval_seconds
            )
            with semaphore:
                _wait_for_provider_slot(provider, interval, sleep_fn)
                counters["calls"] += 1
                response = runnable.invoke(messages, config=config)
            listings, raw = _unpack_response(response)
            actual_input, output_tokens, finish_reason = _response_usage(raw)
            if finish_reason in {"length", "max_tokens", "max_output_tokens"}:
                raise RuntimeError("structured_response_truncated")
            _log_attempt(
                logger,
                request_id,
                batch_id,
                provider,
                len(batch),
                input_tokens_est,
                actual_input,
                output_tokens,
                (time.perf_counter() - started) * 1000,
                "ok",
                None,
            )
            counters["input_tokens_actual"] += actual_input or 0
            counters["output_tokens_actual"] += output_tokens or 0
            counters["output_token_batches"] += int(output_tokens is not None)
            return "ok", listings, counters
        except Exception as error:
            latency_ms = (time.perf_counter() - started) * 1000
            status = _status_code(error)
            error_name = type(error).__name__
            truncated = _is_truncated(error) or "truncated" in str(error).casefold()
            raw_response = getattr(error, "raw_response", None)
            actual_input, output_tokens, _ = _response_usage(raw_response)
            counters["input_tokens_actual"] += actual_input or 0
            counters["output_tokens_actual"] += output_tokens or 0
            counters["output_token_batches"] += int(output_tokens is not None)
            if status == 413 or truncated:
                reason = "payload_too_large" if status == 413 else "output_truncated"
                _log_attempt(
                    logger,
                    request_id,
                    batch_id,
                    provider,
                    len(batch),
                    input_tokens_est,
                    actual_input,
                    output_tokens,
                    latency_ms,
                    "split",
                    reason,
                )
                return "split", [], counters

            retryable = status == 429 or status in {408, 500, 502, 503, 504} or error_name in {
                "APIConnectionError",
                "APITimeoutError",
                "TimeoutError",
                "ConnectionError",
            }
            reason = f"http_{status}" if status else error_name
            _log_attempt(
                logger,
                request_id,
                batch_id,
                provider,
                len(batch),
                input_tokens_est,
                actual_input,
                output_tokens,
                latency_ms,
                "retry" if retryable and attempt + 1 < max_attempts else "error",
                reason,
            )
            if not retryable or attempt + 1 >= max_attempts:
                if provider == "groq" and status == 429:
                    _start_groq_cooldown(
                        _float_setting("GROQ_PROPERTY_EXTRACTION_COOLDOWN_SECONDS", 8.0)
                    )
                return "unavailable", [], counters

            retry_after = _retry_after(error)
            delay = max(backoff_base_seconds * (2**attempt), retry_after or 0.0)
            if delay > _float_setting("PROPERTY_EXTRACTION_MAX_BACKOFF_SECONDS", 30.0):
                if provider == "groq" and status == 429:
                    _start_groq_cooldown(delay)
                return "unavailable", [], counters
            retries += 1
            counters["retries"] = retries
            sleep_fn(delay)
    return "unavailable", [], counters


def _halve_source_text(source: dict[str, Any]) -> dict[str, Any] | None:
    text = source.get("page_text")
    if not isinstance(text, str) or len(text) < 300:
        return None
    shortened = dict(source)
    shortened["page_text"] = text[: max(250, len(text) // 2)]
    return shortened


def run_adaptive_property_extraction(
    *,
    sources: list[dict[str, Any]],
    primary: Any,
    fallback: Any,
    system_prompt: str,
    config: Any,
    logger: logging.Logger,
    max_sources_per_batch: int | None = None,
    max_input_tokens: int | None = None,
    max_output_tokens: int | None = None,
    expected_output_tokens_per_source: int | None = None,
    max_provider_attempts: int = 2,
    backoff_base_seconds: float | None = None,
    primary_min_interval_seconds: float | None = None,
    fallback_min_interval_seconds: float | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Extract in bounded batches, splitting only failed batches and keeping successes."""
    max_sources_per_batch = max_sources_per_batch or int(
        _float_setting("PROPERTY_EXTRACTION_MAX_BATCH_SOURCES", 5)
    )
    max_input_tokens = max_input_tokens or int(
        _float_setting("PROPERTY_EXTRACTION_MAX_INPUT_TOKENS", 6000)
    )
    max_output_tokens = max_output_tokens or int(
        _float_setting("PROPERTY_EXTRACTION_MAX_OUTPUT_TOKENS", 4096)
    )
    expected_output_tokens_per_source = expected_output_tokens_per_source or int(
        _float_setting("PROPERTY_EXTRACTION_EXPECTED_OUTPUT_TOKENS_PER_SOURCE", 600)
    )
    backoff_base_seconds = (
        _float_setting("PROPERTY_EXTRACTION_BACKOFF_BASE_SECONDS", 1.0)
        if backoff_base_seconds is None
        else backoff_base_seconds
    )
    primary_min_interval_seconds = (
        _float_setting("GROQ_PROPERTY_EXTRACTION_MIN_INTERVAL_SECONDS", 1.0)
        if primary_min_interval_seconds is None
        else primary_min_interval_seconds
    )
    fallback_min_interval_seconds = (
        _float_setting("GEMINI_PROPERTY_EXTRACTION_MIN_INTERVAL_SECONDS", 1.5)
        if fallback_min_interval_seconds is None
        else fallback_min_interval_seconds
    )
    planned = plan_extraction_batches(
        sources,
        system_prompt,
        max_sources=max_sources_per_batch,
        max_input_tokens=max_input_tokens,
        max_output_tokens=max_output_tokens,
        expected_output_tokens_per_source=expected_output_tokens_per_source,
    )
    request_id = request_id_from_config(config)
    queue: list[tuple[str, list[dict[str, Any]], bool]] = [
        (str(index + 1), batch, False) for index, batch in enumerate(planned)
    ]
    listings: list[Any] = []
    failed_batches = 0
    successful_batches = 0
    fallback_unavailable = False
    provider_calls = {"groq": 0, "gemini": 0}
    retries = 0
    actual_input_tokens_total = 0
    output_tokens_total = 0
    output_token_batches = 0

    logger.info(
        "Property extraction plan | request=%s | sources=%s | batches=%s | max_sources_per_batch=%s | input_token_budget=%s | output_token_limit=%s",
        request_id,
        len(sources),
        len(planned),
        max_sources_per_batch,
        max_input_tokens,
        max_output_tokens,
    )

    while queue:
        batch_id, batch, compacted = queue.pop(0)
        allowed_indices = {
            source.get("source_index")
            for source in batch
            if isinstance(source.get("source_index"), int)
        }
        status, batch_listings, counters = _invoke_provider(
            provider="groq",
            runnable=primary,
            batch=batch,
            system_prompt=system_prompt,
            config=config,
            batch_id=batch_id,
            logger=logger,
            request_id=request_id,
            sleep_fn=sleep_fn,
            max_attempts=max_provider_attempts,
            backoff_base_seconds=backoff_base_seconds,
            primary_min_interval_seconds=primary_min_interval_seconds,
            fallback_min_interval_seconds=fallback_min_interval_seconds,
        )
        provider_calls["groq"] += counters["calls"]
        retries += counters["retries"]
        actual_input_tokens_total += counters["input_tokens_actual"]
        output_tokens_total += counters["output_tokens_actual"]
        output_token_batches += counters["output_token_batches"]

        if status == "cooldown":
            status = "unavailable"
        if status == "unavailable" and fallback is not None and not fallback_unavailable:
            fallback_status, fallback_listings, fallback_counters = _invoke_provider(
                provider="gemini",
                runnable=fallback,
                batch=batch,
                system_prompt=system_prompt,
                config=config,
                batch_id=batch_id,
                logger=logger,
                request_id=request_id,
                sleep_fn=sleep_fn,
                max_attempts=max_provider_attempts,
                backoff_base_seconds=backoff_base_seconds,
                primary_min_interval_seconds=primary_min_interval_seconds,
                fallback_min_interval_seconds=fallback_min_interval_seconds,
            )
            provider_calls["gemini"] += fallback_counters["calls"]
            retries += fallback_counters["retries"]
            actual_input_tokens_total += fallback_counters["input_tokens_actual"]
            output_tokens_total += fallback_counters["output_tokens_actual"]
            output_token_batches += fallback_counters["output_token_batches"]
            status = fallback_status
            batch_listings = fallback_listings
            if status == "unavailable" or status == "cooldown":
                fallback_unavailable = True

        if status == "ok":
            valid_listings = [
                item
                for item in batch_listings
                if getattr(item, "source_index", None)
                in allowed_indices
                or (
                    isinstance(item, dict)
                    and item.get("source_index") in allowed_indices
                )
            ]
            listings.extend(valid_listings)
            successful_batches += 1
            continue

        if status == "split":
            if len(batch) > 1:
                middle = len(batch) // 2
                queue[0:0] = [
                    (f"{batch_id}.1", batch[:middle], compacted),
                    (f"{batch_id}.2", batch[middle:], compacted),
                ]
                continue
            if not compacted:
                shortened = _halve_source_text(batch[0])
                if shortened is not None:
                    queue.insert(0, (f"{batch_id}.compact", [shortened], True))
                    continue
        failed_batches += 1

    metrics = {
        "source_count": len(sources),
        "planned_batches": len(planned),
        "successful_batches": successful_batches,
        "failed_batches": failed_batches,
        "provider_calls": provider_calls,
        "retries": retries,
        "extracted_records": len(listings),
        "input_tokens_est_total": sum(
            estimate_tokens(system_prompt)
            + estimate_tokens(_serialized_sources(batch))
            for batch in planned
        ),
        "input_tokens_actual_total": actual_input_tokens_total or None,
        "output_tokens_actual": output_tokens_total if output_token_batches else None,
    }
    logger.info(
        "Property extraction summary | request=%s | sources=%s | planned_batches=%s | successful_batches=%s | failed_batches=%s | extracted_records=%s | provider_calls=%s | retries=%s | input_tokens_est=%s | input_tokens_actual=%s | output_tokens_actual=%s",
        request_id,
        metrics["source_count"],
        metrics["planned_batches"],
        metrics["successful_batches"],
        metrics["failed_batches"],
        metrics["extracted_records"],
        json.dumps(provider_calls, sort_keys=True),
        retries,
        metrics["input_tokens_est_total"],
        metrics["input_tokens_actual_total"] or "unknown",
        metrics["output_tokens_actual"] if metrics["output_tokens_actual"] is not None else "unknown",
    )
    return {"listings": listings, "metrics": metrics}
