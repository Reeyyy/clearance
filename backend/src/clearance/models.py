"""The database schema.

Groups are the unit of permission. A person can read a document, or request or approve an
entitlement, when the relevant list of groups shares a group with theirs.
"""

import uuid
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, ClassVar

from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        list[str]: ARRAY(Text),
        datetime: DateTime(timezone=True),
    }


class Person(Base):
    __tablename__ = "people"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    title: Mapped[str]
    team: Mapped[str]
    manager_id: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    groups: Mapped[list[str]]

    def in_any(self, groups: list[str]) -> bool:
        return not set(self.groups).isdisjoint(groups)


class Document(Base):
    __tablename__ = "documents"

    slug: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    owner: Mapped[str]
    updated: Mapped[date]
    audience: Mapped[list[str]]
    body: Mapped[str]

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", cascade="all", lazy="raise"
    )


class Chunk(Base):
    """One section of a document: the unit of search and citation."""

    __tablename__ = "chunks"
    __table_args__ = (
        Index("chunks_search", "search", postgresql_using="gin"),
        Index("chunks_audience", "audience", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_slug: Mapped[str] = mapped_column(ForeignKey("documents.slug"))
    anchor: Mapped[str]
    heading: Mapped[str]
    text: Mapped[str]
    audience: Mapped[list[str]]
    """Copied from the document so that search filters on the row it ranks."""
    title_text: Mapped[str]
    search: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', title_text || ' ' || heading), 'A')"
            " || setweight(to_tsvector('english', text), 'B')",
            persisted=True,
        ),
    )

    document: Mapped[Document] = relationship(back_populates="chunks", lazy="raise")


class Entitlement(Base):
    __tablename__ = "entitlements"

    id: Mapped[str] = mapped_column(primary_key=True)
    system: Mapped[str]
    name: Mapped[str]
    description: Mapped[str]
    eligible: Mapped[list[str]]
    approvers: Mapped[str]
    days: Mapped[int | None]

    @property
    def label(self) -> str:
        return f"{self.system} {self.name}"


class Grant(Base):
    __tablename__ = "grants"
    __table_args__ = (UniqueConstraint("person_id", "entitlement_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id"))
    entitlement_id: Mapped[str] = mapped_column(ForeignKey("entitlements.id"))
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    """Who approved the grant. Empty for access held before Clearance existed."""
    granted_at: Mapped[datetime] = mapped_column(default=now)
    expires_at: Mapped[datetime | None]

    entitlement: Mapped[Entitlement] = relationship(lazy="raise")


class ActionKind(StrEnum):
    ACCESS = "access"
    TICKET = "ticket"


class ActionStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Action(Base):
    """A change Clearance proposed. It runs only when a person approves it."""

    __tablename__ = "actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ActionKind]
    status: Mapped[ActionStatus] = mapped_column(default=ActionStatus.PENDING)
    requested_by: Mapped[str] = mapped_column(ForeignKey("people.id"))
    entitlement_id: Mapped[str | None] = mapped_column(ForeignKey("entitlements.id"))
    approvers: Mapped[str | None]
    """The group that decides an access request. Tickets are confirmed by the requester."""
    summary: Mapped[str]
    details: Mapped[str]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conversations.id"))
    tool_use_id: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    decided_at: Mapped[datetime | None]


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    raised_by: Mapped[str] = mapped_column(ForeignKey("people.id"))
    action_id: Mapped[int] = mapped_column(ForeignKey("actions.id"))
    summary: Mapped[str]
    details: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id"))
    title: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Message(Base):
    """One message in the Messages API format, stored exactly as sent and received."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id"))
    role: Mapped[str]
    content: Mapped[Any] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(default=now)
