"""Same-origin API and private, browser-scoped chat history."""

import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from collections import Counter, defaultdict, deque
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import brain, jobs
from .routing import intent

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DB = Path(os.getenv("DATABASE_PATH", "data/alumnx.db"))
DB.parent.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app):
    # Build the local index before accepting requests, off the event loop.
    await asyncio.to_thread(brain.EVIDENCE.semantic.scores, "Alumnx programs")
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
for name in ["httpx", "httpcore", "mcp.client.streamable_http", "pypdf"]:
    logging.getLogger(name).disabled = True


@contextmanager
def db():
    con = sqlite3.connect(DB, timeout=8)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with db() as con:
        con.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS turns(
          id TEXT PRIMARY KEY, owner TEXT NOT NULL, chat TEXT NOT NULL,
          created REAL NOT NULL, payload TEXT NOT NULL, feedback TEXT);
        CREATE INDEX IF NOT EXISTS by_owner ON turns(owner,chat,created);
        """)


init()
limits = defaultdict(deque)
locks = [asyncio.Lock() for _ in range(64)]


@app.middleware("http")
async def security(req: Request, call_next):
    owner = req.cookies.get("alumnx", "")
    fresh = not re.fullmatch("[a-f0-9]{64}", owner)
    if fresh:
        owner = secrets.token_hex(32)
    req.state.owner = owner
    if req.method not in ("GET", "HEAD") and req.headers.get("x-alumnx") != "1":
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "Use the chat interface."}, status_code=403)
    res = await call_next(req)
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


def history(owner, chat):
    with db() as con:
        data = con.execute(
            "SELECT * FROM turns WHERE owner=? AND chat=? ORDER BY created",
            (owner, chat),
        )
        return [
            dict(
                json.loads(r["payload"]),
                id=r["id"],
                created=r["created"],
                feedback=r["feedback"],
            )
            for r in data
        ]


def totals(stages):
    return {k: round(sum(s[k] for s in stages), 9) for k in ("input", "output", "cost")}


def summary(owner):
    with db() as con:
        rows = con.execute(
            "SELECT * FROM turns "
            + ("WHERE owner=? " if owner else "")
            + "ORDER BY created",
            (owner,) if owner else (),
        )
        chats = {}
        for r in rows:
            t = json.loads(r["payload"])
            ref = (
                r["chat"]
                if owner
                else hashlib.sha256((r["owner"] + r["chat"]).encode()).hexdigest()[:24]
            )
            group = chats.setdefault(
                ref,
                dict(
                    id=ref,
                    title=t["question"][:68] if owner else "Chat " + ref[:6],
                    count=0,
                    human=Counter(),
                    ai=Counter(),
                    categories=Counter(),
                    input=0,
                    output=0,
                    cost=0,
                    models=Counter(),
                ),
            )
            group["updated"] = r["created"]
            group["count"] += 1
            group["categories"][t["category"]] += 1
            if r["feedback"]:
                group["human"][r["feedback"]] += 1
            else:
                group["ai"][t["sentiment"]] += 1
            group["models"][t["evaluator"]] += 1
            for k, val in t["usage"].items():
                group[k] += val
        return sorted(chats.values(), key=lambda c: -c["updated"])


@app.get("/api/health")
def health():
    with db() as con:
        con.execute("SELECT 1 FROM turns LIMIT 1")
    return {"ok": True}


@app.get("/api/state")
def state(req: Request):
    return dict(
        chats=summary(req.state.owner),
        gemini=bool(os.getenv("GEMINI_API_KEY")),
        portal=bool(os.getenv("ALUMNX_MCP_URL")),
    )


@app.get("/api/admin")
def admin(req: Request):
    token = os.getenv("ADMIN_TOKEN")
    if not token or not secrets.compare_digest(
        req.headers.get("authorization", "").encode(), ("Bearer " + token).encode()
    ):
        raise HTTPException(403, "Operator access unavailable.")
    return summary(None)


@app.get("/api/chat/{chat}")
def read(chat: str, req: Request):
    return history(req.state.owner, chat)


@app.delete("/api/chat/{chat}")
def delete(chat: str, req: Request):
    with db() as con:
        con.execute(
            "DELETE FROM turns WHERE owner=? AND chat=?", (req.state.owner, chat)
        )
    return {"ok": True}


class Rating(BaseModel):
    value: str | None = Field(default=None, max_length=16)


@app.put("/api/feedback/{turn}")
def rate(turn: str, rating: Rating, req: Request):
    if rating.value is not None and rating.value not in brain.LABELS:
        raise HTTPException(422, "Invalid feedback.")
    with db() as con:
        changed = con.execute(
            "UPDATE turns SET feedback=? WHERE id=? AND owner=?",
            (rating.value, turn, req.state.owner),
        )
        if changed.rowcount == 0:
            raise HTTPException(404, "Reply unavailable.")
    return {"ok": True}


async def respond(q, previous, uploaded=None, *, review=False):
    stages = [brain.stage("Context & routing")]
    profile = uploaded or next(
        (p["profile"] for p in reversed(previous) if p.get("profile")), None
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
    else:
        selection = await asyncio.to_thread(brain.resolve, q, previous)
        data["subject"] = selection.subject
        keys = list(selection.keys)
        stages.append(brain.stage("BM25 retrieval & evidence checks"))
        if selection.semantic:
            stages.append(brain.stage("Semantic retrieval", "Local MiniLM"))
        candidates = []
        if selection.direct_answer:
            stages.append(brain.stage("Reviewed answer"))
        elif keys and os.getenv("GEMINI_API_KEY"):
            candidates = await asyncio.to_thread(brain.EVIDENCE.shortlist, q, keys)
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


@app.post("/api/chat/{chat}")
async def send(chat: str, req: Request, ext: str = "", review: bool = False):
    owner = req.state.owner
    if not re.fullmatch("[a-f0-9]{32}", chat):
        raise HTTPException(400, "Invalid chat.")
    now = time.monotonic()
    if len(limits) > 256:
        for key in list(limits):
            if not limits[key] or limits[key][-1] < now - 60:
                del limits[key]
    for key, cap in [(owner, 20), (req.client.host if req.client else "", 80)]:
        window = limits[key]
        while window and window[0] < now - 60:
            window.popleft()
        if len(window) >= cap:
            raise HTTPException(429, "Too many requests. Please wait a minute.")
        window.append(now)
    raw = bytearray()
    async for chunk in req.stream():
        if len(raw) + len(chunk) > (5 * 1024**2 if ext else 6000):
            raise HTTPException(413, "File or message too large.")
        raw.extend(chunk)
    profile = None
    if ext:
        try:
            profile = await asyncio.to_thread(jobs.analyze, bytes(raw), ext.lower())
        except Exception:
            raise HTTPException(
                422,
                "Use a readable, text-based PDF, DOC or DOCX résumé up to 5 MB and 12 PDF pages.",
            ) from None
        q = "Match my résumé to jobs"
    else:
        q = raw.decode("utf8", "replace").strip()
        if not 1 <= len(q) <= 1200:
            raise HTTPException(422, "Enter a message up to 1,200 characters.")
    async with locks[int(chat[:4], 16) % len(locks)]:
        previous = history(owner, chat)
        data = await respond(q, previous, profile, review=review)
        ident = secrets.token_hex(16)
        created = time.time()
        with db() as con:
            con.execute(
                "INSERT INTO turns VALUES(?,?,?,?,?,NULL)",
                (ident, owner, chat, created, json.dumps(data)),
            )
    return dict(data, id=ident, created=created, feedback=None)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
