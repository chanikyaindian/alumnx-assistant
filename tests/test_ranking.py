from app.services import jobs

PROFILE = {
    "skills": ["Python", "SQL", "Docker", "ETL"],
    "experience": "6 months",
    "roles": ["Data Engineer"],
}


def listings(*roles):
    return jobs.rows(
        [
            {"title": t, "description": d, "url": f"https://example.org/{i}"}
            for i, (t, d) in enumerate(roles)
        ]
    )


def test_breadth_beats_sparse_coverage():
    ranked = jobs.rank(
        listings(
            ("Recruiter", "SQL"),
            ("Data Engineer II", "Python SQL 3+ years"),
            ("Data Intern", "Python SQL Excel Power BI"),
            (
                "Data Engineer",
                "Python SQL Spark Airflow AWS Kafka Azure Databricks Docker Snowflake",
            ),
        ),
        PROFILE,
    )
    assert [r["title"] for r in ranked][:2] == ["Data Intern", "Data Engineer"]
    assert "Experience gap" in next(
        r["why"] for r in ranked if r["title"] == "Data Engineer II"
    )


def test_exact_search():
    ranked = jobs.rank(
        listings(("Senior AI Engineer", "LLM"), ("AI Engineer", "LLM")),
        query="AI Engineer",
    )
    assert ranked[0]["title"] == "AI Engineer"


def test_seniority():
    assert (
        jobs.experience_fit(PROFILE, "Engineer", "Internal and international systems")[
            0
        ]
        == 0
    )
    assert jobs.experience_fit(PROFILE, "Data Engineer", "0–2 yrs")[0] > 0
    assert jobs.experience_fit(PROFILE, "Lead Engineer", "SQL")[0] < 0
    for years in ("2 to 5 years", "10+ years", "3-5 yrs"):
        assert jobs.experience_fit(PROFILE, "Engineer", years)[0] < 0


def test_company_is_not_role_evidence():
    ranked = jobs.rank(
        listings(("Recruiter at Data Engineer Co", "SQL"), ("Data Engineer", "SQL")),
        PROFILE,
    )
    assert ranked[0]["title"] == "Data Engineer"
    assert "Matches your role" not in ranked[1]["why"]
