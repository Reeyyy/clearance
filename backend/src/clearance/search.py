"""Full-text search over the documents a person is allowed to read.

The permission filter is part of the query that ranks the results, so a chunk the person cannot
read never leaves the database.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import Text, cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from clearance.models import Chunk, Document, Person


@dataclass(frozen=True)
class Hit:
    slug: str
    anchor: str
    title: str
    heading: str
    text: str
    updated: date

    @property
    def label(self) -> str:
        return self.title if self.heading == self.title else f"{self.title}: {self.heading}"

    @property
    def source(self) -> str:
        return f"/documents/{self.slug}#{self.anchor}"


async def search(session: AsyncSession, person: Person, query: str, limit: int = 6) -> list[Hit]:
    # Return chunks that match any of the words, but put those that match all of them first.
    # Within each group, titles and headings count for more than body text.
    all_words = func.plainto_tsquery("english", query)
    any_word = cast(func.replace(cast(all_words, Text), "&", "|"), TSQUERY)
    rank = func.ts_rank(Chunk.search, any_word)
    rows = await session.execute(
        select(Chunk, Document.title, Document.updated)
        .join(Document)
        .where(Chunk.audience.overlap(person.groups))
        .where(Chunk.search.op("@@")(any_word))
        .order_by(Chunk.search.op("@@")(all_words).desc(), rank.desc(), Chunk.id)
        .limit(limit)
    )
    hits = [
        Hit(chunk.document_slug, chunk.anchor, title, chunk.heading, chunk.text, updated)
        for chunk, title, updated in rows
    ]
    return await _with_openings(session, person, hits)


async def _with_openings(session: AsyncSession, person: Person, hits: list[Hit]) -> list[Hit]:
    """Put each document's opening before the first of its sections found.

    An opening often sets rules for the whole document, such as which policy applies when two
    disagree, so a section read without it can be misleading.
    """
    rows = await session.execute(
        select(Chunk, Document.title, Document.updated)
        .join(Document)
        .where(Chunk.document_slug.in_({hit.slug for hit in hits}))
        .where(Chunk.heading == Document.title)
        .where(Chunk.audience.overlap(person.groups))
    )
    openings = {
        chunk.document_slug: Hit(
            chunk.document_slug, chunk.anchor, title, chunk.heading, chunk.text, updated
        )
        for chunk, title, updated in rows
    }
    ordered: dict[Hit, None] = {}
    for hit in hits:
        if hit.slug in openings:
            ordered[openings[hit.slug]] = None
        ordered[hit] = None
    return list(ordered)


async def readable_document(session: AsyncSession, person: Person, slug: str) -> Document | None:
    """The document, or None if it does not exist or the person cannot read it.

    The two cases look the same to the caller, so a restricted document's existence is not revealed.
    """
    return await session.scalar(
        select(Document).where(Document.slug == slug, Document.audience.overlap(person.groups))
    )
