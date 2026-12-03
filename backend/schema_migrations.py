"""Runtime check that production uses the current Alembic schema."""

from contextlib import nullcontext
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError


BACKEND_DIR = Path(__file__).resolve().parent


def expected_schema_heads() -> set[str]:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return set(ScriptDirectory.from_config(config).get_heads())


def assert_schema_current(bind: Engine | Connection) -> None:
    """Fail startup without revealing connection details when migration is missing."""
    try:
        connection_context = bind.connect() if isinstance(bind, Engine) else nullcontext(bind)
        with connection_context as connection:
            applied = set(
                connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
            )
    except SQLAlchemyError:
        raise RuntimeError(
            "Database schema migration state is missing or unavailable; run alembic upgrade head."
        ) from None

    if applied != expected_schema_heads():
        raise RuntimeError(
            "Database schema is not at the current Alembic revision; run alembic upgrade head."
        )
