"""Add durable lead-call authorization and job state.

Revision ID: 20261205_0001
Revises: 20261204_0001
"""

from alembic import op
import sqlalchemy as sa


revision = "20261205_0001"
down_revision = "20261204_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())
    if "lead_call_authorizations" not in existing_tables:
        op.create_table(
        "lead_call_authorizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.String(80), nullable=False),
        sa.Column("idempotency_key", sa.String(36), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("call_id", sa.String(120), sa.ForeignKey("call_records.call_id"), nullable=True),
        sa.Column("customer_name", sa.String(100), nullable=True),
        sa.Column("destination_phone", sa.String(30), nullable=False),
        sa.Column("enquiry_snapshot", sa.Text(), nullable=True),
        sa.Column("consent_granted", sa.Boolean(), nullable=False),
        sa.Column("consent_captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consent_source", sa.String(120), nullable=False),
        sa.Column("consent_text", sa.Text(), nullable=False),
        sa.Column("consent_version", sa.String(32), nullable=False),
        sa.Column("authorization_status", sa.String(24), nullable=False),
        sa.Column("authorization_reason", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("request_id", name="uq_lead_call_authorization_request_id"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_lead_call_auth_tenant_key"),
        sa.UniqueConstraint("call_id", name="uq_lead_call_authorization_call_id"),
        )

    existing_tables = set(sa.inspect(bind).get_table_names())
    if "lead_call_jobs" not in existing_tables:
        op.create_table(
        "lead_call_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("authorization_id", sa.Integer(), sa.ForeignKey("lead_call_authorizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.String(80), nullable=False),
        sa.Column("call_id", sa.String(120), sa.ForeignKey("call_records.call_id"), nullable=False),
        sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("destination_phone", sa.String(30), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="authorized"),
        sa.Column("dispatch_phase", sa.String(32), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dispatch_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("room_name", sa.String(180), nullable=True),
        sa.Column("participant_identity", sa.String(180), nullable=True),
        sa.Column("sip_call_id", sa.String(180), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("authorization_id", name="uq_lead_call_job_authorization"),
        sa.UniqueConstraint("call_id", name="uq_lead_call_job_call_id"),
        sa.UniqueConstraint("room_name", name="uq_lead_call_job_room_name"),
        sa.UniqueConstraint("participant_identity", name="uq_lead_call_job_participant_identity"),
        )

    index_specs = {
        "lead_call_authorizations": {
            "ix_lead_call_authorizations_tenant_id": ["tenant_id"],
            "ix_lead_call_authorizations_lead_id": ["lead_id"],
            "ix_lead_call_authorizations_employee_id": ["employee_id"],
        },
        "lead_call_jobs": {
            "ix_lead_call_jobs_tenant_id": ["tenant_id"],
            "ix_lead_call_jobs_lead_id": ["lead_id"],
            "ix_lead_call_jobs_employee_id": ["employee_id"],
            "ix_lead_call_jobs_status": ["status"],
            "ix_lead_call_jobs_sip_call_id": ["sip_call_id"],
        },
    }
    for table_name, indexes in index_specs.items():
        existing_indexes = {item["name"] for item in sa.inspect(bind).get_indexes(table_name)}
        for index_name, columns in indexes.items():
            if index_name not in existing_indexes:
                op.create_index(index_name, table_name, columns)


def downgrade() -> None:
    op.drop_table("lead_call_jobs")
    op.drop_table("lead_call_authorizations")
