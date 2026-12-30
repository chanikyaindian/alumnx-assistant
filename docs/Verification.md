# Alumnx Assistant verification

## Assignment checklist

| Participant guide | What to review | Verification |
| --- | --- | --- |
| Scope 1, knowledge and conversation | Ask about the Accelerator and follow up about fees. Ask for a seat count, then switch to mentorship. | Reviewed source labels, explicit missing answers, persistent history, follow-up and topic change tests |
| Scope 1, usage | Click the token count below an answer and open Usage in the header. | Input, output and estimated USD by stage, response and conversation. Provider failures without usage metadata are excluded. |
| Scope 2, uploads | Choose the paperclip and attach Sample-Resume.pdf or a text-based Word file. | PDF checked against live providers. DOCX tested with a synthetic file. Legacy DOC support has no live fixture. |
| Scope 2, recommendations | Search by role or use the uploaded profile. Inspect the ranking explanations and open a returned link. | Two read-only MCP searches. Provider links are deduplicated and ranked locally. |
| Scope 3, feedback | Mark replies Happy, Neutral or Not happy. Select the same rating again to clear it. | A human rating replaces the inferred label in analytics. Clearing it restores the inferred label. |
| Scope 3, analytics | Open Analytics and inspect a chat. Try Operator view with the local token. | Categories, satisfaction, human and AI distributions, tokens and costs by chat. Operator authorization and workspace isolation tested. |
| Section 5, deliverables | Architecture.pdf, README.md and the local 2 minute 36 second narrated Walkthrough.mp4 | The video illustrates the flow and is distributed separately. The README links to the hosted app and the diagrams. |

## 30 December 2026 · Overview and hybrid retrieval

The app searches 50 reviewed entries from the 17-page Alumnx AI Labs Overview. A separate entry for the Talent Hunt fee comes from the original knowledge base, section 6. The Overview does not specify that fee.

All five live checks passed using the configured Gemini and Alumnx MCP services.

| Check | Result |
| --- | --- |
| Gemini founder question | Selected the correct founder entry |
| Local MiniLM and Gemini | Retrieved and selected the portfolio advice for "How do I catch a recruiter's eye with my work?" |
| Gemini skill review | Prioritized four skills found in the fictional sample |
| MCP keyword search | Returned five unique HTTPS job links |
| MCP sample résumé search | Returned five unique HTTPS job links, each with at least one skill in common with the sample |

The three Gemini requests used 350 input and 71 output tokens for an estimated $0.000194. The searches were read-only. Shared skills confirm overlap, but job eligibility and listing availability still need individual review.

In a separate browser check after restarting the server, "Who got hired by DataBeat?" returned Deepanshu Sonwane, AI Engineer at DataBeat, with the Success stories citation on pages 14–15. The chat displayed 99 tokens and an estimated $0.00003975.

The local suite passed 274 tests with MiniLM available. With semantic search disabled, 269 passed and five model-specific tests were skipped. The regression suite includes unsupported claims about a Delhi campus and a cofounder. These checks measure behavior on the tested questions only.

## Earlier run on 30 December 2026

The live script passed all four checks. Gemini identified the founder with 155 input and 25 output tokens. The skill review selected four existing skills with 76 input and 34 output tokens. Combined estimated model cost was $0.00014625 for the standalone run. The keyword search and the fictional profile search each returned five unique HTTPS links. Every profile result shared at least one detected skill.

A separate browser upload of Sample-Resume.pdf with Gemini enabled selected Python, SQL, ETL and PostgreSQL. The usage dialog reported 110 tokens and an estimated $0.00007 for this upload. Alumnx returned five matches led by the Data Engineer role at Ai Palette. The test used the provided job links without submitting applications.

After the live run, the local code received additional topic-switch checks and a change to avoid repeating the same skills in job explanations. The earlier offline suite passed 225 tests, including 132 single-question cases, six conversations and 24 topic switches. The Node UI checks and isolated server restart check passed. The local operator token worked with a disposable test database. The question set measures regression coverage. Unusual phrasing, ambiguous follow-ups and unfamiliar skills can still be missed.

## 29 December 2026 · Local Windows review · Python 3.11

### Live provider checks

The standalone test verified the founder answer with Gemini, using 200 input and 25 output tokens. The keyword and résumé searches each returned five distinct HTTPS links. All five résumé matches included a shared skill. The fictional PDF in this directory was the only résumé used in the live check.

### Browser walkthrough

- The assistant answered the Accelerator question from its reviewed source during a Gemini fallback. “What does it cost?” returned both plans, ₹20,060 and ₹25,000. The model reported 209 input and 25 output tokens.
- Reloading preserved the thread and its Happy rating. Opening Analytics showed the user-provided rating separately from the inferred responses.
- “Find AI Engineer jobs” returned five listings. Uploading the sample PDF extracted the Data Engineer role, a B.Tech, six months of experience and eight skills. The portal returned five matches.
- After restarting the app, a repeat search used the saved profile. [Ai Palette’s Data Engineer role](https://alumnx.com/jobs/54c74aac) was first before and after the ranking change. Opening that result on the portal confirmed Bengaluru and 0–2 years. The other four destinations were not individually audited. Availability can change.
- At a 390 × 844 viewport, returning from Analytics to New chat originally collapsed the input. The corrected input measured 24 CSS pixels and accepted a question. Gemini timed out, the source-backed founder answer appeared with a fallback label, and the next cohort question succeeded with 301 reported tokens.
- Final browser totals were three chats and seven turns, including one human rating and six inferred ratings. Two successful Gemini turns accounted for 535 reported tokens and an estimated $0.00019625. Unmetered timeouts are excluded. The standalone test is separate from these totals. These ratings are test activity and do not measure real user satisfaction.

### Repeatable checks

Run the commands in the README from the project root. The original Python suite passed 55 tests. The Node rendering smoke test and the two-start package check passed. The latter verifies service health, static assets, session isolation and SQLite persistence using installed dependencies. No Docker runtime was available to build an image. No external deployment or submission was performed.
