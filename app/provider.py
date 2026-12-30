"""Bounded provider calls. No requests, credentials or resume text are cached."""

import asyncio
import hashlib
import json
import os
import time
from collections import OrderedDict, deque
from threading import Lock

import httpx

_cache = OrderedDict()
_recent = {}
_paused_until = {}
_last_timeout = {}
_lock = Lock()
TTL = 300
CAPACITY = 128
REQUEST_BUDGET = 6
COOLDOWN = 15
TRANSIENT = {429, 500, 502, 503, 504}


def cache_key(payload):
    """Hash the entire redacted context, model, candidate text and configuration."""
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
        if _paused_until.get(key, 0) > time.monotonic():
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
    async with httpx.AsyncClient(timeout=httpx.Timeout(5, connect=2)) as client:
        for attempt in range(2):
            if not reserve(api, model):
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
                if attempt or response.status_code not in TRANSIENT:
                    return response.raise_for_status().json()
                delay = retry_delay(response)
                if delay > 5:
                    response.raise_for_status()
                reason = f"HTTP {response.status_code}"
            usage.append(stage(f"Gemini retry after {reason}", "Retry"))
            await asyncio.sleep(delay)
