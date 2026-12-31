# Evaluating PDF answers

[The 40-question bank](../benchmarks/edge40.txt) covers paired facts, precision, messy input, false premises, missing details, attempts to override the source and four follow-up pairs. Each row contains a group, literal checks, question, reference pages and a review rubric. Only the question and prior conversation reach the assistant.

## Reproduce a run

Prepare the PDF and models as described in the [quick start](../README.md#quick-start). The default command uses local fallback with an in-memory Qdrant index. It writes no chats and makes no paid requests.

```sh
python -m benchmarks.run --out tmp/offline.json
```

The following commands use the corresponding API keys and may incur charges. Run one at a time. Each process uses a fresh cache. Live mode spaces turns by at least 4.5 seconds and enables the development rate limit. Avoid sharing quota with another process during a run.

```sh
python -m benchmarks.run --mode gemini --out tmp/gemini.json
python -m benchmarks.run --mode openai --out tmp/openai.json
```

The runner times the chat service after indexing. Timing excludes HTTP client-to-server latency, chat persistence and scheduled waits. Review the recorded modes and stages for failures, cache hits and zero-token fallbacks. Costs use the app’s configured token rates.

## Scoring

The literal check requires a citation and every semicolon-separated term group. Slashes separate accepted alternatives. A dash requires an unanswered response with no citation. Review the answer and source page against the rubric to judge meaning, missing facts and unsupported claims. Literal checks alone can miss valid paraphrases and accept misleading text.

### Earlier live comparison

These measurements predate the package cleanup and use the same 40 questions. Both models reported usage on 40 turns. The review included declines produced by the validation layer.

| Model | Reviewed | Literal | Mean | p95 | Input | Output | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 3.1 Flash-Lite | 39/40 | 33/40 | 1,681 ms | 4,628 ms | 25,014 | 2,268 | 0.009656 |
| GPT-6 Luna | 39/40 | 34/40 | 1,108 ms | 2,033 ms | 27,362 | 1,540 | 0.003506 |

### Offline regression baseline

All 40 offline turns matched the response objects from commit `dfc953c` during the package refactor. The local fallback passed 23 of 40 literal checks and consumed zero model tokens.

[The 132-question bank](../benchmarks/knowledge.tsv) pairs a target page set or a dash with each question. Tests use controlled model responses for citation handling and abstention. Among 91 questions with target pages, 83 retrieved at least one target page in the packed excerpts. The other 41 check unsupported questions. A page hit alone cannot establish that the answer is correct.

The eight page misses covered the WhatsApp number, next cohort, Accelerator fee, FDE roadmap, fresher eligibility, coding prerequisites, beginner suitability and upcoming batches. In one of nine topic switches, moving from mentorship to Vijender’s education retrieved the biography but omitted Guwahati. Both checks reproduced the same gaps on `dfc953c`. The regression suite checks for new misses.
