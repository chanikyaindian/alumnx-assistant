"""Bounded provider calls. Cache only standalone answers under digests, never raw requests or credentials."""

import asyncio
import hashlib
import json
import os
import time
from collections import OrderedDict, deque
from contextlib import nullcontext
from contextvars import ContextVar
from threading import Lock

import httpx

_cache = OrderedDict()
_recent = {}
_paused_until = {}
_last_timeout = {}
_lock = Lock()
TTL = 300
CAPACITY = 128
REQUEST_BUDGET = 18
transport = ContextVar("gemini_transport", default=None)
COOLDOWN = 15
TRANSIENT = {429, 500, 502, 503, 504}


def cache_key(payload):
    """Hash request identity, model, candidate text and configuration."""
    data = json.dumps(
        [os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL"), payload],
        ensure_ascii=False,
    )
    return hashlib.sha256(data.encode()).digest()


def lookup(key):
    with _lock:
        item = _cache.get(key)
        if item and item[0] > time.monotonic():
            _cache.move_to_end(key)
            return item[1]
        _cache.pop(key, None)


def remember(key, value):
    with _lock:
        _cache[key] = (time.monotonic() + TTL, value)
        _cache.move_to_end(key)
        if len(_cache) > CAPACITY:
            _cache.popitem(last=False)


def reserve(api, model):
    """A per-process rolling window. Other processes may share the same quota."""
    key = hashlib.sha256((api + model).encode()).digest()
    with _lock:
        now = time.monotonic()
        requests = _recent.setdefault(key, deque())
        while requests and requests[0] <= now - 60:
            requests.popleft()
        if len(requests) >= 15:
            return False
        requests.append(now)
        return True


def retry_delay(response):
    value = response.headers.get("Retry-After")
    if value is None:
        return 5 if response.status_code == 429 else 1
    try:
        return max(1, float(value))
    except ValueError:
        # Do not guess when a provider uses an absolute retry date.
        return float("inf")


async def request(api, model, body, usage, stage, operation):
    key = (hashlib.sha256((api + model).encode()).digest(), operation)
    with _lock:
        if (
            max(_paused_until.get(key, 0), _paused_until.get(key[0], 0))
            > time.monotonic()
        ):
            usage.append(stage("Gemini temporarily unavailable", "Local fallback"))
            return None
        _paused_until.pop(key, None)
    try:
        async with asyncio.timeout(REQUEST_BUDGET):
            result = await _send(api, model, body, usage, stage)
        with _lock:
            _last_timeout.pop(key, None)
        return result
    except (TimeoutError, httpx.TransportError, httpx.HTTPStatusError) as error:
        delay = COOLDOWN
        if isinstance(error, httpx.HTTPStatusError):
            if error.response.status_code not in TRANSIENT:
                raise
            delay = max(delay, min(60, retry_delay(error.response)))
            if error.response.status_code == 429:
                # Share provider backoff across evidence and skill calls, including
                # other workers. Respect longer explicit delays.
                seconds = retry_delay(error.response)
                delay = max(60, seconds) if seconds != float("inf") else 60
                with _lock:
                    _paused_until[key[0]] = time.monotonic() + delay
                if os.getenv("ALUMNX_ENV", "development").lower() != "production" and (
                    dsn := os.getenv("ALUMNX_POSTGRES_DSN")
                ):
                    from .postgres import reserve_gemini

                    await asyncio.to_thread(reserve_gemini, dsn, pause_seconds=delay)
                raise
        # One slow answer should not suppress a subsequent healthy call.
        # Keep skill review independent of evidence selection.
        with _lock:
            now = time.monotonic()
            if isinstance(error, (TimeoutError, httpx.TimeoutException)):
                previous = _last_timeout.get(key)
                _last_timeout[key] = now
                if previous is None or now - previous > 60:
                    raise
            _last_timeout.pop(key, None)
            _paused_until[key] = max(_paused_until.get(key, 0), now + delay)
        raise


async def _send(api, model, body, usage, stage):
    # A failed read might already have been billed. Retry only explicit
    # temporary HTTP errors and connection failures, once, within one deadline.
    shared = transport.get()
    async with (
        nullcontext(shared)
        if shared
        else httpx.AsyncClient(timeout=httpx.Timeout(17, connect=3))
    ) as client:
        for attempt in range(2):
            dsn = os.getenv("ALUMNX_POSTGRES_DSN")
            if os.getenv("ALUMNX_ENV", "development").lower() == "production":
                allowed = True
            elif dsn:
                from .postgres import reserve_gemini

                allowed = await asyncio.to_thread(reserve_gemini, dsn)
            else:
                allowed = reserve(api, model)
            if not allowed:
                usage.append(stage("Gemini request limit", "Local fallback"))
                return None
            try:
                response = await client.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    + model
                    + ":generateContent",
                    headers={"x-goog-api-key": api},
                    json=body,
                )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if attempt:
                    raise
                reason = "connection"
                delay = 1
            else:
                if (
                    response.status_code == 429
                    and "Retry-After" not in response.headers
                ):
                    response.raise_for_status()
                if attempt or response.status_code not in TRANSIENT:
                    return response.raise_for_status().json()
                delay = retry_delay(response)
                if delay > 5:
                    response.raise_for_status()
                reason = f"HTTP {response.status_code}"
            usage.append(stage(f"Gemini retry after {reason}", "Retry"))
            await asyncio.sleep(delay)


async def luna_answer(payload, instruction, properties, name, usage):
    """Use the same evidence contract as Gemini, with OpenAI Responses."""
    from .brain import stage

    def convert(spec):
        converted = dict(spec)
        converted["type"] = spec["type"].lower()
        if "items" in spec:
            converted["items"] = convert(spec["items"])
        return converted

    api = os.environ["OPENAI_API_KEY"]
    model = "gpt-6-luna"
    schema = {
        "type": "object",
        "properties": {k: convert(v) for k, v in properties.items()},
        "required": list(properties),
        "additionalProperties": False,
    }
    body = {
        "model": model,
        "store": False,
        "instructions": instruction,
        "input": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        "reasoning": {"effort": "none"},
        "text": {
            "format": {
                "type": "json_schema",
                "name": "pdf_answer",
                "strict": True,
                "schema": schema,
            }
        },
        "max_output_tokens": 512,
    }
    shared = transport.get()
    try:
        async with (
            asyncio.timeout(18),
            nullcontext(shared) if shared else httpx.AsyncClient() as client,
        ):
            if os.getenv(
                "ALUMNX_ENV", "development"
            ).lower() != "production" and not reserve(api, model):
                usage.append(stage("OpenAI request limit", "Local fallback"))
                return None
            response = await client.post(
                "https://api.openai.com/v1/responses",
                headers={"Authorization": "Bearer " + api},
                json=body,
                timeout=17,
            )
            data = response.raise_for_status().json()
        meta = data["usage"]
        i, o = meta["input_tokens"], meta["output_tokens"]
        cached = meta.get("input_tokens_details", {}).get("cached_tokens", 0)
        cost = ((i - cached) * 0.10 + cached * 0.01 + o * 0.50) / 1e6
        usage.append(stage(name, model, i, o, cost))
        if data["status"] != "completed":
            raise ValueError
        return json.loads(
            next(
                p["text"]
                for item in data["output"]
                if item["type"] == "message"
                for p in item["content"]
                if p["type"] == "output_text"
            )
        )
    except httpx.HTTPStatusError as error:
        usage.append(
            stage(f"OpenAI HTTP {error.response.status_code}", "Local fallback")
        )
    except (
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        TypeError,
        KeyError,
        StopIteration,
    ):
        usage.append(stage("OpenAI unavailable or invalid response", "Local fallback"))
    return None
