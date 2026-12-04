import os

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def build_engine() -> AsyncEngine:
    return create_async_engine(
        os.environ["VERIGYM_DATABASE_URL"], pool_size=8, max_overflow=4,
        pool_timeout=5, pool_pre_ping=True,
    )
