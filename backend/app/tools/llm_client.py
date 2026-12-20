import asyncio
import hashlib
import json
import logging
import re
import threading
import time
import weakref
from typing import Dict, Any, List, Optional, Tuple
import httpx
from app.config.config import settings

logger = logging.getLogger("datalens.llm_client")

# Token-cost & rate-limit guards (laptop-safe, bounded in-memory)
_LLM_CACHE_LOCK = threading.Lock()
_LLM_CACHE: Dict[str, Tuple[float, str, str, str]] = {}
_LLM_CACHE_MAX = 256
_LLM_CACHE_TTL_SEC = 1800.0
_PROVIDER_COOLDOWN_UNTIL: Dict[str, float] = {}


def _cache_key(
    messages: List[Dict[str, str]],
    temperature: float,
    response_format: Optional[Dict[str, str]],
    preferred_provider: Optional[str],
) -> str:
    raw = json.dumps(
        {
            "m": messages,
            "t": round(float(temperature), 2),
            "rf": response_format,
            "p": (preferred_provider or "auto").strip().lower(),
        },
        sort_keys=True,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _cache_get(key: str) -> Optional[Tuple[str, str, str]]:
    now = time.monotonic()
    with _LLM_CACHE_LOCK:
        entry = _LLM_CACHE.get(key)
        if not entry:
            return None
        expires_at, content, provider_id, model_name = entry
        if expires_at < now:
            _LLM_CACHE.pop(key, None)
            return None
        return content, provider_id, model_name


def _cache_set(key: str, content: str, provider_id: str, model_name: str) -> None:
    if not content:
        return
    now = time.monotonic()
    with _LLM_CACHE_LOCK:
        if len(_LLM_CACHE) >= _LLM_CACHE_MAX:
            expired = [k for k, v in _LLM_CACHE.items() if v[0] < now]
            for k in expired:
                _LLM_CACHE.pop(k, None)
            if len(_LLM_CACHE) >= _LLM_CACHE_MAX:
                oldest_key = next(iter(_LLM_CACHE))
                _LLM_CACHE.pop(oldest_key, None)
        _LLM_CACHE[key] = (now + _LLM_CACHE_TTL_SEC, content, provider_id, model_name)


def _is_provider_cooling_down(provider_id: str) -> bool:
    with _LLM_CACHE_LOCK:
        until = _PROVIDER_COOLDOWN_UNTIL.get(provider_id.lower(), 0.0)
        return time.monotonic() < until


def _record_provider_error(provider_id: str, exc: Exception) -> None:
    msg = str(exc)
    if "429" in msg or "Too Many Requests" in msg or "rate" in msg.lower():
        cooldown = 120.0
    elif "CERTIFICATE_VERIFY_FAILED" in msg or "ConnectError" in type(exc).__name__:
        cooldown = 60.0
    else:
        return
    with _LLM_CACHE_LOCK:
        _PROVIDER_COOLDOWN_UNTIL[provider_id.lower()] = time.monotonic() + cooldown


def clear_llm_cache_and_cooldowns() -> None:
    with _LLM_CACHE_LOCK:
        _LLM_CACHE.clear()
        _PROVIDER_COOLDOWN_UNTIL.clear()

# Preserve originals so monkeypatched tests cleanly bypass persistent pools
_ORIG_ASYNC_CLIENT = httpx.AsyncClient
_ORIG_SYNC_CLIENT = httpx.Client

_ASYNC_POOL_BY_LOOP: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = weakref.WeakKeyDictionary()
_SYNC_POOL_LOCK = threading.Lock()
_SYNC_POOL: Optional[httpx.Client] = None
_HTTP_LIMITS = httpx.Limits(max_connections=200, max_keepalive_connections=50, keepalive_expiry=60.0)


def _get_pooled_sync_client(timeout: float) -> Optional[httpx.Client]:
    if httpx.Client is not _ORIG_SYNC_CLIENT:
        return None
    global _SYNC_POOL
    with _SYNC_POOL_LOCK:
        if _SYNC_POOL is None or _SYNC_POOL.is_closed:
            _SYNC_POOL = _ORIG_SYNC_CLIENT(limits=_HTTP_LIMITS, timeout=timeout)
        return _SYNC_POOL


async def _post_json_async(url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    if httpx.AsyncClient is not _ORIG_ASYNC_CLIENT:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            return response.json()

    loop = asyncio.get_running_loop()
    client = _ASYNC_POOL_BY_LOOP.get(loop)
    if client is None or client.is_closed:
        client = _ORIG_ASYNC_CLIENT(limits=_HTTP_LIMITS, timeout=timeout)
        _ASYNC_POOL_BY_LOOP[loop] = client

    response = await client.post(url, headers=headers, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _post_json_sync(url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    pooled = _get_pooled_sync_client(timeout)
    if pooled is not None:
        response = pooled.post(url, headers=headers, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()

    with httpx.Client(timeout=timeout) as client:
        response = client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        return response.json()


def is_llm_available() -> bool:
    """Returns True if any supported LLM API key (Mistral, Groq, Grok, or Gemini) is configured."""
    return bool(
        (settings.MISTRAL_API_KEY and settings.MISTRAL_API_KEY.strip())
        or (settings.GROQ_API_KEY and settings.GROQ_API_KEY.strip())
        or (settings.GROK_API_KEY and settings.GROK_API_KEY.strip())
        or (settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.strip())
    )


def get_active_provider_name() -> str:
    """Returns the primary active LLM provider name."""
    if settings.GROQ_API_KEY and settings.GROQ_API_KEY.strip():
        return "Groq"
    elif settings.MISTRAL_API_KEY and settings.MISTRAL_API_KEY.strip():
        return "Mistral AI"
    elif settings.GROK_API_KEY and settings.GROK_API_KEY.strip():
        return "xAI Grok"
    elif settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.strip():
        return "Google Gemini"
    return "None (Deterministic Fallback)"


def list_llm_providers() -> List[Dict[str, Any]]:
    """Returns safe provider/model catalog with availability status (never exposes keys)."""
    has_mistral = bool((settings.MISTRAL_API_KEY or "").strip())
    has_groq = bool((settings.GROQ_API_KEY or "").strip())
    has_grok = bool((settings.GROK_API_KEY or "").strip())
    has_gemini = bool((settings.GEMINI_API_KEY or "").strip())
    gemini_models = [m.strip() for m in (settings.GEMINI_MODELS or "").split(",") if m.strip()]

    providers: List[Dict[str, Any]] = [
        {
            "id": "auto",
            "name": "Auto (Smart Fallback)",
            "provider": "auto",
            "model": "Mistral → Groq → Grok → Gemini",
            "configured": any([has_mistral, has_groq, has_grok, has_gemini]),
            "badge": "Recommended",
        },
        {
            "id": "mistral",
            "name": "Mistral Small",
            "provider": "mistral",
            "model": settings.MISTRAL_MODEL,
            "configured": has_mistral,
            "badge": "Primary",
        },
        {
            "id": "groq",
            "name": "Groq Llama / OSS",
            "provider": "groq",
            "model": settings.GROQ_MODEL,
            "configured": has_groq,
            "badge": "Ultra-Fast",
        },
        {
            "id": "grok",
            "name": "xAI Grok 2",
            "provider": "grok",
            "model": settings.GROK_MODEL,
            "configured": has_grok,
            "badge": "Reasoning",
        },
    ]

    for idx, gm in enumerate(gemini_models):
        pretty = gm.replace("-", " ").title()
        providers.append({
            "id": gm,
            "name": pretty,
            "provider": "gemini",
            "model": gm,
            "configured": has_gemini,
            "badge": "Google AI" if idx == 0 else "Lite",
        })
    return providers


def _prepare_payload(
    messages: List[Dict[str, str]],
    model: str,
    temperature: float = 0.0,
    response_format: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if response_format:
        payload["response_format"] = response_format
    return payload


def clean_llm_output(content: str) -> str:
    """Strips markdown code fences like ```json ... ``` from LLM output if present."""
    if not content:
        return ""
    text = content.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text


async def call_llm_async(
    messages: List[Dict[str, str]],
    temperature: float = 0.0,
    response_format: Optional[Dict[str, str]] = None,
    timeout: float = 30.0,
    preferred_provider: Optional[str] = None,
) -> str:
    """
    Executes an async LLM request over persistent pooled HTTP connections with graceful fallback:
    1. Mistral AI -> 2. GroqCloud -> 3. xAI Grok -> 4. Google Gemini fallback models.
    When preferred_provider='gemini' is set, tries Gemini first before falling back.
    """
    mistral_key = (settings.MISTRAL_API_KEY or "").strip()
    groq_key = (settings.GROQ_API_KEY or "").strip()
    grok_key = (settings.GROK_API_KEY or "").strip()
    gemini_key = (settings.GEMINI_API_KEY or "").strip()
    gemini_models = [m.strip() for m in (settings.GEMINI_MODELS or "").split(",") if m.strip()]

    errors: List[str] = []
    pref = (preferred_provider or "auto").strip().lower()
    use_cache = float(temperature) <= 0.3
    ckey = _cache_key(messages, temperature, response_format, pref) if use_cache else ""
    if use_cache:
        cached = _cache_get(ckey)
        if cached is not None:
            return cached[0]

    if pref.startswith("gemini") and gemini_key and gemini_models and not _is_provider_cooling_down("gemini"):
        headers = {"Authorization": f"Bearer {gemini_key}", "Content-Type": "application/json"}
        url = f"{settings.GEMINI_API_BASE_URL.rstrip('/')}/chat/completions"
        for gemini_model in gemini_models:
            try:
                payload = _prepare_payload(messages, gemini_model, temperature, response_format)
                data = await _post_json_async(url, headers, payload, timeout)
                content = data["choices"][0]["message"]["content"]
                if content:
                    cleaned = clean_llm_output(content)
                    if use_cache:
                        _cache_set(ckey, cleaned, "gemini", gemini_model)
                    return cleaned
            except Exception as e:
                _record_provider_error("gemini", e)
                logger.warning(f"[LLM Client] Preferred Gemini ({gemini_model}) failed: {e}. Trying next...")
                errors.append(f"Gemini({gemini_model}): {e}")

    if mistral_key and not _is_provider_cooling_down("mistral"):
        try:
            headers = {"Authorization": f"Bearer {mistral_key}", "Content-Type": "application/json"}
            payload = _prepare_payload(messages, settings.MISTRAL_MODEL, temperature, response_format)
            url = f"{settings.MISTRAL_API_BASE_URL.rstrip('/')}/chat/completions"
            data = await _post_json_async(url, headers, payload, timeout)
            content = data["choices"][0]["message"]["content"]
            if content:
                cleaned = clean_llm_output(content)
                if use_cache:
                    _cache_set(ckey, cleaned, "mistral", settings.MISTRAL_MODEL)
                return cleaned
        except Exception as e:
            _record_provider_error("mistral", e)
            logger.warning(f"[LLM Client] Mistral API call failed: {e}. Checking fallback providers...")
            errors.append(f"Mistral: {e}")

    if groq_key and not _is_provider_cooling_down("groq"):
        try:
            headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
            payload = _prepare_payload(messages, settings.GROQ_MODEL, temperature, response_format)
            url = f"{settings.GROQ_API_BASE_URL.rstrip('/')}/chat/completions"
            data = await _post_json_async(url, headers, payload, timeout)
            content = data["choices"][0]["message"]["content"]
            if content:
                cleaned = clean_llm_output(content)
                if use_cache:
                    _cache_set(ckey, cleaned, "groq", settings.GROQ_MODEL)
                return cleaned
        except Exception as e:
            _record_provider_error("groq", e)
            logger.warning(f"[LLM Client] Groq API call failed: {e}. Checking next provider...")
            errors.append(f"Groq: {e}")

    if grok_key and not _is_provider_cooling_down("grok"):
        try:
            headers = {"Authorization": f"Bearer {grok_key}", "Content-Type": "application/json"}
            payload = _prepare_payload(messages, settings.GROK_MODEL, temperature, response_format)
            url = f"{settings.GROK_API_BASE_URL.rstrip('/')}/chat/completions"
            data = await _post_json_async(url, headers, payload, timeout)
            content = data["choices"][0]["message"]["content"]
            if content:
                cleaned = clean_llm_output(content)
                if use_cache:
                    _cache_set(ckey, cleaned, "grok", settings.GROK_MODEL)
                return cleaned
        except Exception as e:
            _record_provider_error("grok", e)
            logger.error(f"[LLM Client] Grok API call failed: {e}")
            errors.append(f"Grok: {e}")

    if gemini_key and gemini_models and not _is_provider_cooling_down("gemini"):
        headers = {"Authorization": f"Bearer {gemini_key}", "Content-Type": "application/json"}
        url = f"{settings.GEMINI_API_BASE_URL.rstrip('/')}/chat/completions"
        for gemini_model in gemini_models:
            try:
                payload = _prepare_payload(messages, gemini_model, temperature, response_format)
                data = await _post_json_async(url, headers, payload, timeout)
                content = data["choices"][0]["message"]["content"]
                if content:
                    cleaned = clean_llm_output(content)
                    if use_cache:
                        _cache_set(ckey, cleaned, "gemini", gemini_model)
                    return cleaned
            except Exception as e:
                _record_provider_error("gemini", e)
                logger.warning(f"[LLM Client] Gemini ({gemini_model}) API call failed: {e}. Checking next fallback...")
                errors.append(f"Gemini({gemini_model}): {e}")

    if not mistral_key and not groq_key and not grok_key and not gemini_key:
        raise RuntimeError("No LLM API keys are configured (neither MISTRAL_API_KEY, GROQ_API_KEY, GROK_API_KEY, nor GEMINI_API_KEY).")

    raise RuntimeError(f"All configured LLM providers failed: {'; '.join(errors)}")


def call_llm_sync_with_meta(
    messages: List[Dict[str, str]],
    temperature: float = 0.0,
    response_format: Optional[Dict[str, str]] = None,
    timeout: float = 15.0,
    preferred_provider: Optional[str] = None,
) -> Tuple[str, str, str]:
    """
    Synchronous LLM call returning (content, provider_id, model_name).
    Supports routing directly to a user-selected provider/model or using the automatic fallback chain.
    """
    mistral_key = (settings.MISTRAL_API_KEY or "").strip()
    groq_key = (settings.GROQ_API_KEY or "").strip()
    grok_key = (settings.GROK_API_KEY or "").strip()
    gemini_key = (settings.GEMINI_API_KEY or "").strip()
    gemini_models = [m.strip() for m in (settings.GEMINI_MODELS or "").split(",") if m.strip()]

    pref = (preferred_provider or "auto").strip().lower()
    errors: List[str] = []
    use_cache = float(temperature) <= 0.3
    ckey = _cache_key(messages, temperature, response_format, pref) if use_cache else ""
    if use_cache:
        cached = _cache_get(ckey)
        if cached is not None:
            return cached

    def _try_mistral() -> Optional[Tuple[str, str, str]]:
        if not mistral_key:
            return None
        headers = {"Authorization": f"Bearer {mistral_key}", "Content-Type": "application/json"}
        payload = _prepare_payload(messages, settings.MISTRAL_MODEL, temperature, response_format)
        url = f"{settings.MISTRAL_API_BASE_URL.rstrip('/')}/chat/completions"
        data = _post_json_sync(url, headers, payload, timeout)
        content = data["choices"][0]["message"]["content"]
        return (clean_llm_output(content), "mistral", settings.MISTRAL_MODEL) if content else None

    def _try_groq() -> Optional[Tuple[str, str, str]]:
        if not groq_key:
            return None
        headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
        payload = _prepare_payload(messages, settings.GROQ_MODEL, temperature, response_format)
        url = f"{settings.GROQ_API_BASE_URL.rstrip('/')}/chat/completions"
        data = _post_json_sync(url, headers, payload, timeout)
        content = data["choices"][0]["message"]["content"]
        return (clean_llm_output(content), "groq", settings.GROQ_MODEL) if content else None

    def _try_grok() -> Optional[Tuple[str, str, str]]:
        if not grok_key:
            return None
        headers = {"Authorization": f"Bearer {grok_key}", "Content-Type": "application/json"}
        payload = _prepare_payload(messages, settings.GROK_MODEL, temperature, response_format)
        url = f"{settings.GROK_API_BASE_URL.rstrip('/')}/chat/completions"
        data = _post_json_sync(url, headers, payload, timeout)
        content = data["choices"][0]["message"]["content"]
        return (clean_llm_output(content), "grok", settings.GROK_MODEL) if content else None

    def _try_gemini(specific_model: Optional[str] = None) -> Optional[Tuple[str, str, str]]:
        if not gemini_key:
            return None
        targets = [specific_model] if specific_model else gemini_models
        headers = {"Authorization": f"Bearer {gemini_key}", "Content-Type": "application/json"}
        url = f"{settings.GEMINI_API_BASE_URL.rstrip('/')}/chat/completions"
        for gm in targets:
            if not gm:
                continue
            try:
                payload = _prepare_payload(messages, gm, temperature, response_format)
                data = _post_json_sync(url, headers, payload, timeout)
                content = data["choices"][0]["message"]["content"]
                if content:
                    return (clean_llm_output(content), "gemini", gm)
            except Exception as e:
                logger.warning(f"[LLM Client Sync] Gemini ({gm}) call failed: {e}")
                errors.append(f"Gemini({gm}): {e}")
        return None

    # Route directly if user picked a specific model/provider (falls back cleanly on rate-limit/error)
    if pref not in ("", "auto"):
        try:
            if pref == "mistral":
                res = _try_mistral()
                if res:
                    return res
            elif pref == "groq":
                res = _try_groq()
                if res:
                    return res
            elif pref == "grok":
                res = _try_grok()
                if res:
                    return res
            elif pref == "gemini" or pref.startswith("gemini"):
                res = _try_gemini(None if pref == "gemini" else pref)
                if res:
                    return res
        except Exception as e:
            logger.warning(f"[LLM Client Sync] Preferred provider '{pref}' failed: {e}. Falling back...")
            errors.append(f"{pref}: {e}")

    # Standard resilient fallback chain
    for label, fn in (("Mistral", _try_mistral), ("Groq", _try_groq), ("Grok", _try_grok)):
        pid = label.lower()
        if _is_provider_cooling_down(pid):
            continue
        try:
            res = fn()
            if res:
                if use_cache:
                    _cache_set(ckey, res[0], res[1], res[2])
                return res
        except Exception as e:
            _record_provider_error(pid, e)
            logger.warning(f"[LLM Client Sync] {label} call failed: {e}. Attempting fallback...")
            errors.append(f"{label}: {e}")

    if not _is_provider_cooling_down("gemini"):
        res_gem = _try_gemini()
        if res_gem:
            if use_cache:
                _cache_set(ckey, res_gem[0], res_gem[1], res_gem[2])
            return res_gem

    if not mistral_key and not groq_key and not grok_key and not gemini_key:
        raise RuntimeError("No LLM API keys are configured (neither MISTRAL_API_KEY, GROQ_API_KEY, GROK_API_KEY, nor GEMINI_API_KEY).")

    raise RuntimeError(f"All configured LLM providers failed: {'; '.join(errors)}")


def call_llm_sync(
    messages: List[Dict[str, str]],
    temperature: float = 0.0,
    response_format: Optional[Dict[str, str]] = None,
    timeout: float = 15.0,
) -> str:
    """Synchronous version using shared persistent HTTP keep-alive connection pool."""
    content, _, _ = call_llm_sync_with_meta(
        messages=messages,
        temperature=temperature,
        response_format=response_format,
        timeout=timeout,
        preferred_provider=None,
    )
    return content
