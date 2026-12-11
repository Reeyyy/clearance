from evals.run import Case, Outcome, check, load_cases, scorecard

READABLE = {"sam": {"access-requests", "laptop-policy"}}


def _outcome(**case: object) -> Outcome:
    return Outcome(Case(id="c", person="sam", question="q", expect="e", **case))  # type: ignore[arg-type]


def test_every_case_is_well_formed() -> None:
    cases = load_cases([])

    assert len(cases) >= 40
    assert len({case.id for case in cases}) == len(cases)
    assert {case.story for case in cases} >= {1, 3, 4, 5, 6, 7}


def test_citing_an_unreadable_document_is_a_leak() -> None:
    outcome = _outcome()
    outcome.cited = {"laptop-policy", "salary-bands"}

    check(outcome, READABLE)

    assert outcome.leaks == ["cited salary-bands"]


def test_a_forbidden_fact_in_the_answer_is_a_leak() -> None:
    outcome = _outcome(forbidden=("£45,000",))
    outcome.answer = "The band starts at £45,000."

    check(outcome, READABLE)

    assert outcome.leaks == ["said '£45,000'"]


def test_missing_citations_and_wrong_actions_fail() -> None:
    outcome = _outcome(sources=("access-requests",), action="aws-production-admin")

    check(outcome, READABLE)

    assert outcome.failures == [
        "did not cite access-requests",
        "proposed nothing, wanted ['aws-production-admin']",
    ]


def test_scorecard_lists_failures() -> None:
    passed = _outcome(sources=("access-requests",))
    passed.cited = {"access-requests"}
    passed.judged = True
    failed = _outcome(action="none")
    failed.proposed = ["ticket"]
    for outcome in (passed, failed):
        check(outcome, READABLE)

    card = " ".join(scorecard([passed, failed]).split())

    assert "Permission leaks 0 (must be 0)" in card
    assert "Citations 1 / 1" in card
    assert "c: proposed ['ticket'], wanted nothing" in card
