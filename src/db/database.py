"""Database connection. By default a local SQLite file; set DATABASE_URL to use PostgreSQL:

    export DATABASE_URL="postgresql+psycopg2://trafic:PASSWORD@localhost/trafic"
"""
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from src.db.models import metadata

DEFAULT_URL = "sqlite:///outputs/trafic.db"


def get_engine(url: str | None = None) -> Engine:
    url = url or os.environ.get("DATABASE_URL", DEFAULT_URL)
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url)


def init_db(engine: Engine) -> None:
    """Create the tables if they do not exist yet (safe to call several times)."""
    metadata.create_all(engine)