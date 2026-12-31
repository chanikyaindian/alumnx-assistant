"""Windows-friendly local launcher. Keep this console open during the review."""

import os
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn


def main():
    os.chdir(Path(__file__).resolve().parent)
    from scripts.index_knowledge import main as prepare_index

    prepare_index()
    config = uvicorn.Config(
        "app.scale:app", host="127.0.0.1", port=8766, access_log=False
    )
    server = uvicorn.Server(config)

    def open_when_ready():
        for _ in range(300):
            if server.started:
                webbrowser.open("http://127.0.0.1:8766/")
                break
            time.sleep(0.1)

    threading.Thread(target=open_when_ready, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
