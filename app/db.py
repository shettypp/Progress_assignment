"""Database engine configuration for the Team Data Hub."""

import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


def create_database_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy engine from an explicit URL or DATABASE_URL."""
    url = database_url or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL before creating the database engine.")

    return create_engine(url, pool_pre_ping=True)
