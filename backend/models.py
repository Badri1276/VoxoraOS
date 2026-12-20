"""SQLAlchemy database models for VoxoraOS."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


employee_knowledge_sources = Table(
    "employee_knowledge_sources",
    Base.metadata,
    Column("employee_id", ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True),
    Column("source_id", ForeignKey("knowledge_sources.id", ondelete="CASCADE"), primary_key=True),
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Employee(Base):
    """Persisted configuration for one AI employee."""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, default="default", index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(100), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(
        String(35), nullable=False, default="te-IN"
    )
    code_mixing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    voice: Mapped[str] = mapped_column(String(80), nullable=False, default="Nalini")
    tts_model: Mapped[str] = mapped_column(String(32), nullable=False, default="timbre-v2.5")
    stt_model: Mapped[str] = mapped_column(String(32), nullable=False, default="prisma-v3.0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    knowledge_sources: Mapped[list["KnowledgeSource"]] = relationship(
        secondary=employee_knowledge_sources,
        back_populates="employees",
        passive_deletes=True,
    )


class KnowledgeSource(Base):
    """Business text or FAQ assigned to one or more voice employees."""

    __tablename__ = "knowledge_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    question: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    employees: Mapped[list[Employee]] = relationship(
        secondary=employee_knowledge_sources,
        back_populates="knowledge_sources",
        passive_deletes=True,
    )
    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
        order_by="KnowledgeChunk.position",
    )


class KnowledgeChunk(Base):
    """Searchable, source-linked segment used for local lexical retrieval."""

    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[KnowledgeSource] = relationship(back_populates="chunks")


class Lead(Base):
    """Customer lead captured by a VoxoraOS employee."""

    __tablename__ = "leads"
    __table_args__ = (
        Index(
            "uq_leads_tenant_employee_conversation",
            "tenant_id",
            "employee_id",
            "conversation_id",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, default="default", index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id"), nullable=False, index=True
    )
    conversation_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )
    customer_name: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    phone: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )
    email: Mapped[str | None] = mapped_column(String(254), nullable=True, index=True)
    property_type: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )
    location: Mapped[str | None] = mapped_column(
        String(150), nullable=True
    )
    bhk: Mapped[int | None] = mapped_column(Integer, nullable=True)
    budget: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    timeline: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    requirements: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="new"
    )
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="normal")
    intent: Mapped[str | None] = mapped_column(String(80), nullable=True)
    follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class CallRecord(Base):
    """Persisted post-call record; transcript fields are written after the session."""

    __tablename__ = "call_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, default="default", index=True)
    call_id: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=False, index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    customer_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="in_progress", index=True)
    outcome: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    requirements: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class WorkflowEvent(Base):
    """Durable webhook outbox item; delivery is at-least-once with a stable key."""

    __tablename__ = "workflow_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, default="default", index=True)
    event_key: Mapped[str] = mapped_column(String(180), nullable=False, unique=True, index=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    response_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(240), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowEventClaim(Base):
    """Durable 24-hour idempotency claim before a workflow performs side effects."""

    __tablename__ = "workflow_event_claims"
    __table_args__ = (
        UniqueConstraint("tenant_id", "event_key", name="uq_workflow_event_claim_tenant_key"),
        Index("ix_workflow_event_claims_claimed_at", "claimed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False)
    event_key: Mapped[str] = mapped_column(String(180), nullable=False)
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class WorkflowSetting(Base):
    """Workspace-local enablement for one supported workflow template."""

    __tablename__ = "workflow_settings"

    slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class CallRecoveryPolicy(Base):
    """Tenant-controlled call recovery and authorized outbound SIP settings."""

    __tablename__ = "call_recovery_policies"

    tenant_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lead_outbound_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    timezone: Mapped[str] = mapped_column(String(80), nullable=False)
    weekdays: Mapped[str] = mapped_column(String(32), nullable=False, default="0,1,2,3,4")
    start_local: Mapped[str] = mapped_column(String(5), nullable=False, default="09:00")
    end_local: Mapped[str] = mapped_column(String(5), nullable=False, default="17:00")
    sip_trunk_id: Mapped[str | None] = mapped_column(String(180), nullable=True)
    outbound_caller_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    sms_sender_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    business_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    alert_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    booking_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class CallRecoveryConsent(Base):
    """Explicit, tenant-scoped recovery permissions and opt-out state."""

    __tablename__ = "call_recovery_consents"
    __table_args__ = (UniqueConstraint("tenant_id", "phone", name="uq_recovery_consent_tenant_phone"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    sms_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    callback_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    do_not_call: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_source: Mapped[str] = mapped_column(String(200), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class CallRecoveryJob(Base):
    """Durable, idempotent callback attempt with auditable outcome state."""

    __tablename__ = "call_recovery_jobs"
    __table_args__ = (UniqueConstraint("tenant_id", "event_key", name="uq_recovery_job_tenant_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    event_key: Mapped[str] = mapped_column(String(180), nullable=False)
    call_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    room_name: Mapped[str | None] = mapped_column(String(180), nullable=True, unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="blocked")
    reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(80), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class LeadCallAuthorization(Base):
    """Immutable consent evidence and tenant-scoped idempotency for lead calls."""

    __tablename__ = "lead_call_authorizations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_lead_call_auth_tenant_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), nullable=False, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=False, index=True)
    call_id: Mapped[str | None] = mapped_column(ForeignKey("call_records.call_id"), nullable=True, unique=True)
    customer_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    destination_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    enquiry_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    consent_granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    consent_captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consent_source: Mapped[str] = mapped_column(String(120), nullable=False)
    consent_text: Mapped[str] = mapped_column(Text, nullable=False)
    consent_version: Mapped[str] = mapped_column(String(32), nullable=False)
    authorization_status: Mapped[str] = mapped_column(String(24), nullable=False)
    authorization_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class LeadCallJob(Base):
    """Recoverable lead-form outbound job, separate from missed-call recovery."""

    __tablename__ = "lead_call_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    authorization_id: Mapped[int] = mapped_column(
        ForeignKey("lead_call_authorizations.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("call_records.call_id"), nullable=False, unique=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), nullable=False, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=False, index=True)
    destination_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="authorized", index=True)
    dispatch_phase: Mapped[str | None] = mapped_column(String(32), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatch_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    room_name: Mapped[str | None] = mapped_column(String(180), nullable=True, unique=True)
    participant_identity: Mapped[str | None] = mapped_column(String(180), nullable=True, unique=True)
    sip_call_id: Mapped[str | None] = mapped_column(String(180), nullable=True, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
