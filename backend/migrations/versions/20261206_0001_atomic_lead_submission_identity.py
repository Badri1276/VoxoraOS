"""Enforce atomic tenant-scoped lead submission identity.

Revision ID: 20261206_0001
Revises: 20261205_0001
"""

from alembic import op
import sqlalchemy as sa


revision = "20261206_0001"
down_revision = "20261205_0001"
branch_labels = None
depends_on = None

INDEX_NAME = "uq_leads_tenant_employee_conversation"


def upgrade() -> None:
    bind = op.get_bind()
    duplicate = bind.execute(sa.text(
        "SELECT tenant_id, employee_id, conversation_id "
        "FROM leads GROUP BY tenant_id, employee_id, conversation_id "
        "HAVING COUNT(*) > 1 LIMIT 1"
    )).first()
    if duplicate:
        raise RuntimeError(
            "Cannot add lead submission uniqueness while duplicate tenant/employee/conversation rows exist. "
            "Resolve those rows before retrying this migration."
        )

    existing = {item["name"] for item in sa.inspect(bind).get_indexes("leads")}
    if INDEX_NAME not in existing:
        op.create_index(
            INDEX_NAME,
            "leads",
            ["tenant_id", "employee_id", "conversation_id"],
            unique=True,
        )


def downgrade() -> None:
    existing = {item["name"] for item in sa.inspect(op.get_bind()).get_indexes("leads")}
    if INDEX_NAME in existing:
        op.drop_index(INDEX_NAME, table_name="leads")
