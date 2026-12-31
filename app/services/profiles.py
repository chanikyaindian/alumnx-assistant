"""Read resumes in memory and retain a bounded set of matched labels."""

import io
import re
import struct
import zipfile

import olefile
from defusedxml import ElementTree
from pypdf import PdfReader

SKILLS = [
    "Python",
    "SQL",
    "Java",
    "JavaScript",
    "TypeScript",
    "Go",
    "Rust",
    "C",
    "C++",
    "C#",
    "PHP",
    "Ruby",
    "Kotlin",
    "Swift",
    "Scala",
    "HTML",
    "CSS",
    "React",
    "Next.js",
    "Vue",
    "Angular",
    "Node.js",
    "Express",
    "Spring Boot",
    "Django",
    "FastAPI",
    "Flask",
    "REST",
    "GraphQL",
    "PostgreSQL",
    "MySQL",
    "MongoDB",
    "Redis",
    "Supabase",
    "AWS",
    "Azure",
    "GCP",
    "Docker",
    "Kubernetes",
    "Linux",
    "Terraform",
    "Git",
    "CI/CD",
    "Pandas",
    "NumPy",
    "Spark",
    "Hadoop",
    "Hive",
    "Airflow",
    "Kafka",
    "ETL",
    "dbt",
    "Snowflake",
    "Databricks",
    "BigQuery",
    "Power BI",
    "Tableau",
    "Excel",
    "Machine Learning",
    "Deep Learning",
    "TensorFlow",
    "PyTorch",
    "scikit-learn",
    "NLP",
    "LLM",
    "RAG",
    "LangChain",
    "LangGraph",
    "MCP",
    "OpenAI",
    "Generative AI",
    "Computer Vision",
    "MLOps",
    "Figma",
    "UI/UX",
    "Flutter",
    "Selenium",
    "Salesforce",
    "SAP",
    "Jira",
    "Agile",
    "Marketing",
    "SEO",
    "Sales",
    "Accounting",
    "Finance",
    "Product Management",
    "Business Analysis",
    "Data Analysis",
    "Communication",
    "Cassandra",
    "DynamoDB",
    "Redshift",
    "DAX",
    "Looker",
    "Power Query",
    "Jenkins",
    "GitHub Actions",
    "Ansible",
    "Apache Flink",
    "Delta Lake",
    "Elasticsearch",
    "RabbitMQ",
    "MQTT",
    "HDFS",
    "HBase",
    "Keras",
    "OpenCV",
    "Hugging Face",
    "FAISS",
    "Pinecone",
    "ChromaDB",
    "Qdrant",
    "Streamlit",
    "CrewAI",
    "Gemini",
    "LangSmith",
    "Ragas",
    "Tailwind CSS",
    "Spring",
    "Redux",
    "NestJS",
    ".NET",
    "ASP.NET",
    "Blazor",
    "Oracle",
    "Snowpark",
    "Matplotlib",
    "Seaborn",
    "Jupyter",
    "Bash",
]
ALIASES = {
    "Go": r"golang|(?-i:Go)(?!\s+(?:to|through|live|ahead))",
    "Spark": r"(?:py)?spark|spark sql",
    "AWS": r"aws|amazon web services",
    "NLP": r"nlp|natural language processing",
    "RAG": r"rag|retrieval[ -]augmented generation",
    "MCP": r"mcp|model context protocol",
    "Kubernetes": r"kubernetes|k8s",
    "Tailwind CSS": r"tailwind(?:\s?css)?",
    "Vue": r"vue(?:\.?js)?",
    "ETL": r"etl|extract,? transform,? (?:and )?load",
    "Apache Flink": r"(?:apache )?flink",
    "Hugging Face": r"hugging\s?face",
    "Git": r"git(?:hub|lab)?",
    "REST": r"restful|rest(?:\s*apis?)?",
    "CI/CD": r"ci[ /-]+cd",
    "Spring": r"spring(?! boot)",
    "Computer Vision": r"computer[ -]vision",
    "React": r"react(?:\.?js)?",
    "Next.js": r"next\.?js",
    "Node.js": r"node\.?js",
    "PostgreSQL": "postgres(?:ql)?",
    "JavaScript": "javascript|js",
    "Machine Learning": "machine learning|ml",
    "LLM": "llms?|large language models?",
    "Generative AI": r"gen(?:erative)?\s?ai",
    "scikit-learn": "scikit.learn|sklearn",
    "GCP": "google cloud|gcp",
    "Power BI": r"power\s?bi",
}
PATTERNS = {
    s: re.compile(
        r"(?<![\w+#])(?:" + ALIASES.get(s, re.escape(s)) + r")(?![\w+#])", re.IGNORECASE
    )
    for s in SKILLS
}


def old_word(raw):
    # Word 97-2003 piece table. Skip formatting records and decode each text run.
    with olefile.OleFileIO(io.BytesIO(raw)) as doc:
        stream = doc.openstream("WordDocument").read()
        flags = struct.unpack_from("<H", stream, 10)[0]
        if flags & 0x100:
            raise ValueError
        table = doc.openstream("1Table" if flags & 512 else "0Table").read()
        pos, size = struct.unpack_from("<II", stream, 418)
        table = table[pos : pos + size]
        pos = 0
        while table[pos] == 1:
            pos += 3 + struct.unpack_from("<H", table, pos + 1)[0]
        if table[pos] != 2:
            raise ValueError
        count = (struct.unpack_from("<I", table, pos + 1)[0] - 4) // 12
        if not 0 < count < 20000:
            raise ValueError
        cp = struct.unpack_from(f"<{count + 1}I", table, pos + 5)
        if cp[-1] > 200000:
            raise ValueError
        runs = []
        for j in range(count):
            start = struct.unpack_from(
                "<I", table, pos + 5 + 4 * (count + 1) + 8 * j + 2
            )[0]
            length = cp[j + 1] - cp[j]
            if length < 0:
                raise ValueError
            single = start & 0x40000000
            start = (start & 0x3FFFFFFF) // (2 if single else 1)
            data = stream[start : start + length * (1 if single else 2)]
            runs.append(
                data.decode("cp1252" if single else "utf-16-le", errors="ignore")
            )
        return "".join(runs)


def analyze(raw, ext):
    if ext == "pdf" and raw.startswith(b"%PDF"):
        pdf = PdfReader(io.BytesIO(raw))
        if pdf.is_encrypted or len(pdf.pages) > 12:
            raise ValueError
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    elif ext == "docx" and raw.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(raw)) as doc:
            part = doc.getinfo("word/document.xml")
            if part.file_size > 4000000:
                raise ValueError
            xml = ElementTree.fromstring(doc.read(part))
            text = "\n".join(
                "".join(t.text or "" for t in para.findall(".//{*}t"))
                for para in xml.iter()
                if para.tag.endswith("}p")
            )
    elif ext == "doc" and raw.startswith(olefile.MAGIC):
        text = old_word(raw)
    else:
        raise ValueError
    return parse_profile(text)


def degrees(text):
    return re.findall(
        r"\b(?:[BM]\.?\s?(?:Tech|Sc|CA|BA|Com)|(?-i:[BM]\.?\s?[ESA])|Ph\.?D|Bachelor(?:'s)?(?: of (?:Arts|Science|Technology|Engineering|Business|Commerce))?|Master(?:'s)?(?: of (?:Arts|Science|Technology|Engineering|Business|Commerce))?|Diploma|MBA)\b",
        text,
        re.IGNORECASE,
    )


def parse_profile(text):
    # Remove addresses and URLs first so e.g. github.com or java@example.org
    # do not turn into candidate skills. Only matched labels leave this function.
    text = re.sub(
        r"(?i)\S+@\S+|(?:https?://|www\.|github\.com/|linkedin\.com/)\S+", " ", text
    )
    text = " ".join(text.split())
    if not 25 <= len(text) <= 150000:
        raise ValueError
    # Business domains in project descriptions are not automatically job skills.
    skill_text = re.sub(
        r"\b(?:sales|marketing|finance|accounting)\s+(?=data\b|reports?\b|figures?\b|dashboard\w*\b|records?\b|dataset\w*\b|transactions?\b|metrics\b|pipeline\w*\b|analytics\b|teams?\b)",
        "",
        text,
        flags=re.IGNORECASE,
    )
    skill_text = re.sub(
        r"\b(?:no experience (?:in|with)|unfamiliar with|never used|no knowledge of)\s+[\w+#.]+",
        "",
        skill_text,
        flags=re.IGNORECASE,
    )
    skills = extract(skill_text)
    degree = degrees(text)
    amount = r"\d{1,2}(?:\.\d)?\+?\s*(?:years?|yrs?|months?|mos?)"
    duration = rf"({amount}(?:\s+(?:and\s+)?\d{{1,2}}\s+months?)?)"
    years = re.search(
        rf"\b{duration}\b(?:\s+of)?(?:\s+[\w-]+){{0,3}}\s+experience\b",
        text,
        re.IGNORECASE,
    )
    if not years:
        years = re.search(
            rf"\b(?:total |professional |work )?experience\s*[:=-]\s*{duration}\b",
            text,
            re.IGNORECASE,
        )
    if years:
        experience = re.sub(r"\bmos?\b", "months", years[1].lower()).replace("+", "")
    elif re.search(r"\bintern(?:ship)?\b", text, re.IGNORECASE):
        experience = "Internship"
    elif re.search(r"\b(fresher|student|entry.level)\b", text, re.IGNORECASE):
        experience = "Entry level"
    else:
        experience = ""
    roles = re.findall(
        r"\b(?:Forward Deployed (?:Software )?Engineer|FDE|SDE|SDET|DevOps Engineer|(?:AI|ML|NLP|GenAI|Generative AI|Data|Software|Web|Platform|Analytics|Database|Security|Site Reliability|Computer Vision|Full[ -]?Stack|Front[ -]?End|Back[ -]?End|Cloud|Machine Learning|DevOps|Product|Business|UX|UI|QA|Marketing|Sales) (?:Engineering Intern|Engineer|Scientist|Developer|Analyst|Manager|Designer|Intern|Specialist))\b",
        text,
        re.IGNORECASE,
    )
    if not skills and not roles and not degree:
        raise ValueError
    return {
        "skills": skills[:36],
        "education": list(dict.fromkeys(degree))[:4],
        "experience": experience,
        "roles": list(dict.fromkeys(roles))[:4],
    }


def extract(text):
    return [s for s, pat in PATTERNS.items() if pat.search(text)]


def profile_text(profile):
    return "\n".join(
        f"{k}: {', '.join(v) if isinstance(v, list) else v}"
        for k, v in profile.items()
        if v
    )
