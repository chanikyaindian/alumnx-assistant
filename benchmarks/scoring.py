import re

from app.rag.pdf_rag import MISSING


def norm(value):
    return re.sub("[^a-z0-9]+", " ", value.lower()).strip()


def grade(turn, expected):
    if expected == "-":
        return (
            turn["category"] == "Unanswered"
            and turn["answer"] == MISSING
            and not turn["sources"]
        )
    answer = " " + norm(turn["answer"]) + " "
    return bool(turn["sources"]) and all(
        any(" " + norm(term) + " " in answer for term in group.split("/"))
        for group in expected.split(";")
    )
