import asyncio

from app.providers.common import model_text
from app.services import jobs
from app.services.chat import respond
from app.services.routing import intent


def test_job_search_refinements(rag):
    def ask(q, previous):
        return asyncio.run(respond(q, previous, evidence=rag))

    previous = []
    for q, expected in [
        ("Find Python developer jobs in Hyderabad", "Python developer in Hyderabad"),
        ("Only remote ones", "Python developer remote"),
        ("In Bengaluru instead", "Python developer in Bengaluru"),
        ("In Chennai", "Python developer in Chennai"),
        ("Only hybrid", "Python developer hybrid"),
        ("Find Data Analyst jobs", "Data Analyst"),
    ]:
        turn = ask(q, previous)
        assert turn["query"] == expected
        previous.append(turn)
    assert "Mentorship" in ask("What about mentorship?", previous)["subject"]


def test_search_after_resume():
    prev = [{"category": "R\u00e9sum\u00e9", "query": ""}]
    profile = {"roles": ["Data Engineer"]}
    assert intent("Remote only", prev, profile) == ("search", "Data Engineer remote")
    assert intent("Try again", prev, profile) == ("resume", "")
    prev[0]["category"] = "Resume"
    assert intent("Remote only", prev, profile) == ("search", "Data Engineer remote")


def test_work_mode_and_location():
    rows = [
        {
            "title": "Python Developer",
            "url": f"https://example.org/remote/{i}",
            "location": loc,
        }
        for i, loc in enumerate(
            ["Bengaluru", "Hyderabad", "No remote", "Remote", "Hybrid", "On-site", ""]
        )
    ]
    for query, idx in [
        ("remote", 3),
        ("in Bangalore", 0),
        ("in Hyderabad", 1),
        ("hybrid", 4),
        ("on-site", 5),
    ]:
        results = jobs.rank(jobs.rows(rows), query="Python Developer " + query)
        assert [item["url"] for item in results] == [rows[idx]["url"]]


def test_enhanced_profile():
    profile = jobs.parse_profile(
        "Forward Deployed Engineer, B.Tech. Work experience: 1 year 6 months. PySpark, K8s, Amazon Web Services, Retrieval-Augmented Generation. java@example.org https://github.com/demo/sql"
    )
    assert set(profile["skills"]) == {"Spark", "Kubernetes", "AWS", "RAG"}
    assert profile["roles"] == ["Forward Deployed Engineer"]
    assert profile["experience"] == "1 year 6 months"
    assert jobs.experience_fit(profile, "Engineer", "1.5 years")[0] >= 0
    assert jobs.experience_fit(profile, "Engineer", "24 months of experience")[0] < 0


def test_title_alignment():
    data = [
        {"title": t, "url": f"https://example.org/{i}", "skills": ["SQL", "Python"]}
        for i, t in enumerate(
            ["Data Analyst", "Data Engineering Intern", "Senior Data Engineer"]
        )
    ]
    profile = {
        "roles": ["Data Engineer"],
        "skills": ["SQL", "Python"],
        "experience": "6 months",
    }
    ranked = jobs.rank(jobs.rows(data), profile)
    assert ranked[0]["title"] == "Data Engineering Intern"
    assert ranked[-1]["title"] == "Senior Data Engineer"


def test_model_context_redaction():
    payload = model_text(
        "Write to demo@example.org, +91 90123 45678 or https://example.org/private"
    )
    assert "example" not in payload and "45678" not in payload


def test_unsupported_fields_are_not_sent():
    profile = jobs.parse_profile(
        "Python Data Engineer, Bachelor of PrivateSurname. Contact java@example.org"
    )
    assert "PrivateSurname" not in jobs.profile_text(profile)
