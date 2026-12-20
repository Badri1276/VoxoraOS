"""Add a per-tenant lead outbound enable independent of missed-call recovery.

Revision ID: 20261206_0002
Revises: 20261206_0001
"""

from alembic import op
import sqlalchemy as sa


revision = "20261206_0002"
down_revision = "20261206_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("call_recovery_policies")}
    if "lead_outbound_enabled" not in columns:
        op.add_column(
            "call_recovery_policies",
            sa.Column(
                "lead_outbound_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("call_recovery_policies")}
    if "lead_outbound_enabled" in columns:
        op.drop_column("call_recovery_policies", "lead_outbound_enabled")
