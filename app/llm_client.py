"""Centralized Gemini API client wrapper for Datrix LLM modules."""

from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_APP_DIR = Path(__file__).resolve().parent
load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(_APP_DIR / ".env", override=False)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_MAX_RETRIES = 2
DEFAULT_RETRY_BASE_SECONDS = 0.4

_T = TypeVar("_T")
_CLIENT_LOCK = threading.Lock()
_CACHED_CLIENTS: dict[tuple[str, int], genai.Client] = {}


class LLMError(Exception):
    """Base domain exception for backend LLM failures without leaking credentials."""

    def __init__(self, detail: str, status_code: int = 502):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class LLMConfigurationError(LLMError):
    """Raised when GEMINI_API_KEY is missing or misconfigured."""

    def __init__(self, detail: str = "GEMINI_API_KEY is not configured on the backend."):
        super().__init__(detail, status_code=503)


class LLMAuthError(LLMError):
    """Raised when Gemini rejects the API key or permissions."""

    def __init__(self, detail: str = "Gemini API authentication failed. Verify GEMINI_API_KEY."):
        super().__init__(detail, status_code=502)


class LLMRateLimitError(LLMError):
    """Raised when Gemini free-tier quota or rate limits are exceeded."""

    def __init__(self, detail: str = "Gemini API rate limit or quota exceeded. Please try again shortly."):
        super().__init__(detail, status_code=429)


class LLMTimeoutError(LLMError):
    """Raised when a Gemini API request times out."""

    def __init__(self, detail: str = "Gemini API request timed out."):
        super().__init__(detail, status_code=504)


class LLMNetworkError(LLMError):
    """Raised on network or transport failures while contacting Gemini."""

    def __init__(self, detail: str = "Unable to reach the Gemini API due to a network error."):
        super().__init__(detail, status_code=503)


class LLMResponseError(LLMError):
    """Raised when Gemini returns an empty, blocked, or malformed response."""

    def __init__(self, detail: str = "Gemini returned an empty or malformed response."):
        super().__init__(detail, status_code=502)


_RETRYABLE_ERRORS = (LLMRateLimitError, LLMTimeoutError, LLMNetworkError)


def _retry_sleep(seconds: float) -> None:
    """Sleep helper isolated for deterministic retry unit tests."""
    time.sleep(seconds)


def _compute_retry_delay(attempt: int, base_seconds: float = DEFAULT_RETRY_BASE_SECONDS) -> float:
    return base_seconds * (2 ** attempt) + random.uniform(0.0, 0.15)


def _call_with_retry(
    operation: str,
    fn: Callable[[], _T],
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> _T:
    """Retry idempotent LLM calls on transient quota/timeout/network failures."""
    last_exc: Optional[LLMError] = None
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            mapped = _map_exception(exc)
            last_exc = mapped
            if not isinstance(mapped, _RETRYABLE_ERRORS) or attempt >= max_retries:
                raise mapped from exc
            delay = _compute_retry_delay(attempt)
            logger.warning(
                "Retrying Gemini %s after %s (attempt %d/%d, delay=%.2fs)",
                operation,
                type(mapped).__name__,
                attempt + 1,
                max_retries + 1,
                delay,
            )
            _retry_sleep(delay)
    assert last_exc is not None
    raise last_exc


def get_gemini_api_key() -> str:
    """Read GEMINI_API_KEY exclusively from backend environment variables."""
    load_dotenv(_PROJECT_ROOT / ".env", override=False)
    load_dotenv(_APP_DIR / ".env", override=False)
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    lower = key.lower()
    if not key or lower.startswith(("your_", "replace_", "<your", "changeme")):
        raise LLMConfigurationError(
            "Gemini API is not configured. Set a valid GEMINI_API_KEY in backend environment variables."
        )
    return key


def get_gemini_model() -> str:
    """Read GEMINI_MODEL from backend environment variables, defaulting cleanly."""
    load_dotenv(_PROJECT_ROOT / ".env", override=False)
    load_dotenv(_APP_DIR / ".env", override=False)
    model = (os.getenv("GEMINI_MODEL") or "").strip()
    return model or DEFAULT_GEMINI_MODEL


def _get_client(timeout_seconds: float = 30.0) -> genai.Client:
    """Return a cached thread-safe genai.Client keyed by API key and timeout."""
    api_key = get_gemini_api_key()
    timeout_ms = max(1000, int(timeout_seconds * 1000))
    cache_key = (api_key, timeout_ms)

    client = _CACHED_CLIENTS.get(cache_key)
    if client is not None:
        return client

    with _CLIENT_LOCK:
        client = _CACHED_CLIENTS.get(cache_key)
        if client is None:
            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )
            _CACHED_CLIENTS[cache_key] = client
        return client


def strip_markdown_fences(text: str) -> str:
    """Remove surrounding markdown code fences (e.g. ```sql / ```json) cleanly."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].lstrip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _extract_response_text(response: Any) -> str:
    """Extract text safely from a Gemini GenerateContentResponse or chunk."""
    if response is None:
        return ""
    try:
        text = getattr(response, "text", None)
        if isinstance(text, str) and text:
            return text
    except Exception:
        pass

    candidates = getattr(response, "candidates", None) or []
    parts_text: list[str] = []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            part_text = getattr(part, "text", None)
            if isinstance(part_text, str) and part_text:
                parts_text.append(part_text)
    return "".join(parts_text)


def _check_blocked_prompt(response: Any) -> None:
    feedback = getattr(response, "prompt_feedback", None)
    block_reason = getattr(feedback, "block_reason", None)
    if block_reason:
        raise LLMResponseError(
            f"Gemini blocked the prompt ({block_reason})."
        )
    candidates = getattr(response, "candidates", None) or []
    if candidates:
        finish_reason = str(getattr(candidates[0], "finish_reason", "") or "")
        if "SAFETY" in finish_reason.upper() or "PROHIBITED" in finish_reason.upper():
            raise LLMResponseError(
                f"Gemini response could not be completed ({finish_reason})."
            )


def _map_exception(exc: Exception) -> LLMError:
    """Map Google GenAI SDK / transport / timeout exceptions without leaking secrets."""
    if isinstance(exc, LLMError):
        return exc

    exc_type = type(exc).__name__.lower()
    raw_msg = str(exc) or ""
    lower_msg = raw_msg.lower()

    if isinstance(exc, genai_errors.APIError):
        code = int(getattr(exc, "code", 0) or 0)
        status_str = str(getattr(exc, "status", "") or "").upper()
        api_msg = str(getattr(exc, "message", "") or "").lower()

        if code == 429 or "RESOURCE_EXHAUSTED" in status_str or "quota" in api_msg or "rate limit" in api_msg:
            return LLMRateLimitError()
        if (
            code in (401, 403)
            or "UNAUTHENTICATED" in status_str
            or "PERMISSION_DENIED" in status_str
            or "api key" in api_msg
            or "api_key_invalid" in api_msg
        ):
            return LLMAuthError()
        if code in (408, 504) or "DEADLINE_EXCEEDED" in status_str:
            return LLMTimeoutError()
        if code in (502, 503) or "UNAVAILABLE" in status_str:
            return LLMNetworkError("Gemini API service is temporarily unavailable.")
        if code == 400 or "INVALID_ARGUMENT" in status_str:
            return LLMResponseError("Gemini rejected the request payload.")
        return LLMError(f"Gemini API error (status {code or 'unknown'}).", status_code=502)

    if isinstance(exc, TimeoutError) or "timeout" in exc_type or "timed out" in lower_msg:
        return LLMTimeoutError()

    if (
        isinstance(exc, (ConnectionError, OSError))
        or "connect" in exc_type
        or "transport" in exc_type
        or "dns" in lower_msg
        or "network" in lower_msg
    ):
        return LLMNetworkError()

    logger.error("Unexpected Gemini client failure: %s", type(exc).__name__)
    return LLMError("An unexpected error occurred while communicating with Gemini.", status_code=502)


def _build_config(
    *,
    system_prompt: Optional[str] = None,
    temperature: float = 0.0,
    max_output_tokens: int = 220,
    response_mime_type: Optional[str] = None,
) -> types.GenerateContentConfig:
    kwargs: dict[str, Any] = {
        "temperature": temperature,
        "max_output_tokens": max_output_tokens,
    }
    if system_prompt:
        kwargs["system_instruction"] = system_prompt
    if response_mime_type:
        kwargs["response_mime_type"] = response_mime_type
    return types.GenerateContentConfig(**kwargs)


def generate_text(
    prompt: str,
    *,
    system_prompt: Optional[str] = None,
    temperature: float = 0.0,
    max_output_tokens: int = 220,
    timeout_seconds: float = 30.0,
    model: Optional[str] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> str:
    """Generate a non-streaming text completion from Gemini."""
    client = _get_client(timeout_seconds=timeout_seconds)
    target_model = (model or "").strip() or get_gemini_model()
    config = _build_config(
        system_prompt=system_prompt,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )

    def _invoke() -> str:
        response = client.models.generate_content(
            model=target_model,
            contents=prompt,
            config=config,
        )
        _check_blocked_prompt(response)
        text = _extract_response_text(response).strip()
        if not text:
            raise LLMResponseError("Gemini returned an empty text response.")
        return text

    return _call_with_retry("generate_text", _invoke, max_retries=max_retries)


def generate_json(
    prompt: str,
    *,
    system_prompt: Optional[str] = None,
    temperature: float = 0.0,
    max_output_tokens: int = 160,
    timeout_seconds: float = 30.0,
    model: Optional[str] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> dict[str, Any]:
    """Generate a JSON object response from Gemini and validate its structure."""
    client = _get_client(timeout_seconds=timeout_seconds)
    target_model = (model or "").strip() or get_gemini_model()
    config = _build_config(
        system_prompt=system_prompt,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
    )

    def _invoke() -> dict[str, Any]:
        response = client.models.generate_content(
            model=target_model,
            contents=prompt,
            config=config,
        )
        _check_blocked_prompt(response)
        raw = strip_markdown_fences(_extract_response_text(response))
        if not raw:
            raise LLMResponseError("Gemini returned an empty JSON response.")

        candidate = raw
        if not candidate.startswith("{"):
            start = candidate.find("{")
            end = candidate.rfind("}")
            if start != -1 and end > start:
                candidate = candidate[start : end + 1]

        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise LLMResponseError("Gemini returned malformed JSON.") from exc

        if not isinstance(parsed, dict):
            raise LLMResponseError("Gemini JSON response must be an object.")
        return parsed

    return _call_with_retry("generate_json", _invoke, max_retries=max_retries)


def stream_text(
    prompt: str,
    *,
    system_prompt: Optional[str] = None,
    temperature: float = 0.0,
    max_output_tokens: int = 220,
    timeout_seconds: float = 45.0,
    model: Optional[str] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> Iterator[str]:
    """Stream text delta chunks from Gemini, retrying only before any token is emitted."""
    client = _get_client(timeout_seconds=timeout_seconds)
    target_model = (model or "").strip() or get_gemini_model()
    config = _build_config(
        system_prompt=system_prompt,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )

    for attempt in range(max_retries + 1):
        emitted_any = False
        try:
            stream = client.models.generate_content_stream(
                model=target_model,
                contents=prompt,
                config=config,
            )
            for chunk in stream:
                _check_blocked_prompt(chunk)
                token = _extract_response_text(chunk)
                if token:
                    emitted_any = True
                    yield token
            if not emitted_any:
                raise LLMResponseError("Gemini returned an empty streaming response.")
            return
        except Exception as exc:
            mapped = _map_exception(exc)
            if emitted_any or not isinstance(mapped, _RETRYABLE_ERRORS) or attempt >= max_retries:
                raise mapped from exc
            delay = _compute_retry_delay(attempt)
            logger.warning(
                "Retrying Gemini stream_text before first token after %s (attempt %d/%d, delay=%.2fs)",
                type(mapped).__name__,
                attempt + 1,
                max_retries + 1,
                delay,
            )
            _retry_sleep(delay)

