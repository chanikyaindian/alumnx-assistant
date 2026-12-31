# Optimized Main and Scale

31 December 2026. Both backends answered the [same 40 edge cases](../scripts/edge_cases.txt) as the [previous PDF benchmark](PDF-benchmark.md). The prompts informed the optimizations, so these results measure regressions on known questions. They do not estimate general accuracy or concurrent capacity.

## Live results

| Version | Automatic | Source review | Mean ms | Median ms | p95 ms | Input | Output | Total tokens | Estimated USD | Timeouts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Main before | 30/40 | 30/40 | 1,805.0 | 1,380.3 | 5,716.2 | 5,132 | 557 | 5,689 | 0.0029321 | 5 |
| Main after | 39/40 | 40/40 | 472.9 | 15.8 | 2,937.4 | 1,752 | 211 | 1,963 | 0.0010531 | 1 |
| Scale before | 30/40 | 38/40 | 3,358.7 | 3,355.8 | 5,669.0 | 19,018 | 557 | 19,575 | 0.0070979 | 11 |
| Scale after | 30/40 | 40/40 | 286.7 | 19.9 | 1,747.5 | 1,829 | 101 | 1,930 | 0.0008012 | 0 |

Mean and median include local replies and provider waits. Each live question ran once per backend. The two measurements took place at different times, so provider performance can also affect the change. The [Google standard rates](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) used throughout are $0.30 per million input tokens and $2.50 per million output tokens. Charges for timed-out requests can be missing from usage. Estimates exclude hosting and storage.

- Main reduced mean response time by 73.8%, reported tokens by 65.5% and estimated cost by 64.1%. Gemini completed 5 selections. One request fell back to local retrieval after a timeout. The run gained 10 reviewed passes and lost none.
- Scale reduced mean response time by 91.5%, reported tokens by 90.1% and estimated cost by 88.7%. Gemini completed 5 selections. No requests required fallback. The run gained 2 reviewed passes and lost none.

## Offline results

Five passes per backend, 200 requests each. Neither backend used Gemini tokens. Scores count each distinct edge case once. The separate 70-question bank uses the original automatic grader in a local check.

| Version | Automatic | Source review | Mean ms | Median ms | p95 ms | 70-question check |
|---|---:|---:|---:|---:|---:|---:|
| Main before | 22/40 | 23/40 | 35.2 | 29.9 | 62.3 | 70/70 |
| Main after | 39/40 | 40/40 | 16.4 | 14.2 | 24.2 | 70/70 |
| Scale before | 29/40 | 37/40 | 56.3 | 55.4 | 89.6 | 29/70 |
| Scale after | 30/40 | 40/40 | 17.7 | 19.2 | 27.1 | 38/70 |

## Scoring and reproduction

Automatic checks require literal phrases and a source for factual replies, or the expected refusal without citations. Source review checks the actual answers for equivalent wording, complete comparisons and the requested week. The PDF uses abbreviations such as Jan and numeric durations such as 6 months. The automatic grader expects January and six months. Q12 gets credit for identifying the weekday range and separating the Saturday approval step. Excluding that ambiguous question gives 39/39 for Main and 39/39 for Scale.

The automatic score also retained every previous pass. Scale now supplies both plan rows for Q3 and both dated submission steps plus the cutoff time for Q17. The literal grader still misses these table and date formats. On Main, Q37 uses the plural “appointments” and describes the handoff to a person. That phrasing accounts for Main’s one-point difference between automatic and reviewed scores. Scale’s other live wording differences were on Q2, Q5, Q9–12, Q16 and Q33.

The 70-question offline check measures phrase matches only. Scale still misses many ordinary questions. For example, the support-email question returns the mentorship support channels and omits the contact address. This bank deserves separate review before using the edge results to choose a deployment.

Scale at `e71bf0e` precomputes search features, joins complementary rows, answers strong matches locally and limits uncertain requests to four excerpts. Main at `c422cb3` includes the existing uncommitted answer-completeness edits during measurement. It precomputes BM25 weights and resolves concrete facts and relative weeks locally. Both use Gemini 3.5 Flash-Lite when needed.

Use the [previous setup and runner](PDF-benchmark.md#reproduction) with a fresh output path. The final run used fresh stores on PostgreSQL 18 and Qdrant 1.16.2 for Scale and SQLite for Main. Request order alternates. Warm latency includes retrieval, model calls and storage. Indexing, quota pacing and startup are excluded. There were four paired follow-ups and no response-cache hits. Earlier development runs, including a partial log with 475 requests, are excluded from the table and cost estimates.

Question bank SHA-256 `b99afbf42d5562cd3579d5aaa5edaf2401d37a303a9652c9c5c4875da039748d`
