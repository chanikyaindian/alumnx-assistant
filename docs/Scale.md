# Running the experimental backend

The scale entry point is `app.scale:app`. It serves the existing web client on port 8766. The original `app.main:app`, launch script and deployment files still select SQLite and in-memory MiniLM. Both entry points share routing, answer validation, prompts, job ranking and the HTTP response format.

## Local preview

Run these commands from this checkout using Python 3.11. If the virtual environment is already prepared, run `Start-Scale.cmd` directly.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-scale.txt
.\.venv\Scripts\python.exe -m scripts.setup_semantic
.\Start-Scale.cmd
```

Open [the preview](http://127.0.0.1:8766). Ask “How do I catch a recruiter's eye with my work?” and inspect the MiniLM + Qdrant stage. Then ask about mentorship, follow up with “What does it cost?” and test an unsupported refund policy. With no credentials the app retrieves reviewed answers locally. Gemini and portal access are optional and use the existing environment variables.

On other platforms, activate your environment and run the two commands below after installing the dependencies and preparing MiniLM.

```sh
python -m scripts.index_knowledge
python -m uvicorn app.scale:app --host 127.0.0.1 --port 8766 --no-access-log
```

The preview uses one worker, embedded Qdrant in `data/qdrant` and a separate SQLite file at `data/preview.db`. Override these with `QDRANT_PATH` and `SCALE_SQLITE_PATH`. Stop the preview before reindexing because embedded Qdrant takes an exclusive directory lock. The scale entry point requires MiniLM even if the original backend has semantic search disabled.

## Multiple workers

Use a dedicated PostgreSQL database and a Qdrant HTTP endpoint. The app requires both settings together. Start with empty stores. Existing SQLite history stays separate.

For a local two-worker experiment, Docker Compose can start just the databases. In this checkout's ignored `.env`, set the following values. Replace the placeholder with a long random alphanumeric password before starting Compose. Keep the lines in order so python-dotenv can expand the password.

```dotenv
POSTGRES_PASSWORD=replace_with_random_alphanumeric_value
ALUMNX_POSTGRES_DSN=postgresql://alumnx:${POSTGRES_PASSWORD}@127.0.0.1:55432/alumnx
QDRANT_URL=http://127.0.0.1:56333
ALUMNX_POOL_SIZE=8
```

With the virtual environment active, run

```sh
docker compose -f compose.scale.yaml up -d --wait
python -m scripts.index_knowledge
python -m uvicorn app.scale:app --host 127.0.0.1 --port 8766 --workers 2 --no-access-log
```

Use [readiness](http://127.0.0.1:8766/api/ready) to check storage and the expected collection. [Health](http://127.0.0.1:8766/api/health) checks chat storage only. Stop Uvicorn before running `docker compose -f compose.scale.yaml down`. The named volumes persist. Unset the two service URLs to return to the embedded preview.

For existing services, skip Compose. Set the DSN and URL directly, including the Qdrant REST port. Use TLS and private networking for remote services. The optional `QDRANT_API_KEY` requires HTTPS. The first worker initializes [the schema](../app/schema.sql) under a database lock. Give the experimental account DDL rights in its own database. No hosted service or existing chat history is required.

## How a turn works

```mermaid
flowchart TD
    TSV["Reviewed facts and question examples"] --> Build["Offline MiniLM indexer"]
    Build --> V[("Qdrant collection per corpus and model")]
    Browser["Existing chat UI"] --> API["FastAPI workers"]
    API --> DB[("PostgreSQL chats, turns and rate counters")]
    DB --> Route["Recent context and saved profile"]
    Route -->|Knowledge| Gate["Subject, spelling and support checks"]
    Gate --> Lex["BM25 postings"]
    Gate -->|Indirect question| Query["Local query embedding"]
    Query --> V
    V -->|Up to 24 distinct IDs| Rank["Hybrid retrieval"]
    Lex --> Rank
    Rank -->|Up to four candidates| LLM["Optional Gemini evidence and sentiment"]
    Rank --> Render["Reviewed text, sources or abstention"]
    LLM -->|Validated IDs| Render
    Gate -->|Direct answer or blocked request| Render
    Route -->|Resume or search| Jobs["Local parsing and ranking"]
    Jobs -->|Optional consent| Skills["Gemini skill selection"]
    Skills --> Tools["Read-only Alumnx Jobs MCP"]
    Jobs --> Tools
    Tools -->|Listings and checked links| Save["Save turn and dashboard totals"]
    Render --> Save
    Save --> DB
    Save --> Browser
```

### Indexing and retrieval

The [indexer](../scripts/index_knowledge.py) uses the same reviewed sources and question examples as the local backend. Today that produces 51 passages and 82 examples. Each point carries a 384-dimensional normalized vector and one evidence key. Source text and citations come from the application. Questions, chats and résumés are never added to Qdrant. A shared Qdrant service receives query embeddings, which should also be treated as sensitive.

The collection name includes a digest of the tokenizer, ONNX model, encoding recipe and ordered input rows. Rerunning the indexer skips a completed collection. Interrupted batches can be upserted again with stable point IDs. Run one indexer before starting workers after changing the corpus or model. Workers require a matching collection and point count. Keep the previous collection until the old workers have drained. Cleanup of old versions is manual.

BM25 uses a per-worker inverted index and retains up to 64 lexical matches. Qdrant groups by evidence key so several example questions cannot crowd out distinct passages. Indirect matches use the existing 80% cosine and 20% normalized BM25 weighting. Subject and confidence checks still apply. A failed vector query leaves the lexical and direct rules available. A question needing semantic confirmation can go unanswered. For 51 facts, in-memory search remains simpler. The experiment moves vector indexing out of worker startup and allows multiple workers to share a larger corpus.

### Model boundary

The [evidence prompt](../app/prompts/evidence.v1.txt) and [skills prompt](../app/prompts/skills.v1.txt) are static Gemini system instructions. User text goes in the separate JSON payload. The evidence-selection cache includes the prompt contents. Update the versioned prompt file and its import when publishing a revision, then restart workers.

Gemini can choose supplied evidence and sentence numbers or abstain. Python renders the answer from reviewed text and preserves sensitive caveats. The optional résumé review can only reorder recognized skill labels. Application code selects the two read-only MCP operations and validates returned listings. Local stages consume zero paid tokens. Provider usage and costs use the existing response metadata.

### State and limits

PostgreSQL serializes changes for each browser and chat with a transaction-scoped advisory lock. The worker reads the latest eight turns and the most recent profile, then saves the reply, usage, sentiment and dashboard counters atomically. Opening the chat still returns its full history. A distant conversational reference may need restating. Changing or removing a rating adjusts human and inferred counts in the same transaction. Deleting a chat cascades to its turns and removes its saved profile. Operator summaries replace chat IDs and titles.

A turn holds a pooled connection while awaiting Gemini or MCP. The default limit is eight connections per worker. Two workers can therefore use 16 connections. Pool pressure and lock timeouts can return HTTP 503. Shared browser and host limits use fixed one-minute buckets of 20 and 80 requests respectively. Model throttling, cooldowns and verified-answer caches are still per process. Before public traffic, measure contention, coordinate model quotas and set retention and access controls. Chat text is stored in plaintext. The operator view still fetches all chat summaries. This branch has no production capacity target.

## Verification

See the [paired backend comparison](Backend-comparison.md) for latency, accuracy, tokens, pricing and reproduction commands.

Install the scale dependencies and `requirements-dev.txt`, then run

```sh
python -m pytest -q
node tests/client.test.cjs
python -m scripts.check_package
```

[Scale tests](../tests/test_scale.py) cover persistent vector search, all 132 reviewed cases, fallback, prompt separation and cache invalidation. The shared-worker test runs only when `TEST_POSTGRES_DSN` and `TEST_QDRANT_URL` point to disposable isolated services. It creates tables, writes test chats and indexes the public corpus. It uses two independent FastAPI instances and the fictional sample résumé. The package smoke test checks the original entry point across restarts. The tests require no live Gemini or job credentials.
