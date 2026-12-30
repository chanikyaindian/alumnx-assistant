"""In-memory resume processing and read-only Alumnx MCP client."""

import asyncio
import json
import os
import re
from urllib.parse import urlsplit

import httpx

from .routing import MODE
from .profiles import analyze, parse_profile, extract, profile_text, degrees

KEYWORD = "search_jobs_by_keyword"
RESUME = "search_jobs_by_resume"


def arguments(schema, tool, value):
    if tool not in (KEYWORD, RESUME):
        raise ValueError
    props = schema.get("properties", {})
    wanted = (
        "resume|cv|text|profile|content"
        if tool == RESUME
        else "keyword|query|search|term|role|title"
    )
    key = next(
        (
            k
            for k in props
            if re.search(wanted, k, re.I) and props[k].get("type", "string") == "string"
        ),
        None,
    )
    if not key:
        raise ValueError
    args = {key: value}
    for name in schema.get("required", []):
        if name == key:
            continue
        if name in ("limit", "pageSize", "page_size", "top_k"):
            args[name] = 15
        elif name == "page":
            args[name] = 1
        elif "default" in props[name]:
            args[name] = props[name]["default"]
        else:
            raise ValueError
    return args


def rows(obj):
    """Accept structured results, JSON text and human-readable markdown lists."""
    if isinstance(obj, list):
        for part in obj:
            yield from rows(part)
    elif isinstance(obj, dict):
        d = {re.sub("[^a-z0-9]", "", k.lower()): v for k, v in obj.items()}

        def pick(names):
            return next((str(d[k]).strip() for k in names.split() if d.get(k)), "")

        url = pick(
            "joblink joburl jobdetailurl jobdetailsurl jobposturl link url applylink applyurl applicationurl applicationlink redirecturl"
        )
        title = pick("title jobtitle role position designation name")
        if url and title:
            yield {
                "title": title[:125],
                "url": url,
                "company": pick("companyname company organization employer")[:100],
                "location": pick("location joblocation city workmode")[:85],
                "experience": pick("experience experiencerange experiencerequired")[:55],
                "detail": str(obj)[:9000],
            }
        else:
            for k, v in obj.items():
                if isinstance(v, (dict, list)) or k in (
                    "text",
                    "data",
                    "result",
                    "content",
                    "message",
                    "jobs",
                ):
                    yield from rows(v)
    elif isinstance(obj, str):
        clean = re.sub(
            r"^.*?\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$",
            "",
            obj.strip(),
            flags=re.S,
        )
        try:
            decoded = json.loads(clean)
        except ValueError:
            decoded = None
        if isinstance(decoded, (list, dict)):
            yield from rows(decoded)
            return
        prev = 0
        for match in re.finditer(r"https://[^\s<>)\]]+", obj):
            part = obj[prev : match.start()].replace("*", "")
            prev = match.end()
            headings = re.findall(
                r"(?:^|\n)\s*(?:#+\s*)?(?:\d+[.)]|(?:job )?title:)\s*([^\n]+)",
                part,
                re.I,
            )
            links = re.findall(r"\[([^\]]+)\]\($", part)
            lines = [
                line.strip(" #-·\t")
                for line in part.splitlines()
                if line.strip(" #-·\t")
            ]
            title = (headings or links or lines[:1] or [""])[-1].strip()
            title = re.sub(r"^\[|\]\($", "", title)

            def field(label):
                # MCP may put several labelled fields on one pipe-delimited line.
                found = re.search(
                    r"(?im)(?:^|\|)[ \t\-•]*" + label + r":[ \t]*([^|\r\n]+)", part
                )
                return found[1].strip()[:90] if found else ""

            if title:
                yield {
                    "url": match[0].rstrip(".,;"),
                    "title": title[:125],
                    "company": field("company"),
                    "location": field("location"),
                    "experience": field("experience"),
                    "detail": part,
                }


def experience_fit(profile, title, detail):
    """Use the lower bound for a range, and avoid matching words like 'internal'."""
    experience = profile.get("experience", "").lower()
    amounts = re.findall(r"(\d+(?:\.\d+)?)\s*(years?|yrs?|months?)", experience)
    if amounts:
        years = sum(
            float(n) / (12 if unit.startswith("month") else 1) for n, unit in amounts
        )
    elif experience in {"internship", "entry level"}:
        years = 0
    else:
        return 0, ""
    requirement = re.search(
        r"\b(\d{1,2}(?:\.\d+)?)(?:\s*(?:to|[-–—])\s*\d{1,2})?\s*\+?\s*(yrs?|years?|months?)\b",
        detail,
        re.I,
    )
    senior = re.search(r"\b(?:senior|sr|principal|staff|lead|director)\b", title, re.I)
    if (
        requirement
        and float(requirement[1])
        / (12 if requirement[2].lower().startswith("month") else 1)
        > years
    ):
        return -45, f"Experience gap: listing mentions {requirement[0]}"
    if years >= 2 and re.search(
        r"\b(?:intern|internship|trainee|freshers?)\b", title, re.I
    ):
        return -30, "Listing targets students or fresh graduates"
    if years < 2 and senior:
        return -40, "Check seniority requirements"
    if years < 2 and (
        requirement
        or re.search(
            r"\b(?:junior|intern|internship|fresher|entry[ -]level|graduate trainee)\b",
            detail,
            re.I,
        )
    ):
        return 25, "Early-career role"
    return 0, ""


def role_words(text):
    text = text.casefold()
    for pattern, term in [
        (r"\bmachine learning\b", "ml"),
        (r"\bartificial intelligence\b", "ai"),
        (r"\bforward deployed\b", "fde"),
        (r"\bengineering\b", "engineer"),
        (r"\binternships?\b", "intern"),
        (r"\bsde\b", "software engineer"),
        (r"\b(back|front)[ -]end\b", r"\1end"),
        (r"\bfull[ -]stack\b", "fullstack"),
    ]:
        text = re.sub(pattern, term, text)
    return set(re.findall(r"[a-z0-9]+(?:\+\+|#)?", text))


def location_fit(query, item):
    """Require evidence for a requested work mode. Never infer remote from silence."""
    where = item.get("location", "")
    detail = " ".join((where, item["title"], item["detail"].replace(item["url"], "")))
    mode = MODE.search(query)
    reason = ""
    if mode:
        hybrid = re.search(r"\bhybrid\b", detail, re.I)
        onsite = re.search(r"\bon[ -]?site\b", detail, re.I)
        remote = re.search(
            r"\b(?:remote|work from home|wfh)\b(?![\x27\x22]?\s*:\s*(?:false|0))",
            detail,
            re.I,
        )
        requested = mode[1].lower()
        if requested == "hybrid":
            if not hybrid:
                return None
            reason = "Hybrid"
        elif requested.startswith("on"):
            if not onsite or hybrid:
                return None
            reason = "On-site"
        else:
            if (
                not remote
                or hybrid
                or onsite
                or re.search(
                    r"\b(?:not|no|non|isn't)[ -]+(?:fully )?(?:remote|wfh|work from home)\b",
                    detail,
                    re.I,
                )
            ):
                return None
            reason = "Remote"
    city = re.search(r"\bin (.+)$", MODE.sub("", query).strip(), re.I)
    if city:

        def normalized(value):
            return re.sub(r"\bbangalore\b", "bengaluru", value.casefold())

        target = normalized(city[1])
        if not re.search(
            r"\b" + re.escape(target) + r"\b", normalized(where or detail)
        ):
            return None
        reason = "Location match" + (" / " + reason if reason else "")
    return reason


# Role families are based on the title only. A shared word like "engineer"
# or "data" cannot by itself establish the same occupation.
FAMILIES = {
    "analytics": r"data analy(?:st|tics)|business intelligence|bi (?:analyst|reporting|developer)|power bi",
    "data": r"data (?:engineer|platform|pipeline)|etl (?:developer|engineer)|analytics engineer|big data",
    "frontend": r"front ?end|react(?:js)?|angular|vue",
    "backend": r"back ?end|(?:java|node|django|spring boot|golang) (?:engineer|developer)|server side",
    "ai": r"ai|ml|machine learning|nlp|computer vision|genai|llm|deep learning",
    "devops": r"devops|site reliability|sre|cloud (?:infrastructure|engineer)|platform engineer",
}


def families(title):
    title = re.sub(r"[^a-z0-9]+", " ", title.casefold()).replace(
        "engineering", "engineer"
    )
    return {
        key
        for key, pattern in FAMILIES.items()
        if re.search(r"\b(?:" + pattern + r")\b", title)
    }


def qualification_overlap(education, detail):
    """Credit explicit degree equivalents, never infer a missing qualification."""
    names = {
        "bachelors": "bachelor",
        "masters": "master",
        "bacheloroftechnology": "btech",
        "bachelorofengineering": "be",
        "bachelorofscience": "bsc",
        "bachelorofcommerce": "bcom",
        "masteroftechnology": "mtech",
        "masterofengineering": "me",
        "masterofscience": "msc",
        "masterofcommerce": "mcom",
    }

    def key(value):
        normalized = re.sub("[^a-z]", "", value.casefold())
        return names.get(normalized, normalized)

    offered = {key(degree) for degree in education}
    for degree in degrees(detail):
        required = key(degree)
        if required in offered:
            return True
        if required in {"bachelor", "master"} and any(
            candidate.startswith(required[0]) for candidate in offered
        ):
            return True
    return False


def rank(items, profile=None, query="", *, recommendations=False):
    seen = set()
    results = []
    for item in items:
        url = item["url"]
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or "/mcp/" in url.lower()
            or url in seen
        ):
            continue
        location = location_fit(query, item)
        if location is None:
            continue
        seen.add(url)
        title = re.split(r"\s+at\s+", item["title"], maxsplit=1, flags=re.I)[0]
        desc = item["detail"].replace(url, "")
        jobskills = set(extract(desc))
        has = set((profile or {}).get("skills", []))
        overlap = sorted(jobskills & has)
        tokens = role_words(title)
        query_role = re.split(r"\bin\s+", MODE.sub("", query), maxsplit=1, flags=re.I)[
            0
        ]
        targets = (
            [role_words(query_role)]
            if query_role.strip()
            else [role_words(r) for r in (profile or {}).get("roles", [])]
        )
        sought = max(
            targets, key=lambda t: len(t & tokens) / max(1, len(t)), default=set()
        )
        title_hit = tokens & sought
        # Sparse listings should not get full credit for a single shared keyword.
        coverage = len(overlap) / max(1, len(jobskills))
        breadth = min(len(overlap) / max(1, min(3, len(has))), 1)
        score = 25 * coverage + 35 * breadth
        score += 35 * len(title_hit) / max(1, len(sought))
        if query and sought and tokens == sought:
            score += 15
        reasons = [location] if location else []
        priority = [s for s in (profile or {}).get("priority", []) if s in overlap]
        if priority:
            score += min(8, 2 * len(priority))
            reasons.append("Priority skills: " + ", ".join(priority))
        other = [s for s in overlap if s not in priority]
        if other:
            reasons.append(
                ("Also shared: " if priority else "Shared skills: ")
                + ", ".join(other[:6])
            )
        if title_hit and title_hit == sought:
            reasons.append("Matches your search" if query else "Matches your role")
        elif title_hit - {"engineer", "developer", "analyst", "manager", "intern"}:
            reasons.append("Related role")
        if profile:
            desired = set().union(*(families(r) for r in profile.get("roles", [])))
            offered = families(title)
            same = bool(desired & offered)
            exact = bool(sought and title_hit == sought)
            if recommendations and exact:
                score += 15
            if same:
                score += 24 if not exact else 0
                if not exact:
                    reasons.append("Related specialization")
            delta, explanation = experience_fit(profile, title, desc)
            score += delta
            if explanation:
                reasons.append(explanation)
            if qualification_overlap(profile.get("education", []), desc):
                score += 5
                reasons.append("Qualification mentioned")
            if recommendations:
                # Scoring supports inspecting the full candidate list in tests.
                # The app shows only aligned jobs without known experience gaps.
                if delta < 0:
                    continue
                if not (same or exact):
                    if len(overlap) < 2 or (desired and offered):
                        continue
                    if desired and not re.search(
                        r"\b(?:developer|software|engineer|engineering|sde|intern|analyst|programmer|technical)\b",
                        title,
                        re.I,
                    ):
                        continue
                if not overlap and jobskills and has:
                    continue
        results.append(
            (
                score,
                {
                    **{k: v for k, v in item.items() if k != "detail"},
                    "listed_skills": sorted(jobskills),
                    "why": " · ".join(reasons) or "Suggested by Alumnx Jobs",
                },
            )
        )
    return [r for _, r in sorted(results, key=lambda pair: -pair[0])[:5]]


async def search(query, profile):
    url = os.getenv("ALUMNX_MCP_URL", "").strip()
    if not url:
        return [], "Alumnx Jobs isn’t connected yet. You can browse the portal below."
    if not re.fullmatch(r"https://(?:api\.)?alumnx\.com/mcp/[^\s]+", url):
        return [], "The Alumnx connection needs to be checked."
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    jobs = []
    try:
        async with asyncio.timeout(25), httpx.AsyncClient(
            timeout=20, follow_redirects=False
        ) as http:
            async with streamable_http_client(url, http_client=http) as (
                reader,
                writer,
                _,
            ):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    tools = {
                        t.name: t.inputSchema
                        for t in (await session.list_tools()).tools
                    }

                    async def fetch(method, value):
                        args = arguments(tools[method], method, value)
                        reply = await session.call_tool(method, args)
                        if reply.isError:
                            raise ValueError
                        content = reply.structuredContent or [
                            part.text for part in reply.content if part.type == "text"
                        ]
                        return list(rows(content))

                    pool = await fetch(
                        KEYWORD if query else RESUME, query or profile_text(profile)
                    )
                    jobs = rank(pool, profile, query, recommendations=bool(profile))
                    roles = (profile or {}).get("roles", [])
                    # Only one extra read, on the same MCP session. Never use
                    # contact information or fabricated links to fill the list.
                    if not query and roles and KEYWORD in tools:
                        target = roles[0]
                        direct = any(
                            families(target) & families(j["title"].split(" at ")[0])
                            for j in jobs[:1]
                        )
                        if not direct or len(jobs) < 2:
                            try:
                                extra = await asyncio.wait_for(
                                    fetch(KEYWORD, target), timeout=7
                                )
                            except (TimeoutError, ValueError, httpx.HTTPError):
                                extra = []
                            jobs = rank(pool + extra, profile, recommendations=True)
        return jobs, (
            "Here are the strongest matches from Alumnx Jobs."
            if jobs
            else "No openings matched the requested filters with a usable link. Try a broader role or location."
        )
    except Exception:
        if jobs:
            return jobs, "Here are the available matches from Alumnx Jobs."
        # MCP exception groups can contain the private URL. Never log or return them.
        return [], "I couldn’t reach Alumnx Jobs. Please retry the search in a moment."
