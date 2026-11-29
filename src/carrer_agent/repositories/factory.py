"""Repository factory selecting SQLite/Postgres via SAFEMIGRATE_DATABASE_URL."""

import os
from functools import lru_cache

from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository


@lru_cache(maxsize=1)
def get_repository() -> SqlSafeMigrateRepository:
    """Return a singleton initialized SafeMigrate SQL repository."""
    db_url = (
        os.getenv("SAFEMIGRATE_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or "sqlite:///./safemigrate.db"
    ).strip()
    if db_url.startswith("postgres://"):
        db_url = "postgresql+psycopg://" + db_url[len("postgres://") :]
    elif db_url.startswith("postgresql://"):
        db_url = "postgresql+psycopg://" + db_url[len("postgresql://") :]
    repo = SqlSafeMigrateRepository(database_url=db_url)
    repo.create_tables()
    repo.seed_if_empty()
    return repo
