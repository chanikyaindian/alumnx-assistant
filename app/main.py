"""Same-origin API for embedded and shared PDF retrieval."""

import asyncio
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg import OperationalError
from psycopg_pool import PoolTimeout, TooManyRequests
from pydantic import BaseModel, Field

from app.config import ROOT, load_settings, use_openai
from app.database.postgres import PostgresStore
from app.database.storage import SQLiteStore
from app.providers import client as provider
from app.rag.pdf_rag import PDFRag
from app.rag.pdf_source import pdf_index
from app.rag.vector import client
from app.services import jobs, sentiment
from app.services.chat import respond

load_settings()
routes = APIRouter()
for name in ["httpx", "httpcore", "mcp.client.streamable_http", "pypdf"]:
    logging.getLogger(name).disabled = True


@asynccontextmanager
async def lifespan(app):
    dsn = os.getenv("ALUMNX_POSTGRES_DSN")
    if bool(dsn) != bool(os.getenv("QDRANT_URL")):
        raise RuntimeError(
            "Set both ALUMNX_POSTGRES_DSN and QDRANT_URL for shared mode."
        )
    async with (
        httpx.AsyncClient(
            timeout=httpx.Timeout(17, connect=3),
            limits=httpx.Limits(
                max_connections=15, max_keepalive_connections=5, keepalive_expiry=45
            ),
        ) as http_client,
        storage(app, dsn),
    ):
        app.state.http_client = http_client
        yield


@asynccontextmanager
async def storage(app, dsn):
    with client() as db:
        index = await asyncio.to_thread(pdf_index, db)
        if not await asyncio.to_thread(index.ready):
            raise RuntimeError(
                "Run python -m scripts.index_knowledge before starting workers."
            )
        app.state.evidence = await asyncio.to_thread(PDFRag, index)
        if dsn:
            store = PostgresStore(dsn, int(os.getenv("ALUMNX_POOL_SIZE", "8")))
            try:
                await asyncio.to_thread(store.open)
                app.state.store = store
                yield
            finally:
                await asyncio.to_thread(store.close)
        else:
            app.state.store = SQLiteStore(
                os.getenv("SCALE_SQLITE_PATH") or "data/preview.db"
            )
            yield


async def security(req: Request, call_next):
    owner = req.cookies.get("alumnx", "")
    fresh = not re.fullmatch("[a-f0-9]{64}", owner)
    if fresh:
        owner = secrets.token_hex(32)
    req.state.owner = owner
    if req.method not in ("GET", "HEAD") and req.headers.get("x-alumnx") != "1":
        return JSONResponse({"detail": "Use the chat interface."}, status_code=403)
    token = provider.transport.set(req.app.state.http_client)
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


@routes.get("/api/health")
def health(req: Request):
    if not req.app.state.store.healthy():
        raise HTTPException(503, "Storage unavailable.")
    return {"ok": True}


@routes.get("/api/ready")
def ready(req: Request):
    health(req)
    index = req.app.state.evidence.semantic
    if not index.available():
        raise HTTPException(503, "Check the vector index.")
    return {
        "ok": True,
        "index": index.name,
        "search_index": index.search.name if index.search else None,
    }


@routes.get("/api/state")
def state(req: Request):
    return {
        "chats": req.app.state.store.summary(req.state.owner),
        "gemini": bool(os.getenv("GEMINI_API_KEY")),
        "rag_provider": "OpenAI" if use_openai() else "Gemini",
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
    if rating.value is not None and rating.value not in sentiment.LABELS:
        raise HTTPException(422, "Invalid feedback.")
    if not req.app.state.store.rate(req.state.owner, turn, rating.value):
        raise HTTPException(404, "Reply unavailable.")
    return {"ok": True}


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
                "Upload a resume up to 5 MB in PDF, DOC or DOCX format. PDFs must contain selectable text and have 12 pages or fewer.",
            ) from None
        q = "Match my resume to jobs"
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


async def unavailable(request, error):
    return JSONResponse(
        {"detail": "Storage is busy or unavailable. Please retry."}, status_code=503
    )


def create_app():
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    api.middleware("http")(security)
    api.include_router(routes)
    api.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
    for error in (OperationalError, PoolTimeout, TooManyRequests):
        api.add_exception_handler(error, unavailable)
    return api


app = create_app()
