import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clearance.models import Document, Person
from clearance.search import readable_document, search


async def test_finds_the_relevant_section(session: AsyncSession, people: dict[str, Person]) -> None:
    hits = await search(session, people["sam"], "how often are laptops replaced")

    assert hits[0].slug in {"laptop-policy", "laptop-standard-2023"}
    assert hits[0].source.startswith(f"/documents/{hits[0].slug}#")


async def test_surfaces_both_sides_of_a_conflict(
    session: AsyncSession, people: dict[str, Person]
) -> None:
    hits = await search(session, people["sam"], "expense a monitor")

    assert {"expenses-policy", "hybrid-working"} <= {hit.slug for hit in hits}


async def test_returns_a_documents_opening_with_its_sections(
    session: AsyncSession, people: dict[str, Person]
) -> None:
    """The expenses policy says in its opening that it overrides other documents."""
    hits = await search(session, people["sam"], "expense a monitor")

    expenses = [hit.anchor for hit in hits if hit.slug == "expenses-policy"]
    assert expenses[:2] == ["expenses-policy", "home-office-equipment"]
    assert len(hits) == len(set(hits))


@pytest.mark.parametrize("person_id", ["sam", "priya", "tom", "grace", "alex"])
async def test_never_returns_a_document_the_person_cannot_read(
    session: AsyncSession, people: dict[str, Person], person_id: str
) -> None:
    """Search for every document by its own words, as everyone, and check nothing leaks."""
    person = people[person_id]
    for document in await session.scalars(select(Document)):
        hits = await search(session, person, f"{document.title} {document.body}", limit=50)
        readable = person.in_any(document.audience)
        assert all(person.in_any(_audience(hit.slug)) for hit in hits)
        if not readable:
            assert document.slug not in {hit.slug for hit in hits}


async def test_hides_restricted_documents_from_the_viewer(
    session: AsyncSession, people: dict[str, Person]
) -> None:
    assert await readable_document(session, people["sam"], "salary-bands") is None
    assert await readable_document(session, people["sam"], "no-such-document") is None
    assert await readable_document(session, people["grace"], "salary-bands") is not None


async def test_returns_nothing_for_an_unrelated_query(
    session: AsyncSession, people: dict[str, Person]
) -> None:
    assert await search(session, people["sam"], "zebra xylophone") == []


AUDIENCES = {
    "salary-bands": ["people"],
    "disciplinary-process": ["people"],
    "hiring-offers": ["engineering-leads", "people"],
    "promotion-calibration": ["engineering-leads"],
    "break-glass-accounts": ["it"],
    "joiners-and-leavers": ["it"],
    "on-call": ["engineering"],
    "production-access-runbook": ["engineering"],
    "github": ["engineering"],
    "incident-response": ["engineering"],
    "dashboards": ["product", "engineering"],
    "release-process": ["product", "engineering"],
}


def _audience(slug: str) -> list[str]:
    """Audiences written out by hand, so the test does not trust the data it is checking."""
    return AUDIENCES.get(slug, ["everyone"])
