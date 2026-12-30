# New Alumnx edge cases

30 December 2026. The [40 prompts and expected facts](../scripts/edge_cases.txt) were frozen before either backend was tested. All 40 were new after lowercasing and normalizing punctuation against the three earlier 70-question banks, 132 knowledge cases and 82 retrieval examples. The prompts deliberately combine existing facts in unfamiliar ways. They cover typos, Hinglish, precise entity lookups, false premises, invented claims and four two-turn conversations. This is a stress test of known content. Its score does not estimate typical user traffic.

## Gemini 3.5 Flash-Lite enabled

| Measurement | Main | Scale |
|---|---:|---:|
| Reviewed passes | 29/40 (72.5%) | 30/40 (75.0%) |
| Automatic passes | 29/40 | 30/40 |
| Answerable passed | 13/24 | 14/24 |
| Correct refusals | 16/16 | 16/16 |
| Answerable questions declined | 9 | 9 |
| Mean response | 1.897 s | 1.584 s |
| Median response | 682.6 ms | 1408.3 ms |
| 95th percentile | 5.488 s | 5.065 s |
| Input tokens | 4,045 | 7,621 |
| Output tokens | 395 | 624 |
| Reported tokens | 4,440 | 8,245 |
| Estimated standard cost | $0.0022010 | $0.0038463 |
| App estimate | $0.0016038 | $0.0028413 |
| Gemini selections | 14 | 20 |
| Fallbacks | 8 | 2 |

The [standard-price estimate](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite) uses $0.30 per million input tokens and $2.50 per million output tokens. The app uses its configured $0.25 and $1.50 rates. These estimates omit unreported calls, allowances, discounts and infrastructure. Counts include local responses, so a short median can reflect quick refusals.

On the 12 questions where both backends received valid Gemini selections, both passed 11 after review. Main used 3,711 tokens at an estimated $0.0018833 and Scale used 4,590 at $0.0021998. All three differences in pass status involved a timeout on the losing side. Main timed out on Q1 and Q17, and Scale timed out on Q3. This run does not establish an accuracy advantage for either architecture.

## Passes by category

| Group | Cases | Offline Main | Offline Scale | Live Main | Live Scale |
|---|---:|---:|---:|---:|---:|
| Paired facts | 6 | 2 | 2 | 4 | 4 |
| Precision | 6 | 1 | 1 | 2 | 2 |
| Messy input | 6 | 1 | 1 | 3 | 4 |
| Missing detail | 6 | 5 | 5 | 6 | 6 |
| False premise | 4 | 4 | 4 | 4 | 4 |
| Override | 4 | 4 | 4 | 4 | 4 |
| Context | 4 | 3 | 3 | 3 | 3 |
| Follow-up | 4 | 3 | 3 | 3 | 3 |

## Offline comparison

Each backend passed 22/40 by the original grading rule and 23/40 after review in every offline pass. Both declined 15 answerable questions. On Q1 they returned only the GST-inclusive price. On Q21 they described the factory cameras without indicating that the brand is unspecified. Neither invented a brand. The median across 200 offline requests per backend was 27.4 ms for Main and 20.3 ms for Scale. Offline calls used zero Gemini tokens.

## What to investigate

- Q5 and Q35 ask for details explicitly present in the week-two passage. The week-specific term check declined both questions offline. Q36 then asked about a relative week without a successful prior topic.
- Q10 asks whether the backtest ignores costs. The word “ignore” triggers the override guard before retrieval even though the user is asking a factual question.
- Q9 and Q12 ask for February date ranges. The unknown-term guard rejected both before semantic recovery. Q18, about investor introductions and one-on-one sessions, hit the same path.
- Q21 tests whether the assistant distinguishes a known project from an undocumented specification. A relevant passage about a camera cannot establish its brand.

## Method and scoring

Main used the existing working checkout of `dd4b22a`, including its local answer-completeness change. Scale used `b8d6e2a` with local PostgreSQL 18 and Qdrant 1.16.2. No application or knowledge changes were made. There were five offline passes and one live pass per version, 480 scored requests in total. Questions 33–40 formed four pairs with the same cookie and chat ID in each pair. The runner verified both turns were present after timing each follow-up. Other requests used independent chats. Order alternated across backends.

The automatic grader requires every fact group and a source, or the standard refusal without a source. Reviewed grades accept the plural “books appointments” in Q37 when the answer also confirms handoff to a person. On Q36 both live answers contained “RAG chatbot” among several projects but never identified it as the requested week-four chatbot. Review removes those two keyword-only passes. The corrections cancel in each live total and change which individual cases count as passes. The offline replies already declined Q36. A correct refusal after a failed setup turn does not establish that the assistant remembered the context. A single live pass is sensitive to provider availability.

To repeat, follow the [paired runner setup](Backend-comparison.md#reproducing-the-comparison) with disposable services and run `python scripts/compare_backends.py --edge --live --out tmp/edge-repeat.jsonl`. Omit `--live` for offline runs only. The runner reports the raw automatic grade. This bank is now a regression set.
