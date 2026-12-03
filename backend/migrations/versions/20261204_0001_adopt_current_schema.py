"""Create current tables and safely adopt the known pre-migration schema.

Revision ID: 20261204_0001
Revises:
"""

from alembic import op

from database import create_database
import models  # noqa: F401 - metadata registration is required for create_all.

revision = "20261204_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create absent tables and add only known, non-destructive legacy fields."""
    create_database(bind=op.get_bind())


def downgrade() -> None:
    raise RuntimeError(
        "The schema-adoption baseline is forward-only. Restore a database backup to roll back."
    )
