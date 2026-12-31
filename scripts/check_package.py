"""Boot the isolated runtime package twice with the same storage and no credentials."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def serve(folder):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        "ALUMNX_MCP_URL": "",
        "GEMINI_API_KEY": "",
        "OPENAI_API_KEY": "",
        "ADMIN_TOKEN": "",
        "SECURE_COOKIE": "0",
        "ALUMNX_POSTGRES_DSN": "",
        "QDRANT_URL": "",
        "QDRANT_PATH": "data/qdrant",
        "ALUMNX_OVERVIEW_PDF": "data/overview.pdf",
        "SCALE_SQLITE_PATH": str(folder / "volume" / "alumnx.db"),
    }
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-access-log",
            "--log-level",
            "warning",
        ],
        cwd=folder,
        env=env,
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            headers={"X-Alumnx": "1"},
        ) as client:
            for _ in range(300):
                if proc.poll() is not None:
                    raise RuntimeError("App failed to start")
                try:
                    if client.get("/api/ready", timeout=1).json()["ok"]:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Health check timed out")
            yield client
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def run():
    (ROOT / "tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as scratch:
        folder = Path(scratch)
        for name in ("app", "web"):
            shutil.copytree(
                ROOT / name,
                folder / name,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        (folder / "data").mkdir()
        (folder / "scripts").mkdir()
        shutil.copyfile(ROOT / "data/overview.pdf", folder / "data/overview.pdf")
        search = ROOT / "data/overview.search.json"
        if search.is_file():
            shutil.copyfile(search, folder / "data/overview.search.json")
        for script in ("__init__.py", "index_knowledge.py"):
            shutil.copyfile(ROOT / "scripts" / script, folder / "scripts" / script)
        subprocess.run(
            [sys.executable, "-m", "scripts.index_knowledge"],
            cwd=folder,
            env={
                **os.environ,
                "QDRANT_URL": "",
                "QDRANT_PATH": "data/qdrant",
                "ALUMNX_OVERVIEW_PDF": "data/overview.pdf",
            },
            check=True,
        )
        chat = "/api/chat/" + "1" * 32
        with serve(folder) as client:
            for uri in ("/", "/client.js", "/style.css", "/guide.svg", "/logo.svg"):
                assert client.get(uri).status_code == 200
            assert client.get("/.env").status_code == 404
            assert client.get("/api/admin").status_code == 403
            first = client.post(chat, content="Is a job guaranteed?").json()
            assert "do not guarantee a job" in first["answer"]
            assert "p. 7" in first["sources"][0]
            cookies = httpx.Cookies(client.cookies)
        print("PASS  Runtime package, assets, health, private routes and chat")
        with serve(folder) as client:
            assert client.get(chat).json() == []
            client.cookies.clear()
            client.cookies.update(cookies)
            assert client.get(chat).json() == [first]
            assert (
                client.post(chat, content="Refund policy?").json()["category"]
                == "Unanswered"
            )
        print("PASS  Session isolation and PDF history after restart")


if __name__ == "__main__":
    run()
