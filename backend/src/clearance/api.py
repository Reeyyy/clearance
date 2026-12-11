"""The HTTP API: people, conversations, documents and approvals.

Identity comes from the X-Person header, which the demo's person picker sets. In production it
would come from single sign-on; every check after that lookup is the same either way.
"""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Annotated

from anthropic import APIError, AsyncAnthropic
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clearance import actions, prompts, transcript
from clearance.actions import ActionError
from clearance.agent import Agent, Cited, Event, Finished, Proposed, Text, ToolStarted
from clearance.config import Settings
from clearance.db import Sessions, connect
from clearance.model import Claude, Model
from clearance.models import Action, Conversation, Entitlement, Message, Person
from clearance.search import readable_document

log = logging.getLogger(__name__)


class PersonOut(BaseModel):
    id: str
    name: str
    title: str
    team: str


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime


class ActionOut(BaseModel):
    id: int
    kind: str
    status: str
    summary: str
    details: str
    requested_by: PersonOut
    approvers: str | None
    decided_by: PersonOut | None
    created_at: datetime
    decided_at: datetime | None
    tool_use_id: str | None
    can_decide: bool


class ConversationDetail(ConversationOut):
    messages: list[transcript.MessageOut]
    actions: list[ActionOut]


class DocumentOut(BaseModel):
    slug: str
    title: str
    owner: str
    updated: date
    body: str


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class DecisionIn(BaseModel):
    approve: bool


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    sessions: Sessions = request.app.state.sessions
    async with sessions() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def current_person(session: SessionDep, x_person: Annotated[str, Header()]) -> Person:
    person = await session.get(Person, x_person)
    if person is None:
        raise HTTPException(401, "Unknown person.")
    return person


PersonDep = Annotated[Person, Depends(current_person)]
router = APIRouter(prefix="/api")


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/people")
async def people(session: SessionDep) -> list[PersonOut]:
    rows = await session.scalars(select(Person).order_by(Person.name))
    return [_person(p) for p in rows]


@router.get("/conversations")
async def conversations(session: SessionDep, person: PersonDep) -> list[ConversationOut]:
    rows = await session.scalars(
        select(Conversation)
        .where(Conversation.person_id == person.id)
        .order_by(Conversation.created_at.desc())
    )
    return [ConversationOut.model_validate(c, from_attributes=True) for c in rows]


@router.post("/conversations", status_code=201)
async def start_conversation(
    session: SessionDep, person: PersonDep, body: MessageIn
) -> ConversationOut:
    conversation = Conversation(person_id=person.id, title=_title(body.text))
    session.add(conversation)
    await session.commit()
    return ConversationOut.model_validate(conversation, from_attributes=True)


@router.get("/conversations/{conversation_id}")
async def conversation(
    session: SessionDep, person: PersonDep, conversation_id: uuid.UUID
) -> ConversationDetail:
    found = await _own_conversation(session, person, conversation_id)
    messages = await session.scalars(
        select(Message).where(Message.conversation_id == found.id).order_by(Message.id)
    )
    proposed = await session.scalars(
        select(Action).where(Action.conversation_id == found.id).order_by(Action.id)
    )
    return ConversationDetail(
        id=found.id,
        title=found.title,
        created_at=found.created_at,
        messages=transcript.display(list(messages)),
        actions=[await _action(session, a, person) for a in proposed],
    )


@router.post("/conversations/{conversation_id}/messages")
async def send(
    request: Request,
    session: SessionDep,
    person: PersonDep,
    conversation_id: uuid.UUID,
    body: MessageIn,
) -> StreamingResponse:
    await _own_conversation(session, person, conversation_id)
    # The reply can take a while; don't hold this request's connection open while it streams.
    await session.close()
    events = _stream(
        request.app.state.sessions, request.app.state.agent, person.id, conversation_id, body.text
    )
    return StreamingResponse(events, media_type="text/event-stream")


@router.get("/documents/{slug}")
async def document(session: SessionDep, person: PersonDep, slug: str) -> DocumentOut:
    found = await readable_document(session, person, slug)
    if found is None:
        raise HTTPException(404, "No such document.")
    return DocumentOut.model_validate(found, from_attributes=True)


@router.get("/approvals")
async def approvals(session: SessionDep, person: PersonDep) -> list[ActionOut]:
    return [await _action(session, a, person) for a in await actions.awaiting(session, person)]


@router.post("/actions/{action_id}/decision")
async def decide(
    session: SessionDep, person: PersonDep, action_id: int, body: DecisionIn
) -> ActionOut:
    try:
        action = await actions.decide(session, action_id, person, body.approve)
    except ActionError as error:
        raise HTTPException(409, str(error)) from error
    await session.commit()
    return await _action(session, action, person)


def create_app(settings: Settings | None = None, model: Model | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine, sessions = connect(settings.database_url)
        async with sessions() as session:
            entitlements = list(await session.scalars(select(Entitlement)))
        app.state.sessions = sessions
        app.state.agent = Agent(
            model or Claude(AsyncAnthropic(), settings.model, settings.effort),
            prompts.system_prompt(entitlements),
            settings.max_turns,
        )
        yield
        await engine.dispose()

    app = FastAPI(title="Clearance", lifespan=lifespan)
    app.include_router(router)
    if settings.static_dir:
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
    return app


async def _stream(
    sessions: Sessions, agent: Agent, person_id: str, conversation_id: uuid.UUID, text: str
) -> AsyncIterator[str]:
    # The stream outlives the request's own session, so it opens one for the whole reply and
    # commits only when the reply is complete.
    async with sessions() as session:
        try:
            async with session.begin():
                person = await session.get_one(Person, person_id)
                conversation = await session.get_one(Conversation, conversation_id)
                async for event in agent.reply(session, person, conversation, text):
                    yield await _sse(session, person, event)
        except APIError as error:
            log.warning(
                "Claude API error in conversation %s: %s", conversation_id, type(error).__name__
            )
            yield _frame("error", {"message": "Claude is unavailable right now. Please try again."})


async def _sse(session: AsyncSession, person: Person, event: Event) -> str:
    match event:
        case Text(block, text):
            return _frame("text", {"block": block, "text": text})
        case Cited(block, citation):
            return _frame("citation", {"block": block, **citation.__dict__})
        case ToolStarted(name):
            return _frame("tool", {"name": name})
        case Proposed(action):
            return _frame(
                "action", (await _action(session, action, person)).model_dump(mode="json")
            )
        case Finished(usage):
            return _frame("done", {"cost_usd": round(usage.cost, 5), **usage.__dict__})


def _frame(name: str, data: object) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def _action(session: AsyncSession, action: Action, viewer: Person) -> ActionOut:
    requester = await session.get_one(Person, action.requested_by)
    decider = await session.get(Person, action.decided_by) if action.decided_by else None
    return ActionOut(
        id=action.id,
        kind=action.kind,
        status=action.status,
        summary=action.summary,
        details=action.details,
        requested_by=_person(requester),
        approvers=action.approvers,
        decided_by=_person(decider) if decider else None,
        created_at=action.created_at,
        decided_at=action.decided_at,
        tool_use_id=action.tool_use_id,
        can_decide=action.status == "pending" and actions.can_decide(viewer, action),
    )


async def _own_conversation(
    session: AsyncSession, person: Person, conversation_id: uuid.UUID
) -> Conversation:
    found = await session.get(Conversation, conversation_id)
    if found is None or found.person_id != person.id:
        raise HTTPException(404, "No such conversation.")
    return found


def _person(person: Person) -> PersonOut:
    return PersonOut(id=person.id, name=person.name, title=person.title, team=person.team)


def _title(text: str) -> str:
    first_line = text.strip().splitlines()[0]
    return first_line if len(first_line) <= 60 else first_line[:57].rstrip() + "..."
