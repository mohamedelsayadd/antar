import json

import pytest

from antar import agent, prefill

CV = """Sara Ali
Born 12 March 1999, Nationality: Egyptian
AI Engineer at Nile Labs, Jan 2024 - present
BSc Computer Science, Cairo University, 2016 - 2020"""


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


@pytest.mark.parametrize("text", ["Sorry, no.", "{broken}", "", "} {"])
def test_bad_answers(answer, text):
    assert answer(text) == {}


def test_typed_values_are_kept(cfg):
    cfg.major, cfg.gpa, cfg.years_experience = "Physics", "", None
    prefill.fill(cfg, {"major": "Computer Science", "gpa": "3.5", "years_experience": 0.0})
    assert (cfg.major, cfg.gpa, cfg.years_experience) == ("Physics", "3.5", 0.0)
