"""The tools Claude can call.

Every tool runs as the person in the conversation; no tool takes a person's identity or groups as
input. Read tools answer straight away. Write tools only create a pending action.
"""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clearance import actions
from clearance.actions import ActionError, Origin
from clearance.model import Block
from clearance.models import Action, Person
from clearance.search import search


@dataclass
class Context:
    session: AsyncSession
    person: Person
    origin: Origin = actions.NOWHERE
    proposed: list[Action] = field(default_factory=list)
    """Actions created during this turn, for the interface to show as cards."""


@dataclass(frozen=True)
class Result:
    content: str | list[Block]
    is_error: bool = False

    def block(self, tool_use_id: str) -> Block:
        return {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": self.content,
            "is_error": self.is_error,
        }


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchPolicies(Input):
    query: str = Field(description="What to look for, in plain words.")


class FindPerson(Input):
    name: str = Field(description="All or part of the person's name.")


class ListAccess(Input):
    person_id: str = Field(description="The person's id, from find_person or the conversation.")


class RequestAccess(Input):
    entitlement_id: str = Field(description="An entitlement id from the catalogue.")
    reason: str = Field(description="Why the person needs it, in their words.")


class RaiseTicket(Input):
    summary: str = Field(description="One line for the ticket title.")
    details: str = Field(description="What the person needs, with anything already tried.")


async def _search_policies(ctx: Context, args: SearchPolicies) -> Result:
    hits = await search(ctx.session, ctx.person, args.query)
    if not hits:
        return Result("No documents available to this person match that search.")
    return Result(
        [
            {
                "type": "search_result",
                "source": hit.source,
                "title": f"{hit.title}: {hit.heading} (updated {hit.updated:%-d %B %Y})",
                "content": [{"type": "text", "text": hit.text}],
                "citations": {"enabled": True},
            }
            for hit in hits
        ]
    )


async def _find_person(ctx: Context, args: FindPerson) -> Result:
    people = await ctx.session.scalars(
        select(Person)
        .where(Person.name.icontains(args.name, autoescape=True))
        .order_by(Person.name)
    )
    found = [
        {"id": p.id, "name": p.name, "title": p.title, "team": p.team, "manager_id": p.manager_id}
        for p in people
    ]
    return Result(json.dumps(found) if found else "Nobody matches that name.")


async def _list_access(ctx: Context, args: ListAccess) -> Result:
    subject = await ctx.session.get(Person, args.person_id)
    if subject is None or not actions.can_view_access(ctx.person, subject):
        return Result(
            "You can only see your own access, or your reports' if you manage them.", True
        )
    grants = await actions.holdings(ctx.session, subject)
    return Result(
        json.dumps(
            [
                {
                    "entitlement_id": grant.entitlement_id,
                    "access": grant.entitlement.label,
                    "expires": grant.expires_at.isoformat() if grant.expires_at else None,
                }
                for grant in grants
            ]
        )
    )


async def _request_access(ctx: Context, args: RequestAccess) -> Result:
    action = await actions.request_access(
        ctx.session, ctx.person, args.entitlement_id, args.reason, ctx.origin
    )
    ctx.proposed.append(action)
    return Result(
        f"Request {action.id} created. It is waiting for a member of the {action.approvers} "
        "group to approve it. Nothing has changed yet."
    )


async def _raise_ticket(ctx: Context, args: RaiseTicket) -> Result:
    action = await actions.raise_ticket(
        ctx.session, ctx.person, args.summary, args.details, ctx.origin
    )
    ctx.proposed.append(action)
    return Result(
        f"Ticket draft {action.id} created. {ctx.person.name} must confirm it before it is sent."
    )


def _schema(model: type[Input]) -> Block:
    """The model's JSON schema without pydantic's generated titles, which only add noise."""
    schema = model.model_json_schema()
    schema.pop("title", None)
    for prop in schema["properties"].values():
        prop.pop("title", None)
    return schema


@dataclass(frozen=True)
class Tool[I: Input]:
    name: str
    description: str
    input: type[I]
    run: Callable[[Context, I], Awaitable[Result]]

    def definition(self) -> Block:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": _schema(self.input),
            "strict": True,
        }


TOOLS: list[Tool[Any]] = [
    Tool(
        "search_policies",
        "Search Tidewell's policy documents. Only returns documents the person you are helping "
        "is allowed to read. Search before answering any policy question.",
        SearchPolicies,
        _search_policies,
    ),
    Tool(
        "find_person",
        "Look someone up in the staff directory: name, title, team and manager.",
        FindPerson,
        _find_person,
    ),
    Tool(
        "list_access",
        "List the access a person currently holds. Works for the person you are helping, for "
        "their reports if they are a manager, and for anyone if they work in IT.",
        ListAccess,
        _list_access,
    ),
    Tool(
        "request_access",
        "Create an access request for the person you are helping. Changes nothing: it waits "
        "for the system's approvers to decide. Refused if their role is not eligible.",
        RequestAccess,
        _request_access,
    ),
    Tool(
        "raise_ticket",
        "Draft an IT ticket for the person you are helping, for anything you cannot resolve. "
        "Changes nothing until they confirm it.",
        RaiseTicket,
        _raise_ticket,
    ),
]
WRITE_TOOLS = frozenset({"request_access", "raise_ticket"})
DEFINITIONS = [tool.definition() for tool in TOOLS]
_BY_NAME = {tool.name: tool for tool in TOOLS}


async def run(ctx: Context, name: str, raw_input: object) -> Result:
    tool = _BY_NAME.get(name)
    if tool is None:
        return Result(f"There is no tool called {name}.", is_error=True)
    try:
        args = tool.input.model_validate(raw_input)
        return await tool.run(ctx, args)
    except ValidationError as error:
        return Result(f"Invalid input: {error}", is_error=True)
    except ActionError as error:
        return Result(str(error), is_error=True)
