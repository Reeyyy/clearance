"""Tests run against a real Postgres, because the permission filter is SQL.

The company is loaded once. Each test runs inside a transaction that is rolled back afterwards,
so tests cannot see each other's changes.
"""

import os
from collections.abc import AsyncIterator

import psycopg
import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from clearance.company import load_company
from clearance.config import Settings
from clearance.db import Sessions, reset
from clearance.models import Person

DATABASE_URL = os.environ.get(
    "CLEARANCE_TEST_DATABASE_URL",
    "postgresql+psycopg://clearance:clearance@localhost:5432/clearance_test",
)


def _create_database(url: str) -> None:
    parsed = make_url(url)
    admin = parsed.set(drivername="postgresql", database="postgres").render_as_string(
        hide_password=False
    )
    with psycopg.connect(admin, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (parsed.database,)
        ).fetchone()
        if not exists:
            connection.execute(f'CREATE DATABASE "{parsed.database}"')


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    _create_database(DATABASE_URL)
    engine = create_async_engine(DATABASE_URL)
    await reset(engine, load_company(Settings().company_dir))
    yield engine
    await engine.dispose()


@pytest.fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as connection:
        transaction = await connection.begin()
        yield connection
        await transaction.rollback()


@pytest.fixture
def sessions(connection: AsyncConnection) -> Sessions:
    """Sessions that commit to a savepoint inside the test's transaction."""
    return Sessions(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest.fixture
async def session(sessions: Sessions) -> AsyncIterator[AsyncSession]:
    async with sessions() as session:
        yield session


@pytest.fixture
async def people(session: AsyncSession) -> dict[str, Person]:
    return {p.id: p for p in await session.scalars(select(Person))}
