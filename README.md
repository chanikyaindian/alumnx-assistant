# Alumnx Assistant · PDF retrieval backend

Scale indexes the Alumnx AI Labs Overview PDF directly. It combines BM25 and Qdrant retrieval with Gemini-first conversational answers, optional GPT-6 Luna, page citations and PostgreSQL chat storage. See the [optimized 40-question comparison](docs/Optimized-benchmark.md). [Read the architecture and run guide](docs/Scale.md) for the flowchart, local database setup and multi-worker tests. The [hosted app](https://chanikyaindian--alumnx-assistant-web.us-east.modal.run) runs the PDF backend with embedded Qdrant and volume-backed SQLite.

## Run locally

On Windows with Python 3.11, run these commands from this checkout.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-scale.txt
.\.venv\Scripts\python.exe -m scripts.setup_semantic
$env:ALUMNX_OVERVIEW_PDF = "$HOME\Downloads\Alumnx-AI-Labs-Overview.pdf"
.\Start-Scale.cmd
```

Open [localhost on port 8766](http://127.0.0.1:8766). Knowledge questions use Gemini by default. To choose GPT-6 Luna, set `RAG_PROVIDER=openai` and `OPENAI_API_KEY`. The development limit is 15 requests per minute per provider. See [model and cache behavior](docs/Scale.md#grounded-answer-generation). For Gemini, set `GEMINI_API_KEY`, `GEMINI_MODEL` and matching token rates in the ignored local `.env`. Set `ALUMNX_MCP_URL` for job search. The preview uses persistent embedded Qdrant and its own SQLite database. You can also place the source in ignored `data/overview.pdf` and run `Start-Scale.cmd` with the environment prepared. To share state across workers, follow [Multiple workers](docs/Scale.md#multiple-workers).

## Try the application

[Open the live app](https://chanikyaindian--alumnx-assistant-web.us-east.modal.run) · [Architecture flow](docs/Architecture-Flow.pdf) · [Test results](docs/Evaluation.md)

No login is required. After a period of inactivity the first request may take a few seconds while the server starts. Use the [fictional sample resume](docs/Sample-Resume.pdf) to test matching.

A web chat for prospective Alumnx learners. Ask about programs and cohorts, compare fees, upload a résumé, or search the Alumnx Jobs portal. Users can reopen chats, rate answers and inspect model costs. The analytics screen separates user ratings from inferred sentiment.

## Legacy API quick start

Python 3.11 is the tested runtime. The FastAPI server also serves the UI. There is no frontend install or database setup.

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.setup_semantic
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --no-access-log
```

On Windows, **Start-Alumnx.cmd** now starts the PDF backend on port 8766 using the Scale dependencies and source PDF above. The browser opens after Uvicorn starts. Keep the console open. Ctrl+C stops it.

For other platforms create a virtual environment, install requirements and use the command below. Open [localhost](http://127.0.0.1:8765). No login is required.

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --no-access-log
```

## Local semantic search

Run `python -m scripts.setup_semantic` with the same Python environment as the server. This reads the local Hugging Face cache or downloads the pinned [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) tokenizer and ONNX model once, about 91 MB. No model download occurs during chat. To run offline, prepare the cache first or supply MINILM_PATH. The app falls back to lexical retrieval if the model is missing. The Docker build prepares the cache for the unprivileged runtime user.

Try asking "How do I catch a recruiter's eye with my work?" and open the reply's token count. The local semantic stage should show zero paid tokens. Gemini, when enabled, is charged separately according to its reported usage.

## Configuration

Edit the ignored .env locally. Restart after changes. Never copy it into a submission, screenshot or video.

| Variable | Purpose |
| --- | --- |
| ALUMNX_MCP_URL | Personal connection from [Alumnx Jobs](https://alumnx.com/jobs), under Connect through MCP. Required for live listings. |
| GEMINI_API_KEY | Enables grounded answers, sentiment and optional skill review. |
| GEMINI_MODEL | Defaults to gemini-3.1-flash-lite. |
| INPUT_USD_PER_MILLION / OUTPUT_USD_PER_MILLION | Standard paid text rate assumptions of $0.25 / $1.50. Adjust for other models or pricing. |
| DATABASE_PATH | Local SQLite path, default data/alumnx.db. |
| SECURE_COOKIE | Use 0 for local HTTP and 1 for HTTPS deployments. |
| SEMANTIC_SEARCH | Set to 0 to disable local vector retrieval. Enabled by default. |
| MINILM_PATH | Optional path to a trusted local directory with tokenizer.json and onnx/model.onnx. |
| ADMIN_TOKEN | Optional long random operator secret. Blank disables cross-browser analytics. |

Review [model pricing](https://ai.google.dev/gemini-api/docs/pricing) for your account. Input and output counts come from usageMetadata. Output includes reasoning tokens through total minus prompt. Estimates exclude free allowances, discounts and any external job provider charges. Local steps display zero. A missing provider response cannot be metered. The per-query stage breakdown distinguishes a failed provider call from a local answer.

Without a model key, reviewed knowledge answers and local sentiment still work. Without a portal connection, the chat shows the extracted résumé profile and a portal link. It never loads demo jobs into production.

## Try the complete flow

1. Ask “What is the AI FDE Accelerator?” Follow up with “What does it cost?” and “Can I get a refund?” Check the source label, the comparison and the unsupported-answer behavior.
2. Refresh, reopen the same chat and inspect the tokens next to a reply. Use **Usage** in the header for the conversation total.
3. Search “Find AI Engineer jobs”. Attach [the fictional sample](docs/Sample-Resume.pdf) with the paperclip. To test Gemini, check **Use Gemini to prioritize skills** before choosing the file. Send the attachment. Inspect job reasons and open the supplied portal links. Only test your own résumé or a fictional one.
4. Choose Happy, Neutral or Not happy on a reply. Click again to clear it. Analytics shows human ratings, predicted sentiment for unrated replies, topics, costs and per-chat totals. Select a row for more detail. In **Analytics**, select **Operator view** and enter the value of ADMIN_TOKEN from the private .env for cross-browser totals. The dashboard uses pseudonymous chat IDs and omits messages and profiles.
5. Use the trash icon next to a chat to delete its turns, profile and feedback.

## Original architecture and decisions

[Flowchart](docs/Architecture.pdf) · [Walkthrough script](scripts/walkthrough.json)

- **Knowledge sources.** The provided 17-page Alumnx-AI-Labs-Overview.pdf is the primary reference. The app uses 50 manually reviewed entries with PDF page numbers plus a separate fee entry from section 6 of the [original knowledge base](https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/edit?usp=sharing). The older document explicitly described the hunt as free. The overview omits the entry fee and agrees with the participant guide on dates. The app labels the older source separately. The original documents are excluded from the repository. Update app/knowledge.tsv when facts change, then restart. The search examples in app/topics.tsv supply phrasing only.
- **Spelling and phrasing.** Knowledge questions are matched against vocabulary derived from the source cues and aliases. The matcher considers insertions, deletions, substitutions and swapped letters, with up to two edits for longer words. It skips ambiguous corrections and uses the cached tokenizer to protect common words when available. Original chat text stays intact. Job queries and uploaded files bypass this step.
- **Retrieval.** Topic constraints handle explicit questions and protect against cross-program answers. For indirect questions, the server combines normalized BM25 scores (20%) with the highest cosine similarity to a fact or its example questions (80%). For borderline matches, Gemini can review up to four candidates. Without confirmation the assistant declines. Very weak matches and blocked requests are rejected locally. For this small dataset a matrix in memory is sufficient. The server builds document vectors once at startup when MiniLM is available. Query vectors stay local. Direct answers for a simple Accelerator overview, plan guarantees, office verification and mentorship applications preserve the reviewed facts and caveats without a model call.
- **Answering.** The assistant ranks related evidence using BM25, MiniLM and subject constraints. For a known topic it keeps the first candidate and adds related passages up to a maximum of four. Specific names and weeks narrow the search. Gemini selects at most two cited entries and can choose complete sentences for a shorter answer. The server uses reviewed text and preserves caveats for plans, outcomes and deadlines. Unsupported details can still be missed. There is no web fallback.
- **Provider reliability.** In development the server permits 15 attempts per rolling minute across workers sharing PostgreSQL, or per credential and model in a single embedded process, including retries. It retries a connection failure or temporary HTTP error once within a bounded provider budget. Long retry delays and read timeouts fall back locally. After a failed transient HTTP retry or two timeouts within a minute, the affected operation pauses for 15 seconds, extended up to 60 seconds for a provider retry delay. Evidence selection and skill review have separate cooldowns except for HTTP 429. Without an explicit short retry delay the app skips the retry and shares a cooldown of at least 60 seconds across both operations and all PostgreSQL workers. Shared project, token and daily limits still apply at the provider. Valid standalone answers are cached by a digest of the request, candidate text, model and credential for up to five minutes, with 128 entries per process. Follow-ups and uploaded profiles bypass the cache. Hits incur zero new tokens. Usage estimates include only provider-reported token counts.
- **Search.** Only search_jobs_by_keyword and search_jobs_by_resume are callable through the MCP session. With a profile, the app can add one read-only search for the extracted target role if the first list is short or misaligned. It validates HTTPS links, removes duplicates and checks requested city and work mode. It ranks by skill coverage, breadth, role words, specialization, experience and recognized education. A role title can outweigh incidental overlap such as SQL. Experience gaps, entry-only roles for experienced profiles and weak matches are filtered from recommendations. Some job descriptions are incomplete. Cards include location and experience when supplied. For similar postings, they highlight different listed skills or show a portal listing ID when available. The top five links are suggestions, and a search can return fewer than five. Qualification equivalents are positive evidence only. Always check eligibility in the original listing.
- **Résumé privacy.** Uploads are bounded at 5 MB. The parser handles text PDFs up to 12 pages, DOCX and unencrypted Word 97–2003 DOC piece tables. Scans require OCR outside the app. Only pattern-matched profile fields are persisted and sent for résumé search. An optional review sends only detected role and skill labels to Gemini. The backend checks up to four selected skills against the extracted list and falls back to the original profile on failure. Experience comes from explicit duration or junior indicators. A finite vocabulary can miss unusual skills. Obvious emails, phone numbers and URLs are removed from the text sent for model selection. This is a heuristic. Chat messages are stored as entered, so avoid pasting sensitive text.
- **Sentiment.** A lightweight text classifier built from labelled phrases uses word and bigram counts, negation, repetition and recent context. Gemini can evaluate sentiment in the evidence-selection call. Explicit feedback always replaces the inference for reporting. Happy percentage uses human ratings alone. These estimates have no validated accuracy guarantee.
- **Storage.** SQLite WAL works for a single persistent service. A random HTTP-only SameSite cookie restores only that browser’s chats. Clearing cookies loses access. Cross-device account sync and multi-replica writes would need identity and a shared database. Keep the data volume private and encrypted. This version stores chat text locally in plaintext.

## Verification

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
node tests/client.test.cjs
python -m scripts.check_package
python -m scripts.check_live
```

The Python tests use local fixtures including an in-process FastMCP server, simulated model usage, two independent clients and a synthetic résumé. The [question set](tests/knowledge_cases.tsv) includes 91 answerable questions and 41 unsupported ones. The tests verify the expected evidence or abstention. Additional cases cover follow-ups, topic changes, privacy, ranking, token accounting and failure handling. These regression checks do not predict real-world accuracy. The Node smoke test exercises HTML generation without a browser. The package check launches the runtime files twice on loopback to verify isolation and storage across restarts. It uses installed Python dependencies and does not build the Docker image. The final command (or Test-Live.cmd on Windows) needs network access and credentials. It makes three Gemini requests and two read-only searches. It also verifies that local MiniLM and Gemini work together on an indirect portfolio question. All profile data comes from the fictional sample. It exits nonzero unless the model selects the founder answer, prioritizes only skills present in the profile and both searches return usable links. The results are written to tmp/live-check.json. No credentials are printed.

## Hosted deployment

The live app runs on Modal as a single FastAPI service. It scales to zero when idle. The first request starts the server and loads MiniLM. The app uses HTTPS and secure browser cookies. A new browser session starts with an empty workspace unless it retains the original cookie.

For a separate deployment, install the deployment client in an authenticated Python 3.11 environment and create a Modal Secret named `alumnx-assistant-runtime` with `GEMINI_API_KEY` and `ALUMNX_MCP_URL`. Set the Gemini model, matching token prices and an optional operator token in the same secret. Keep the values out of source control.

```sh
python -m pip install modal==1.7.1
modal deploy --strategy recreate deploy_modal.py
```

The [deployment entry point](deploy_modal.py) packages the runtime files and builds the PDF manifest and embedded Qdrant index with pinned MiniLM during the image build. It runs SQLite on local disk and saves a consistent database snapshot to the private `alumnx-assistant-history` volume after each successful chat, rating or deletion. Use one container and recreate it on updates to avoid concurrent writers. This storage design targets small demo workloads. For larger traffic use a managed database.

## Container deployment

Both Docker and Modal builds require the source at `data/overview.pdf` in the build checkout. Keep the PDF private. Neither image includes the developer database or credentials. The default container uses embedded Qdrant and a single SQLite writer. For shared services, index the same PDF in remote Qdrant before starting workers.

```sh
docker build -t alumnx-assistant .
docker run --rm -p 127.0.0.1:8000:8000 --env-file .env -e SCALE_SQLITE_PATH=/data/alumnx.db -e ALUMNX_OVERVIEW_PDF=data/overview.pdf -e QDRANT_PATH=data/qdrant -v alumnx-data:/data alumnx-assistant
```

For hosting use a single replica, HTTPS, an encrypted persistent volume mounted at /data writable by the assistant user, and a secret store for credentials. Expose container port 8000. Check /api/ready. Configure proxy request limits, rate limits, retention and provider spending limits before accepting public traffic. The in-process request limiter resets on restart.

## Review materials

See [the latest evaluation](docs/Evaluation.md) for the revised application. Run `python -m scripts.benchmark --fresh` for the local validation set and `Benchmark-Fresh.cmd` for the optional provider run. The live script can resume an interrupted checkpoint and uses provider quota. An interrupted run retains the existing questions and profile results. Use `python -m scripts.benchmark --replay` to repeat the development set.

See [the benchmark report](docs/Benchmark.md) for 50 knowledge questions, 20 unsupported requests and a controlled ranking test using six fictional profiles. Run `python -m scripts.benchmark` and `python -m scripts.benchmark_ranking` for the local benchmarks. The optional `Benchmark-Live.cmd` uses provider quota.

See [Verification](docs/Verification.md) for the scope checklist and dated live test results.

The architecture diagrams and fictional resume are in the docs directory. The video is an illustrated explanation with synthetic narration and selected results from a live browser test on 29 December 2026. It is excluded from source control. On Windows, regenerate with ReportLab, PyMuPDF, FFmpeg, Segoe UI and a system speech voice using python scripts/materials.py, then scripts/narrate.ps1 in PowerShell, then python -m scripts.video.
