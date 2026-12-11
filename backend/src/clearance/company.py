"""Load the made-up company from the files in company/.

The loader builds unsaved database rows and checks that the files agree with each other, so a
typo in a group name fails loudly instead of silently hiding a document from everyone.
"""

import re
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from clearance.models import Chunk, Document, Entitlement, Grant, Person

FRONT_MATTER = re.compile(r"\A\+\+\+\n(?P<meta>.*?)\n\+\+\+\n(?P<body>.*)\Z", re.DOTALL)


@dataclass(frozen=True)
class Company:
    people: list[Person]
    entitlements: list[Entitlement]
    grants: list[Grant]
    documents: list[Document]


def load_company(root: Path) -> Company:
    people_file = _read_toml(root / "people.toml")
    people = [_person(entry) for entry in people_file["person"]]
    entitlements = [
        _entitlement(entry) for entry in _read_toml(root / "entitlements.toml")["entitlement"]
    ]
    grants = [
        Grant(person_id=entry["id"], entitlement_id=entitlement_id)
        for entry in people_file["person"]
        for entitlement_id in entry.get("access", [])
    ]
    documents = [
        parse_document(path.stem, path.read_text(encoding="utf-8"))
        for path in sorted((root / "documents").rglob("*.md"))
    ]
    company = Company(people, entitlements, grants, documents)
    _check(company)
    return company


def parse_document(slug: str, text: str) -> Document:
    match = FRONT_MATTER.match(text)
    if not match:
        raise ValueError(f"{slug}: missing +++ front matter")
    meta = tomllib.loads(match["meta"])
    document = Document(
        slug=slug,
        title=meta["title"],
        owner=meta["owner"],
        updated=meta["updated"],
        audience=meta["audience"],
        body=match["body"].strip(),
    )
    document.chunks = [
        Chunk(
            anchor=anchor,
            heading=heading,
            text=section,
            audience=document.audience,
            title_text=document.title,
        )
        for anchor, heading, section in split_sections(document.title, document.body)
    ]
    return document


def split_sections(title: str, body: str) -> list[tuple[str, str, str]]:
    """Split a document at its `## ` headings into (anchor, heading, text) triples.

    Text before the first heading becomes a section named after the document.
    """
    sections: list[tuple[str, list[str]]] = [(title, [])]
    for line in body.splitlines():
        if line.startswith("## "):
            sections.append((line.removeprefix("## ").strip(), []))
        else:
            sections[-1][1].append(line)
    return [
        (slugify(heading), heading, "\n".join(lines).strip())
        for heading, lines in sections
        if "\n".join(lines).strip()
    ]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _person(entry: dict[str, Any]) -> Person:
    return Person(
        id=entry["id"],
        name=entry["name"],
        title=entry["title"],
        team=entry["team"],
        manager_id=entry.get("manager"),
        groups=entry["groups"],
    )


def _entitlement(entry: dict[str, Any]) -> Entitlement:
    return Entitlement(
        id=entry["id"],
        system=entry["system"],
        name=entry["name"],
        description=entry["description"],
        eligible=entry["eligible"],
        approvers=entry["approvers"],
        days=entry.get("days"),
    )


def _check(company: Company) -> None:
    problems = [*_unknown_groups(company), *_broken_references(company), *_duplicates(company)]
    if problems:
        raise ValueError("company data is inconsistent:\n" + "\n".join(problems))


def _unknown_groups(company: Company) -> list[str]:
    groups = {group for person in company.people for group in person.groups}
    used = [(f"document {d.slug}", d.audience) for d in company.documents] + [
        (f"entitlement {e.id}", [*e.eligible, e.approvers]) for e in company.entitlements
    ]
    return [
        f"{owner}: unknown group {g}" for owner, names in used for g in names if g not in groups
    ]


def _broken_references(company: Company) -> list[str]:
    people = {person.id for person in company.people}
    entitlements = {entitlement.id for entitlement in company.entitlements}
    managers = [
        f"person {p.id}: unknown manager {p.manager_id}"
        for p in company.people
        if p.manager_id and p.manager_id not in people
    ]
    grants = [
        f"person {g.person_id}: unknown entitlement {g.entitlement_id}"
        for g in company.grants
        if g.entitlement_id not in entitlements
    ]
    return managers + grants


def _duplicates(company: Company) -> list[str]:
    slugs = Counter(d.slug for d in company.documents)
    return [f"duplicate document slug {slug}" for slug, count in sorted(slugs.items()) if count > 1]


def _read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)
