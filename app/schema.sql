CREATE TABLE IF NOT EXISTS alumnx_chats (
    owner text NOT NULL,
    chat text NOT NULL,
    summary jsonb NOT NULL,
    profile jsonb,
    PRIMARY KEY (owner, chat)
);

CREATE TABLE IF NOT EXISTS alumnx_turns (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id text UNIQUE NOT NULL,
    owner text NOT NULL,
    chat text NOT NULL,
    created double precision NOT NULL,
    payload jsonb NOT NULL,
    feedback text,
    FOREIGN KEY (owner, chat) REFERENCES alumnx_chats ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS alumnx_history ON alumnx_turns (owner, chat, seq);

CREATE TABLE IF NOT EXISTS alumnx_limits (
    bucket bigint NOT NULL,
    identity_hash bytea NOT NULL,
    requests integer NOT NULL,
    PRIMARY KEY (bucket, identity_hash)
);

CREATE TABLE IF NOT EXISTS alumnx_gemini_calls (
    sent timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS alumnx_gemini_pause (
    id integer PRIMARY KEY CHECK (id = 1),
    until_at timestamptz NOT NULL
);
