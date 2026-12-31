import asyncio
import json
import os
from contextlib import nullcontext

import httpx

from app.config import development

from .client import reserve, transport
from .common import stage


async def luna_answer(payload, instruction, properties, name, usage):
    """Use the same evidence contract as Gemini, with OpenAI Responses."""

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
            if development() and not reserve(api, model):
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
