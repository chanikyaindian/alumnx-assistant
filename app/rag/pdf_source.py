"""Layout reader for the Alumnx overview. Preserve table associations and printed pages."""

import hashlib
import io
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

import pdfplumber

from . import search_index
from .vector import VectorIndex


def clean(text):
    text = re.sub(r"(?<=-)\n", "", text or "")
    return " ".join(text.split())


def table_chunks(rows):
    """A row is atomic. Keep side-by-side features and compact schedules together."""
    header, *body = [[clean(c) for c in row] for row in rows]
    if not body:
        yield " · ".join(header)
    elif header[0] == "Website":
        yield "\n".join(f"{k} — {v}" for k, v in [header, *body])
    elif header[0] in {"Rank", "When"}:
        yield "\n".join(f"{k} — {v}" for k, v in body)
    elif header[0] == "Week":
        for week, theme, topics, projects in body:
            project, sep, sat = projects.partition("Sat:")
            if not sep:
                raise ValueError("Expected separate Saturday project in curriculum")
            yield (
                f"{week} · {theme} (Mon to Fri)\nWeekly project — {project.strip()}"
                f"\nSaturday — {sat.strip()}\n{header[2]} {topics}"
            )
    elif not header[0]:
        for feature, *cells in body:
            yield (
                feature
                + "\n"
                + "\n".join(
                    f"{plan} — {cell}"
                    for plan, cell in zip(header[1:], cells, strict=True)
                )
            )
    elif header[0] in {"Key ingredients", "Area", "Step"}:
        for name, value in body:
            yield f"{name} — {value}"
    else:
        for cells in body:
            yield "\n".join(
                f"{key} — {value}" for key, value in zip(header, cells, strict=True)
            )


def blocks(page):
    tables = page.find_tables()
    events = [(t.bbox[1], "table", t.extract()) for t in tables]
    for line in page.extract_text_lines():
        y = line["top"]
        if y < 52 or y > page.height - 62:
            continue
        if any(t.bbox[1] <= y <= t.bbox[3] for t in tables):
            continue
        size = line["chars"][0]["size"]
        level = 1 if size >= 20 else 2 if size >= 14 else 3 if size >= 12.4 else 0
        events.append((y, level, clean(line["text"])))
    return sorted(events, key=lambda e: e[0])


def parse_pdf(content):
    docs = {}
    headings = []
    fingerprint = hashlib.sha256(content).hexdigest()[:16]
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages[1:]:  # title page
            number = page.page_number
            lines = []

            def emit(text, kind, number=number):
                title = " / ".join(headings)
                if not title:
                    raise ValueError("Missing section heading in overview")
                key = f"{fingerprint}-p{number}-{len(docs) + 1}"
                docs[key] = {
                    "page": number,
                    "title": title,
                    "kind": kind,
                    "answer": text,
                    "source": f"Alumnx AI Labs Overview · p. {number} · {title}",
                    "category": headings[0],
                    "cues": f"{title} {text}",
                }

            def flush(lines=lines, emit=emit):
                if lines:
                    emit(clean("\n".join(lines)), "text")
                    lines.clear()

            last = 0
            for y, level, value in blocks(page):
                if level:
                    flush()
                    if level == "table":
                        for text in table_chunks(value):
                            emit(text, "table")
                    else:
                        headings[level - 1 :] = [
                            re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", value)
                        ]
                    continue
                # Keep an individual testimonial, including the role, in one passage.
                if (
                    lines
                    and y - last > 20
                    and (
                        "Success stories" in headings
                        or sum(len(line.split()) for line in lines) >= 65
                    )
                ):
                    flush()
                if "chat.whatsapp.com" not in value:
                    lines.append(value)
                last = y
            flush()
            page.flush_cache()
    if not docs:
        raise ValueError(
            "No text extracted. Supply the text-based Alumnx overview PDF."
        )
    return docs


def load_docs(*, build=False):
    path = Path(os.getenv("ALUMNX_OVERVIEW_PDF") or "data/overview.pdf")
    if not path.is_file():
        raise RuntimeError(f"Missing overview at {path}. Set ALUMNX_OVERVIEW_PDF.")
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    manifest = Path("data") / f"overview.v1.{digest}.json"
    if build:
        docs = parse_pdf(content)
        manifest.parent.mkdir(exist_ok=True)
        with NamedTemporaryFile(
            "w", encoding="utf8", dir=manifest.parent, delete=False
        ) as tmp:
            json.dump(docs, tmp, ensure_ascii=False)
        Path(tmp.name).replace(manifest)
        return docs
    if not manifest.is_file():
        raise RuntimeError("New or changed PDF. Run python -m scripts.index_knowledge.")
    return json.loads(manifest.read_text(encoding="utf8"))


def pdf_index(db, *, build=False):
    docs = load_docs(build=build)
    return VectorIndex(
        db,
        docs,
        expansions=search_index.load(docs),
        rows=[(key, d["cues"]) for key, d in docs.items()],
    )
