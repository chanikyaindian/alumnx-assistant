# Alumnx Assistant pre-deployment retest

30 December 2026 | Python 3.11 on Windows | Local FastAPI service

All four findings from the first walkthrough were addressed. External services can still time out. The app now limits the wait for Gemini and preserves reviewed answers during an outage.

## Results

| Check | Final result |
|---|---|
| Automated tests | 371 passed, including 10 new regression cases. Node rendering checks passed. |
| Offline question bank | 50/50 supported prompts answered with expected source content and 20/20 unsupported prompts declined. This is a regression set, not an estimate of accuracy on new user questions. |
| Live integrations | 5/5 passed, including Gemini evidence selection, MiniLM with Gemini, skill review and both read-only MCP searches. |
| Browser walkthroughs | 47 checks passed with providers enabled and 41 passed with providers disabled. Chromium used 1366 x 865 and 390 x 844 viewports. |
| Search results | Five keyword results, two fictional PDF matches and three fictional DOCX matches. Cards contained distinct HTTPS links and matching reasons within each result set. |
| Analytics | After six turns the connected dashboard showed two explicit ratings and four estimates. Its 598 tokens and estimated $0.0002495 agreed with the recorded replies. The complete connected walkthrough had an estimated $0.00041825 of reported usage, excluding separate tests. |
| Persistence | The isolated package started twice. Browser isolation, saved history, topic changes and context after restart passed. Clearing a rating restored its estimated sentiment. |

## Reproducing the fixes

1. Ask whether Alumnx has an office in Pune. The reply states the location is unconfirmed and cites the Hyderabad office. A reference to the founder's education no longer supplies office evidence.
2. Ask about Accelerator fees and then ask whether the more expensive plan guarantees a job. The answer states there is no guarantee. Ask how to sign up for mentorship. The answer explains the application requirement and gives Alumnx contact details. Both paths work offline.
3. Upload a fictional Data Engineer DOCX with two years of experience, Python and SQL. Two Heizen listings had different portal links. One showed 2-5 years and FastAPI. The other showed 0-4 years and JavaScript and TypeScript. Results depend on current portal inventory.
4. The local index initializes at startup. The first Accelerator overview took 0.3 seconds after startup in the final connected browser run. The pricing follow-up used Gemini and took 3.4 seconds. These are individual observations. The six-second budget covers the Gemini request and optional retry, excluding startup, local processing and job searches.

An intermediate test found a single timeout could delay unrelated requests. The final version separates evidence selection from skill review. Simulated HTTP 503 responses and timeouts verified the fallback, pause and recovery behavior. The final live service checks passed.

## Hosted verification

The deployed HTTPS app passed 47 Chromium checks with live providers. The walkthrough used a clean browser workspace and a second browser context to verify isolation. It covered pricing follow-ups, an unsupported refund question, token and cost totals, rating changes, PDF and DOCX uploads, keyword and resume matches, distinct job cards, the mobile layout, and deletion. The hosted dashboard totals matched the responses. The test workspace was cleared afterward.

The hosted service uses a Modal image. The separate Dockerfile, production concurrency and physical mobile devices were not tested. Mobile checks used Chromium emulation.
