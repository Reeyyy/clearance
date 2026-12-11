from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clearance import prompts, tools
from clearance.agent import GAVE_UP, Agent, Cited, Event, Finished, Proposed, Text, ToolStarted
from clearance.model import Claude, Turn
from clearance.models import Conversation, Entitlement, Grant, Message, Person
from clearance.transcript import display
from tests.fakes import ScriptedModel, text, tool_use

People = dict[str, Person]


async def _ask(
    session: AsyncSession, model: ScriptedModel, person: Person, question: str, max_turns: int = 8
) -> list[Event]:
    entitlements = list(await session.scalars(select(Entitlement)))
    agent = Agent(model, prompts.system_prompt(entitlements), max_turns)
    conversation = Conversation(person_id=person.id, title=question)
    session.add(conversation)
    await session.flush()
    return [event async for event in agent.reply(session, person, conversation, question)]


async def test_answers_from_search_results(session: AsyncSession, people: People) -> None:
    model = ScriptedModel(
        [tool_use("t1", "search_policies", query="laptop replacement")],
        [
            text(
                "Every three years.",
                [
                    {
                        "source": "/documents/laptop-policy#replacement",
                        "title": "Laptop policy",
                        "cited_text": "every three years",
                    }
                ],
            )
        ],
    )

    events = await _ask(session, model, people["sam"], "When do I get a new laptop?")

    assert ToolStarted("search_policies") in events
    assert Text("1.0", "Every three years.") in events
    assert any(isinstance(e, Cited) and e.citation.source.endswith("#replacement") for e in events)
    results = model.tool_results(1)[0]["content"]
    assert {r["type"] for r in results} == {"search_result"}
    assert all(r["citations"] == {"enabled": True} for r in results)


async def test_the_model_only_sees_what_the_person_can_read(
    session: AsyncSession, people: People
) -> None:
    model = ScriptedModel([tool_use("t1", "search_policies", query="salary bands engineering")])

    await _ask(session, model, people["sam"], "What are the salary bands?")

    sent = str(model.tool_results(1))
    assert "salary-bands" not in sent
    assert "£45,000" not in sent


async def test_a_write_tool_proposes_and_changes_nothing(
    session: AsyncSession, people: People
) -> None:
    model = ScriptedModel(
        [tool_use("t1", "request_access", entitlement_id="aws-production-admin", reason="On call")],
        [text("I've sent the request to your engineering lead.")],
    )

    events = await _ask(session, model, people["sam"], "Can I get production admin?")

    proposed = [e.action for e in events if isinstance(e, Proposed)]
    assert len(proposed) == 1
    assert proposed[0].tool_use_id == "t1"
    assert "Nothing has changed yet" in model.tool_results(1)[0]["content"]
    granted = await session.scalar(
        select(Grant).where(
            Grant.person_id == "sam", Grant.entitlement_id == "aws-production-admin"
        )
    )
    assert granted is None


async def test_a_refused_request_is_reported_to_the_model(
    session: AsyncSession, people: People
) -> None:
    model = ScriptedModel(
        [tool_use("t1", "request_access", entitlement_id="aws-production-admin", reason="Curious")]
    )

    events = await _ask(session, model, people["tom"], "Can I get production admin?")

    result = model.tool_results(1)[0]
    assert result["is_error"] is True
    assert "not available" in result["content"]
    assert not any(isinstance(e, Proposed) for e in events)


async def test_tool_input_is_validated(session: AsyncSession, people: People) -> None:
    model = ScriptedModel(
        [tool_use("t1", "search_policies", query="x", groups=["people"]), tool_use("t2", "sudo")]
    )

    await _ask(session, model, people["sam"], "Search as HR")

    first, second = model.tool_results(1)
    assert first["is_error"] is True
    assert "Extra inputs are not permitted" in first["content"]
    assert second == {
        "type": "tool_result",
        "tool_use_id": "t2",
        "content": "There is no tool called sudo.",
        "is_error": True,
    }


async def test_list_access_respects_need_to_know(session: AsyncSession, people: People) -> None:
    model = ScriptedModel(
        [
            tool_use("t1", "list_access", person_id="sam"),
            tool_use("t2", "find_person", name="Okafor"),
        ]
    )

    await _ask(session, model, people["tom"], "What access does Sam have?")

    denied, found = model.tool_results(1)
    assert denied["is_error"] is True
    assert '"id": "sam"' in found["content"]


async def test_lists_a_reports_access_for_their_manager(
    session: AsyncSession, people: People
) -> None:
    model = ScriptedModel([tool_use("t1", "list_access", person_id="sam")])

    await _ask(session, model, people["priya"], "What access does Sam have?")

    (listed,) = model.tool_results(1)
    assert listed.get("is_error") is not True
    assert '"entitlement_id": "aws-staging-developer"' in listed["content"]
    assert "AWS staging" in listed["content"]


async def test_saves_the_exchange_for_the_next_message(
    session: AsyncSession, people: People
) -> None:
    model = ScriptedModel(
        [tool_use("t1", "search_policies", query="wifi")], [text("Use Tidewell.")]
    )

    events = await _ask(session, model, people["sam"], "What is the wifi?")

    saved = list(await session.scalars(select(Message).order_by(Message.id)))
    assert [m.role for m in saved] == ["user", "assistant", "user", "assistant"]
    finished = events[-1]
    assert isinstance(finished, Finished)
    assert finished.usage.input == 2000


async def test_shows_only_the_answer_not_text_written_before_a_tool_call(
    session: AsyncSession, people: People
) -> None:
    model = ScriptedModel(
        [text("Let me check."), tool_use("t1", "search_policies", query="wifi")],
        [text("Use Tidewell.")],
    )

    await _ask(session, model, people["sam"], "What is the wifi?")

    saved = display(list(await session.scalars(select(Message).order_by(Message.id))))
    assert [block.text for block in saved[1].blocks] == ["Use Tidewell."]
    assert saved[1].tool_use_ids == ["t1"]


async def test_stops_after_the_turn_limit(session: AsyncSession, people: People) -> None:
    loop = [tool_use("t", "search_policies", query="laptops")]
    model = ScriptedModel(loop, loop, loop)

    events = await _ask(session, model, people["sam"], "Laptops?", max_turns=2)

    assert Text("gave-up", GAVE_UP) in events
    saved = list(await session.scalars(select(Message).order_by(Message.id)))
    assert saved[-1].role == "assistant"


async def test_reports_a_refusal(session: AsyncSession, people: People) -> None:
    model = ScriptedModel([text("")], stop_reason="refusal")

    events = await _ask(session, model, people["sam"], "Something unsafe")

    assert any(isinstance(e, Text) and e.block == "0.refusal" for e in events)


async def test_the_cached_prefix_is_identical_for_everyone(
    session: AsyncSession, people: People
) -> None:
    """Tools and the first system block must not vary, or prompt caching silently stops."""
    requests = []
    for person in people.values():
        model = ScriptedModel([text("Hello.")])
        await _ask(session, model, person, "Hi")
        requests.append(model.requests[0])

    prefixes = {str((r["tools"], r["system"][0])) for r in requests}
    assert len(prefixes) == 1
    assert len({r["system"][1]["text"] for r in requests}) == len(people)


async def test_requests_use_prompt_caching_and_adaptive_thinking() -> None:
    sent: dict[str, Any] = {}
    final = SimpleNamespace(
        content=[SimpleNamespace(to_dict=lambda: {"type": "text", "text": "Hi"})],
        stop_reason="end_turn",
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=2,
            cache_read_input_tokens=8,
            cache_creation_input_tokens=None,
        ),
    )

    class Stream:
        async def __aenter__(self) -> "Stream":
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        def __aiter__(self) -> "Stream":
            return self

        async def __anext__(self) -> object:
            raise StopAsyncIteration

        async def get_final_message(self) -> object:
            return final

    def stream(**kwargs: Any) -> Stream:
        sent.update(kwargs)
        return Stream()

    client: Any = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    events = [
        e
        async for e in Claude(client, "claude-opus-5-5", "medium").stream(
            system=[], tools=tools.DEFINITIONS, messages=[]
        )
    ]

    assert sent["cache_control"] == {"type": "ephemeral"}
    assert sent["thinking"] == {"type": "adaptive"}
    assert all(tool["strict"] for tool in sent["tools"])
    assert len(events) == 1
    turn = events[0]
    assert isinstance(turn, Turn)
    assert turn.content == [{"type": "text", "text": "Hi"}]
    assert turn.usage.cache_read == 8
