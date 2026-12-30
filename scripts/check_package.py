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
        "ADMIN_TOKEN": "",
        "SECURE_COOKIE": "0",
        "DATABASE_PATH": str(folder / "volume" / "alumnx.db"),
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
                    if client.get("/api/health", timeout=1).json()["ok"]:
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
        chat = "/api/chat/" + "1" * 32
        with serve(folder) as client:
            for uri in ("/", "/client.js", "/style.css", "/guide.svg", "/logo.svg"):
                assert client.get(uri).status_code == 200
            assert client.get("/.env").status_code == 404
            assert client.get("/api/admin").status_code == 403
            assert (
                client.post(chat, content="Who founded Alumnx?").json()["topic"]
                == "founder"
            )
            first = client.post(chat, content="Tell me about mentorship").json()
            assert first["topic"] == "mentorship"
            cookies = httpx.Cookies(client.cookies)
        print("PASS  Runtime package, assets, health, private routes and chat")
        with serve(folder) as client:
            assert client.get(chat).json() == []
            client.cookies.clear()
            client.cookies.update(cookies)
            assert client.get(chat).json()[0]["topic"] == "founder"
            assert (
                client.post(chat, content="When does it start?").json()["category"]
                == "Unanswered"
            )
            assert (
                client.post(chat, content="What is the price?").json()["topic"]
                == "mentorship"
            )
            assert (
                client.post(chat, content="Who founded Alumnx?").json()["topic"]
                == "founder"
            )
        print(
            "PASS  Browser isolation, conversation context and topic change after restart"
        )


if __name__ == "__main__":
    run()
