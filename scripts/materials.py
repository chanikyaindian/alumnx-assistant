"""Generate the review flowchart and a fictitious PDF for upload testing."""

from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor

if __package__:
    from .architecture import draw
else:
    from architecture import draw

for name, file in [("Body", "segoeui"), ("Bold", "seguisb")]:
    pdfmetrics.registerFont(TTFont(name, "C:/Windows/Fonts/" + file + ".ttf"))

GREEN = "#087c5d"
INK = "#16352e"
GRAY = "#48655b"
WHITE = "#ffffff"
C = HexColor


def text(x, y, s, size=14, face="Body", color=INK, center=False):
    page.setFillColor(C(color))
    page.setFont(face, size)
    (page.drawCentredString if center else page.drawString)(x, y, s)


draw()

page = Canvas("docs/Sample-Resume.pdf", pagesize=(600, 750))
page.setTitle("Fictional example | Data Engineer")
text(42, 704, "DEMO ONLY    /    FICTIONAL RÉSUMÉ", 12, "Bold", GREEN)
text(42, 643, "Alex Example", 34, "Bold")
text(42, 604, "Data Engineer   ·   alex@example.org", 16, "Body", GRAY)
for i, (title, body) in enumerate(
    [
        ("Education", "B.Tech in Computer Science, Example Institute of Technology."),
        ("Experience", "Data Engineer Intern with 6 months of experience."),
        ("Skills", "Python, SQL, FastAPI, PostgreSQL, Pandas, Docker, Git and ETL."),
        (
            "Project",
            "Built an ETL pipeline to validate sensor events and report hourly averages.",
        ),
        (
            "Quality",
            "Tested duplicate handling, missing readings and database retries.",
        ),
    ]
):
    text(42, 531 - i * 94, title, 17, "Bold", GREEN)
    text(42, 500 - i * 94, body, 14)
page.save()
