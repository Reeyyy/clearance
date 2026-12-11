"""Database engine, sessions and seeding."""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from clearance.company import Company
from clearance.models import Base

Sessions = async_sessionmaker[AsyncSession]


def connect(database_url: str) -> tuple[AsyncEngine, Sessions]:
    engine = create_async_engine(database_url)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def reset(engine: AsyncEngine, company: Company) -> None:
    """Recreate every table and load the company, so each demo starts from the same state."""
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine) as session, session.begin():
        # Managers first, so each report's manager exists when it is inserted.
        for has_manager in (False, True):
            session.add_all(p for p in company.people if (p.manager_id is not None) == has_manager)
            await session.flush()
        session.add_all(company.entitlements)
        session.add_all(company.documents)
        await session.flush()
        session.add_all(company.grants)
