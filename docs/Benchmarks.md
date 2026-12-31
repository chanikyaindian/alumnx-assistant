# Evaluating PDF answers

[The 40-question bank](../benchmarks/edge40.txt) covers paired facts, precision, messy input, false premises, missing details, attempts to override the source and four follow-up pairs. Each row contains a group, literal checks, question, reference pages and a review rubric. Only the question and prior conversation reach the assistant.

## Reproduce a run

Prepare the PDF and models as described in the [quick start](../README.md#quick-start). The default command uses local fallback with an in-memory Qdrant index. It writes no chats and makes no paid requests.

```sh
python -m benchmarks.run --out tmp/offline.json
```

The following commands use the corresponding API keys and may incur charges. Use a single process per provider. Each process uses a fresh cache. Live mode spaces turns by at least 4.5 seconds and enables the development rate limit. Avoid sharing quota with another process during a run.

```sh
python -m benchmarks.run --mode gemini --out tmp/gemini.json
python -m benchmarks.run --mode openai --out tmp/openai.json
```

Use `--bank all` to run all 62 turns or select `--bank retrieval` or `--bank holdout` separately. The [retrieval checks](../benchmarks/retrieval.txt) cover the eight earlier page misses and a two-turn topic switch. The [additional checks](../benchmarks/holdout.txt) include twelve independently worded turns, including two follow-up pairs. All groups run in the same order on each provider. Only a follow-up shares context with the preceding turn.

For a complete provider comparison with optional enrichment, first follow [the ingestion instructions](Architecture.md#optional-search-expansion). Use the same generated file for both providers. Keep the two output names distinct. A partial JSONL file next to each report contains the completed turns if a run is interrupted.

```sh
python -m benchmarks.run --mode gemini --bank all --out tmp/gemini-all.json
python -m benchmarks.run --mode openai --bank all --out tmp/openai-all.json
```

The runner times the chat service after indexing. Timing excludes HTTP client-to-server latency, chat persistence and scheduled waits. Review the recorded modes and stages for failures, cache hits and zero-token fallbacks. Costs use the app’s configured token rates.

## Scoring

The literal check requires a citation and every semicolon-separated term group. Slashes separate accepted alternatives. A dash requires an unanswered response with no citation. Review the answer and source page against the rubric to judge meaning, missing facts and unsupported claims. Literal checks alone can miss valid paraphrases and accept misleading text.

### Live comparison after retrieval changes

The final local run used prompt v4 and the same 123 PDF passages and 615 generated search phrases for each provider. Both models reported usage for all 62 turns. There were no cache hits, retries or quota errors. The 15 RPM development limit applied per provider. Other verification tasks ran on the same machine, so individual timings can vary.

| Provider | Reviewed | Literal | Mean | Median | p95 | Input tokens | Output tokens | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 3.1 Flash-Lite | 60/62 | 50/62 | 794 ms | 724 ms | 1,108 ms | 45,905 | 3,604 | 0.016882 |
| GPT-6 Luna | 60/62 | 51/62 | 1,169 ms | 1,014 ms | 2,372 ms | 49,393 | 2,789 | 0.006334 |

| Reviewed group | Gemini | GPT |
| --- | ---: | ---: |
| Original 40 | 40/40 | 39/40 |
| Retrieval and topic switch | 8/10 | 9/10 |
| Additional 12 | 12/12 | 12/12 |

The review assessed the final displayed answer, counting supported refusals as correct and incomplete or unsupported advice as misses. Gemini missed the practical FDE career path and omitted the distinction between programming knowledge and prior AI experience. GPT lost a career guidance answer during validation and gave conflicting guidance about fresher eligibility. Nine Gemini replies were declined by validation on questions asking for undocumented facts. These count toward application accuracy and usage, but do not demonstrate that the underlying model itself refused correctly.

The shared enrichment job ran once for 13 Gemini calls, using 10,605 input and 9,326 output tokens at an estimated $0.016640. Provider costs above exclude ingestion. Rates per million tokens were $0.25 input and $1.50 output for Gemini, $0.10 input, $0.01 cached input and $0.50 output for GPT. Actual billing depends on the account.

This is a regression comparison after debugging, not a blind accuracy estimate. The test suite measures a separate retrieval property. The packed excerpts contain at least one target page for 91/91 answerable cases, up from 83/91. All nine topic switches include the expected text, up from eight. The application has no runtime dependency on the test banks.

### Earlier live comparison

These measurements predate the package cleanup and use the same 40 questions. Both models reported usage on 40 turns. The review included declines produced by the validation layer.

| Model | Reviewed | Literal | Mean | p95 | Input | Output | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 3.1 Flash-Lite | 39/40 | 33/40 | 1,681 ms | 4,628 ms | 25,014 | 2,268 | 0.009656 |
| GPT-6 Luna | 39/40 | 34/40 | 1,108 ms | 2,033 ms | 27,362 | 1,540 | 0.003506 |

### Offline regression baseline

All 40 offline turns matched the response objects from commit `dfc953c` during the package refactor. The local fallback passed 23 of 40 literal checks and consumed zero model tokens.

[The 132-question bank](../benchmarks/knowledge.tsv) pairs a target page set or a dash with each question. Tests use controlled model responses for citation handling and abstention. Among 91 questions with target pages, 83 retrieved at least one target page in the packed excerpts. The other 41 check unsupported questions. A page hit alone cannot establish that the answer is correct.

Before the retrieval changes, the eight page misses covered the WhatsApp number, next cohort, Accelerator fee, FDE roadmap, fresher eligibility, coding prerequisites, beginner suitability and upcoming batches. In one of nine topic switches, moving from mentorship to Vijender’s education retrieved the biography but omitted Guwahati. Both checks reproduced the same gaps on `dfc953c`. The regression suite now requires all 91 target pages to be represented and checks all nine topic switches without exceptions.
