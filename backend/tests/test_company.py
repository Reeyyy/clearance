import shutil
from pathlib import Path

import pytest

from clearance.company import load_company, parse_document, split_sections
from clearance.config import Settings

COMPANY = Settings().company_dir


def test_loads_the_company() -> None:
    company = load_company(COMPANY)

    assert {p.id for p in company.people} == {"sam", "priya", "tom", "grace", "alex"}
    assert len(company.documents) >= 30
    assert all(document.chunks for document in company.documents)


def test_permissions_are_by_team_not_seniority() -> None:
    documents = {d.slug: d for d in load_company(COMPANY).documents}

    assert documents["salary-bands"].audience == ["people"]
    assert "people" not in documents["on-call"].audience


def test_rejects_an_unknown_group(tmp_path: Path) -> None:
    shutil.copytree(COMPANY, tmp_path, dirs_exist_ok=True)
    policy = tmp_path / "documents" / "it" / "software.md"
    policy.write_text(policy.read_text().replace('["everyone"]', '["evryone"]'))

    with pytest.raises(ValueError, match="software: unknown group evryone"):
        load_company(tmp_path)


def test_rejects_a_document_without_front_matter() -> None:
    with pytest.raises(ValueError, match="missing"):
        parse_document("notes", "## Just a heading\n")


def test_splits_at_second_level_headings() -> None:
    body = "Intro line.\n\n## First part\n\nOne.\n\n## Second part\n\nTwo."

    assert split_sections("Policy", body) == [
        ("policy", "Policy", "Intro line."),
        ("first-part", "First part", "One."),
        ("second-part", "Second part", "Two."),
    ]


def test_drops_empty_sections() -> None:
    assert split_sections("Policy", "## Only heading\n\nText.") == [
        ("only-heading", "Only heading", "Text.")
    ]
