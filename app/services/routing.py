"""Separate job searches from program questions and resolve location refinements."""

import re

MODE = re.compile(r"\b(remote|hybrid|on[ -]?site|work from home|wfh)\b", re.IGNORECASE)
LOCATION = re.compile(r"\s+in\s+[^,]+$", re.IGNORECASE)


def refine(prior, query):
    if not prior:
        return query
    clean = MODE.sub("", prior).strip()
    role = LOCATION.sub("", clean).strip()
    if re.fullmatch(
        r"(?:in )?(remote|hybrid|on[ -]?site|work from home|wfh)", query, re.IGNORECASE
    ):
        mode = MODE.search(query)[1].lower()
        return (
            role + " " + ("remote" if mode in ("work from home", "wfh") else mode)
        ).strip()[:100]
    if query.lower().startswith("in "):
        return (role + " in " + query[3:]).strip()[:100]
    if re.fullmatch(
        "internships?|entry.level|freshers?|junior|senior", query, re.IGNORECASE
    ):
        return (
            re.sub(
                r"\b(internships?|entry.level|freshers?|junior|senior)\b",
                "",
                role,
                flags=re.IGNORECASE,
            ).strip()
            + " "
            + query
        )
    return query


def intent(q, previous, profile):
    text = q.strip(" ?.!")
    follow = previous and previous[-1]["category"] in ("Job search", "Resume", "Résumé")
    if re.search(r"\b(full.time job|day job)\b", text, re.IGNORECASE) and not re.search(
        r"\b(find|show|search|openings|looking)\b", text, re.IGNORECASE
    ):
        return None
    if re.search(
        r"\b(guarantee\w*|placements?|referrals?|board|portal|hunt|hackathon|competition|accelerator|course|while working|day job|alumni|alumnus|support|fees?|stories|help (?:me )?(?:get|land|secure) (?:a )?job)\b",
        text,
        re.IGNORECASE,
    ):
        return None
    if re.search(
        r"\b(resume|résumé|cv|my skills|my profile|matches for me|match me)\b",
        text,
        re.IGNORECASE,
    ):
        if profile and re.search(
            "skills|summary|qualification|experience|profile details",
            text,
            re.IGNORECASE,
        ):
            return ("profile", "")
        return ("resume", "")
    if follow and re.fullmatch(
        r"(try again|retry|more|show more|search again|again)", text, re.IGNORECASE
    ):
        last = previous[-1].get("query", "")
        return ("search", last) if last else ("resume", "")
    if (
        follow
        and re.search(r"\b(what|how) about\b", text, re.IGNORECASE)
        and re.search(
            r"\b(founder|mentorship|accelerator|programs?|classes|curriculum|syllabus|schedule|tuition|price|cost|cohort)\b",
            text,
            re.IGNORECASE,
        )
    ):
        return None
    # A question about employment is not necessarily a request for listings.
    # Avoid sending informational questions to the external job search tool.
    if (
        not follow
        and (
            re.search(r"\b(what|why|how|which|when|who|where)\b", text, re.IGNORECASE)
            or re.search(
                r"(?:^|[,;:]\s*)(?:do|does|did|is|are|was|were|would|should|could|can|will|has|have)\b",
                text,
                re.IGNORECASE,
            )
        )
        and not re.search(
            r"(?<![\w-])(find|show|list|search|available|open|hiring|vacancies|openings?|opportunities|apply|looking|recommend)(?![\w-])",
            text,
            re.IGNORECASE,
        )
    ):
        return None
    if not (
        re.search(
            r"\b(jobs?|vacancies|openings?|opportunities|hiring|internships?|positions?|find .*roles?|search for)\b",
            text,
            re.IGNORECASE,
        )
        or (
            follow
            and re.search(
                r"^(in |only |what about |how about |remote|instead |hybrid|on.site|work from home|change (?:it )?to |switch to )",
                text,
                re.IGNORECASE,
            )
        )
    ):
        return None
    query = re.sub(
        r"\b(please|can|you|i|want|a|an|am|looking|find|show|me|any|the|some|search|for|as|jobs?|vacancies|openings?|opportunities|hiring|roles?|positions?|alumnx|relevant|matching|best|what|how|about|only|instead|ones?|those|results|change (?:it )?to|switch to)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    query = " ".join(query.split())[:100]
    if follow:
        prior = previous[-1].get("query", "")
        if not prior and profile:
            prior = next(iter(profile.get("roles", [])), "")
        query = refine(prior, query)
    return ("search", query)
