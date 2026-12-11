"""Turn stored Messages API history into what the chat shows.

One reply from Clearance can span several API messages (text, tool calls, tool results, more
text). The chat shows it as one message, with its citations and the cards for any actions.
"""

from typing import Any

from pydantic import BaseModel

from clearance.models import Message


class CitationOut(BaseModel):
    source: str
    title: str
    cited_text: str


class BlockOut(BaseModel):
    text: str
    citations: list[CitationOut]


class MessageOut(BaseModel):
    role: str
    blocks: list[BlockOut]
    tool_use_ids: list[str]
    """Tool calls in this reply, so the chat can place each action's card."""


def display(messages: list[Message]) -> list[MessageOut]:
    shown: list[MessageOut] = []
    for message in messages:
        if message.role == "user":
            if isinstance(message.content, str):
                shown.append(
                    MessageOut(role="user", blocks=[_text(message.content)], tool_use_ids=[])
                )
            continue  # tool results belong to the reply around them
        if not shown or shown[-1].role != "assistant":
            shown.append(MessageOut(role="assistant", blocks=[], tool_use_ids=[]))
        reply = shown[-1]
        for block in message.content:
            if block["type"] == "text":
                reply.blocks.append(_text(block["text"], block.get("citations") or []))
            elif block["type"] == "tool_use":
                reply.tool_use_ids.append(block["id"])
    return shown


def _text(text: str, citations: list[dict[str, Any]] | None = None) -> BlockOut:
    return BlockOut(
        text=text,
        citations=[
            CitationOut(source=c["source"], title=c.get("title") or "", cited_text=c["cited_text"])
            for c in citations or []
            if c.get("type") == "search_result_location"
        ],
    )
