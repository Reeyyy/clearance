"""The boundary with the Claude API.

The agent loop depends on the small `Model` protocol below rather than on the SDK, so tests can
script the model's turns and the loop can be read without knowing the SDK's event types.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol, cast

from anthropic import AsyncAnthropic

Block = dict[str, Any]
MessageParam = dict[str, Any]

# Claude Opus 5.5, US dollars per million tokens. Cache writes are for the five-minute cache.
PRICES = {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}


@dataclass(frozen=True)
class Usage:
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input + other.input,
            self.output + other.output,
            self.cache_read + other.cache_read,
            self.cache_write + other.cache_write,
        )

    @property
    def cost(self) -> float:
        tokens = {
            "input": self.input,
            "output": self.output,
            "cache_read": self.cache_read,
            "cache_write": self.cache_write,
        }
        return sum(tokens[kind] * PRICES[kind] for kind in tokens) / 1_000_000


@dataclass(frozen=True)
class Citation:
    source: str
    title: str
    cited_text: str


@dataclass(frozen=True)
class TextDelta:
    index: int
    text: str


@dataclass(frozen=True)
class CitationDelta:
    index: int
    citation: Citation


@dataclass(frozen=True)
class Turn:
    """A finished response: its content blocks exactly as the API sent them."""

    content: list[Block]
    stop_reason: str | None
    usage: Usage


StreamEvent = TextDelta | CitationDelta | Turn


class Model(Protocol):
    def stream(
        self, *, system: list[Block], tools: list[Block], messages: list[MessageParam]
    ) -> AsyncIterator[StreamEvent]:
        """Yield text and citations as they arrive, then the finished turn."""
        ...


class Claude:
    def __init__(self, client: AsyncAnthropic, model: str, effort: str) -> None:
        self._client = client
        self._model = model
        self._effort = effort

    async def stream(
        self, *, system: list[Block], tools: list[Block], messages: list[MessageParam]
    ) -> AsyncIterator[StreamEvent]:
        async with self._client.beta.messages.stream(
            model=self._model,
            max_tokens=16_000,
            thinking={"type": "adaptive"},
            output_config={"effort": cast(Any, self._effort)},
            # Cache everything up to the newest message, so each turn reuses the last.
            cache_control={"type": "ephemeral"},
            # If a safety classifier declines, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=cast(Any, system),
            tools=cast(Any, tools),
            messages=cast(Any, messages),
        ) as stream:
            async for event in stream:
                if event.type != "content_block_delta":
                    continue
                if event.delta.type == "text_delta":
                    yield TextDelta(event.index, event.delta.text)
                elif event.delta.type == "citations_delta":
                    citation = event.delta.citation
                    if citation.type == "search_result_location":
                        yield CitationDelta(
                            event.index,
                            Citation(citation.source, citation.title or "", citation.cited_text),
                        )
            message = await stream.get_final_message()
        usage = message.usage
        yield Turn(
            content=[block.to_dict() for block in message.content],
            stop_reason=message.stop_reason,
            usage=Usage(
                usage.input_tokens,
                usage.output_tokens,
                usage.cache_read_input_tokens or 0,
                usage.cache_creation_input_tokens or 0,
            ),
        )
