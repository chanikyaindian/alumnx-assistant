"""Local storage and the shared dashboard projection for both backends."""

import asyncio
import hashlib
import json
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path


def new_summary(question):
    return {
        "title": question[:68],
        "count": 0,
        "human": {},
        "ai": {},
        "categories": {},
        "input": 0,
        "output": 0,
        "cost": 0,
        "models": {},
    }


def increment(counts, label, delta=1):
    counts[label] = counts.get(label, 0) + delta
    if not counts[label]:
        del counts[label]


def add_turn(group, turn, created, feedback=None):
    group["updated"] = created
    group["count"] += 1
    increment(group["categories"], turn["category"])
    increment(group["models"], turn["evaluator"])
    if feedback:
        increment(group["human"], feedback)
    else:
        increment(group["ai"], turn["sentiment"])
    for key, value in turn["usage"].items():
        group[key] += value


def present(group, owner, chat, admin):
    # Combine old and new upload categories without rewriting saved chats.
    categories = group["categories"]
    if "Résumé" in categories:
        increment(categories, "Resume", categories.pop("Résumé"))
    if group["title"] == "Match my résumé to jobs":
        group["title"] = "Match my resume to jobs"
    if admin:
        ref = hashlib.sha256((owner + chat).encode()).hexdigest()[:24]
        return dict(group, id=ref, title="Chat " + ref[:6])
    return dict(group, id=chat)


class SQLiteStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.limits = defaultdict(deque)
        self.locks = [asyncio.Lock() for _ in range(64)]
        with self.db() as con:
            con.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS turns(
                  id TEXT PRIMARY KEY, owner TEXT NOT NULL, chat TEXT NOT NULL,
                  created REAL NOT NULL, payload TEXT NOT NULL, feedback TEXT);
                CREATE INDEX IF NOT EXISTS by_owner ON turns(owner,chat,created);
            """)

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.path, timeout=8)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def healthy(self):
        with self.db() as con:
            con.execute("SELECT 1 FROM turns LIMIT 1")
        return True

    async def allow(self, owner, host):
        now = time.monotonic()
        if len(self.limits) > 256:
            for key in list(self.limits):
                if not self.limits[key] or self.limits[key][-1] < now - 60:
                    del self.limits[key]
        for key, cap in [(owner, 20), (host, 80)]:
            window = self.limits[key]
            while window and window[0] < now - 60:
                window.popleft()
            if len(window) >= cap:
                return False
            window.append(now)
        return True

    def history(self, owner, chat):
        with self.db() as con:
            rows = con.execute(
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
                for r in rows
            ]

    def summary(self, owner):
        with self.db() as con:
            rows = con.execute(
                "SELECT * FROM turns "
                + ("WHERE owner=? " if owner else "")
                + "ORDER BY created",
                (owner,) if owner else (),
            )
            chats = {}
            for row in rows:
                turn = json.loads(row["payload"])
                key = (row["owner"], row["chat"])
                if key not in chats:
                    chats[key] = new_summary(turn["question"])
                add_turn(chats[key], turn, row["created"], row["feedback"])
            results = [
                present(group, *key, owner is None) for key, group in chats.items()
            ]
            return sorted(results, key=lambda c: -c["updated"])

    def rate(self, owner, turn, value):
        with self.db() as con:
            return (
                con.execute(
                    "UPDATE turns SET feedback=? WHERE id=? AND owner=?",
                    (value, turn, owner),
                ).rowcount
                > 0
            )

    def delete(self, owner, chat):
        with self.db() as con:
            con.execute("DELETE FROM turns WHERE owner=? AND chat=?", (owner, chat))

    def _save(self, owner, chat, data):
        ident = secrets.token_hex(16)
        created = time.time()
        with self.db() as con:
            con.execute(
                "INSERT INTO turns VALUES(?,?,?,?,?,NULL)",
                (ident, owner, chat, created, json.dumps(data)),
            )
        return dict(data, id=ident, created=created, feedback=None)

    async def exchange(self, owner, chat, answer):
        async with self.locks[int(chat[:4], 16) % len(self.locks)]:
            previous = await asyncio.to_thread(self.history, owner, chat)
            data = await answer(previous, None)
            return await asyncio.to_thread(self._save, owner, chat, data)
