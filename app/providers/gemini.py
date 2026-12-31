"""Schema-constrained Gemini answers and opt-in skill review."""

import json
import os

import httpx

from app import prompts

from . import client
from .common import stage


async def review_skills(profile, usage):
    """Prioritize existing skill labels without sending a resume or contact details."""
    skills = profile["skills"]
    if not skills or not os.getenv("GEMINI_API_KEY"):
        return profile
    result = await structured(
        {"roles": profile["roles"], "skills": skills},
        prompts.SKILLS,
        {
            "priority": {
                "type": "ARRAY",
                "items": {"type": "STRING", "enum": skills},
                "maxItems": 4,
            }
        },
        "Role and skill review",
        usage,
    )
    if result is None:
        return profile
    labels = result.get("priority")
    if (
        isinstance(labels, list)
        and 1 <= len(labels) <= 4
        and all(isinstance(label, str) and label in skills for label in labels)
    ):
        return {**profile, "priority": list(dict.fromkeys(labels))}
    usage.append(stage("Unverified Gemini skills", "Local fallback"))
    return profile


async def structured(payload, instruction, properties, name, usage, *, max_tokens=512):
    api = os.getenv("GEMINI_API_KEY")
    if not api:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    config = {
        "responseMimeType": "application/json",
        "temperature": 0,
        "maxOutputTokens": max_tokens,
        "responseSchema": {
            "type": "OBJECT",
            "properties": properties,
            "required": list(properties),
        },
    }
    body = {
        "systemInstruction": {"parts": [{"text": instruction}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": json.dumps(
                            payload, ensure_ascii=False, separators=(",", ":")
                        )
                    }
                ],
            }
        ],
        "generationConfig": config,
    }
    try:
        data = await client.request(api, model, body, usage, stage, name)
        if data is None:
            return None
        meta = data["usageMetadata"]
        i = meta["promptTokenCount"]
        o = meta["totalTokenCount"] - i
        if not all(type(v) is int and v >= 0 for v in (i, o)):
            raise ValueError
        cost = (
            i * float(os.getenv("INPUT_USD_PER_MILLION", ".25"))
            + o * float(os.getenv("OUTPUT_USD_PER_MILLION", "1.50"))
        ) / 1e6
        usage.append(stage(name, model, i, o, cost))
        result = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
        if not isinstance(result, dict):
            raise TypeError
        return result
    except (TimeoutError, httpx.TimeoutException):
        usage.append(stage("Gemini timeout", "Local fallback"))
    except httpx.HTTPStatusError as error:
        usage.append(
            stage(f"Gemini HTTP {error.response.status_code}", "Local fallback")
        )
    except httpx.HTTPError:
        usage.append(stage("Gemini unavailable", "Local fallback"))
    except (ValueError, TypeError, KeyError, IndexError):
        usage.append(stage("Invalid Gemini response", "Local fallback"))
    return None
