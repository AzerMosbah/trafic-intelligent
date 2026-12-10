"""Database connection.

By default a local SQLite file (`outputs/trafic.db`); set `DATABASE_URL` in the environment or
in a `.env` file at the repository root to use PostgreSQL:

    DATABASE_URL=postgresql+psycopg2://trafic:PASSWORD@localhost/trafic

The `.env` file is read without any extra dependency (python-dotenv is not required).
"""
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from src.db.models import metadata

DEFAULT_URL = "sqlite:///outputs/trafic.db"
ROOT = Path(__file__).resolve().parents[2]


def load_env(path: Path | None = None) -> None:
    """Minimal `.env` reader: KEY=VALUE lines, `#` comments. Never overrides real env vars."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        os.environ.setdefault(key, value)


def get_engine(url: str | None = None) -> Engine:
    load_env()
    url = url or os.environ.get("DATABASE_URL", DEFAULT_URL)
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, future=True)


def is_postgres(engine: Engine) -> bool:
    return engine.dialect.name == "postgresql"


def init_db(engine: Engine) -> None:
    """Create every table if it does not exist yet (safe to call several times)."""
    metadata.create_all(engine)
