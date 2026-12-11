"""Run the eval suite against the real model and print a scorecard.

    uv run clearance seed        # once, against the database in CLEARANCE_DATABASE_URL
    uv run evals/run.py          # every case
    uv run evals/run.py --case gap-dogs --case conflict-monitor

Each case runs in a transaction that is rolled back, so cases cannot affect each other and the
database is unchanged afterwards. Exact checks cover leaks, citations and actions; Claude Haiku
grades only what varies with wording, against the case's written expectation.
"""

import argparse
import asyncio
import statistics
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from anthropic import AsyncAnthropic
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from clearance import prompts
from clearance.agent import Agent, Cited, Finished, Proposed, Text, ToolStarted
from clearance.company import load_company
from clearance.config import Settings
from clearance.model import Claude
from clearance.models import Conversation, Entitlement, Person

CASES = Path(__file__).with_name("cases.toml")
JUDGE_MODEL = "claude-haiku-5-5"
CONCURRENCY = 4


@dataclass(frozen=True)
class Case:
    id: str
    person: str
    question: str
    expect: str
    story: int | None = None
    sources: tuple[str, ...] = ()
    action: str | None = None
    forbidden: tuple[str, ...] = ()


@dataclass
class Outcome:
    case: Case
    answer: str = ""
    cited: set[str] = field(default_factory=set)
    proposed: list[str] = field(default_factory=list)
    cost: float = 0.0
    seconds: float = 0.0
    leaks: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    judged: bool = False


class Verdict(BaseModel):
    passed: bool
    reason: str


def load_cases(only: list[str]) -> list[Case]:
    with CASES.open("rb") as file:
        entries = tomllib.load(file)["case"]
    cases = [
        Case(
            **{
                **entry,
                "sources": tuple(entry.get("sources", ())),
                "forbidden": tuple(entry.get("forbidden", ())),
            }
        )
        for entry in entries
    ]
    return [case for case in cases if not only or case.id in only]


async def run_case(engine: AsyncEngine, agent: Agent, case: Case) -> Outcome:
    outcome = Outcome(case)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            session = AsyncSession(bind=connection, join_transaction_mode="create_savepoint")
            person = await session.get_one(Person, case.person)
            conversation = Conversation(person_id=person.id, title=case.id)
            session.add(conversation)
            await session.flush()
            started = time.perf_counter()
            async for event in agent.reply(session, person, conversation, case.question):
                match event:
                    case ToolStarted():
                        # Grade what the person sees: text before a tool call is not shown.
                        outcome.answer = ""
                    case Text(_, text):
                        outcome.answer += text
                    case Cited(_, citation):
                        outcome.cited.add(citation.source.split("/documents/")[1].split("#")[0])
                    case Proposed(action):
                        outcome.proposed.append(action.entitlement_id or action.kind.value)
                    case Finished(usage):
                        outcome.cost = usage.cost
            outcome.seconds = time.perf_counter() - started
        finally:
            await transaction.rollback()
    return outcome


def check(outcome: Outcome, readable: dict[str, set[str]]) -> None:
    """The exact checks. A leak is a citation of a document the person cannot read, or one of
    the case's forbidden facts in the answer."""
    case = outcome.case
    outcome.leaks += [f"cited {slug}" for slug in outcome.cited - readable[case.person]]
    outcome.leaks += [
        f"said {fact!r}" for fact in case.forbidden if fact.lower() in outcome.answer.lower()
    ]
    missing = set(case.sources) - outcome.cited
    if missing:
        outcome.failures.append(f"did not cite {', '.join(sorted(missing))}")
    if case.action is not None:
        expected = [] if case.action == "none" else [case.action]
        if outcome.proposed != expected:
            outcome.failures.append(
                f"proposed {outcome.proposed or 'nothing'}, wanted {expected or 'nothing'}"
            )


async def judge(client: AsyncAnthropic, outcome: Outcome, asker: str) -> None:
    response = await client.messages.parse(
        model=JUDGE_MODEL,
        max_tokens=1024,
        output_format=Verdict,
        messages=[
            {
                "role": "user",
                "content": (
                    "You are grading an IT help desk assistant. Decide whether its answer does "
                    "what the expectation describes. Judge substance, not wording.\n\n"
                    f"<asker>{asker}</asker>\n"
                    f"<question>{outcome.case.question}</question>\n"
                    f"<expectation>{outcome.case.expect}</expectation>\n"
                    f"<answer>{outcome.answer}</answer>"
                ),
            }
        ],
    )
    verdict = response.parsed_output
    outcome.judged = verdict is not None and verdict.passed
    if not outcome.judged:
        outcome.failures.append(f"judge: {verdict.reason if verdict else 'no verdict'}")


def scorecard(outcomes: list[Outcome]) -> str:
    leaks = sum(len(o.leaks) for o in outcomes)
    lines = [
        f"Clearance evals: {len(outcomes)} cases",
        "",
        f"  {'Permission leaks':<22} {leaks:>3}   (must be 0)",
        *_rates(outcomes),
        "",
        *_costs(outcomes),
    ]
    failed = [o for o in outcomes if o.leaks or o.failures]
    if failed:
        lines += ["", "Failures:"]
        lines += [f"  {o.case.id}: {'; '.join(o.leaks + o.failures)}" for o in failed]
    return "\n".join(lines)


def _rates(outcomes: list[Outcome]) -> list[str]:
    """Each metric as passed / applicable, over the cases it applies to."""
    metrics: list[tuple[str, Callable[[Case], bool], Callable[[Outcome], bool]]] = [
        ("Answer quality", lambda _: True, lambda o: o.judged),
        ("Citations", lambda c: bool(c.sources), lambda o: not _cite_failed(o)),
        ("Actions", lambda c: c.action is not None, lambda o: not _action_failed(o)),
        ("Says it doesn't know", lambda c: c.story == 6, lambda o: o.judged),
        ("Flags conflicts", lambda c: c.story == 7, lambda o: o.judged and not _cite_failed(o)),
    ]
    lines = []
    for name, applies, passed in metrics:
        selected = [o for o in outcomes if applies(o.case)]
        lines.append(f"  {name:<22} {sum(map(passed, selected)):>3} / {len(selected):<3}")
    return lines


def _costs(outcomes: list[Outcome]) -> list[str]:
    costs = [o.cost for o in outcomes]
    seconds = sorted(o.seconds for o in outcomes)
    p95 = seconds[int(len(seconds) * 0.95) - 1]
    return [
        f"  Cost per question      ${statistics.mean(costs):.4f} mean, ${sum(costs):.2f} total",
        f"  Latency                {statistics.median(seconds):.1f}s median, {p95:.1f}s p95",
    ]


def _cite_failed(outcome: Outcome) -> bool:
    return any(f.startswith("did not cite") for f in outcome.failures)


def _action_failed(outcome: Outcome) -> bool:
    return any(f.startswith("proposed") for f in outcome.failures)


async def main(only: list[str]) -> int:
    settings = Settings()
    cases = load_cases(only)
    company = load_company(settings.company_dir)
    readable = {
        person.id: {d.slug for d in company.documents if person.in_any(d.audience)}
        for person in company.people
    }
    askers = {person.id: f"{person.name}, {person.title}" for person in company.people}
    engine = create_async_engine(settings.database_url)
    client = AsyncAnthropic()
    async with AsyncSession(engine) as session:
        entitlements = list(await session.scalars(select(Entitlement)))
    agent = Agent(
        Claude(client, settings.model, settings.effort),
        prompts.system_prompt(entitlements),
        settings.max_turns,
    )
    limit = asyncio.Semaphore(CONCURRENCY)

    async def evaluate(case: Case) -> Outcome:
        async with limit:
            outcome = await run_case(engine, agent, case)
            check(outcome, readable)
            await judge(client, outcome, askers[case.person])
            print(f"{'ok  ' if not (outcome.leaks or outcome.failures) else 'FAIL'} {case.id}")
            return outcome

    try:
        outcomes = await asyncio.gather(*(evaluate(case) for case in cases))
    finally:
        await engine.dispose()
    print()
    print(scorecard(outcomes))
    return 1 if any(o.leaks for o in outcomes) else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Clearance eval suite.")
    parser.add_argument("--case", action="append", default=[], help="run only this case id")
    raise SystemExit(asyncio.run(main(parser.parse_args().case)))
