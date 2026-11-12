"""Database engine, ORM base, and request-scoped session dependency."""

import os
from pathlib import Path
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

load_dotenv()

DEFAULT_DATABASE_PATH = Path(__file__).resolve().with_name("voxoraos.db")
DATABASE_URL = os.getenv(
    "VOXORA_DATABASE_URL",
    f"sqlite:///{DEFAULT_DATABASE_PATH.as_posix()}",
)
database_url = make_url(DATABASE_URL)
is_sqlite = database_url.get_backend_name() == "sqlite"

if is_sqlite:
    sqlite_path = database_url.database
    is_memory_database = (
        sqlite_path in (None, "", ":memory:")
        or database_url.query.get("mode") == "memory"
        or (sqlite_path is not None and sqlite_path.startswith("file::memory:"))
    )
    if sqlite_path and not is_memory_database:
        if sqlite_path.startswith("file:"):
            sqlite_path = sqlite_path.removeprefix("file:")
        Path(sqlite_path).expanduser().resolve().parent.mkdir(
            parents=True, exist_ok=True
        )

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if is_sqlite else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Base class used by SQLAlchemy models."""


def get_db() -> Generator[Session, None, None]:
    """Yield one database session per request and always close it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_database() -> None:
    """Create any registered tables if they do not exist yet."""
    Base.metadata.create_all(bind=engine)
