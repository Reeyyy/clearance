"""A scripted stand-in for Claude, so the loop can be tested without the API."""

import copy
from collections.abc import AsyncIterator
from typing import Any

from clearance.model import Block, CitationDelta, MessageParam, StreamEvent, TextDelta, Turn, Usage
from clearance.model import Citation as ModelCitation


def text(value: str, citations: list[dict[str, Any]] | None = None) -> Block:
    return {"type": "text", "text": value, "citations": citations}


def tool_use(tool_use_id: str, tool: str, /, **arguments: Any) -> Block:
    return {"type": "tool_use", "id": tool_use_id, "name": tool, "input": arguments}


class ScriptedModel:
    """Plays back one turn per call and records every request it receives."""

    def __init__(self, *turns: list[Block], stop_reason: str | None = None) -> None:
        self._turns = list(turns)
        self._stop_reason = stop_reason
        self.requests: list[dict[str, Any]] = []

    async def stream(
        self, *, system: list[Block], tools: list[Block], messages: list[MessageParam]
    ) -> AsyncIterator[StreamEvent]:
        self.requests.append(
            copy.deepcopy({"system": system, "tools": tools, "messages": messages})
        )
        content = self._turns.pop(0) if self._turns else [text("Done.")]
        for index, block in enumerate(content):
            if block["type"] == "text":
                for citation in block.get("citations") or []:
                    yield CitationDelta(
                        index,
                        ModelCitation(
                            citation["source"], citation["title"], citation["cited_text"]
                        ),
                    )
                yield TextDelta(index, block["text"])
        uses_tools = any(block["type"] == "tool_use" for block in content)
        stop_reason = self._stop_reason or ("tool_use" if uses_tools else "end_turn")
        yield Turn(content, stop_reason, Usage(input=1000, output=100))

    def tool_results(self, request: int) -> list[Block]:
        """The tool results sent in the given request."""
        last = self.requests[request]["messages"][-1]
        assert last["role"] == "user"
        results: list[Block] = last["content"]
        return results
