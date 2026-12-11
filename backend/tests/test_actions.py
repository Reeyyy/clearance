from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clearance import actions
from clearance.actions import ActionError
from clearance.models import ActionStatus, Grant, Person, Ticket

People = dict[str, Person]


async def _grant(session: AsyncSession, person: str, entitlement: str) -> Grant | None:
    return await session.scalar(
        select(Grant).where(Grant.person_id == person, Grant.entitlement_id == entitlement)
    )


async def test_a_request_changes_nothing_until_approved(
    session: AsyncSession, people: People
) -> None:
    action = await actions.request_access(
        session, people["sam"], "aws-production-admin", "On call next week"
    )

    assert action.status is ActionStatus.PENDING
    assert action.approvers == "engineering-leads"
    assert await _grant(session, "sam", "aws-production-admin") is None


async def test_approval_runs_with_the_approvers_authority(
    session: AsyncSession, people: People
) -> None:
    action = await actions.request_access(session, people["sam"], "aws-production-admin", "On call")

    await actions.decide(session, action.id, people["priya"], approve=True)

    grant = await _grant(session, "sam", "aws-production-admin")
    assert grant is not None
    assert grant.approved_by == "priya"
    assert grant.expires_at is not None
    assert grant.expires_at - grant.granted_at == timedelta(days=7)
    assert action.status is ActionStatus.APPROVED
    assert action.decided_by == "priya"


async def test_rejection_grants_nothing(session: AsyncSession, people: People) -> None:
    action = await actions.request_access(session, people["sam"], "aws-production-admin", "On call")

    await actions.decide(session, action.id, people["priya"], approve=False)

    assert action.status is ActionStatus.REJECTED
    assert await _grant(session, "sam", "aws-production-admin") is None


async def test_an_ineligible_role_is_refused_with_alternatives(
    session: AsyncSession, people: People
) -> None:
    with pytest.raises(ActionError) as refused:
        await actions.request_access(session, people["tom"], "aws-production-admin", "Curious")

    assert "not available to product managers" in str(refused.value)
    assert "grafana-production-dashboards" in str(refused.value)


@pytest.mark.parametrize(
    ("decider", "allowed"),
    [("sam", False), ("tom", False), ("grace", False), ("priya", True), ("alex", True)],
)
async def test_only_the_approving_group_decides(
    session: AsyncSession, people: People, decider: str, allowed: bool
) -> None:
    action = await actions.request_access(session, people["sam"], "aws-production-admin", "On call")

    assert actions.can_decide(people[decider], action) is allowed


async def test_nobody_approves_their_own_request(session: AsyncSession, people: People) -> None:
    action = await actions.request_access(
        session, people["priya"], "aws-production-admin", "On call"
    )

    with pytest.raises(ActionError, match="cannot decide"):
        await actions.decide(session, action.id, people["priya"], approve=True)
    assert actions.can_decide(people["alex"], action)


async def test_a_decision_is_final(session: AsyncSession, people: People) -> None:
    action = await actions.request_access(session, people["sam"], "aws-production-admin", "On call")
    await actions.decide(session, action.id, people["priya"], approve=False)

    with pytest.raises(ActionError, match="already rejected"):
        await actions.decide(session, action.id, people["alex"], approve=True)


async def test_eligibility_is_checked_again_when_approved(
    session: AsyncSession, people: People
) -> None:
    action = await actions.request_access(session, people["sam"], "aws-production-admin", "On call")
    people["sam"].groups = ["everyone"]  # Sam moves out of engineering before the decision

    with pytest.raises(ActionError, match="no longer eligible"):
        await actions.decide(session, action.id, people["priya"], approve=True)


async def test_refuses_access_already_held_or_pending(
    session: AsyncSession, people: People
) -> None:
    with pytest.raises(ActionError, match="already has"):
        await actions.request_access(session, people["sam"], "aws-staging-developer", "Deploys")

    await actions.request_access(session, people["sam"], "aws-production-read-only", "Debugging")
    with pytest.raises(ActionError, match="pending request"):
        await actions.request_access(session, people["sam"], "aws-production-read-only", "Again")


async def test_refuses_an_unknown_entitlement(session: AsyncSession, people: People) -> None:
    with pytest.raises(ActionError, match="no entitlement"):
        await actions.request_access(session, people["sam"], "root-everything", "Please")


async def test_renews_expired_access(session: AsyncSession, people: People) -> None:
    first = await actions.request_access(session, people["sam"], "aws-production-admin", "On call")
    await actions.decide(session, first.id, people["priya"], approve=True)
    grant = await _grant(session, "sam", "aws-production-admin")
    assert grant is not None
    grant.expires_at = datetime.now(UTC) - timedelta(days=1)

    second = await actions.request_access(session, people["sam"], "aws-production-admin", "Again")
    await actions.decide(session, second.id, people["alex"], approve=True)

    assert grant.approved_by == "alex"
    assert grant.expires_at > datetime.now(UTC)


async def test_a_ticket_is_confirmed_by_the_person_it_is_for(
    session: AsyncSession, people: People
) -> None:
    action = await actions.raise_ticket(
        session, people["tom"], "Dog in the office", "Is it allowed?"
    )

    assert not actions.can_decide(people["alex"], action)
    await actions.decide(session, action.id, people["tom"], approve=True)

    ticket = await session.scalar(select(Ticket).where(Ticket.action_id == action.id))
    assert ticket is not None
    assert ticket.raised_by == "tom"


async def test_lists_what_each_person_can_decide(session: AsyncSession, people: People) -> None:
    access = await actions.request_access(session, people["sam"], "aws-production-admin", "On call")
    ticket = await actions.raise_ticket(session, people["sam"], "Printer", "Jammed")

    assert [a.id for a in await actions.awaiting(session, people["priya"])] == [access.id]
    assert [a.id for a in await actions.awaiting(session, people["sam"])] == [ticket.id]
    assert await actions.awaiting(session, people["grace"]) == []


async def test_requestable_excludes_held_and_ineligible(
    session: AsyncSession, people: People
) -> None:
    offered = {e.id for e in await actions.requestable(session, people["tom"])}

    assert offered == {"grafana-production-dashboards"}


@pytest.mark.parametrize(
    ("viewer", "subject", "allowed"),
    [
        ("sam", "sam", True),
        ("priya", "sam", True),
        ("sam", "priya", False),
        ("tom", "sam", False),
        ("alex", "grace", True),
    ],
)
def test_who_can_see_whose_access(people: People, viewer: str, subject: str, allowed: bool) -> None:
    assert actions.can_view_access(people[viewer], people[subject]) is allowed
