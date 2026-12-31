"""Regression cases from the review and new paraphrases outside the BM25 cases."""

import asyncio
import os

import pytest

from app import brain, jobs, main
from app.routing import intent
from app.semantic import FILES, SemanticIndex, model_path


@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ALUMNX_MCP_URL", "")


def ask(q, history=None):
    return asyncio.run(main.respond(q, history or []))


@pytest.mark.parametrize(
    "q,topic,needle",
    [
        ("When does the next batch kick off?", "schedule", "18 January"),
        ("What time will the sessions run on Saturdays?", "schedule", "11 AM"),
        ("What is taught in the fourth week?", "week4", "chunking"),
        (
            "Will I be able to attend the Accelerator alongside my full-time job?",
            "schedule",
            "weekday",
        ),
        ("Who got hired by DataBeat?", "stories", "Deepanshu Sonwane"),
        ("Who got hired at EPAM?", "stories", "Sai Santhosh"),
        ("What is taught in the 2nd week?", "week2", "CrewAI"),
        ("What are the live sessions during the Talent Hunt?", "huntlive", "8:30"),
        ("Where is the Alumnx blog?", "blog", "alumnx.com/blog"),
        ("What advice for senior leaders?", "leaders", "vendors"),
        ("What past workshops were held?", "workshops", "November"),
        ("Do I need to pay to enter the Talent Hunt?", "huntfee", "free"),
    ],
)
def test_answer_and_source(q, topic, needle):
    turn = ask(q)
    assert turn["topic"] == topic
    assert needle in turn["answer"]
    assert turn["sources"][0].startswith(
        "Original knowledge" if topic == "huntfee" else "Overview p"
    )
    if topic == "stories":
        assert "Tradl" not in turn["answer"]


@pytest.mark.parametrize(
    "question",
    [
        "Is there a money-back guarantee if I don't get placed?",
        "Can I pay half upfront?",
        "Can I take the Accelerator in Marathi?",
        "What will I learn in the 7th week?",
        "What is the fee for the robotics course?",
        "How big is the next Accelerator intake?",
        "Is the mentorship on Zoom?",
        "When does mentorship registration open?",
        "Who owns Alumnx?",
        "Where is your Boston office?",
        "What is the average salary of a DataBeat employee?",
        "Is there an evening batch in Mumbai?",
    ],
)
def test_refuse_missing_details(question):
    assert ask(question)["answer"] == brain.MISSING


def test_week_navigation():
    history = []
    for q, topic in [
        ("What happens in week four?", "week4"),
        ("And the following week?", "week5"),
        ("Next week?", "week6"),
        ("Next week?", ""),
    ]:
        turn = ask(q, history)
        assert turn["topic"] == topic
        history.append(turn)


@pytest.mark.parametrize(
    "question,expected",
    [
        ("How do I catch a recruiter's eye with my work?", "portfolio"),
        ("Where have people ended up after graduating?", "stories"),
        ("Can the instructors troubleshoot my code?", "support"),
        ("How can I make an impression on recruiters?", "portfolio"),
        ("Can my company organize a team workshop?", "corporate"),
    ],
)
def test_real_local_model(question, expected):
    if os.getenv("SEMANTIC_SEARCH") == "0" or not all(
        (model_path() / f).exists() for f in FILES
    ):
        pytest.skip("Run python -m scripts.setup_semantic to enable model checks")
    turn = ask(question)
    assert turn["topic"] == expected
    assert any(s["model"] == "Local MiniLM" for s in turn["stages"])
    assert turn["usage"] == {"input": 0, "output": 0, "cost": 0}


def test_missing_model_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv("MINILM_PATH", str(tmp_path))
    monkeypatch.setattr(brain.EVIDENCE, "semantic", SemanticIndex(brain.DOCS))
    assert ask("What is taught in the fourth week?")["topic"] == "week4"
    assert (
        ask("Where have people ended up after graduating?")["answer"] == brain.MISSING
    )


def test_job_search_refinements():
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
    assert ask("What about mentorship?", previous)["topic"] == "mentorship"


def test_search_after_resume():
    prev = [{"category": "R\u00e9sum\u00e9", "query": ""}]
    profile = {"roles": ["Data Engineer"]}
    assert intent("Remote only", prev, profile) == ("search", "Data Engineer remote")
    assert intent("Try again", prev, profile) == ("resume", "")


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
    payload = brain.model_text(
        "Write to demo@example.org, +91 90123 45678 or https://example.org/private"
    )
    assert "example" not in payload and "45678" not in payload


def test_unsupported_fields_are_not_sent():
    profile = jobs.parse_profile(
        "Python Data Engineer, Bachelor of PrivateSurname. Contact java@example.org"
    )
    assert "PrivateSurname" not in jobs.profile_text(profile)


@pytest.mark.parametrize(
    "question,target",
    [
        ("Who is Alumnx's cofounder?", ""),
        ("Does Alumnx have a physical campus in Delhi?", ""),
        ("What is Alumnx's annual turnover?", ""),
        ("How much time should I dedicate every day?", "schedule"),
        ("During which week do we study vector databases?", "week4"),
        ("Which week teaches MCP?", "week6"),
        (
            "Can a manager without coding experience sign up for mentorship?",
            "mentorship",
        ),
        ("Is the course instructor an IIT graduate?", "founder"),
        ("How do I build a strong portfolio?", "portfolio"),
        ("Can I do the FDE contest with my friend?", "hunt"),
        ("Can they help our company use AI?", "corporate"),
    ],
)
def test_separate_review_prompts(question, target):
    assert ask(question)["topic"] == target


@pytest.mark.parametrize(
    "question, expected",
    [
        ("Which institute did the founder graduate from for his B.Tech?", "founder"),
        ("If I take Standard, do I still get a certificate?", "plans"),
        ("Does the more expensive Accelerator plan include mock interviews?", "plans"),
        ("What dates are set aside for vector databases and chunking?", "week4"),
        (
            "For how many months can mentorship participants reach out by email?",
            "mentorsupport",
        ),
        ("Who became a Python developer at GlobalData?", "stories"),
        ("Is there an EMI option with zero interest for the Accelerator?", ""),
        (
            "What is the exact monthly stipend in rupees for the Talent Hunt winners?",
            "",
        ),
        ("What percentage of the last Accelerator batch got hired within 90 days?", ""),
        ("Will Alumnx provide a laptop for the full six weeks?", ""),
        ("Does FDE bootcamp include a free laptop?", ""),
        ("Are there scholarships for Alumnx couces?", ""),
        ("FDE boot camp fees?", "plans"),
    ],
)
def test_review_questions(question, expected):
    assert ask(question)["topic"] == expected


def test_course_list_and_bootcamp_in_conversation():
    history = []
    for question, expected in [
        ("Hi", ""),
        ("list the all alumnx couces", "programs"),
        ("FDE bootcamp", "accelerator"),
        ("hi", ""),
        ("what is alumnx", "about"),
        ("list the all alumnx couces", "programs"),
        ("list the all alumnx courses", "programs"),
    ]:
        reply = ask(question, history)
        assert reply["topic"] == expected
        history.append(reply)
    assert history[-1]["answer"] == history[-2]["answer"]
