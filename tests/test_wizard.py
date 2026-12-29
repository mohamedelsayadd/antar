import httpx
import pytest

from antar import agent, chatgpt, claude, config, wizard


@pytest.fixture
def answers(monkeypatch):
    """Answer the wizard's questions in order; fails if it asks more."""

    def use(*values):
        queue = list(values)
        questions = []

        def answer(question=""):
            questions.append(question)
            return queue.pop(0)

        monkeypatch.setattr("builtins.input", answer)
        monkeypatch.setattr(wizard, "getpass", answer)
        return questions

    return use


@pytest.fixture
def providers(monkeypatch):
    monkeypatch.setattr(chatgpt, "sign_in", lambda: None)
    monkeypatch.setattr(chatgpt, "list_models", lambda: ["gpt-a", "gpt-b"])
    monkeypatch.setattr(claude, "sign_in", lambda: None)
    monkeypatch.setattr(claude, "save_key", lambda key: config.save_secrets(anthropic_api_key=key))
    monkeypatch.setattr(claude, "list_models", lambda: ["claude-opus-x", "claude-haiku-x"])
    monkeypatch.setattr(agent, "ask", lambda cfg, system, text: "OK")


def test_login_switches_provider(cfg, providers, answers, capsys):
    answers("1", "2")
    wizard.login_llm(cfg, "chatgpt", choose_model=True)
    assert (config.load().llm_provider, config.load().llm_model) == ("chatgpt", "gpt-b")
    answers("2", "sk-secret")
    wizard.login_llm(cfg, "claude", choose_model=False)
    assert (config.load().llm_provider, config.load().llm_model) == ("claude", "claude-haiku-x")
    output = capsys.readouterr().out
    assert "billed per token" in output and "sk-secret" not in output


def test_claude_subscription_default_and_warning_requires_yes(cfg, providers, answers, monkeypatch, capsys):
    signed_in = []
    monkeypatch.setattr(claude, "sign_in", lambda: signed_in.append(True))
    answers("", "y")
    with pytest.raises(config.UserError, match="stopped"):
        wizard.login_llm(cfg, "claude", choose_model=False)
    output = capsys.readouterr().out
    assert "forbid" in output and "restricted" in output and signed_in == []

    answers("", "yes")
    wizard.login_llm(cfg, "claude", choose_model=False)
    assert signed_in == [True]
    assert (config.load().llm_provider, config.load().llm_model) == ("claude", "claude-haiku-x")


def test_openai_key(cfg, providers, answers, monkeypatch, capsys):
    monkeypatch.setattr(chatgpt, "save_key", lambda key: config.save_secrets(openai_api_key=key))
    answers("2", "sk-secret")
    wizard.login_llm(cfg, "chatgpt", choose_model=False)
    assert config.load_secrets()["openai_api_key"] == "sk-secret" and config.load().llm_provider == "chatgpt"
    output = capsys.readouterr().out
    assert "platform.openai.com/api-keys" in output and "sk-secret" not in output


def test_refused_openai_key(cfg, answers, monkeypatch):
    transport = httpx.MockTransport(lambda request: httpx.Response(401, json={}))
    monkeypatch.setattr(chatgpt, "http", httpx.Client(transport=transport))
    answers("2", "bad")
    with pytest.raises(config.UserError, match="OpenAI refused the key"):
        wizard.login_llm(cfg, "chatgpt", choose_model=False)
    assert config.load_secrets() == {}


def test_chatgpt_stays_overall_default_provider(answers):
    answers("")
    assert wizard.choose_provider(config.Config()) == "chatgpt"


def test_failed_test_call_changes_nothing(cfg, providers, answers, monkeypatch):
    def fail(*args):
        raise ValueError("subscription_sharing_user_not_eligible")

    monkeypatch.setattr(agent, "ask", fail)
    answers("")
    with pytest.raises(config.UserError, match="cannot share its plan"):
        wizard.login_llm(cfg, "chatgpt", choose_model=False)
    assert config.load().llm_model == "test-model"


def test_refused_claude_key(cfg, answers, monkeypatch):
    transport = httpx.MockTransport(lambda request: httpx.Response(401, json={}))
    monkeypatch.setattr(claude, "http", httpx.Client(transport=transport))
    answers("2", "bad")
    with pytest.raises(config.UserError, match="refused the key"):
        wizard.login_llm(cfg, "claude", choose_model=False)
    assert config.load_secrets() == {}


def pdf(text: str) -> bytes:
    """A minimal one-page PDF."""
    stream = "BT /F1 12 Tf 50 700 Td " + " ".join(f"({line}) Tj 0 -20 Td" for line in text.splitlines()) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        " /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
    ]
    output, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    end = f"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n{len(output)}\n%%EOF\n"
    return f"{output}xref\n0 5\n0000000000 65535 f \n{table}{end}".encode()


CV_TEXT = (
    "Sara Ali\nNationality: Egyptian\nAI Engineer at Nile Labs since 2024\n"
    "Built RAG services with FastAPI and PostgreSQL for three large customers in Cairo and Giza"
)


@pytest.fixture
def world(home, providers, site, use_smtp, tmp_path, monkeypatch):
    """Everything outside the wizard is fake."""
    from types import SimpleNamespace

    from antar import linkedin, prefill, schedule

    (tmp_path / "my cv.pdf").write_bytes(pdf(CV_TEXT))
    state = SimpleNamespace(cv=str(tmp_path / "my cv.pdf"), smtp=use_smtp(), site=site, schedule=[])
    state.found = {"nationality": "Egyptian", "years_experience": 2.0, "current_company": "Nile Labs"}
    site.results = {
        'hiring "AI Engineer"': [("Mona", "AI Engineer in Cairo")],
        'hiring "ML Engineer"': [("Omar", "ML Engineer in Cairo")],
    }
    config.save_secrets(gmail_address="", gmail_app_password="")
    monkeypatch.setattr(linkedin, "install_browser", lambda: None)
    monkeypatch.setattr(linkedin, "sign_in", lambda: None)
    state.reads = 0

    def extract(cfg, cv):
        state.reads += 1
        if isinstance(state.found, Exception):
            raise state.found
        return dict(state.found)

    monkeypatch.setattr(prefill, "extract", extract)
    monkeypatch.setattr(schedule, "turn_on", lambda: state.schedule.append("on"))
    monkeypatch.setattr(schedule, "turn_off", lambda: state.schedule.append("off"))
    return state


PERSON = ["Sara Ali", "sara@example.com", "+20 100 000 0000", "Cairo", "Egypt"]


def test_quick_setup_asks_only_what_is_needed(world, answers, capsys):
    asked = answers("yes", "1", "1", "1", world.cv, *PERSON, "AI Engineer", "", "sara@gmail.com", "abcd efgh")
    wizard.setup(config.load(), None)
    assert [question.split(" [")[0].split(" (")[0].rstrip(": ") for question in asked[4:12]] == [
        "Path of your CV", "Full name", "Email", "Phone", "City", "Country",
        "Job titles you want, separated by commas",
        "Press Enter if this is right, or type the number of a line to correct",
    ]  # fmt: skip
    assert len(asked) == 14
    cfg = config.load()
    assert config.problems(cfg) == []
    assert (cfg.countries, cfg.remote, cfg.excluded_countries) == (["Egypt"], True, [])
    assert cfg.queries == ['hiring "AI Engineer"', 'hiring "AI Engineer" Egypt', 'hiring "AI Engineer" remote']
    assert (cfg.llm_model, cfg.years_experience, cfg.current_company) == ("gpt-a", 2.0, "Nile Labs")
    assert config.load_secrets()["gmail_app_password"] == "abcdefgh"
    assert [m["Subject"] for m in world.smtp.sent] == ["Antar: test email"] and world.schedule == ["on"]
    assert "Built RAG services" in (config.HOME / "cv.txt").read_text()
    output = capsys.readouterr().out
    assert "your CV seems to show: nationality" in output and "estimated" in output and "The search works." in output
    assert "abcd" not in output


def test_years_are_asked_only_if_the_cv_does_not_show_them(world, answers):
    world.found = {}
    answers("yes", "1", "1", "1", world.cv, *PERSON, "AI Engineer", "many", "1.5", "sara@gmail.com", "pw")
    wizard.setup(config.load(), None)
    assert config.load().years_experience == 1.5


def test_running_again_keeps_everything_with_enter(world, answers):
    answers("yes", "1", "1", "1", world.cv, *PERSON, "AI Engineer", "", "sara@gmail.com", "pw")
    wizard.setup(config.load(), None)
    before = config.load()
    answers(*[""] * 12)
    wizard.setup(config.load(), None)
    assert config.load() == before and world.reads == 1


def test_a_new_cv_changes_nothing_after_setup(world, answers, capsys):
    answers("yes", "1", "1", "1", world.cv, *PERSON, "AI Engineer", "", "sara@gmail.com", "pw")
    wizard.setup(config.load(), None)
    before = config.load()
    world.found = {"major": "Computer Science"}
    capsys.readouterr()
    answers(world.cv)
    wizard.setup(config.load(), "cv")
    assert "your CV seems to show: nationality" in capsys.readouterr().out
    answers("", "", "n", world.cv, *[""] * 9)
    wizard.setup(config.load(), None)
    assert config.load() == before and world.reads == 1


CONTACT = dict(zip(("name", "email", "phone", "city", "country"), PERSON, strict=True))


def test_enter_accepts_what_the_cv_filled(world, answers, capsys):
    world.found |= {**CONTACT, "job_titles": ["AI Engineer", "ML Engineer"]}
    asked = answers("yes", "1", "1", "1", world.cv, *[""] * 7, "", "pw")
    wizard.setup(config.load(), None)
    cfg = config.load()
    assert {field: getattr(cfg, field) for field in CONTACT} == CONTACT
    assert cfg.job_titles == ["AI Engineer", "ML Engineer"] and cfg.queries[0] == 'hiring "AI Engineer"'
    assert cfg.countries == ["Egypt"] and config.problems(cfg) == []
    assert "Full name [Sara Ali]: " in asked
    output = capsys.readouterr().out
    assert "Filled from your CV:" in output
    assert "  Full name: Sara Ali\n" in output and "  Job titles: AI Engineer, ML Engineer\n" in output


def test_a_failed_reading_is_tried_again_once(world, answers, capsys):
    world.found = config.UserError("no usable answer")
    answers("yes", "1", "1", "1", world.cv, "", *PERSON, "AI Engineer", "2", "sara@gmail.com", "pw")
    wizard.setup(config.load(), None)
    output = capsys.readouterr().out
    assert world.reads == 2 and output.count("no usable answer") == 2 and "type your details" in output


def test_an_interrupted_setup_reads_the_kept_cv(world, answers):
    answers("yes", "1", "1", "1", world.cv, "")
    with pytest.raises(IndexError):  # stopped at the second question
        wizard.setup(config.load(), None)
    answers("1", "", "", *PERSON, "AI Engineer", "", "sara@gmail.com", "pw")
    wizard.setup(config.load(), None)
    assert world.reads == 2 and config.load().current_company == "Nile Labs"


def test_new_titles_update_generated_queries_but_not_own_ones(world, answers):
    answers("yes", "1", "1", "1", world.cv, *PERSON, "AI Engineer", "", "sara@gmail.com", "pw")
    wizard.setup(config.load(), None)
    answers(*[""] * 8, "ML Engineer", "", "", "")
    wizard.setup(config.load(), None)
    cfg = config.load()
    assert cfg.queries[0] == 'hiring "ML Engineer"'
    cfg.queries = ["my own search"]
    answers(*[""] * 8, "Data Engineer", "", "", "")
    wizard.setup(cfg, None)
    assert config.load().queries == ["my own search"]


def test_full_setup_asks_everything(world, answers):
    fields = ["", "", "1999-03-12", *[""] * 11]  # 14 profile fields; years keep the estimate
    answers(
        "yes", "2", "2", "2", "sk-key", "1", world.cv, *PERSON, "AI Engineer", *fields,
        "Egypt, UAE", "n", "India", "25,000 EGP", "40,000 EGP", "y", "", "-", "one more", "",
        "sara@gmail.com", "pw", "10", "1", "9-18", "21:00", "y", "n",
    )  # fmt: skip
    wizard.setup(config.load(), None)
    cfg = config.load()
    assert (cfg.llm_provider, cfg.llm_model, cfg.date_of_birth) == ("claude", "claude-opus-x", "1999-03-12")
    assert (cfg.countries, cfg.remote, cfg.excluded_countries) == (["Egypt", "UAE"], False, ["India"])
    assert (cfg.current_salary, cfg.expected_salary) == ("25,000 EGP", "40,000 EGP")
    assert cfg.queries == ['hiring "AI Engineer"', "one more"]
    assert (cfg.max_emails_per_day, cfg.max_pages, cfg.active_hours, cfg.report_time) == (10, 1, [9, 18], "21:00")
    assert cfg.tailor_cv and world.schedule == ["off"] and config.problems(cfg) == []


def test_risks_must_be_accepted(world, answers):
    answers("y")
    with pytest.raises(config.UserError, match="stopped"):
        wizard.setup(config.load(), None)
    assert not (config.HOME / "config.json").exists()


def test_bad_cv_files(world, answers, tmp_path, capsys):
    (tmp_path / "scan.pdf").write_bytes(pdf("x"))
    (tmp_path / "word.pdf").write_bytes(b"not a pdf")
    answers(str(tmp_path / "none.pdf"), str(tmp_path / "scan.pdf"), str(tmp_path / "word.pdf"), f"'{world.cv}'")
    wizard.read_cv()
    output = capsys.readouterr().out
    assert "Cannot read" in output and "probably a scan" in output and "not a readable PDF" in output
    assert (config.HOME / "cv.pdf").read_bytes() == pdf(CV_TEXT)


def test_wrong_app_password_is_asked_again(cfg, answers, use_smtp, monkeypatch, capsys):
    import smtplib

    fake = use_smtp()
    monkeypatch.setattr(fake, "login", lambda user, password: password == "right" or _refuse(smtplib))
    answers("", "wrong", "", "right")
    wizard.gmail_step(cfg)
    assert "refused" in capsys.readouterr().out and config.load_secrets()["gmail_app_password"] == "right"


def _refuse(smtplib):
    raise smtplib.SMTPAuthenticationError(535, b"no")


def test_blocked_test_search(world, cfg, answers):
    from antar import linkedin

    world.site.results = dict.fromkeys(cfg.queries, linkedin.Blocked("check"))
    with pytest.raises(config.UserError, match="did not allow"):
        wizard.linkedin_step(cfg)
