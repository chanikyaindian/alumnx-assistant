"""Pooled PostgreSQL chat store. One transaction per change, independent across chats."""

import hashlib
import secrets
from pathlib import Path

import anyio
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .storage import add_turn, increment, new_summary, present


def reserve_gemini(dsn, *, pause_seconds=0):
    """Commit the shared quota before sending, even if the chat rolls back."""
    # Chat workers hold a transaction while answering. Borrowing from that
    # same pool here could deadlock when every worker holds a connection.
    with psycopg.connect(dsn, connect_timeout=3) as con:
        con.execute("SET LOCAL lock_timeout = '2s'")
        con.execute("SELECT pg_advisory_xact_lock(713502, 2)")
        if pause_seconds:
            con.execute(
                """INSERT INTO alumnx_gemini_pause (id, until_at)
                   VALUES (1, clock_timestamp() + %s * interval '1 second')
                   ON CONFLICT (id) DO UPDATE SET until_at =
                       greatest(alumnx_gemini_pause.until_at, EXCLUDED.until_at)""",
                (pause_seconds,),
            )
            return False
        if con.execute(
            "SELECT 1 FROM alumnx_gemini_pause WHERE until_at > clock_timestamp()"
        ).fetchone():
            return False
        con.execute(
            "DELETE FROM alumnx_gemini_calls WHERE sent <= clock_timestamp() - interval '60 seconds'"
        )
        if con.execute("SELECT count(*) FROM alumnx_gemini_calls").fetchone()[0] >= 15:
            return False
        con.execute("INSERT INTO alumnx_gemini_calls DEFAULT VALUES")
        return True


def initialize(pool):
    with pool.connection() as con:
        # Serialize first boot when several workers start against an empty database.
        con.execute("SELECT pg_advisory_xact_lock(713502, 1)")
        con.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))


def lock_chat(con, owner, chat):
    # A chat may have no rows yet. Lock even the first turn against concurrent
    # sends and deletion. The lock is automatically released on rollback.
    con.execute("SET LOCAL lock_timeout = '8s'")
    con.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (owner + chat,)
    )


class PostgresStore:
    def __init__(self, dsn, size):
        self.pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=size,
            timeout=5,
            max_waiting=size * 2,
            kwargs={"row_factory": dict_row, "connect_timeout": 4},
            open=False,
        )

    def open(self):
        self.pool.open(wait=True, timeout=10)
        initialize(self.pool)

    def close(self):
        self.pool.close()

    def healthy(self):
        with self.pool.connection() as con:
            con.execute("SELECT 1 FROM alumnx_chats LIMIT 1")
        return True

    async def allow(self, owner, host):
        return await anyio.to_thread.run_sync(self._allow, owner, host)

    def _allow(self, owner, host):
        with self.pool.connection() as con:
            minute = con.execute(
                "SELECT floor(extract(epoch FROM now()) / 60)::bigint AS bucket"
            ).fetchone()["bucket"]
            con.execute("DELETE FROM alumnx_limits WHERE bucket < %s", (minute - 1,))
            for key, cap in [("browser/" + owner, 20), ("host/" + host, 80)]:
                cursor = con.execute(
                    """INSERT INTO alumnx_limits VALUES (%s, %s, 1)
                    ON CONFLICT (bucket, identity_hash) DO UPDATE
                    SET requests = alumnx_limits.requests + 1
                    WHERE alumnx_limits.requests < %s""",
                    (minute, hashlib.sha256(key.encode()).digest(), cap),
                )
                if not cursor.rowcount:
                    return False
        return True

    def history(self, owner, chat):
        with self.pool.connection() as con:
            rows = con.execute(
                """SELECT id, created, feedback, payload FROM alumnx_turns
                   WHERE owner=%s AND chat=%s ORDER BY seq""",
                (owner, chat),
            )
            return [dict(row.pop("payload"), **row) for row in rows]

    def summary(self, owner):
        with self.pool.connection() as con:
            rows = con.execute(
                "SELECT owner, chat, summary FROM alumnx_chats"
                + (" WHERE owner=%s" if owner else ""),
                (owner,) if owner else (),
            )
            results = [
                present(row["summary"], row["owner"], row["chat"], owner is None)
                for row in rows
            ]
            return sorted(results, key=lambda c: -c["updated"])

    def delete(self, owner, chat):
        with self.pool.connection() as con:
            lock_chat(con, owner, chat)
            con.execute(
                "DELETE FROM alumnx_chats WHERE owner=%s AND chat=%s", (owner, chat)
            )

    def rate(self, owner, turn, value):
        with self.pool.connection() as con:
            ref = con.execute(
                "SELECT chat FROM alumnx_turns WHERE owner=%s AND id=%s", (owner, turn)
            ).fetchone()
            if not ref:
                return False
            chat = ref["chat"]
            lock_chat(con, owner, chat)
            row = con.execute(
                """SELECT summary, feedback, payload->>'sentiment' AS mood
                   FROM alumnx_turns JOIN alumnx_chats USING (owner, chat)
                   WHERE owner=%s AND id=%s""",
                (owner, turn),
            ).fetchone()
            if not row:
                return False
            group = row["summary"]
            for label, delta in [(row["feedback"], -1), (value, 1)]:
                increment(
                    group["human" if label else "ai"], label or row["mood"], delta
                )
            con.execute(
                "UPDATE alumnx_turns SET feedback=%s WHERE owner=%s AND id=%s",
                (value, owner, turn),
            )
            con.execute(
                "UPDATE alumnx_chats SET summary=%s WHERE owner=%s AND chat=%s",
                (Jsonb(group), owner, chat),
            )
            return True

    async def exchange(self, owner, chat, answer):
        return await anyio.to_thread.run_sync(self._exchange, owner, chat, answer)

    def _exchange(self, owner, chat, answer):
        with self.pool.connection() as con:
            lock_chat(con, owner, chat)
            state = con.execute(
                "SELECT summary, profile FROM alumnx_chats WHERE owner=%s AND chat=%s",
                (owner, chat),
            ).fetchone()
            rows = con.execute(
                """SELECT payload FROM alumnx_turns WHERE owner=%s AND chat=%s
                   ORDER BY seq DESC LIMIT 8""",
                (owner, chat),
            ).fetchall()
            previous = [r["payload"] for r in reversed(rows)]
            profile = state["profile"] if state else None
            # Run the async provider calls on the main loop while this worker
            # owns the connection. No second connection is needed for the turn.
            data = anyio.from_thread.run(answer, previous, profile)
            ident = secrets.token_hex(16)
            created = con.execute(
                "SELECT extract(epoch FROM clock_timestamp())::float8 AS ts"
            ).fetchone()["ts"]
            group = state["summary"] if state else new_summary(data["question"])
            add_turn(group, data, created)
            profile = data.get("profile") or profile
            con.execute(
                """INSERT INTO alumnx_chats (owner, chat, summary, profile)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (owner, chat) DO UPDATE
                   SET summary=excluded.summary, profile=excluded.profile""",
                (owner, chat, Jsonb(group), Jsonb(profile) if profile else None),
            )
            con.execute(
                """INSERT INTO alumnx_turns (id, owner, chat, created, payload)
                   VALUES (%s, %s, %s, %s, %s)""",
                (ident, owner, chat, created, Jsonb(data)),
            )
            return dict(data, id=ident, created=created, feedback=None)
