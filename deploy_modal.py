"""Deploy with modal deploy --strategy recreate deploy_modal.py."""

import asyncio
import os
from pathlib import Path
import shutil
import sqlite3

import modal


ROOT = Path(__file__).resolve().parent
app = modal.App("alumnx-assistant")
history = modal.Volume.from_name("alumnx-assistant-history", create_if_missing=True)
credentials = modal.Secret.from_name(
    "alumnx-assistant-runtime", required_keys=["GEMINI_API_KEY", "ALUMNX_MCP_URL"]
)

# Only package runtime files. The development database and .env stay local.
image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install_from_requirements(str(ROOT / "requirements.txt"))
    .add_local_dir(ROOT / "app", "/root/app", copy=True, ignore=["**/__pycache__/**", "*.pyc"])
    .add_local_file(ROOT / "scripts" / "setup_semantic.py", "/root/scripts/setup_semantic.py", copy=True)
    .add_local_file(ROOT / "scripts" / "__init__.py", "/root/scripts/__init__.py", copy=True)
    .run_commands("cd /root && python -m scripts.setup_semantic")
    .add_local_dir(ROOT / "web", "/root/web")
)


def snapshot(source, target):
    """Copy a consistent SQLite snapshot, including committed WAL data."""
    temporary = target.with_suffix(".pending")
    with sqlite3.connect(source) as reader, sqlite3.connect(":memory:") as copy:
        reader.backup(copy)
        temporary.write_bytes(copy.serialize())
    temporary.replace(target)


@app.function(
    image=image,
    secrets=[credentials],
    env={"DATABASE_PATH": "/tmp/alumnx.db", "SECURE_COOKIE": "1"},
    volumes={"/history": history},
    cpu=1.0,
    memory=1024,
    max_containers=1,
    min_containers=0,
    scaledown_window=120,
    timeout=90,
)
@modal.concurrent(max_inputs=8)
@modal.asgi_app()
def web():
    # SQLite's active files and locks stay on local disk. Only one container
    # writes the durable snapshot. Use recreate on subsequent deployments.
    local = Path(os.environ["DATABASE_PATH"])
    saved = Path("/history/alumnx.db")
    if saved.exists():
        shutil.copyfile(saved, local)

    from app.main import app as assistant

    lock = asyncio.Lock()

    @assistant.middleware("http")
    async def persist(request, call_next):
        response = await call_next(request)
        if request.method in {"POST", "PUT", "DELETE"} and response.status_code < 300:
            async with lock:
                await asyncio.to_thread(snapshot, local, saved)
                await history.commit.aio()
        return response

    return assistant
