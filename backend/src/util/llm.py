from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from dotenv import load_dotenv
from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, APITimeoutError

load_dotenv()

logger = logging.getLogger(__name__)
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
_cooldown_lock = threading.Lock()
_groq_cooldown_until = 0.0
_fallback_disabled = False


def create_chat_model() -> ChatOpenAI:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured.")

    return ChatOpenAI(
        model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        api_key=api_key,
        base_url=os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
        timeout=float(os.getenv("GROQ_TIMEOUT_SECONDS", "30")),
        # The provider wrapper owns retries/failover. SDK retries can honor long
        # Retry-After values and delay the configured Gemini fallback.
        max_retries=0,
    )


def create_fallback_chat_model() -> ChatOpenAI | None:
    """Create the optional Gemini fallback through its OpenAI-compatible API."""
    if os.getenv("LLM_FALLBACK_ENABLED", "true").strip().lower() in {
        "0", "false", "no", "off"
    }:
        return None

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    return ChatOpenAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        api_key=api_key,
        base_url=GEMINI_OPENAI_BASE_URL,
        timeout=float(os.getenv("GEMINI_TIMEOUT_SECONDS", "30")),
        max_retries=0,
    )


def _error_details(error: Exception) -> tuple[int | None, str | None]:
    status_code = getattr(error, "status_code", None)
    body = getattr(error, "body", None)
    if not isinstance(body, dict):
        response = getattr(error, "response", None)
        try:
            body = response.json() if response is not None else None
        except (AttributeError, ValueError):
            body = None

    if isinstance(body, dict):
        error_body = body.get("error", body)
        if isinstance(error_body, dict):
            code = error_body.get("code")
            if isinstance(code, str):
                return status_code, code
    return status_code, None


def _is_invalid_fallback_credentials(error: Exception) -> bool:
    """Detect a Gemini API key rejection without exposing the key or response."""
    if getattr(error, "status_code", None) != 400:
        return False
    body = getattr(error, "body", None)
    if not isinstance(body, dict):
        response = getattr(error, "response", None)
        try:
            body = response.json() if response is not None else None
        except (AttributeError, ValueError):
            body = None
    if not isinstance(body, dict):
        return False
    payload = body.get("error", body)
    if not isinstance(payload, dict):
        return False
    message = str(payload.get("message", "")).casefold()
    if "valid api key" in message or "api key not valid" in message:
        return True
    details = payload.get("details", [])
    return isinstance(details, list) and any(
        isinstance(item, dict)
        and item.get("reason") == "API_KEY_INVALID"
        for item in details
    )


def _is_fallback_disabled() -> bool:
    with _cooldown_lock:
        return _fallback_disabled


def _disable_fallback_after_auth_error() -> None:
    global _fallback_disabled, _groq_cooldown_until
    with _cooldown_lock:
        _fallback_disabled = True
        # Stop routing every request to a credential that Google rejected.
        # The primary provider can be tried again immediately.
        _groq_cooldown_until = 0.0
    logger.error(
        "Gemini fallback disabled because Google rejected its API key; "
        "check GEMINI_API_KEY and restart the backend after correcting it."
    )


def _invoke_fallback(fallback: Runnable, input: Any, config: RunnableConfig) -> Any:
    try:
        return fallback.invoke(input, config=config)
    except Exception as error:
        if _is_invalid_fallback_credentials(error):
            _disable_fallback_after_auth_error()
        raise


async def _ainvoke_fallback(
    fallback: Runnable, input: Any, config: RunnableConfig
) -> Any:
    try:
        return await fallback.ainvoke(input, config=config)
    except Exception as error:
        if _is_invalid_fallback_credentials(error):
            _disable_fallback_after_auth_error()
        raise


def _is_retryable_groq_failure(error: Exception) -> tuple[bool, bool, str]:
    """Return (eligible, quota_limited, safe_reason) for provider failures."""
    if isinstance(error, (APIConnectionError, APITimeoutError)):
        return True, False, "connection_or_timeout"

    status_code, error_code = _error_details(error)
    if status_code == 400 and error_code == "blocked_api_access":
        return True, True, "spend_limit"
    if status_code == 429:
        return True, True, "rate_limit"
    if status_code in {408, 498, 500, 502, 503, 504}:
        return True, False, "provider_unavailable"
    return False, False, "non_retryable_provider_error"


def _cooldown_seconds() -> float:
    try:
        return max(0.0, float(os.getenv("LLM_FALLBACK_COOLDOWN_SECONDS", "300")))
    except ValueError:
        logger.warning("Invalid LLM_FALLBACK_COOLDOWN_SECONDS; using 300 seconds")
        return 300.0


def _is_groq_in_cooldown() -> bool:
    with _cooldown_lock:
        return time.monotonic() < _groq_cooldown_until


def _start_groq_cooldown() -> None:
    global _groq_cooldown_until
    seconds = _cooldown_seconds()
    if seconds <= 0:
        return
    with _cooldown_lock:
        _groq_cooldown_until = time.monotonic() + seconds


def with_provider_fallback(
    primary: Runnable,
    fallback: Runnable | None,
    operation: str,
    fallback_on_schema_error: bool = False,
) -> Runnable:
    """Run Groq first, switching to Gemini only for transient/quota failures."""
    if fallback is None:
        return primary

    def invoke_with_fallback(input: Any, config: RunnableConfig) -> Any:
        if _is_groq_in_cooldown() and not _is_fallback_disabled():
            logger.warning(
                "LLM fallback | operation=%s | provider=gemini | reason=groq_cooldown",
                operation,
            )
            return _invoke_fallback(fallback, input, config)

        try:
            return primary.invoke(input, config=config)
        except Exception as error:
            eligible, quota_limited, reason = _is_retryable_groq_failure(error)
            status_code, _ = _error_details(error)
            schema_error = (
                status_code == 400 or isinstance(error, (TypeError, ValueError))
            )
            if not eligible and fallback_on_schema_error and schema_error:
                logger.warning(
                    "LLM fallback | operation=%s | provider=gemini | reason=schema_error | error=%s",
                    operation,
                    type(error).__name__,
                )
                if _is_fallback_disabled():
                    raise
                return _invoke_fallback(fallback, input, config)
            if not eligible:
                raise
            if quota_limited:
                _start_groq_cooldown()
            if _is_fallback_disabled():
                raise
            logger.warning(
                "LLM fallback | operation=%s | provider=gemini | reason=%s | error=%s",
                operation,
                reason,
                type(error).__name__,
            )
            return _invoke_fallback(fallback, input, config)

    async def ainvoke_with_fallback(input: Any, config: RunnableConfig) -> Any:
        if _is_groq_in_cooldown() and not _is_fallback_disabled():
            logger.warning(
                "LLM fallback | operation=%s | provider=gemini | reason=groq_cooldown",
                operation,
            )
            return await _ainvoke_fallback(fallback, input, config)

        try:
            return await primary.ainvoke(input, config=config)
        except Exception as error:
            eligible, quota_limited, reason = _is_retryable_groq_failure(error)
            status_code, _ = _error_details(error)
            schema_error = (
                status_code == 400 or isinstance(error, (TypeError, ValueError))
            )
            if not eligible and fallback_on_schema_error and schema_error:
                logger.warning(
                    "LLM fallback | operation=%s | provider=gemini | reason=schema_error | error=%s",
                    operation,
                    type(error).__name__,
                )
                if _is_fallback_disabled():
                    raise
                return await _ainvoke_fallback(fallback, input, config)
            if not eligible:
                raise
            if quota_limited:
                _start_groq_cooldown()
            if _is_fallback_disabled():
                raise
            logger.warning(
                "LLM fallback | operation=%s | provider=gemini | reason=%s | error=%s",
                operation,
                reason,
                type(error).__name__,
            )
            return await _ainvoke_fallback(fallback, input, config)

    return RunnableLambda(
        invoke_with_fallback,
        afunc=ainvoke_with_fallback,
        name=f"{operation}_provider_fallback",
    )
