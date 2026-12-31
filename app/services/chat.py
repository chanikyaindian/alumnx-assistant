"""Route chat turns and account for all model and local stages."""

import os
import re

from app.config import use_openai
from app.providers.common import stage
from app.providers.gemini import review_skills

from . import jobs
from .routing import intent
from .sentiment import sentiment


def totals(stages):
    return {k: round(sum(s[k] for s in stages), 9) for k in ("input", "output", "cost")}


async def respond(
    q, previous, uploaded=None, *, evidence, review=False, saved_profile=None
):
    stages = [stage("Context & routing")]
    profile = uploaded or next(
        (p["profile"] for p in reversed(previous) if p.get("profile")), saved_profile
    )
    mood = sentiment(q, previous)
    evaluator = "Local classifier"
    route = ("resume", "") if uploaded else intent(q, previous, profile)
    data = {
        "question": q,
        "topic": "",
        "sources": [],
        "jobs": [],
        "profile": uploaded,
        "stages": stages,
    }
    if route:
        mode, query = route
        data["query"] = query
        data["category"] = "Résumé" if mode != "search" else "Job search"
        if uploaded:
            stages.append(stage("Résumé extraction"))
            if review:
                profile = await review_skills(profile, stages)
                data["profile"] = profile
        if mode == "profile" and profile:
            data["answer"] = "Here’s the profile from your last upload."
            data["profile"] = profile
        elif not query and not profile:
            data["answer"] = (
                "Attach a PDF or Word résumé for personalised matches, or tell me a role, like “Find Python developer jobs”."
            )
        else:
            data["jobs"], data["answer"] = await jobs.search(query, profile)
            stages.extend(
                [
                    stage(
                        "Alumnx Jobs",
                        "MCP" if os.getenv("ALUMNX_MCP_URL") else "Disconnected",
                    ),
                    stage("Match ranking"),
                ]
            )
            data["portal"] = True
    elif re.fullmatch(
        r"(?i)(hi|hello|hey|help|good (morning|evening|afternoon)|what can you do)[!.? ]*",
        q,
    ):
        data.update(
            category="General",
            answer="Hi! Ask me about Alumnx courses, career paths or alumni. You can also search for jobs by title or attach a résumé.",
        )
    elif re.fullmatch(
        r"(?i)(thanks?|thank you|great|perfect|awesome|ok|nice|very helpful|that was helpful)[!. ]*",
        q,
    ):
        data.update(
            category="General",
            answer="You’re welcome! I’m here if you have another question.",
        )
    else:
        response, rating = await evidence.answer(q, previous, stages)
        data.update(response)
        if rating:
            mood = rating
            evaluator = "GPT-6 Luna" if use_openai() else "Gemini"
            if response.get("answer_mode") == "Cache":
                evaluator += " (cached)"
    if evaluator == "Local classifier":
        stages.append(stage("Contextual sentiment", evaluator))
    data.update(sentiment=mood, evaluator=evaluator, usage=totals(stages))
    return data
