import pytest

from antar import guard

CV = """Sara Ali | Cairo
Address: 12 Tahrir Street, Dokki, Cairo
Nationality: Egyptian
Born 12 March 1999
Current salary: 25,000 EGP
AI Engineer at Nile Labs since 2024
Built RAG services with FastAPI and PostgreSQL
https://github.com/sara-ali"""
POST = "We are hiring an AI Engineer. Send your CV to jobs@example.com"
BODY = "Hello, I am an AI Engineer at Nile Labs and I built RAG services with FastAPI."
EVIDENCE = ["AI Engineer at Nile Labs"]


def check(cfg, body=BODY, post=POST, subject="AI Engineer application", evidence=EVIDENCE):
    return guard.problems(cfg, CV, post, subject, body, evidence)


def test_a_true_email_passes(cfg):
    assert check(cfg) == []
    assert check(cfg, f"{BODY} I have 2 years of experience, since 2024: https://github.com/sara-ali.") == []
    assert check(cfg, "أعمل مهندسة ذكاء اصطناعي منذ ٢٠٢٤ ولدي خبرة ٢ سنة.") == []


@pytest.mark.parametrize(
    "body",
    [
        "I have 7 years of experience.", "I have seven years of experience.", "لدي ٧ سنوات خبرة",
        "I improved speed by 40%.", "See https://evil.example/cv", "See evil.io/cv", "Write to boss@evil.com",
        "Dear [Name], hello", "Hello {company}", "x" * 1501, "  ",
    ],
)  # fmt: skip
def test_invented_or_unfinished_content_is_refused(cfg, body):
    assert check(cfg, body)


@pytest.mark.parametrize("evidence", [[], [""], ["Expert in Kubernetes"], [*EVIDENCE, "PhD from MIT"]])
def test_evidence_must_be_real(cfg, evidence):
    assert check(cfg, evidence=evidence)


def test_evidence_ignores_spacing_and_case(cfg):
    assert check(cfg, evidence=["ai engineer  at NILE labs", "years_experience: 2"]) == []


PRIVATE = [
    ("I live at 12 Tahrir Street.", "Please send your home address", "أرسل السيرة الذاتية وعنوان السكن"),
    ("I live in Dokki.", "Send name, phone, address and CV", "محل الإقامة مطلوب"),
    ("I am Egyptian.", "Mention your nationality", "يرجى ذكر الجنسية"),
    ("I was born on 12/03/1999.", "Include your date of birth", "مع ذكر تاريخ الميلاد"),
    ("Birthdate: March 12th, 1999", "Include DOB", "تاريخ الميلاد"),
    ("My expected salary is 40k.", "Share your expected salary", "مع ذكر الراتب المتوقع"),
    ("I am looking for ٤٠٬٠٠٠ EGP.", "Send CV and salary expectations", "الراتب المطلوب"),
]


@pytest.mark.parametrize("sentence,english,arabic", PRIVATE)
def test_private_fields_only_when_asked(cfg, sentence, english, arabic):
    body = f"{BODY} {sentence}"
    assert check(cfg, body)
    assert check(cfg, body, post=f"{POST}. {english}") == []
    assert check(cfg, body, post=f"{POST}. {arabic}") == []


@pytest.mark.parametrize(
    "post", ["Send it to this email address: a@b.com", "You will address customer needs", "Any nationality is welcome",
             "Attractive salary", "Competitive package"],
)  # fmt: skip
def test_these_posts_do_not_ask(cfg, post):
    assert guard.requested(cfg, post) == {}


@pytest.mark.parametrize(
    "sentence",
    ["My current salary is good.", "I earn 25,000 EGP.", "Now at 25k.", "Now at 25 000 EGP.", "Now at 25.000 EGP.",
     "أتقاضى راتبا جيدا", "راتبي ٢٥٠٠٠", "Now at ٢٥ ألف", "Now at 25000"],
)  # fmt: skip
def test_current_salary_never_passes(cfg, sentence):
    post = f"{POST}. Send your current salary and expected salary. الراتب الحالي"
    assert "the current salary must never be mentioned" in check(cfg, f"{BODY} {sentence}", post=post)


def test_equal_salaries_allow_the_figure_only_as_the_expected_one(cfg):
    cfg.expected_salary = "25k EGP"
    post = f"{POST}. Send your expected salary"
    assert check(cfg, f"{BODY} My expected salary is 25,000 EGP.", post=post) == []
    assert check(cfg, f"{BODY} My current salary is 25,000 EGP.", post=post)
    assert check(cfg, f"{BODY} I want 25,000 EGP.")


def test_unset_expected_salary_is_not_invented(cfg):
    cfg.expected_salary = ""
    assert check(cfg, f"{BODY} My expected salary is negotiable.", post=f"{POST}. Send your expected salary")


def test_the_model_does_not_see_private_values(cfg):
    seen = f"{guard.visible_profile(cfg)}\n{guard.visible_cv(cfg, CV)}"
    for value in ("Tahrir", "Dokki", "Egyptian", "1999", "25,000", "40,000", "salary"):
        assert value not in seen
    assert "Built RAG services" in seen and "Nile Labs" in seen
    asked = guard.requested(cfg, "Send nationality and current salary")
    assert asked == {"nationality": "Egyptian"}


def test_private_fields_in_a_cv(cfg):
    assert guard.private_fields(CV) == ["address", "nationality", "current_salary"]
    assert guard.private_fields("Built an address book and a salary prediction model") == []


def test_reviewed_text_needs_no_evidence_but_every_other_check_stays(cfg):
    assert guard.find(cfg, CV, POST, "Subject", BODY, None) == []
    assert guard.find(cfg, CV, POST, "Subject", "I have 7 years. My salary is 25,000.", None) == [
        ("numbers", "7, 25000"), ("current_salary", ""),
    ]  # fmt: skip
