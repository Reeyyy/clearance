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
    return [
        Hit(chunk.document_slug, chunk.anchor, title, chunk.heading, chunk.text, updated)
        for chunk, title, updated in rows
    ]


async def readable_document(session: AsyncSession, person: Person, slug: str) -> Document | None:
    """The document, or None if it does not exist or the person cannot read it.

    The two cases look the same to the caller, so a restricted document's existence is not revealed.
    """
    return await session.scalar(
        select(Document).where(Document.slug == slug, Document.audience.overlap(person.groups))
    )
