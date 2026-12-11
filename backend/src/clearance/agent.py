"""The conversation loop: stream a turn, run the tools it asks for, repeat.

The loop never commits. The caller owns the transaction, so an API request commits a finished
exchange and an eval rolls it back.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clearance import prompts, tools
from clearance.actions import Origin
from clearance.model import (
    Block,
    Citation,
    CitationDelta,
    MessageParam,
    Model,
    TextDelta,
    Turn,
    Usage,
)
from clearance.models import Action, Conversation, Message, Person

GAVE_UP = "I couldn't finish that within my step limit. Please try asking in a narrower way."
DECLINED = "I can't help with that request."


@dataclass(frozen=True)
class Text:
    block: str
    """Identifies the content block across the turns of one reply."""
    text: str


@dataclass(frozen=True)
class Cited:
    block: str
    citation: Citation


@dataclass(frozen=True)
class ToolStarted:
    name: str


@dataclass(frozen=True)
class Proposed:
    action: Action


@dataclass(frozen=True)
class Finished:
    usage: Usage


Event = Text | Cited | ToolStarted | Proposed | Finished


class Agent:
    def __init__(self, model: Model, system_prompt: str, max_turns: int) -> None:
        self._model = model
        self._system_prompt = system_prompt
        self._max_turns = max_turns

    async def reply(
        self, session: AsyncSession, person: Person, conversation: Conversation, text: str
    ) -> AsyncIterator[Event]:
        history = await session.scalars(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)
        )
        sent: list[MessageParam] = [{"role": m.role, "content": m.content} for m in history]
        new: list[MessageParam] = [{"role": "user", "content": text}]
        manager = await session.get(Person, person.manager_id) if person.manager_id else None
        system: list[Block] = [
            {"type": "text", "text": self._system_prompt},
            {"type": "text", "text": prompts.about(person, manager, datetime.now(UTC).date())},
        ]
        usage = Usage()

        for step in range(self._max_turns):
            turn: Turn | None = None
            async for event in self._model.stream(
                system=system, tools=tools.DEFINITIONS, messages=sent + new
            ):
                match event:
                    case TextDelta(index, delta):
                        yield Text(f"{step}.{index}", delta)
                    case CitationDelta(index, citation):
                        yield Cited(f"{step}.{index}", citation)
                    case Turn():
                        turn = event
            assert turn is not None, "a model stream must end with its turn"
            usage += turn.usage
            new.append({"role": "assistant", "content": turn.content})

            if turn.stop_reason == "refusal":
                yield Text(f"{step}.refusal", DECLINED)
                break
            tool_uses = [block for block in turn.content if block["type"] == "tool_use"]
            if turn.stop_reason != "tool_use" or not tool_uses:
                break

            context = tools.Context(session, person)
            results = []
            for block in tool_uses:
                yield ToolStarted(block["name"])
                context.origin = Origin(conversation.id, block["id"])
                result = await tools.run(context, block["name"], block["input"])
                results.append(result.block(block["id"]))
            for action in context.proposed:
                yield Proposed(action)
            new.append({"role": "user", "content": results})
        else:
            # Out of steps with tool results unanswered: close the exchange so the next message
            # starts from a valid history.
            new.append({"role": "assistant", "content": [{"type": "text", "text": GAVE_UP}]})
            yield Text("gave-up", GAVE_UP)

        session.add_all(
            Message(conversation_id=conversation.id, role=m["role"], content=m["content"])
            for m in new
        )
        await session.flush()
        yield Finished(usage)
