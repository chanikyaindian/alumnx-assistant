"""Render a narrated, locally reproducible illustrated explanation. Run narrate.ps1 first."""

import asyncio
import json
import os
import wave
import subprocess
from pathlib import Path

import fitz
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

os.environ.update(GEMINI_API_KEY="", ALUMNX_MCP_URL="", DATABASE_PATH="tmp/video.db")
from app import jobs, main

for n, f in [("R", "segoeui"), ("B", "seguisb"), ("T", "georgiai")]:
    pdfmetrics.registerFont(TTFont(n, "C:/Windows/Fonts/" + f + ".ttf"))
g = "#087c5d"
lime = "#a5f1d1"
ink = "#13342e"
gray = "#526d62"
white = "#ffffff"
mint = "#def5e9"
pdf = Canvas("tmp/frames.pdf", pagesize=(1280, 720))
scenes = json.loads(Path("scripts/walkthrough.json").read_text(encoding="utf8"))
durations = []
with wave.open("tmp/narration.wav", "wb") as out:
    for i in range(len(scenes)):
        with wave.open(f"tmp/scene{i}.wav", "rb") as src:
            if not i:
                out.setparams(src.getparams())
            durations.append(src.getnframes() / src.getframerate() + 0.52)
            out.writeframes(src.readframes(src.getnframes()))
            out.writeframes(
                bytes(
                    round(0.52 * src.getframerate())
                    * src.getsampwidth()
                    * src.getnchannels()
                )
            )


def box(x, y, w, h, color, r=15):
    pdf.setFillColor(HexColor(color))
    pdf.roundRect(x, 720 - y - h, w, h, r, fill=1, stroke=0)


def text(x, y, t, size=23, font="R", color=ink, width=1100):
    pdf.setFont(font, size)
    pdf.setFillColor(HexColor(color))
    for para in t.splitlines():
        if not para:
            y += size * 0.5
            continue
        line = ""
        for word in para.split():
            candidate = (line + " " + word).strip()
            if pdfmetrics.stringWidth(candidate, font, size) > width and line:
                pdf.drawString(x, 720 - y, line)
                y += size * 1.35
                line = word
            else:
                line = candidate
        pdf.drawString(x, 720 - y, line)
        y += size * 1.35
    return y


def card(x, y, w, h, title, detail, fill=white):
    box(x, y, w, h, fill, 22)
    text(x + 28, y + 48, title, 25, "B", g, w - 52)
    text(x + 28, y + 99, detail, 23, "R", ink, w - 52)


turns = []
for question in [
    "What is the AI FDE Accelerator?",
    "What does it cost?",
    "Can I get a refund?",
]:
    turns.append(asyncio.run(main.respond(question, turns)))
profile = jobs.analyze(Path("docs/Sample-Resume.pdf").read_bytes(), "pdf")
# Selected examples from the browser run on 29 December, in display order.
matches = [
    {
        "title": "Data Engineer at Ai Palette",
        "why": "Bengaluru    /    0–2 years    /    Python    /    alumnx.com/jobs/54c74aac",
    },
    {
        "title": "AI/ML Intern at IQVIA",
        "why": "Internship    /    Pandas and Python    /    alumnx.com/jobs/c311aeb4",
    },
]
for i, (title, sub, _) in enumerate(scenes):
    box(0, 0, 1280, 720, "#eff7f3", 0)
    box(0, 0, 1280, 84, ink, 0)
    text(60, 54, "Alumnx AI Labs", 30, "B", white)
    text(965, 51, "FDE TALENT HUNT     /     " + str(i + 1).zfill(2), 19, "B", lime)
    text(64, 163, title, 49, "B")
    text(66, 210, sub, 26, "T", g)
    if i == 0:
        for j, (a, b) in enumerate(
            [
                (
                    "01   Explore",
                    "Compare programs, fees and cohort schedules with a source attached.",
                ),
                (
                    "02   Match",
                    "Turn a résumé into a shortlist of relevant openings with reasons.",
                ),
                (
                    "03   Measure",
                    "Review satisfaction and usage at the level of a single reply or an entire chat.",
                ),
            ]
        ):
            card(65 + j * 390, 284, 365, 270, a, b)
    elif i in [1, 2, 3]:
        t = turns[i - 1]
        box(685, 247, 525, 65, mint)
        text(720, 289, t["question"], 24, "B")
        box(65, 330, 1050, 270, white)
        text(94, 370, "ALUMNX ASSISTANT", 16, "B", g)
        text(94, 410, t["answer"], 22, "R", ink, 993)
        text(
            94, 579, "   /   ".join(t["sources"]) or "No supporting passage", 17, "B", g
        )
    elif i == 4:
        card(
            65,
            260,
            427,
            310,
            "Sample-Resume.pdf",
            "Fictional candidate\n\nData Engineer Intern\nB.Tech in Computer Science\nSix months of experience",
        )
        card(
            515,
            260,
            699,
            310,
            "Extracted profile",
            jobs.profile_text(profile).replace("\n", "\n\n"),
            white,
        )
    elif i == 5:
        card(
            65,
            268,
            550,
            270,
            "Search by keyword",
            "Find AI Engineer jobs\n\nThe agent passes a short phrase to search_jobs_by_keyword.",
        )
        card(
            635,
            268,
            560,
            270,
            "Search by résumé",
            "Compare the extracted skills and experience with vacancies using search_jobs_by_resume.",
        )
    elif i == 6:
        for j, item in enumerate(matches):
            card(
                65,
                262 + 158 * j,
                1145,
                135,
                item["title"],
                item["why"],
                mint if j == 0 else white,
            )
    elif i == 7:
        card(
            65,
            263,
            548,
            302,
            "First question",
            "What is the AI FDE Accelerator?\n\nLocal fallback used the knowledge base.\nNo provider tokens were reported.",
        )
        card(
            635,
            263,
            560,
            302,
            "Follow-up with Gemini",
            "What does it cost?\n\n209 input tokens   +   25 output tokens\n234 tokens total    /    $0.00008975 estimated",
        )
    elif i == 8:
        card(
            65,
            260,
            550,
            300,
            "Human provided",
            "1 Happy rating in the browser test\n\nThe learner can change the rating or remove it to restore the estimate.",
        )
        card(
            635,
            260,
            560,
            300,
            "AI evaluated",
            "3 unrated replies classified as Neutral\n\nThe dashboard counts a human rating only once, replacing the AI estimate.",
        )
    else:
        for j, (a, b) in enumerate(
            [
                (
                    "Browser",
                    "Chat history, résumé uploads, feedback and usage details.",
                ),
                (
                    "FastAPI agent",
                    "Evidence selection, search tools, ranking and sentiment.",
                ),
                ("SQLite", "Private turns, token records and aggregate analytics."),
            ]
        ):
            card(65 + j * 390, 278, 365, 245, a, b)
        text(
            65,
            590,
            "Review the architecture diagram and run the live checks before publishing.",
            24,
            "B",
            g,
        )
    text(
        65,
        665,
        "LOCAL WALKTHROUGH     /     "
        + ("ALUMNX JOBS     /     29 DEC 2026" if i in [5, 6] else "ALUMNX ASSISTANT"),
        16,
        "B",
        gray,
    )
    box(810, 650, 390, 8, "#c6ded3", 4)
    box(810, 650, (i + 1) * 39, 8, g, 4)
    pdf.showPage()
pdf.save()
doc = fitz.open("tmp/frames.pdf")
with open("tmp/frames.txt", "w", encoding="ascii") as f:
    for i, page in enumerate(doc):
        page.get_pixmap().save(f"tmp/f{i}.png")
        f.write(f"file 'f{i}.png'\nduration {durations[i]}\n")
    f.write("file 'f9.png'\n")
subprocess.run(
    [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        "tmp/frames.txt",
        "-i",
        "tmp/narration.wav",
        "-vf",
        "fps=12,format=yuv420p",
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        "-shortest",
        "docs/Walkthrough.mp4",
    ],
    check=True,
)
