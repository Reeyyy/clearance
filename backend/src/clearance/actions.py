"""Requests that change something, and the people who decide them.

Clearance can only propose a change. Creating an action changes nothing; a person approves it in
a separate request, and only then does it run, recorded under the approver's name. The rules are
checked when the action is created, when it is decided, and again when it runs.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from clearance.models import Action, ActionKind, ActionStatus, Entitlement, Grant, Person, Ticket

log = logging.getLogger(__name__)


class ActionError(Exception):
    """A request the rules do not allow. The message is safe to show the requester."""


@dataclass(frozen=True)
class Origin:
    """Where an action was proposed, so the conversation can show its card."""

    conversation_id: uuid.UUID | None = None
    tool_use_id: str | None = None


NOWHERE = Origin()


async def request_access(
    session: AsyncSession,
    requester: Person,
    entitlement_id: str,
    reason: str,
    origin: Origin = NOWHERE,
) -> Action:
    entitlement = await session.get(Entitlement, entitlement_id)
    if entitlement is None:
        raise ActionError(f"There is no entitlement called {entitlement_id!r}.")
    if not requester.in_any(entitlement.eligible):
        options = await requestable(session, requester)
        offer = ", ".join(e.id for e in options) or "nothing else"
        raise ActionError(
            f"{entitlement.label} is not available to {requester.title.lower()}s. "
            f"Entitlements this person can request: {offer}."
        )
    if entitlement_id in {grant.entitlement_id for grant in await holdings(session, requester)}:
        raise ActionError(f"{requester.name} already has {entitlement.label}.")
    if await _pending(session, requester, entitlement_id):
        raise ActionError(
            f"{requester.name} already has a pending request for {entitlement.label}."
        )
    return await _create(
        session,
        Action(
            kind=ActionKind.ACCESS,
            requested_by=requester.id,
            entitlement_id=entitlement.id,
            approvers=entitlement.approvers,
            summary=f"Access to {entitlement.label}",
            details=reason,
            conversation_id=origin.conversation_id,
            tool_use_id=origin.tool_use_id,
        ),
    )


async def raise_ticket(
    session: AsyncSession,
    requester: Person,
    summary: str,
    details: str,
    origin: Origin = NOWHERE,
) -> Action:
    return await _create(
        session,
        Action(
            kind=ActionKind.TICKET,
            requested_by=requester.id,
            summary=summary,
            details=details,
            conversation_id=origin.conversation_id,
            tool_use_id=origin.tool_use_id,
        ),
    )


def can_decide(person: Person, action: Action) -> bool:
    """Tickets are sent in the requester's name, so the requester confirms them. Access is
    decided by the approving group, and never by the person who asked for it."""
    if action.kind is ActionKind.TICKET:
        return person.id == action.requested_by
    return (
        action.approvers is not None
        and action.approvers in person.groups
        and person.id != action.requested_by
    )


async def decide(session: AsyncSession, action_id: int, decider: Person, approve: bool) -> Action:
    action = await session.get(Action, action_id, with_for_update=True)
    if action is None or not can_decide(decider, action):
        raise ActionError("You cannot decide this request.")
    if action.status is not ActionStatus.PENDING:
        raise ActionError(f"This request was already {action.status}.")
    now = datetime.now(UTC)
    if approve:
        await _execute(session, action, decider, now)
    action.status = ActionStatus.APPROVED if approve else ActionStatus.REJECTED
    action.decided_by = decider.id
    action.decided_at = now
    log.info("action %s %s by %s", action.id, action.status, decider.id)
    return action


async def awaiting(session: AsyncSession, person: Person) -> list[Action]:
    """Pending actions this person can decide."""
    pending = await session.scalars(
        select(Action)
        .where(Action.status == ActionStatus.PENDING)
        .where(
            or_(
                (Action.kind == ActionKind.TICKET) & (Action.requested_by == person.id),
                (Action.kind == ActionKind.ACCESS)
                & Action.approvers.in_(person.groups)
                & (Action.requested_by != person.id),
            )
        )
        .order_by(Action.created_at)
    )
    return list(pending)


async def holdings(session: AsyncSession, person: Person) -> list[Grant]:
    """The person's access that has not expired."""
    grants = await session.scalars(
        select(Grant)
        .options(joinedload(Grant.entitlement))
        .where(Grant.person_id == person.id)
        .where(or_(Grant.expires_at.is_(None), Grant.expires_at > datetime.now(UTC)))
        .order_by(Grant.entitlement_id)
    )
    return list(grants)


async def requestable(session: AsyncSession, person: Person) -> list[Entitlement]:
    """Entitlements the person may request and does not already hold."""
    held = {grant.entitlement_id for grant in await holdings(session, person)}
    entitlements = await session.scalars(
        select(Entitlement)
        .where(Entitlement.eligible.overlap(person.groups))
        .order_by(Entitlement.id)
    )
    return [e for e in entitlements if e.id not in held]


def can_view_access(viewer: Person, subject: Person) -> bool:
    """People can see their own access; managers see their reports'; IT sees everyone's."""
    return viewer.id in (subject.id, subject.manager_id) or "it" in viewer.groups


async def _execute(session: AsyncSession, action: Action, approver: Person, now: datetime) -> None:
    requester = await session.get_one(Person, action.requested_by)
    match action.kind:
        case ActionKind.ACCESS:
            entitlement = await session.get_one(Entitlement, action.entitlement_id)
            if not requester.in_any(entitlement.eligible):
                raise ActionError(
                    f"{requester.name} is no longer eligible for {entitlement.label}."
                )
            # An expired grant is renewed rather than duplicated.
            grant = await session.scalar(
                select(Grant).where(
                    Grant.person_id == requester.id, Grant.entitlement_id == entitlement.id
                )
            ) or Grant(person_id=requester.id, entitlement_id=entitlement.id)
            grant.approved_by = approver.id
            grant.granted_at = now
            grant.expires_at = now + timedelta(days=entitlement.days) if entitlement.days else None
            session.add(grant)
        case ActionKind.TICKET:
            session.add(
                Ticket(
                    raised_by=requester.id,
                    action_id=action.id,
                    summary=action.summary,
                    details=action.details,
                    created_at=now,
                )
            )


async def _pending(session: AsyncSession, requester: Person, entitlement_id: str) -> bool:
    existing = await session.scalar(
        select(Action.id).where(
            Action.requested_by == requester.id,
            Action.entitlement_id == entitlement_id,
            Action.status == ActionStatus.PENDING,
        )
    )
    return existing is not None


async def _create(session: AsyncSession, action: Action) -> Action:
    session.add(action)
    await session.flush()
    log.info("action %s proposed: %s for %s", action.id, action.kind, action.requested_by)
    return action
