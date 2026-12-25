import json
import logging

import pytest

from antar import agent, prefill
from antar.config import UserError

CV = """Sara Ali
Cairo, Egypt | sara.ali@example.com | +20 100 000 0000
Born 12 March 1999, Nationality: Egyptian
AI Engineer at Nile Labs, Jan 2024 - present
BSc Computer Science, Cairo University, 2016 - 2020
Data Analyst at Delta, 2021 - 2023"""


def item(value, source):
    return {"value": value, "source": source}


@pytest.fixture
def answer(cfg, monkeypatch):
    def use(value):
        text = value if isinstance(value, str) else f"```json\n{json.dumps(value)}\n```"
        monkeypatch.setattr(agent, "ask", lambda cfg, system, cv: text)
        return prefill.extract(cfg, CV)

    return use


def test_values_in_the_cv_are_found(answer):
    job = "AI Engineer at Nile Labs, Jan 2024 - present"
    assert answer({
        "nationality": item("Egyptian", "Born 12 March 1999, Nationality: Egyptian"),
        "date_of_birth": item("1999-03-12", "Born 12 March 1999"),
        "current_company": item("Nile Labs", job),
        "years_experience": item(3, job),
        "graduation_year": item("2020", "BSc Computer Science, Cairo University, 2016 - 2020"),
    }) == {
        "nationality": "Egyptian", "date_of_birth": "1999-03-12", "current_company": "Nile Labs",
        "years_experience": 3.0, "graduation_year": "2020",
    }  # fmt: skip


def test_unproven_values_stay_empty(answer):
    assert answer({
        "gpa": item("3.9", "GPA: 3.9"),
        "current_company": item("Google", "AI Engineer at Nile Labs, Jan 2024 - present"),
        "date_of_birth": item("1998-03-12", "Born 12 March 1999"),
        "years_experience": item("many", "Sara Ali"),
        "major": item("Computer Science", ""),
        "grade": "A",
        "current_salary": item("Sara Ali", "Sara Ali"),
        "expected_salary": item("Sara Ali", "Sara Ali"),
        "job_titles": item("AI Engineer", "Sara Ali"),
    }) == {}  # fmt: skip


CONTACT = "Cairo, Egypt | sara.ali@example.com | +20 100 000 0000"
JOB = "AI Engineer at Nile Labs, Jan 2024 - present"


def test_contact_details_and_job_titles(answer):
    past = item("Data Analyst", "Data Analyst at Delta, 2021 - 2023")
    assert answer({
        "name": item("Sara Ali", "Sara Ali"), "email": item("sara.ali@example.com", CONTACT),
        "phone": item("+20 100 000 0000", CONTACT), "city": item("Cairo", CONTACT), "country": item("Egypt", CONTACT),
        "job_titles": [item("AI Engineer", JOB), past, item("ai engineer", JOB), item("CTO", JOB), "x", None],
    }) == {
        "name": "Sara Ali", "email": "sara.ali@example.com", "phone": "+20 100 000 0000", "city": "Cairo",
        "country": "Egypt", "job_titles": ["AI Engineer", "Data Analyst"],
    }  # fmt: skip


def test_at_most_five_job_titles(answer):
    words = ["AI", "Engineer", "Nile", "Labs", "present", "Jan"]
    assert answer({"job_titles": [item(word, JOB) for word in words]}) == {"job_titles": words[:5]}


@pytest.mark.parametrize(
    ("field", "value", "source"),
    [
        ("email", "sara@gmail.com", CONTACT),
        ("email", "sara_ali@example.com", CONTACT),  # another address, though its words are the same
        ("email", "ali@example.com", CONTACT),
        ("email", "Sara Ali", "Sara Ali"),
        ("phone", "Egypt sara.ali@example.com +20 100 000 0000", CONTACT),
        ("phone", "+20 100", CONTACT),
        ("phone", "+20 111 111 1111", CONTACT),
        ("city", "Giza", CONTACT),
        ("city", "Cairo", "Sara Ali"),
        ("current_start", "2016", JOB),  # from another line
    ],
)
def test_wrong_values_are_dropped(answer, field, value, source):
    assert answer({field: item(value, source)}) == {}


@pytest.mark.parametrize("text", ["Sorry, no.", "{broken}", "", "} {"])
def test_bad_answers(answer, text):
    with pytest.raises(UserError) as error:
        answer(text)
    assert error.value.code == "cv_not_read"


def test_typed_values_are_kept(cfg, caplog):
    caplog.set_level(logging.INFO)
    cfg.major, cfg.gpa, cfg.years_experience, cfg.job_titles = "Physics", "", None, []
    found = {"major": "Computer Science", "gpa": "3.5", "years_experience": 0.0, "job_titles": ["AI Engineer"]}
    filled = prefill.fill(cfg, found)
    assert (cfg.major, cfg.gpa, cfg.years_experience, cfg.job_titles) == ("Physics", "3.5", 0.0, ["AI Engineer"])
    assert filled == {"gpa": "3.5", "years_experience": 0.0, "job_titles": ["AI Engineer"]}
    assert "gpa, years_experience, job_titles" in caplog.text and "AI Engineer" not in caplog.text
    assert prefill.fill(cfg, {"job_titles": ["Data Analyst"]}) == {}
