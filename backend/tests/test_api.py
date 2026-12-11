import json
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from clearance import prompts
from clearance.agent import Agent
from clearance.api import create_app
from clearance.config import Settings
from clearance.db import Sessions
from tests.fakes import ScriptedModel, text, tool_use


@pytest.fixture
def model() -> ScriptedModel:
    return ScriptedModel(
        [tool_use("t1", "request_access", entitlement_id="aws-production-admin", reason="On call")],
        [text("I've asked an engineering lead to approve it.")],
    )


@pytest.fixture
async def client(sessions: Sessions, model: ScriptedModel) -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(static_dir=None))
    # Skip the lifespan: share the test's transaction and use the scripted model.
    app.state.sessions = sessions
    app.state.agent = Agent(model, prompts.system_prompt([]), max_turns=4)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _as(person: str) -> dict[str, str]:
    return {"X-Person": person}


def _events(body: str) -> list[tuple[str, dict[str, object]]]:
    frames = [frame for frame in body.split("\n\n") if frame]
    parsed = []
    for frame in frames:
        name_line, data_line = frame.split("\n")
        parsed.append(
            (name_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: ")))
        )
    return parsed


async def test_rejects_an_unknown_person(client: AsyncClient) -> None:
    response = await client.get("/api/conversations", headers=_as("mallory"))

    assert response.status_code == 401


async def test_restricted_documents_look_like_missing_ones(client: AsyncClient) -> None:
    restricted = await client.get("/api/documents/salary-bands", headers=_as("sam"))
    missing = await client.get("/api/documents/no-such-thing", headers=_as("sam"))
    allowed = await client.get("/api/documents/salary-bands", headers=_as("grace"))

    assert restricted.status_code == missing.status_code == 404
    assert restricted.json() == missing.json()
    assert allowed.json()["title"] == "Salary bands"


async def test_request_and_approve_end_to_end(client: AsyncClient) -> None:
    started = await client.post(
        "/api/conversations", headers=_as("sam"), json={"text": "Prod admin please"}
    )
    conversation_id = started.json()["id"]

    reply = await client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=_as("sam"),
        json={"text": "Can I get admin on the AWS production account?"},
    )
    events = _events(reply.text)
    names = [name for name, _ in events]
    assert names == ["tool", "action", "text", "done"]
    action = events[1][1]
    assert action["status"] == "pending"
    assert action["can_decide"] is False

    waiting = (await client.get("/api/approvals", headers=_as("priya"))).json()
    assert [a["id"] for a in waiting] == [action["id"]]
    assert waiting[0]["requested_by"]["name"] == "Sam Okafor"

    refused = await client.post(
        f"/api/actions/{action['id']}/decision", headers=_as("sam"), json={"approve": True}
    )
    assert refused.status_code == 409

    approved = await client.post(
        f"/api/actions/{action['id']}/decision", headers=_as("priya"), json={"approve": True}
    )
    assert approved.json()["status"] == "approved"
    assert approved.json()["decided_by"]["id"] == "priya"

    detail = (await client.get(f"/api/conversations/{conversation_id}", headers=_as("sam"))).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["tool_use_ids"] == ["t1"]
    assert detail["actions"][0]["status"] == "approved"


async def test_conversations_are_private(client: AsyncClient) -> None:
    started = await client.post("/api/conversations", headers=_as("sam"), json={"text": "Hello"})
    conversation_id = started.json()["id"]

    other = await client.get(f"/api/conversations/{conversation_id}", headers=_as("grace"))
    listed = await client.get("/api/conversations", headers=_as("grace"))

    assert other.status_code == 404
    assert listed.json() == []


async def test_lists_people_for_the_picker(client: AsyncClient) -> None:
    people = (await client.get("/api/people")).json()

    assert [p["id"] for p in people] == ["alex", "grace", "priya", "sam", "tom"]
