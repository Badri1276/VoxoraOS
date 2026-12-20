"""Database engine, ORM base, and request-scoped session dependency."""

import os
from pathlib import Path
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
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
    pool_pre_ping=True,
    **(
        {}
        if is_sqlite
        else {
            "pool_size": int(os.getenv("VOXORA_DB_POOL_SIZE", "5")),
            "max_overflow": int(os.getenv("VOXORA_DB_MAX_OVERFLOW", "10")),
            "pool_timeout": int(os.getenv("VOXORA_DB_POOL_TIMEOUT", "30")),
            "pool_recycle": int(os.getenv("VOXORA_DB_POOL_RECYCLE", "1800")),
        }
    ),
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


def _ensure_legacy_columns(connection) -> None:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if "employees" in tables:
        employee_columns = {column["name"] for column in inspector.get_columns("employees")}
        if "tts_model" not in employee_columns:
            connection.execute(text("ALTER TABLE employees ADD COLUMN tts_model VARCHAR(32) NOT NULL DEFAULT 'timbre-v2.5'"))
        if "stt_model" not in employee_columns:
            connection.execute(text("ALTER TABLE employees ADD COLUMN stt_model VARCHAR(32) NOT NULL DEFAULT 'prisma-v2.5'"))
        if "is_active" not in employee_columns:
            declaration = "BOOLEAN NOT NULL DEFAULT 1" if is_sqlite else "BOOLEAN NOT NULL DEFAULT TRUE"
            connection.execute(text(f"ALTER TABLE employees ADD COLUMN is_active {declaration}"))
    tenant_tables = {"workflow_events", "leads", "call_records", "employees"}
    for table_name in tenant_tables & tables:
        columns = {column["name"] for column in inspect(connection).get_columns(table_name)}
        if "tenant_id" not in columns:
            connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN tenant_id VARCHAR(80) NOT NULL DEFAULT 'default'"))
    if "call_recovery_policies" in tables:
        policy_columns = {column["name"] for column in inspect(connection).get_columns("call_recovery_policies")}
        lead_outbound_default = "BOOLEAN NOT NULL DEFAULT 0" if is_sqlite else "BOOLEAN NOT NULL DEFAULT FALSE"
        for name, declaration in {
            "lead_outbound_enabled": lead_outbound_default,
            "sms_sender_number": "VARCHAR(30)",
            "business_name": "VARCHAR(120)",
            "alert_email": "VARCHAR(254)",
            "booking_url": "VARCHAR(500)",
        }.items():
            if name not in policy_columns:
                connection.execute(text(f"ALTER TABLE call_recovery_policies ADD COLUMN {name} {declaration}"))
    if "leads" not in tables:
        return
    # Additive migration for workflow fields. Existing lead data is retained.
    existing = {column["name"] for column in inspect(connection).get_columns("leads")}
    additions = {
        "email": "VARCHAR(254)",
        "priority": "VARCHAR(20) NOT NULL DEFAULT 'normal'",
        "intent": "VARCHAR(80)",
        "follow_up_at": "TIMESTAMP",
        "notes": "TEXT",
        "updated_at": "TIMESTAMP",
    }
    for name, declaration in additions.items():
        if name not in existing:
            connection.execute(text(f"ALTER TABLE leads ADD COLUMN {name} {declaration}"))
            if name == "updated_at":
                connection.execute(text("UPDATE leads SET updated_at = created_at WHERE updated_at IS NULL"))


def ensure_legacy_columns(bind=None) -> None:
    """Apply the existing non-destructive schema additions to an engine or connection."""
    if bind is None:
        bind = engine
    if isinstance(bind, Engine):
        with bind.begin() as connection:
            _ensure_legacy_columns(connection)
    else:
        _ensure_legacy_columns(bind)


def create_database(bind=None) -> None:
    """Create registered tables and apply additive legacy updates."""
    if bind is None:
        bind = engine
    Base.metadata.create_all(bind=bind)
    ensure_legacy_columns(bind)
