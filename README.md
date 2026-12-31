# Alumnx Assistant

A chat app for prospective learners and job seekers. It answers questions from the Alumnx AI Labs Overview with page citations, matches résumés to job listings and tracks feedback, model usage and estimated cost.

## Quick start

Use Python 3.11. Put the original text-based overview PDF in `data/overview.pdf` or set `ALUMNX_OVERVIEW_PDF` to its path. The PDF and generated indexes are local files. Copy [.env.example](.env.example) to `.env` if you need configuration and have no existing file.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scripts.setup_semantic
.\Start-Alumnx.cmd
```

The launcher indexes the PDF and opens [the chat](http://127.0.0.1:8766). Model preparation downloads the pinned MiniLM models once. For other platforms, use an activated virtual environment and run the following commands.

```sh
python -m pip install -r requirements-dev.txt
python -m scripts.setup_semantic
python -m scripts.index_knowledge
python -m uvicorn app.main:app --host 127.0.0.1 --port 8766 --no-access-log
```

### Optional search enrichment

With the environment activated, use `python -m scripts.enrich` before `python -m scripts.index_knowledge` to add semantic search phrases. This step sends PDF excerpts to Gemini and consumes API quota. It caches the generated phrases locally. The basic installation needs no model API key. See [how enrichment works](docs/Architecture.md#optional-search-expansion).

## Configuration

| Setting | Purpose |
| --- | --- |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Default PDF answer provider. Set the input and output rates in `.env` for cost estimates. |
| `RAG_PROVIDER=openai`, `OPENAI_API_KEY` | Select GPT-6 Luna for PDF questions. Optional skill review uses Gemini separately. |
| `ALUMNX_MCP_URL` | Personal read-only job connection from [Alumnx Jobs](https://alumnx.com/jobs). |
| `ADMIN_TOKEN` | Optional operator access to aggregate analytics. Keep secret. |
| `SECURE_COOKIE` | Use 0 for local HTTP and 1 for HTTPS. |
| `ALUMNX_ENV` | Development limits provider calls to 15 per minute. Production still observes provider and app limits. |

Without model credentials, the app returns a relevant PDF passage when available or declines. Cached and local replies show zero new model tokens. Try “What is Alumnx?”, ask about mentorship and follow up with “What does it cost?”. Use the [fictional résumé](docs/Sample-Resume.pdf) to check matching. Chat history includes messages and extracted profile fields. Keep the databases and credentials private.

## Project layout

| Location | Responsibility |
| --- | --- |
| [app/main.py](app/main.py) and [app/config.py](app/config.py) | FastAPI routes, lifespan, environment and storage selection |
| [app/rag](app/rag/) | Layout-aware PDF parsing, Qdrant vectors, BM25, spelling variants, evidence packing and answer validation |
| [app/providers](app/providers/) and [app/prompts](app/prompts/) | Gemini, OpenAI, request limits, caching and system prompts |
| [app/services](app/services/) | Chat routing, sentiment, résumé extraction, job search and ranking |
| [app/database](app/database/) | SQLite and PostgreSQL persistence |
| [web](web/) | Browser chat, feedback and analytics |
| [scripts](scripts/) | Model setup, indexing and isolated package checks |
| [benchmarks](benchmarks/) and [tests](tests/) | Evaluation cases, benchmark runner and regression suite |

Embedded mode uses SQLite and local Qdrant. See [Architecture](docs/Architecture.md) for the retrieval flow, shared PostgreSQL and Qdrant setup, quotas and data handling. Docker and Modal builds use `requirements.txt` and expect the overview at `data/overview.pdf`.

## Verification

Run from the repository root with the virtual environment active, the PDF present and the models prepared. The UI check requires Node.js.

```sh
python -m pytest -q
node --test tests/client.test.cjs
python -m ruff check .
python -m scripts.check_package
python -m benchmarks.run
```

Set `TEST_POSTGRES_DSN` and `TEST_QDRANT_URL` only for disposable test services. The shared tests write chats, indexes and rate counters. Other tests run locally with simulated provider and jobs responses. See [Benchmarks](docs/Benchmarks.md) for the cases, limitations and optional live runs.
