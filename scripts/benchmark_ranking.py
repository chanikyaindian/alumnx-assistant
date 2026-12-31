"""Closed-set test of the real ranking function against fictional vacancies.

Two suitable positions per intended role, a role with a prohibitive minimum,
and unrelated positions sharing common terms. The order is reversed in a
second run to expose dependence on ties. Labels never enter the ranker.
"""

import json
from pathlib import Path

from app import jobs
from scripts.benchmark_cases import PROFILES, resume

# The first field is the target profile index. X denotes no eligible profile.
LISTINGS = """X|Senior Data Engineer|5 years, Spark Airflow Python ETL SQL PostgreSQL
X|Frontend Developer|4 years, HTML CSS JavaScript React Redux TypeScript
X|Backend Developer|8 years, Java REST Spring Boot Redis Docker MySQL
X|AI Engineer|6 years, Python PyTorch FAISS RAG LangChain NLP
X|Lead DevOps Engineer|10 years, Terraform Linux AWS Jenkins Docker Kubernetes
X|Data Analyst|3 years, Excel Power BI DAX Tableau SQL
X|Sales Analyst|0 years, Sales Excel communication and relationship management
X|QA Engineer|0 years, Selenium JavaScript SQL test design
X|Database Administrator|2 years, Oracle MySQL Linux Redis
X|Mobile Developer|1 year, Java Kotlin REST Android
X|Data Entry Operator|0 years, Excel typing and record checks
X|Technical Support Engineer|0 years, Linux SQL REST ticketing
1|React Developer|1 year, React JavaScript CSS and browser testing
0|ETL Developer|0 years, SQL Python and ETL pipeline maintenance
4|Cloud Infrastructure Engineer|4 years, Terraform AWS Linux and load balancing
3|Machine Learning Engineer|2 years, PyTorch NLP Python for text classification
2|Java Developer|2 years, Java REST Spring Boot API development
5|BI Reporting Intern|0 years, Power BI Excel dashboards
3|AI Engineer|1 year, RAG LangChain Python vector search
4|DevOps Engineer|3 years, Kubernetes Jenkins Docker Terraform
5|Junior Data Analyst|0 years, SQL Tableau Excel
0|Junior Data Engineer|0 years, Python SQL Airflow
2|Back-end Developer|3 years, Spring Boot MySQL Redis REST
1|Front-end Developer|1 year, TypeScript React Redux"""
EXPECTED_SKILLS = [
    "Python|SQL|ETL|Airflow|Spark|PostgreSQL",
    "React|TypeScript|JavaScript|HTML|CSS|Redux",
    "Java|Spring Boot|REST|MySQL|Redis|Docker",
    "Python|PyTorch|NLP|RAG|LangChain|FAISS",
    "AWS|Terraform|Kubernetes|Linux|Docker|Jenkins",
    "Excel|SQL|Power BI|Tableau|DAX",
]


def evaluate():
    labels = {}
    listings = []
    for i, row in enumerate(LISTINGS.splitlines()):
        label, title, detail = row.split("|")
        url = f"https://fixture.invalid/opening/{i}"
        labels[url] = label
        listings.append({"title": title, "url": url, "detail": detail})
    report = []
    for index, spec in enumerate(PROFILES):
        profile = resume(spec)
        expected = set(EXPECTED_SKILLS[index].split("|"))
        found = set(profile["skills"])

        def ranked(items, index=index, profile=profile):
            return [
                {
                    "title": m["title"],
                    "eligible": labels[m["url"]] == str(index),
                    "why": m["why"],
                    "index": int(m["url"].rsplit("/", 1)[1]),
                }
                for m in jobs.rank(items, profile, recommendations=True)
            ]

        first = ranked(listings)
        second = ranked(listings[::-1])
        record = {
            "role": spec[0],
            "parsed": profile,
            "missing": sorted(expected - found),
            "extra": sorted(found - expected),
            "role_degree_experience": profile["roles"] == [spec[0]]
            and profile["education"] == [spec[1]]
            and profile["experience"] == spec[2],
            "ranked": first,
            "reversed": second,
        }
        report.append(record)
        print(
            spec[0],
            "top 2 relevant",
            sum(i["eligible"] for i in first[:2]),
            "top 2 reversed",
            sum(i["eligible"] for i in second[:2]),
        )
    return report


if __name__ == "__main__":
    out = Path("tmp/benchmark-ranking.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(evaluate(), indent=2), encoding="utf8")
