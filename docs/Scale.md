# Running the PDF backend

The scale entry point is `app.scale:app`. It serves the existing web client on port 8766. Docker and Modal use this entry point. The original `app.main:app` remains available for legacy comparisons. The two versions share the HTTP interface, résumé and job handling, and dashboard. Scale has its own PDF retrieval, evidence selection and answer rendering.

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

For existing services, skip Compose. Set the DSN and URL directly, including the Qdrant REST port. Use TLS and private networking for remote services. The optional `QDRANT_API_KEY` requires HTTPS. The first worker initializes [the schema](../app/schema.sql) under a database lock. Give the application account DDL rights in its own database. No hosted service or existing chat history is required.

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
    Route -->|Knowledge| Cache["Standalone answer cache"]
    Cache -->|Hit| Save
    Cache -->|Miss or follow-up| Gate["Original question and recent context"]
    Gate --> Lex["BM25 with optional spelling variants"]
    Gate --> Query["Local query embedding"]
    Query --> V
    V -->|Up to 24 distinct IDs| Rank["Hybrid retrieval"]
    Lex --> Rank
    Rank -->|Up to six excerpts| LLM["Gemini or GPT-6 Luna"]
    LLM -->|Answer, IDs, sentiment| Render["Check citations and numbers, attach PDF pages"]
    LLM -->|Unavailable| Fallback["Source excerpt or abstention"]
    Fallback --> Save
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

[PDF search](../app/pdf_rag.py) embeds the original question. A second lexical view adds possible spelling repairs from document vocabulary. The two views are ranked by BM25, vector similarity, phrase overlap and heading relevance. The prior section can contribute an additional contextual vector query. Document text stays local until the evidence pack is assembled. The system indexes no user chats or résumés.

### Grounded answer generation

The [system prompt](../app/prompts/pdf.v3.txt) asks for a conversational answer, supporting excerpt IDs and sentiment in one request. A knowledge question with evidence and credentials always reaches the selected provider on a cache miss. Each request includes at most six passages totaling 3,400 characters and at most two recent knowledge turns. The retriever adds adjacent material under the same heading without splitting table rows. It sends redacted copies of user text and evidence. Redaction is heuristic. Avoid private details and use only authorized source material.

The API checks citation IDs, numbers and contact details, resolves page labels locally and rejects malformed output. This does not guarantee semantic correctness. If the model declines, the app respects the decline. When the service is unavailable the fallback returns one source passage with lexical or semantic support, or declines. The UI labels generated, cached and fallback answers separately. For ambiguous local matches only, the setup script prepares a pinned [MiniLM cross-encoder](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2). It scores the original question against passage leads when at least two query terms have corpus support. An extra passage is used only when the top reranked result agrees with vector retrieval and separates from the runner-up. If the model is missing or the signals disagree, the app declines. This outage check adds no model calls or tokens to the normal online path.

Set `RAG_PROVIDER=gemini` (default) with `GEMINI_API_KEY` and `GEMINI_MODEL`, or set `RAG_PROVIDER=openai` with `OPENAI_API_KEY` for GPT-6 Luna. Luna uses the Responses API with storage disabled, a strict schema and reasoning effort set to none. No automatic provider switching occurs. Estimate Gemini costs with the selected model's rates in the environment. Luna uses standard text rates for input, cached input and output.

For an exact standalone repeat, a short in-memory cache returns the generated answer before retrieval. Cache identity includes document content, model configuration, instruction version, schema, credential digest and question. Histories, detected contact details, failures and unsupported answers bypass caching. Simultaneous duplicate misses share the worker's per-question lock.

### Design references

- [Microsoft's chunking guidance](https://learn.microsoft.com/en-us/azure/search/vector-search-how-to-chunk-documents) informed the layout-based units.
- [Anthropic's contextual retrieval experiments](https://www.anthropic.com/engineering/contextual-retrieval) motivated retaining heading context and combining keyword and vector search. Here the headings come from the PDF, with no model calls during ingestion.
- [Qdrant hybrid queries](https://qdrant.tech/documentation/search/hybrid-queries/) describe retrieval fusion. This application ranks in Python to include table and heading metadata.
- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output) and [OpenAI structured output](https://developers.openai.com/api/docs/guides/structured-outputs) inform the shared validation contract. [Luna model details](https://developers.openai.com/api/docs/models/gpt-6-luna) give the comparison rates.

The [skills prompt](../app/prompts/skills.v1.txt) remains separate. Optional résumé review can only reorder recognized skill labels. Local stages use zero Gemini tokens. Provider usage and costs use the existing response metadata.

### State and limits

PostgreSQL serializes changes for each browser and chat with a transaction-scoped advisory lock. The worker reads the latest eight turns and the most recent profile, then saves the reply, usage, sentiment and dashboard counters atomically. Opening the chat still returns its full history. A distant conversational reference may need restating. Changing or removing a rating adjusts human and inferred counts in the same transaction. Deleting a chat cascades to its turns and removes its saved profile. Operator summaries replace chat IDs and titles.

A turn holds a pooled connection while awaiting Gemini or MCP. The default limit is eight connections per worker. Two workers can therefore use 16 connections. Pool pressure and lock timeouts can return HTTP 503. Shared browser and host limits use fixed one-minute buckets of 20 and 80 requests respectively. In development Gemini attempts, including retries, share a 15-request rolling minute across workers connected to this database. Quota reservations use a separate short-lived PostgreSQL connection per attempt. Leave headroom beyond the chat pool. Embedded workers instead use a per-process limit. Luna uses a separate per-process development limiter. Set `ALUMNX_ENV=production` to remove the development caps. Provider quotas and application abuse limits still apply. Other services using the same key do not share this ledger. An HTTP 429 without a short explicit retry delay pauses calls across the database for at least a minute. Other cooldowns are per process. Each worker reuses HTTPS connections, coalesces identical standalone PDF requests and caches validated grounded answers for five minutes. The cache holds at most 128 entries, with no raw questions or resume content. Chat context bypasses reuse. Before public traffic, measure contention, coordinate model quotas and set retention and access controls. Chat text is stored in plaintext. The operator view still fetches all chat summaries. This branch has no production capacity target.

## Verification

See the [optimized comparison](Optimized-benchmark.md) for before-and-after measurements and the [original PDF benchmark](PDF-benchmark.md) for setup and reproduction commands. Earlier reports describe the previous TSV-based experiment.

Install the scale dependencies and `requirements-dev.txt`, then run

```sh
python -m pytest -q
node tests/client.test.cjs
python -m scripts.check_package
```

[PDF tests](../tests/test_pdf_rag.py) cover table boundaries, source changes, context, redaction and evidence validation. [Integration tests](../tests/test_scale.py) exercise the supplied PDF when available. The separate 132-case regression test exercises the legacy TSV index. The shared-worker test runs only when `TEST_POSTGRES_DSN` and `TEST_QDRANT_URL` point to disposable isolated services. It creates tables, writes test chats and indexes the public corpus. It uses two independent FastAPI instances and the fictional sample résumé. The package smoke test builds the PDF index and checks the Scale entry point across restarts. The tests require no live Gemini or job credentials.
