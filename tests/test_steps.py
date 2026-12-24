import pytest
from test_wizard import CV_TEXT, pdf

from antar import config, schedule, steps


def test_update_saves_and_normalises(cfg):
    steps.update({"name": "Mona", "years_experience": 3, "headless": True})
    saved = config.load()
    assert (saved.name, saved.years_experience, saved.headless) == ("Mona", 3.0, True)


@pytest.mark.parametrize(
    "field,value",
    [("email", "no"), ("phone", "12"), ("date_of_birth", "12/03/1999"), ("years_experience", 99), ("name", ""),
     ("queries", ["q"] * 6), ("active_hours", [20, 8]), ("report_time", "25:00"), ("max_pages", 0),
     ("max_emails_per_day", "many"), ("queries", "text"), ("llm_model", "x"), ("nonsense", 1),
     ("accepted_risks", False)],
)  # fmt: skip
def test_update_names_the_invalid_field_and_saves_nothing(cfg, field, value):
    with pytest.raises(steps.InvalidFields) as error:
        steps.update({"city": "Giza", field: value})
    assert error.value.fields == [field] and config.load() == cfg


def test_a_half_finished_setup_can_be_saved(home):
    steps.update({"accepted_risks": True})
    cfg = steps.update({"name": "Sara", "country": "Egypt", "job_titles": ["AI Engineer"]})
    assert (cfg.countries, cfg.remote) == (["Egypt"], True)
    assert cfg.queries == ['hiring "AI Engineer"', 'hiring "AI Engineer" Egypt', 'hiring "AI Engineer" remote']


def test_generated_queries_follow_changes_but_own_ones_stay(cfg):
    assert steps.update({"job_titles": ["ML Engineer"]}).queries[0] == 'hiring "ML Engineer"'
    moved = steps.update({"country": "Jordan"})
    assert moved.countries == ["Jordan"] and moved.queries[1] == 'hiring "ML Engineer" Jordan'
    steps.update({"queries": ["my own"]})
    assert steps.update({"job_titles": ["Data Engineer"]}).queries == ["my own"]
    assert steps.update({"queries": []}).queries[0] == 'hiring "Data Engineer"'


def test_cv_files(home, monkeypatch):
    steps.save_cv(pdf(CV_TEXT))
    for data, code in ((pdf("x"), "cv_scan"), (b"no pdf", "cv_unreadable")):
        with pytest.raises(steps.InvalidInput) as error:
            steps.save_cv(data)
        assert error.value.code == code
    monkeypatch.setattr(steps, "MAX_CV_BYTES", 10)
    with pytest.raises(steps.InvalidInput, match="10 MB"):
        steps.save_cv(pdf(CV_TEXT))
    assert (home / "cv.pdf").read_bytes() == pdf(CV_TEXT)


def test_a_waiting_run_uses_settings_saved_meanwhile(cfg, monkeypatch):
    seen = []
    monkeypatch.setattr(schedule, "_run_is_due", lambda cfg: True)
    monkeypatch.setattr(schedule, "_scheduled_run", lambda cfg: seen.append(cfg.city))
    monkeypatch.setattr(schedule.time, "sleep", lambda seconds: steps.update({"city": "Giza"}))
    schedule.tick(cfg)
    assert seen == ["Giza"]
