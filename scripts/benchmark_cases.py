"""Fixed evaluation set. Data and labels stay separate from retrieval."""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

from app import jobs

QUESTIONS = [
    line.split("|")
    for line in Path(__file__)
    .with_name("benchmark.txt")
    .read_text(encoding="utf8")
    .splitlines()
]
# Target role, qualification, experience, technical skills, fictional work sample.
PROFILES = [
    (
        "Data Engineer",
        "B.Tech",
        "6 months",
        "Python SQL ETL Airflow Spark PostgreSQL",
        "Created ingestion jobs for a campus events dashboard.",
    ),
    (
        "Frontend Developer",
        "B.Sc",
        "1 year",
        "React TypeScript JavaScript HTML CSS Redux",
        "Built reusable navigation components for an accessible bookstore.",
    ),
    (
        "Backend Developer",
        "MCA",
        "3 years",
        "Java Spring Boot REST MySQL Redis Docker",
        "Delivered an order management service with caching and database migrations.",
    ),
    (
        "AI Engineer",
        "M.Tech",
        "2 years",
        "Python PyTorch NLP RAG LangChain FAISS",
        "Built a question answering tool and measured citation quality.",
    ),
    (
        "DevOps Engineer",
        "B.E",
        "5 years",
        "AWS Terraform Kubernetes Linux Docker Jenkins",
        "Automated container deployment and monitoring for multiple teams.",
    ),
    (
        "Data Analyst",
        "B.Com",
        "Entry level",
        "Excel SQL Power BI Tableau DAX",
        "Cleaned sales reports and created weekly revenue dashboards.",
    ),
]


def resume(row):
    role, degree, duration, skills, work = row
    lines = [
        "Fictional candidate",
        role,
        degree,
        "Experience: " + duration,
        "Tools: " + skills,
        work,
    ]
    body = "".join(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in lines)
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>',
        )
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        )
    return jobs.analyze(buf.getvalue(), "docx")
