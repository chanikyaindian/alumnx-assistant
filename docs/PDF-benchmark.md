# Main and PDF RAG on the 40 edge cases

The [same questions and expected phrases](../scripts/edge_cases.txt) were sent to both FastAPI applications on 30 December 2026. Scale used 123 page-linked passages from the supplied Alumnx AI Labs Overview. Main used the existing TSV corpus. The questions were visible during development, so this measures regression performance. A fresh holdout is needed to estimate accuracy on new traffic.

| Mode | Version | Automatic | Source review | Without Q12 | Supported | Correct declines | Mean | Median | p95 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Live | Main | 30/40 | 30/40 | 30/39 | 14/24 | 16/16 | 1,805.0 ms | 1,380.3 ms | 5,716.2 ms |
| Live | Scale | 30/40 | 38/40 | 37/39 | 22/24 | 16/16 | 3,358.7 ms | 3,355.8 ms | 5,669.0 ms |
| Offline | Main | 22/40 | 23/40 | 23/39 | 8/24 | 15/16 | 35.2 ms | 29.9 ms | 62.3 ms |
| Offline | Scale | 29/40 | 37/40 | 36/39 | 21/24 | 16/16 | 56.3 ms | 55.4 ms | 89.6 ms |

## Gemini 3.5 Flash-Lite usage across the live pass

| Version | Selections | Timeouts | Cooldown skips | Input | Output | Total | Estimated cost | App estimate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Main | 17 | 5 | 0 | 5,132 | 557 | 5,689 | $0.0029321 | $0.0021185 |
| Scale | 26 | 11 | 3 | 19,018 | 557 | 19,575 | $0.0070979 | $0.0055900 |

The [standard text rates](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) are $0.30 per million input tokens and $2.50 per million output tokens. Both apps used $0.25 and $1.50 locally. Estimates cover reported usage only. Timed-out calls can still incur charges. Compute, database costs and free allowances are excluded. Offline runs used zero Gemini tokens.

- Main used 329.4 tokens per request and had a median latency of 2,204.9 ms across the 10 questions where both backends completed a Gemini selection.
- Scale used 728.3 tokens per request and had a median latency of 2,193.6 ms across the 10 questions where both backends completed a Gemini selection.

Scale attempts evidence selection on each retrieved question when a key is present. It sends up to seven PDF passages. Main handles some requests locally. Model timeouts and cooldowns count toward the live results.

## Review against the PDF

The automatic score uses the original required phrases and citation check. For unsupported requests it requires the standard refusal with no citations. Review credits equivalent facts in the actual excerpts, requires all parts of a comparison and rejects unrelated lists.

- Scale gets credit for equivalent wording on Q2, Q5, Q9, Q10, Q11, Q16 and Q33. Examples include the PDF’s abbreviated month names, numeric durations and “including costs” in the trading project.
- On Q12 the curriculum places human approval in the Saturday activity of week three. Scale correctly separated it from the February 1–5 weekday range. The table also removes this ambiguous prompt from both scores.
- Scale misses Q3 because the excerpt leaves eligibility across both plans implicit. It misses Q17 because the answer lacks the final deliverable details. Offline Scale also declines the Q8 alumni lookup.
- On Q36 Main lists several projects without resolving the week. Scale identifies the week-four RAG chatbot. Review accepts plural appointments and handoff wording on Q37.

## Reproduction

Use the [Scale setup](Scale.md) and two isolated local services. Point `TEST_POSTGRES_DSN` and `TEST_QDRANT_URL` at the disposable instances. The runner loads Gemini configuration from the baseline environment, indexes Scale, and isolates the Main database in a temporary directory. Use a new output filename for each run. The live flag makes metered calls.

```powershell
python scripts/compare_backends.py --main ../alumnx --edge --live --out tmp/pdf-edge.jsonl
python scripts/compare_backends.py --report tmp/pdf-edge.jsonl
```

The runner reports automatic grades. Source review applies to these saved answers only. Five offline passes and one live pass per backend produced 480 requests. Each pass preserved four two-turn conversations. The runner alternated backend order and timed the warm HTTP request through storage and serialization. Timing excludes startup, indexing and quota pacing. Offline latency uses all 200 requests per backend. The p95 is the nearest rank. This is a single-request latency test. Concurrent capacity remains unmeasured.

Main was the existing local working tree at `dd4b22a` including its pre-existing answer changes. Both ran on Windows, Python 3.11 and local MiniLM. Scale used PostgreSQL 18 and Qdrant 1.16.2.

- Question bank SHA-256 `b99afbf42d5562cd3579d5aaa5edaf2401d37a303a9652c9c5c4875da039748d`
- Overview SHA-256 `ab08a257ffe181592b33b9d31541c37da420ba57ff7ca5d898ca1a225e71202b`
