"""Experimental entry point. Embedded preview or shared PostgreSQL and Qdrant."""

import asyncio
import os
from contextlib import asynccontextmanager

from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg_pool import PoolTimeout, TooManyRequests

from .main import create_app
from .pdf_rag import PDFRag
from .pdf_source import pdf_index
from .postgres import PostgresStore
from .storage import SQLiteStore
from .vector import client


@asynccontextmanager
async def lifespan(app):
    dsn = os.getenv("ALUMNX_POSTGRES_DSN")
    if bool(dsn) != bool(os.getenv("QDRANT_URL")):
        raise RuntimeError(
            "Set both ALUMNX_POSTGRES_DSN and QDRANT_URL for shared mode."
        )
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


app = create_app(lifespan)


async def unavailable(request, error):
    return JSONResponse(
        {"detail": "Storage is busy or unavailable. Please retry."}, status_code=503
    )


for error in (OperationalError, PoolTimeout, TooManyRequests):
    app.add_exception_handler(error, unavailable)
