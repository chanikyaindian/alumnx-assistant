"""Same-origin chat API shared by local and scale workers."""

import asyncio
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import brain, jobs, provider
from .routing import intent
from .storage import SQLiteStore

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
routes = APIRouter()
for name in ["httpx", "httpcore", "mcp.client.streamable_http", "pypdf"]:
    logging.getLogger(name).disabled = True


@asynccontextmanager
async def local_lifespan(app):
    app.state.store = SQLiteStore(os.getenv("DATABASE_PATH", "data/alumnx.db"))
    app.state.evidence = brain.EVIDENCE
    await asyncio.to_thread(brain.EVIDENCE.semantic.scores, "Alumnx programs")
    yield


async def security(req: Request, call_next):
    owner = req.cookies.get("alumnx", "")
    fresh = not re.fullmatch("[a-f0-9]{64}", owner)
    if fresh:
        owner = secrets.token_hex(32)
    req.state.owner = owner
    if req.method not in ("GET", "HEAD") and req.headers.get("x-alumnx") != "1":
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "Use the chat interface."}, status_code=403)
    token = provider.transport.set(getattr(req.app.state, "gemini", None))
    try:
        res = await call_next(req)
    finally:
        provider.transport.reset(token)
    if fresh:
        res.set_cookie(
            "alumnx",
            owner,
            httponly=True,
            samesite="lax",
            secure=os.getenv("SECURE_COOKIE") == "1",
            max_age=31536000,
        )
    res.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        }
    )
    return res


def totals(stages):
    return {k: round(sum(s[k] for s in stages), 9) for k in ("input", "output", "cost")}


@routes.get("/api/health")
def health(req: Request):
    if not req.app.state.store.healthy():
        raise HTTPException(503, "Storage unavailable.")
    return {"ok": True}


@routes.get("/api/ready")
def ready(req: Request):
    health(req)
    index = req.app.state.evidence.semantic
    if not hasattr(index, "available"):
        return {"ok": True}
    if not index.available():
        raise HTTPException(503, "Check the vector index.")
    return {"ok": True, "index": index.name}


@routes.get("/api/state")
def state(req: Request):
    return {
        "chats": req.app.state.store.summary(req.state.owner),
        "gemini": bool(os.getenv("GEMINI_API_KEY")),
        "rag_provider": "OpenAI"
        if os.getenv("RAG_PROVIDER", "").lower() == "openai"
        else "Gemini",
        "portal": bool(os.getenv("ALUMNX_MCP_URL")),
    }


@routes.get("/api/admin")
def admin(req: Request):
    token = os.getenv("ADMIN_TOKEN")
    if not token or not secrets.compare_digest(
        req.headers.get("authorization", "").encode(), ("Bearer " + token).encode()
    ):
        raise HTTPException(403, "Operator access unavailable.")
    return req.app.state.store.summary(None)


@routes.get("/api/chat/{chat}")
def read(chat: str, req: Request):
    return req.app.state.store.history(req.state.owner, chat)


@routes.delete("/api/chat/{chat}")
def delete(chat: str, req: Request):
    req.app.state.store.delete(req.state.owner, chat)
    return {"ok": True}


class Rating(BaseModel):
    value: str | None = Field(default=None, max_length=16)


@routes.put("/api/feedback/{turn}")
def rate(turn: str, rating: Rating, req: Request):
    if rating.value is not None and rating.value not in brain.LABELS:
        raise HTTPException(422, "Invalid feedback.")
    if not req.app.state.store.rate(req.state.owner, turn, rating.value):
        raise HTTPException(404, "Reply unavailable.")
    return {"ok": True}


async def respond(
    q, previous, uploaded=None, *, review=False, evidence=None, saved_profile=None
):
    evidence = evidence or brain.EVIDENCE
    stages = [brain.stage("Context & routing")]
    profile = uploaded or next(
        (p["profile"] for p in reversed(previous) if p.get("profile")), saved_profile
    )
    mood = brain.sentiment(q, previous)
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
            stages.append(brain.stage("Résumé extraction"))
            if review:
                profile = await brain.review_skills(profile, stages)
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
                    brain.stage(
                        "Alumnx Jobs",
                        "MCP" if os.getenv("ALUMNX_MCP_URL") else "Disconnected",
                    ),
                    brain.stage("Match ranking"),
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
    elif hasattr(evidence, "answer"):
        response, rating = await evidence.answer(q, previous, stages)
        data.update(response)
        if rating:
            mood = rating
            evaluator = (
                "GPT-6 Luna"
                if os.getenv("RAG_PROVIDER", "").lower() == "openai"
                else "Gemini"
            )
            if response.get("answer_mode") == "Cache":
                evaluator += " (cached)"
    else:
        selection = await asyncio.to_thread(
            evidence.select, q, previous, brain.topic_hint
        )
        data["subject"] = selection.subject
        keys = list(selection.keys)
        stages.append(brain.stage("BM25 retrieval & evidence checks"))
        if selection.semantic:
            stages.append(brain.stage("Semantic retrieval", evidence.semantic.label))
        candidates = []
        if selection.direct_answer:
            stages.append(brain.stage("Reviewed answer"))
        elif keys and os.getenv("GEMINI_API_KEY"):
            candidates = await asyncio.to_thread(evidence.shortlist, q, keys)
        elif not keys:
            candidates = list(selection.review)
        positions = ()
        result = (
            await brain.generate(q, previous, candidates, stages)
            if candidates
            else None
        )
        if result is not None:
            keys, mood, positions = result
            evaluator = (
                "Gemini (cached)" if stages[-1]["model"] == "Local cache" else "Gemini"
            )
        elif not selection.direct_answer:
            keys = keys[:1]
        if keys:
            data["subject"] = brain.subject_for(keys[0])
            docs = [brain.evidence_for(q, k) for k in keys]
            data.update(
                category=docs[0]["category"],
                topic=keys[0],
                answer=selection.direct_answer
                or brain.render_answer(docs, keys, positions),
                sources=[d["source"] for d in docs],
            )
        else:
            data.update(category="Unanswered", answer=brain.MISSING)
    if evaluator == "Local classifier":
        stages.append(brain.stage("Contextual sentiment", evaluator))
    data.update(sentiment=mood, evaluator=evaluator, usage=totals(stages))
    return data


@routes.post("/api/chat/{chat}")
async def send(chat: str, req: Request, ext: str = "", review: bool = False):
    owner = req.state.owner
    if not re.fullmatch("[a-f0-9]{32}", chat):
        raise HTTPException(400, "Invalid chat.")
    store = req.app.state.store
    if not await store.allow(owner, req.client.host if req.client else ""):
        raise HTTPException(429, "Too many requests. Please wait a minute.")
    raw = bytearray()
    async for chunk in req.stream():
        if len(raw) + len(chunk) > (5 * 1024**2 if ext else 6000):
            raise HTTPException(413, "File or message too large.")
        raw.extend(chunk)
    profile = None
    if ext:
        try:
            profile = await asyncio.to_thread(jobs.analyze, bytes(raw), ext.lower())
        except Exception:  # noqa: BLE001 - normalize untrusted file parser errors
            raise HTTPException(
                422,
                "Use a readable, text-based PDF, DOC or DOCX résumé up to 5 MB and 12 PDF pages.",
            ) from None
        q = "Match my résumé to jobs"
    else:
        q = raw.decode("utf8", "replace").replace("\x00", "").strip()
        if not 1 <= len(q) <= 1200:
            raise HTTPException(422, "Enter a message up to 1,200 characters.")

    async def answer(previous, saved_profile):
        return await respond(
            q,
            previous,
            profile,
            review=review,
            evidence=req.app.state.evidence,
            saved_profile=saved_profile,
        )

    return await store.exchange(owner, chat, answer)


def create_app(lifespan):
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    api.middleware("http")(security)
    api.include_router(routes)
    api.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
    return api


app = create_app(local_lifespan)
