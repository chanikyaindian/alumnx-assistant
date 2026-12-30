"""Draw the detailed and flow-only architecture PDFs. Run python -m scripts.architecture."""

from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
INK, BODY, RULE = "#232426", "#37383B", "#D3D2CE"
RUST, PEACH = "#B73C06", "#FFF0E5"
CHARCOAL, SMOKE = "#36373A", "#ECECEB"
ORANGE, WHITE = "#F76216", "#FFFFFF"
LINK = "#626265"


def draw():
    _render(ROOT / "docs" / "Architecture.pdf", False)
    _render(ROOT / "docs" / "Architecture-Flow.pdf", True)


def _render(path, flow):
    WIDTH, HEIGHT = (1280, 890) if flow else (842, 1191)
    fonts = Path("C:/Windows/Fonts")
    for face, name in [
        ("Regular", "segoeui"),
        ("Medium", "seguisb"),
        ("Heavy", "segoeuib"),
        ("Code", "consola"),
    ]:
        pdfmetrics.registerFont(TTFont(face, str(fonts / (name + ".ttf"))))
    page = Canvas(str(path), pagesize=(WIDTH, HEIGHT), invariant=True)
    page.setTitle("Alumnx Assistant | " + ("Agent flow" if flow else "Detailed architecture"))
    page.setAuthor("Alumnx Assistant")
    page.setSubject("Knowledge retrieval, resume matching, Alumnx Jobs MCP and analytics")
    page.setLineJoin(1)
    page.setLineCap(1)

    # Positions use a top-left origin. Keep the chart searchable and vector-based.
    def label(x, y, s, size=13, face="Regular", color=BODY, align="left", limit=None):
        width = pdfmetrics.stringWidth(s, face, size)
        if limit and width > limit:
            raise ValueError(f"{s!r} needs {width:.1f} pt, available {limit}")
        page.setFillColor(HexColor(color))
        page.setFont(face, size)
        {"left": page.drawString, "center": page.drawCentredString, "right": page.drawRightString}[
            align
        ](x, HEIGHT - y, s)

    def lines(x, y, rows, width, size=13, step=18, color=BODY):
        for i, row in enumerate(rows):
            label(x, y + step * i, row, size, color=color, limit=width)

    def box(x, y, w, h, fill=WHITE, border=RULE, radius=10):
        page.setFillColor(HexColor(fill))
        page.setStrokeColor(HexColor(border))
        page.setLineWidth(1.1)
        page.roundRect(x, HEIGHT - y - h, w, h, radius, fill=1, stroke=1)

    def route(*points, color=LINK, weight=1.7, arrow=True, solid=False):
        page.setStrokeColor(HexColor(color))
        page.setFillColor(HexColor(color))
        page.setLineWidth(weight)
        p = page.beginPath()
        p.moveTo(points[0][0], HEIGHT - points[0][1])
        for x, y in points[1:]:
            p.lineTo(x, HEIGHT - y)
        if solid:
            p.close()
        page.drawPath(p, fill=int(solid), stroke=int(not solid))
        if arrow and not solid:
            a, b = points[-2]
            dx, dy = (x > a) - (x < a), (y > b) - (y < b)
            route(
                (x, y),
                (x - 7 * dx + 4 * dy, y - 7 * dy - 4 * dx),
                (x - 7 * dx - 4 * dy, y - 7 * dy + 4 * dx),
                color=color,
                solid=True,
            )

    def node(x, y, w, h, title, rows, accent=INK, fill=WHITE, size=13, pad=16):
        box(x, y, w, h, fill)
        label(x + pad, y + 25, title, 15.4, "Heavy", accent, limit=w - pad * 2)
        lines(x + pad, y + 47, rows, w - pad * 2, size)

    # Header and session context.
    box(-2, -2, WIDTH + 4, HEIGHT + 4, "#FBFAF8", "#FBFAF8", 0)
    route((34, 43), (45, 23), (49, 23), (52, 29), (44, 43), color=ORANGE, solid=True)
    route((47, 43), (54, 31), (61, 43), (56, 43), (54, 40), (52, 43), color=ORANGE, solid=True)
    label(71, 40, "ALUMNX AI LABS   /   FDE TALENT HUNT", 11.5, "Heavy", RUST)
    if flow:
        _flow(page, HEIGHT, label, box, route)
        page.save()
        return
    label(788, 40, "AGENT ARCHITECTURE     /     30 DEC 2026", 11.5, "Medium", LINK, "right")
    label(33, 83, "Alumnx Assistant", 35, "Heavy", INK)
    label(
        35,
        108,
        "Learners can explore programs, compare fees and find jobs that fit their experience in one chat.",
        14.2,
    )
    node(
        34,
        131,
        198,
        98,
        "WhatsApp-style chat",
        [
            "Ask a question, attach a",
            "resume or continue an",
            "earlier conversation.",
        ],
    )
    node(
        264,
        131,
        288,
        98,
        "FastAPI agent",
        [
            "Check input and rate limits. Use an",
            "HTTP-only cookie to load chat history.",
            "Route by intent, context and file type.",
        ],
        RUST,
        PEACH,
    )
    node(
        584,
        131,
        204,
        98,
        "SQLite memory",
        [
            "Store messages, sources,",
            "profile fields, job links,",
            "usage and ratings per chat.",
        ],
    )
    route((232, 179), (264, 179))
    route((584, 179), (552, 179))
    route((408, 229), (408, 248), (217, 248), (217, 268))
    route((408, 248), (605, 248), (605, 268))

    # The two main routes produce a shared turn record.
    for x, color, title in [
        (34, RUST, "A     Knowledge question"),
        (422, CHARCOAL, "B     Resume or job search"),
    ]:
        box(x, 268, 366, 38, ORANGE if color == RUST else INK, ORANGE if color == RUST else INK, 8)
        label(x + 16, 293, title, 16, "Heavy", "#171719" if color == RUST else WHITE)
    route((217, 306), (217, 329), color=RUST)
    node(
        34,
        329,
        366,
        116,
        "Retrieve relevant facts",
        [
            "Correct common typos and resolve follow-ups.",
            "Search 51 reviewed Alumnx entries by topic.",
            "For indirect questions, combine local MiniLM",
            "similarity (80%) with BM25 keyword scores (20%).",
        ],
        RUST,
    )
    route((217, 445), (217, 470), color=RUST)
    node(
        34,
        470,
        366,
        116,
        "Select supporting evidence",
        [
            "Shortlist up to four passages. Gemini can select",
            "up to two and point to relevant sentences.",
            "If Gemini fails, use a strong local match. Require",
            "Gemini confirmation for borderline matches.",
        ],
        RUST,
    )
    route((217, 586), (217, 601), color=RUST)
    diamond = [(217, 601), (326, 640), (217, 679), (108, 640)]
    route(*diamond, color=PEACH, solid=True)
    route(*diamond, diamond[0], color=RUST, arrow=False, weight=1.2)
    label(217, 645, "Enough evidence?", 14, "Heavy", RUST, "center")
    route((108, 640), (73, 640), (73, 696), color=RUST)
    route((326, 640), (361, 640), (361, 696), color=RUST)
    label(82, 678, "YES", 11, "Heavy", RUST)
    label(351, 678, "NO", 11, "Heavy", RUST, "right")
    node(
        34,
        696,
        176,
        81,
        "Cite the source",
        [
            "Show reviewed text",
            "with its source label.",
        ],
        RUST,
        PEACH,
        pad=13,
    )
    node(
        224,
        696,
        176,
        81,
        "Explain the gap",
        [
            "Say what is missing",
            "and offer support.",
        ],
        RUST,
        PEACH,
        pad=13,
    )

    # Each tool is called over a server-side MCP session.
    for x in (517, 707):
        route((x, 306), (x, 329), color=CHARCOAL)
        route((x, 445), (x, 470), color=CHARCOAL)
    node(
        422,
        329,
        190,
        116,
        "Resume profile",
        [
            "Read PDF, DOC or DOCX",
            "in memory. Keep roles,",
            "skills, education and",
            "experience only.",
        ],
        CHARCOAL,
        pad=13,
    )
    node(
        626,
        329,
        162,
        116,
        "Keyword query",
        [
            "Extract a role. Reuse",
            "the last search for",
            "city or work mode",
            "follow-ups.",
        ],
        CHARCOAL,
        pad=12,
    )
    box(422, 470, 366, 116)
    label(438, 495, "Alumnx Jobs", 15.4, "Heavy", CHARCOAL)
    label(772, 494, "READ-ONLY MCP", 11, "Heavy", CHARCOAL, "right")
    label(438, 517, "search_jobs_by_resume", 13, "Code", INK)
    label(438, 535, "search_jobs_by_keyword", 13, "Code", INK)
    lines(
        438,
        556,
        [
            "If a resume search yields too few relevant jobs,",
            "try one extra search for the target role.",
        ],
        334,
    )
    route((605, 586), (605, 607), color=CHARCOAL)
    node(
        422,
        607,
        366,
        98,
        "Filter and rank locally",
        [
            "Check HTTPS links, location and work mode.",
            "Rank unique jobs by role, skills and qualifications.",
            "Filter weak fits and known experience gaps.",
        ],
        CHARCOAL,
    )
    route((605, 705), (605, 724), color=CHARCOAL)
    box(422, 724, 366, 53, SMOKE)
    label(
        438, 745, "Show up to five jobs with links and reasons.", 13.6, "Heavy", CHARCOAL, limit=334
    )
    label(438, 764, "If none match, suggest a broader search.", 13)
    route((122, 777), (122, 797), (605, 797), (605, 777), arrow=False)
    route((312, 777), (312, 797), arrow=False)
    route((411, 797), (411, 818))

    # The return path makes the read/write relationship with SQLite explicit.
    box(34, 818, 754, 116, INK, INK)
    label(51, 845, "Save the turn and reply in chat", 17.5, "Heavy", WHITE)
    label(51, 870, "Sentiment", 13.5, "Heavy", "#FFAE73")
    lines(
        51,
        890,
        [
            "Use Gemini's estimate when available. Otherwise,",
            "a local classifier reads the recent conversation.",
        ],
        350,
        color=WHITE,
    )
    route((411, 858), (411, 916), color="#65666A", weight=1, arrow=False)
    label(439, 870, "Token usage and estimated cost", 13.5, "Heavy", "#FFAE73")
    lines(
        439,
        890,
        ["Track reported input and output tokens and USD", "by stage, reply and conversation."],
        333,
        color=WHITE,
    )
    route((788, 874), (812, 874), (812, 179), (788, 179))
    page.saveState()
    page.translate(812, HEIGHT - 527)
    page.rotate(90)
    page.setFillColor(HexColor("#FBFAF8"))
    page.rect(-75, -9, 150, 19, stroke=0, fill=1)
    page.setFont("Heavy", 10.5)
    page.setFillColor(HexColor(LINK))
    page.drawCentredString(0, -3.5, "SAVE CHAT HISTORY")
    page.restoreState()
    route((217, 934), (217, 962))
    route((605, 934), (605, 962))
    node(
        34,
        962,
        354,
        99,
        "Optional feedback",
        [
            "Choose Happy, Neutral or Not happy.",
            "A rating replaces the estimate in reports.",
            "Clearing it restores the estimate.",
        ],
    )
    route((388, 1011), (422, 1011))
    node(
        422,
        962,
        366,
        99,
        "Analytics dashboard",
        [
            "Separate human ratings from inferred sentiment.",
            "Show question topics, satisfaction and costs by",
            "chat. Operator reports omit messages and profiles.",
        ],
    )
    route((34, 1082), (788, 1082), color=RULE, weight=1, arrow=False)
    label(34, 1106, "GEMINI REQUEST CONTROLS", 11.4, "Heavy", RUST)
    lines(
        34,
        1128,
        [
            "Limit calls to 15 per minute per model and key in each",
            "process. Allow one retry within 6 seconds. Cache valid",
            "selections for standalone questions for five minutes.",
        ],
        367,
        12.6,
    )
    label(422, 1106, "RESUME PRIVACY", 11.4, "Heavy", CHARCOAL)
    lines(
        422,
        1128,
        [
            "Only profile fields go to resume search. With consent,",
            "Gemini sees role and skill labels to prioritize up to four",
            "detected skills. Credentials stay on the server.",
        ],
        366,
        12.6,
    )
    page.save()


def _flow(page, height, label, box, route):
    """Two branches, a shared response, and a storage loop."""

    def center(x, y, title, size=16, color=INK, face="Heavy", limit=None):
        label(x, y, title, size, face, color, "center", limit)

    def step(x, y, w, h, title, detail="", *, fill=WHITE, edge=RULE, title_color=INK):
        box(x, y, w, h, fill, edge, 9)
        middle = y + h / 2
        center(x + w / 2, middle + (-3 if detail else 5.5), title, 16.8, title_color, limit=w - 16)
        if detail:
            center(x + w / 2, middle + 17, detail, 13.4, BODY, "Regular", w - 15)

    def store(x, y, w, h, title, detail):
        # A cylinder distinguishes durable data from executable steps.
        top, bottom = height - y - 9, height - y - h + 9
        page.setLineWidth(1.35)
        page.setFillColor(HexColor(WHITE))
        page.setStrokeColor(HexColor(LINK))
        p = page.beginPath()
        p.moveTo(x, top)
        p.lineTo(x, bottom)
        p.curveTo(x, bottom - 12, x + w, bottom - 12, x + w, bottom)
        p.lineTo(x + w, top)
        p.close()
        page.drawPath(p, fill=1, stroke=1)
        page.setFillColor(HexColor(SMOKE))
        page.ellipse(x, top - 8, x + w, top + 8, fill=1, stroke=1)
        center(x + w / 2, y + h / 2 + 3, title, 16, limit=w - 10)
        center(x + w / 2, y + h / 2 + 21, detail, 13, BODY, "Regular", w - 8)

    def junction(x, y, shade=LINK):
        page.setFillColor(HexColor(shade))
        page.circle(x, height - y, 3.1, stroke=0, fill=1)

    def wire(*points, shade=LINK, tip=True):
        route(*points, color=shade, weight=2, arrow=tip)

    label(34, 84, "Alumnx Assistant", 36, "Heavy", INK)
    label(1242, 40, "AGENT ARCHITECTURE     /     30 DEC 2026", 12, "Medium", LINK, "right")
    label(1242, 83, "Request flow", 22, "Heavy", INK, "right")
    route((34, 101), (1243, 101), color=RULE, weight=1, arrow=False)
    step(90, 126, 277, 65, "Chat interface", "Message or resume upload")
    step(
        465,
        126,
        300,
        65,
        "FastAPI agent",
        "Session context and intent routing",
        fill=ORANGE,
        edge=ORANGE,
    )
    store(870, 119, 284, 79, "SQLite", "Chat history and saved profile")
    wire((367, 158), (465, 158))
    center(416, 149, "REQUEST", 10.5, LINK)
    wire((870, 158), (765, 158))
    center(818, 149, "LOAD", 10.5, LINK)
    box(35, 243, 568, 399, "#FFF4EB", "#F2D3BA", 15)
    box(627, 243, 568, 399, "#F0F0EF", "#DADAD9", 15)
    wire((615, 191), (615, 220), tip=False)
    # Two inputs to the search tools remain separate until ranking.
    wire((615, 220), (431, 220), (431, 265), shade=RUST)
    wire((615, 220), (1046, 220), (1046, 265), shade=CHARCOAL)
    wire((776, 220), (776, 265), shade=CHARCOAL)
    junction(615, 220)
    junction(776, 220, CHARCOAL)
    label(37, 224, "A   /   KNOWLEDGE", 13.5, "Heavy", RUST)
    label(1193, 224, "B   /   JOBS", 13.5, "Heavy", CHARCOAL, "right")
    store(56, 258, 202, 76, "Knowledge base", "51 reviewed entries")
    wire((258, 296), (281, 296), shade=RUST)
    step(281, 265, 300, 62, "Hybrid retrieval", "Topic rules, BM25 and MiniLM", edge="#E1BDA5")
    wire((431, 327), (431, 345), (169, 345), (169, 364), shade=RUST)
    wire((431, 345), (431, 364), shade=RUST)
    junction(431, 345, RUST)
    step(56, 364, 226, 60, "Local fallback", "Strong matches only", edge="#E1BDA5")
    step(302, 364, 258, 60, "Gemini selection", "Evidence IDs and sentences", edge="#E1BDA5")
    wire((169, 424), (169, 441), (431, 441), (431, 424), shade=RUST, tip=False)
    junction(319, 441, RUST)
    wire((319, 441), (319, 458), shade=RUST)
    decision = [(319, 458), (446, 499), (319, 540), (192, 499)]
    route(*decision, color=WHITE, solid=True)
    wire(*decision, decision[0], shade=RUST, tip=False)
    center(319, 504, "Evidence found?", 15.8, RUST)
    wire((192, 499), (169, 499), (169, 561), shade=RUST)
    wire((446, 499), (467, 499), (467, 561), shade=RUST)
    label(181, 539, "YES", 12, "Heavy", RUST)
    label(454, 539, "NO", 12, "Heavy", RUST, "right")
    step(56, 561, 226, 58, "Answer with source", fill=PEACH, edge="#E8B58E", title_color=RUST)
    step(354, 561, 226, 58, "No answer in source", fill=PEACH, edge="#E8B58E", title_color=RUST)
    # Tool boundaries and the local postprocessing path.
    step(649, 265, 254, 62, "Resume parser", "PDF, DOC, DOCX to profile")
    step(919, 265, 254, 62, "Keyword search", "Role, city and work mode")
    wire((776, 327), (776, 365), shade=CHARCOAL)
    wire((1046, 327), (1046, 365), shade=CHARCOAL)
    center(837, 350, "PROFILE", 10.8, LINK)
    center(1092, 350, "QUERY", 10.8, LINK)
    box(649, 365, 524, 86, INK, INK)
    center(911, 393, "Alumnx Jobs  /  Read-only MCP", 17, WHITE)
    route((667, 404), (1155, 404), color="#535458", weight=1, arrow=False)
    for x, name in [(776, "search_jobs_by_resume"), (1046, "search_jobs_by_keyword")]:
        center(x, 431, name, 14.2, "#FFB17C", "Code")
    wire((911, 451), (911, 477), shade=CHARCOAL)
    step(
        697,
        477,
        428,
        60,
        "Local filtering and ranking",
        "Role, skills, experience, education and location",
    )
    wire((911, 537), (911, 561), shade=CHARCOAL)
    step(
        697,
        561,
        428,
        58,
        "Up to five matches with links and reasons",
        fill="#E2E2E1",
        edge="#CACAC9",
    )
    # Merge outcomes. Save the turn once, independently of user feedback.
    wire((169, 619), (169, 664), (911, 664), (911, 619), tip=False)
    wire((467, 619), (467, 664), tip=False)
    for x in [467, 615]:
        junction(x, 664)
    wire((615, 664), (615, 688))
    box(146, 688, 938, 66, INK, INK)
    center(295, 727, "Prepare reply", 19, WHITE)
    for x in [430, 743]:
        route((x, 701), (x, 741), color="#6D6C6D", weight=1, arrow=False)
    center(588, 716, "Sentiment", 16, "#FFB17C")
    center(588, 737, "Gemini or local classifier", 14, WHITE, "Regular")
    center(914, 716, "Tokens and estimated cost", 16, "#FFB17C")
    center(914, 737, "By stage, reply and chat", 14, WHITE, "Regular")
    wire((1084, 721), (1230, 721), (1230, 158), (1154, 158))
    center(1156, 711, "SAVE TURN", 11.8, LINK)
    wire((279, 754), (279, 793))
    wire((950, 754), (950, 793))
    step(146, 793, 266, 65, "Chat reply", "Sources or job cards", fill=PEACH, edge="#EDB991")
    wire((412, 825), (471, 825))
    step(471, 793, 286, 65, "Optional rating", "Happy, Neutral or Not happy")
    wire((757, 825), (816, 825))
    step(
        816,
        793,
        268,
        65,
        "Analytics dashboard",
        "Human ratings and AI estimates",
        fill=PEACH,
        edge="#EDB991",
    )


if __name__ == "__main__":
    draw()
