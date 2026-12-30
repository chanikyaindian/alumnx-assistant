# Alumnx backend comparison

30 December 2026. The two backends received the same [70 regression questions](../scripts/evaluation.txt). Main used the working copy of `dd4b22a` with the local answer-completeness change. Scale used `78f185f` with the same fix, a local PostgreSQL 18 server and Qdrant 1.16.2. The experiment made 840 scored requests on one Windows machine.

## With Gemini 3.5 Flash-Lite enabled

| Measurement | Main | Scale |
|---|---:|---:|
| Overall | 68/70 (97.1%) | 70/70 (100%) |
| Answerable | 48/50 | 50/50 |
| Correct refusals | 20/20 | 20/20 |
| Mean latency | 2.209 s | 2.209 s |
| Median latency | 1.742 s | 1.903 s |
| 95th percentile | 6.067 s | 6.017 s |
| Input tokens | 14,932 | 13,782 |
| Output tokens | 1,501 | 1,067 |
| Total reported tokens | 16,433 | 14,849 |
| Estimated standard cost | $0.0082321 | $0.0068021 |
| Configured app estimate | $0.0059845 | $0.0050460 |
| Accepted Gemini selections | 44 | 34 |
| Timeouts | 8 | 12 |
| Skipped during cooldown | 0 | 6 |
| Local decisions without a fallback | 18 | 18 |

Main returned the course dates for question 22 and omitted the requested demo day, 27 February. For question 30 it named the AI Orchard Agent but omitted computer vision and the harvest report. Both misses came from selecting incomplete excerpts after finding the relevant passage. Scale included the required details in both cases. The two answers account for the entire score difference. Both versions passed every case that used a fallback.

Scale reported 17.4% less estimated spending across the run, but received ten fewer Gemini selections. Requests that timed out could still be billed without returning token counts. The estimates use [Google’s standard text rates](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite) of $0.30 per million input tokens and $2.50 per million output tokens. The application configuration used $0.25 and $1.50. Both estimates exclude infrastructure, free allowances and discounts.

### The 29 questions with successful Gemini responses on both sides

| Measurement | Main | Scale |
|---|---:|---:|
| Passed | 27/29 | 29/29 |
| Median latency | 2.012 s | 2.193 s |
| Input tokens | 9,520 | 11,666 |
| Output tokens | 984 | 887 |
| Total tokens | 10,504 | 12,553 |
| Estimated standard cost | $0.0053160 | $0.0057173 |

Scale used 74 additional input tokens on each matched question, consistent with the longer system instruction. Its total tokens increased by 19.5% and its standard cost increased by 7.5% on these pairs. This subset controls for missing provider responses but can favor requests that were easier to complete.

## Offline

| Measurement | Main | Scale |
|---|---:|---:|
| Passed in each of five runs | 70/70 | 70/70 |
| Mean latency | 44.9 ms | 16.8 ms |
| Median latency | 23.1 ms | 11.3 ms |
| 95th percentile | 94.3 ms | 39.0 ms |
| Gemini tokens and estimated model cost | 0 / $0 | 0 / $0 |

Both versions returned identical offline text for every question. Scale had a lower median time for each of the 70 questions. Both slowed down on pass five, which raised the pooled means and tail latencies. All observations were retained.

The benchmark measures the entire backend, including different storage and lexical retrieval implementations. It cannot isolate the effect of Qdrant or the system prompt. The set has been used in development, and a single serial live pass does not establish performance on unseen questions or concurrent traffic. The local results support keeping reviewed answers available when the provider is slow. Test fresh questions and concurrent load before choosing a deployment architecture.

## Reproducing the comparison

The [paired runner](../scripts/compare_backends.py) uses a sibling `alumnx` checkout for Main. Pass `--main PATH` to use another checkout. Install `requirements-scale.txt` in the Scale environment, prepare MiniLM and point `TEST_POSTGRES_DSN` and `TEST_QDRANT_URL` at **disposable local services**. Use a dedicated database because the runner inserts synthetic conversations. The benchmark indexes the reviewed corpus and uses a temporary SQLite file for Main. The local Qdrant test service runs without a key.

Run from the Scale checkout. The default runs five offline passes. Add `--live` to follow them with a Gemini pass using the baseline model, credential and token prices. Each live pass consumes provider quota. The runner disables the jobs portal and does not use résumés.

```powershell
python scripts/compare_backends.py --live --out tmp/new-run.jsonl
python scripts/compare_backends.py --report tmp/new-run.jsonl
```

Use a new output filename for each run. The second command reads saved observations and does not contact providers. Its cost field uses the configured prices. To reproduce the standard-price estimate for Gemini 3.5 Flash-Lite, multiply input tokens by $0.30 and output tokens by $2.50, add the products and divide by one million.

The runner checks that the two copies of the evaluation set, grader, knowledge and example questions match byte for byte. It sends one request at a time in alternating order, using an independent browser and chat for each question. Timings start just before the in-process HTTP request and stop after the response, including the database write, Gemini call and any retries. Model preparation, startup, quota pauses, browser rendering and network travel between a user and the service are excluded. One unscored semantic request warms each backend.

The grader checks the required phrases and the presence of a source for answerable questions. An unsupported request passes only with the standard refusal and no sources. Offline statistics pool all 350 observations per backend. The 95th percentile uses nearest rank. The matched subset retains a question only when both applications accepted a Gemini selection, including a valid decision to abstain. Fallbacks remain in the end-to-end scores.
