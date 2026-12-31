"""Isolate provider credentials, storage and network access."""

import pytest
from qdrant_client import QdrantClient

from app.providers import client as provider
from app.rag.pdf_rag import PDFRag
from app.rag.pdf_source import pdf_index


@pytest.fixture(scope="session")
def rag():
    db = QdrantClient(":memory:")
    try:
        index = pdf_index(db, build=True)
        index.build()
        yield PDFRag(index)
    finally:
        db.close()


@pytest.fixture(autouse=True)
def reset_provider_state(monkeypatch, tmp_path):
    monkeypatch.setenv("SCALE_SQLITE_PATH", str(tmp_path / "history.db"))
    monkeypatch.setenv("QDRANT_PATH", str(tmp_path / "index"))
    for name in (
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ALUMNX_MCP_URL",
        "ADMIN_TOKEN",
        "ALUMNX_POSTGRES_DSN",
        "QDRANT_URL",
        "QDRANT_API_KEY",
    ):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("SECURE_COOKIE", "0")
    monkeypatch.setenv("RAG_PROVIDER", "gemini")
    monkeypatch.setenv("ALUMNX_ENV", "development")
    monkeypatch.setattr(provider, "_paused_until", {})
    monkeypatch.setattr(provider, "_last_timeout", {})
    monkeypatch.setattr(provider, "_recent", {})
    monkeypatch.setattr(provider, "_cache", provider.OrderedDict())
