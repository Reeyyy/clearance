"""Command line: `clearance seed` resets the database to the made-up company."""

import argparse
import asyncio

from clearance.company import load_company
from clearance.config import Settings
from clearance.db import connect, reset


def main() -> None:
    parser = argparse.ArgumentParser(prog="clearance")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="drop every table and load the company from company/")
    parser.parse_args()
    asyncio.run(_seed(Settings()))


async def _seed(settings: Settings) -> None:
    company = load_company(settings.company_dir)
    engine, _ = connect(settings.database_url)
    try:
        await reset(engine, company)
    finally:
        await engine.dispose()
    print(
        f"Seeded {len(company.people)} people, {len(company.entitlements)} entitlements "
        f"and {len(company.documents)} documents."
    )
