# Running the experimental backend

The scale entry point is `app.scale:app`. It serves the existing web client on port 8766. The original `app.main:app`, launch script and deployment files still select SQLite and in-memory MiniLM. The two versions share the HTTP interface, résumé and job handling, and dashboard. Scale has its own PDF retrieval, evidence selection and answer rendering.

## Local preview

Run these commands from this checkout using Python 3.11. Provide the original text-based Alumnx AI Labs Overview PDF. Set `ALUMNX_OVERVIEW_PDF` in your environment or place the file at `data/overview.pdf`. Keep the source and extracted data out of Git.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-scale.txt
.\.venv\Scripts\python.exe -m scripts.setup_semantic
$env:ALUMNX_OVERVIEW_PDF = "$HOME\Downloads\Alumnx-AI-Labs-Overview.pdf"
.\Start-Scale.cmd
```

Open [the preview](http://127.0.0.1:8766). Ask “How do I catch a recruiter's eye with my work?” and inspect the MiniLM + Qdrant stage. Then ask about mentorship, follow up with “What does it cost?” and test an unsupported refund policy. With no credentials the app returns matching PDF excerpts locally. Gemini and portal access are optional and use the existing environment variables.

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
    PDF["Overview PDF"] --> Layout["Page headings, table rows and prose"]
    Layout --> Manifest["Local JSON manifest per PDF digest"]
    Manifest --> Build["Offline MiniLM indexer"]
    Manifest --> Lex
    Build --> V[("Qdrant collection per corpus and model")]
    Browser["Existing chat UI"] --> API["FastAPI workers"]
    API --> DB[("PostgreSQL chats, turns and rate counters")]
    DB --> Route["Recent context and saved profile"]
    Route -->|Knowledge| Gate["Spelling, terminology and recent context"]
    Gate --> Lex["BM25 postings"]
    Gate --> Query["Local query embedding"]
    Query --> V
    V -->|Up to 24 distinct IDs| Rank["Hybrid retrieval"]
    Lex --> Rank
    Rank -->|Uncertain, up to four candidates| LLM["Optional Gemini evidence and sentiment"]
    Rank -->|Confident or offline| Render["PDF excerpts with pages or abstention"]
    LLM -->|Validated IDs| Render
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

The [indexer](../scripts/index_knowledge.py) uses [pdfplumber](../app/pdf_source.py) to read the overview in layout order. It skips the cover, repeated margins and private group invitations. It carries headings across pages, preserves plan column labels and splits curriculum rows into weekday topics, weekly project and Saturday activity. The supplied 17-page overview yields 123 passages. The parser expects this document’s typography and ruled tables. Check layout tests and review extractions after a redesign. Scans require OCR upstream.

The indexer writes a local manifest named with the PDF SHA-256 and upserts 384-dimensional MiniLM embeddings into Qdrant. Each point carries just the passage ID. The collection digest includes the ordered passages, source fingerprint, model, tokenizer and encoding recipe. A complete collection can be reused. Deploy the same PDF and generated `data/overview.v1.<digest>.json` to every worker. Workers refuse to start without a matching manifest and collection count. Reindex after changing the source, parser or encoder. Keep previous files and collections until previous workers drain.

[PDF search](../app/pdf_rag.py) builds per-worker BM25 postings. It merges up to 24 lexical hits with up to 24 MiniLM hits, then reranks by normalized BM25, cosine similarity, phrase overlap, term coverage, requested week and content type. Spelling correction uses PDF vocabulary. Relative weeks and references can use the preceding PDF turn. A failed vector request leaves lexical retrieval available. No chat, question or résumé is indexed. Treat query embeddings as sensitive.

### Model boundary

Scale precomputes document terms, adjacent word pairs and indexes for comparisons, calendar dates and alumni identities at startup. It joins related rows for plan comparisons and submission deadlines. Unsupported requests can exit before vector search. When lexical coverage and retrieval confidence are sufficient, Scale returns excerpts locally.

For uncertain requests with a key, the [PDF system prompt](../app/prompts/pdf.v1.txt) asks Gemini for excerpt IDs from at most four candidates and a sentiment label. It can decline with an empty list. The request includes redacted question text, optional previous question, resolved week and redacted excerpts. Only use a source approved for that processing. Python validates IDs and renders the local excerpts and page references. Invalid selections are rejected. Missing credentials or a provider failure use local overlap and constraint checks. This reduces the risk of invented facts, though a matching passage may still be incomplete or irrelevant. The PDF path has no response cache.

The [skills prompt](../app/prompts/skills.v1.txt) remains separate. Optional résumé review can only reorder recognized skill labels. Local stages use zero Gemini tokens. Provider usage and costs use the existing response metadata.

### State and limits

PostgreSQL serializes changes for each browser and chat with a transaction-scoped advisory lock. The worker reads the latest eight turns and the most recent profile, then saves the reply, usage, sentiment and dashboard counters atomically. Opening the chat still returns its full history. A distant conversational reference may need restating. Changing or removing a rating adjusts human and inferred counts in the same transaction. Deleting a chat cascades to its turns and removes its saved profile. Operator summaries replace chat IDs and titles.

A turn holds a pooled connection while awaiting Gemini or MCP. The default limit is eight connections per worker. Two workers can therefore use 16 connections. Pool pressure and lock timeouts can return HTTP 503. Shared browser and host limits use fixed one-minute buckets of 20 and 80 requests respectively. Model throttling and cooldowns are per process. Before public traffic, measure contention, coordinate model quotas and set retention and access controls. Chat text is stored in plaintext. The operator view still fetches all chat summaries. This branch has no production capacity target.

## Verification

See the [optimized comparison](Optimized-benchmark.md) for before-and-after measurements and the [original PDF benchmark](PDF-benchmark.md) for setup and reproduction commands. Earlier reports describe the previous TSV-based experiment.

Install the scale dependencies and `requirements-dev.txt`, then run

```sh
python -m pytest -q
node tests/client.test.cjs
python -m scripts.check_package
```

[PDF tests](../tests/test_pdf_rag.py) cover table boundaries, source changes, context, redaction and evidence validation. [Integration tests](../tests/test_scale.py) exercise the supplied PDF when available. The separate 132-case regression test exercises the legacy TSV index. The shared-worker test runs only when `TEST_POSTGRES_DSN` and `TEST_QDRANT_URL` point to disposable isolated services. It creates tables, writes test chats and indexes the public corpus. It uses two independent FastAPI instances and the fictional sample résumé. The package smoke test checks the original entry point across restarts. The tests require no live Gemini or job credentials.
