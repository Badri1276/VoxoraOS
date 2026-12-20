"""Validated lead CRUD with idempotent event creation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from database import get_db
from models import CallRecord, Employee, Lead, utc_now
from workflow_service import queue_workflow_event
from tenant_security import tenant_id_for_request

router = APIRouter(prefix="/api/leads", tags=["leads"])
LeadStatus = Literal["new", "qualified", "contacted", "converted", "lost"]
LeadPriority = Literal["low", "normal", "high"]
_FORM_IDENTITY_FIELDS = ("customer_name", "phone", "email", "requirements")


class LeadCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    employee_id: int = Field(gt=0)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=100)
    customer_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=254)
    property_type: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=150)
    bhk: int | None = Field(default=None, gt=0, le=20)
    budget: str | None = Field(default=None, max_length=100)
    timeline: str | None = Field(default=None, max_length=100)
    requirements: str | None = Field(default=None, max_length=5000)
    intent: str | None = Field(default=None, max_length=80)
    status: LeadStatus = "new"
    priority: LeadPriority = "normal"
    follow_up_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=5000)

    @field_validator("conversation_id")
    @classmethod
    def validate_form_submission_id(cls, value: str | None) -> str | None:
        if value and value.startswith("lead-form-"):
            try:
                UUID(value.removeprefix("lead-form-"))
            except ValueError as exc:
                raise ValueError("Form submission ID must contain a UUID.") from exc
        return value


class LeadUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    employee_id: int | None = Field(default=None, gt=0)
    customer_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=254)
    property_type: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=150)
    bhk: int | None = Field(default=None, gt=0, le=20)
    budget: str | None = Field(default=None, max_length=100)
    timeline: str | None = Field(default=None, max_length=100)
    requirements: str | None = Field(default=None, max_length=5000)
    intent: str | None = Field(default=None, max_length=80)
    status: LeadStatus | None = None
    priority: LeadPriority | None = None
    follow_up_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=5000)


class LeadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_id: int
    conversation_id: str
    customer_name: str | None
    phone: str | None
    email: str | None
    property_type: str | None
    location: str | None
    bhk: int | None
    budget: str | None
    timeline: str | None
    requirements: str | None
    intent: str | None
    status: str
    priority: str
    follow_up_at: datetime | None
    notes: str | None
    created_at: datetime


class LeadListResponse(BaseModel):
    leads: list[LeadRead]


def _enqueue_lead_events(db: Session, lead: Lead, *, created: bool, status_changed: bool, follow_up_changed: bool) -> None:
    db.flush()
    if created:
        queue_workflow_event(db, event_key=f"lead-created:{lead.id}", event_type="lead.created", data={"tenant_id": lead.tenant_id, "lead_id": lead.id, "employee_id": lead.employee_id, "customer_name": lead.customer_name, "phone": lead.phone, "email": lead.email, "property_type": lead.property_type, "bhk": lead.bhk, "budget": lead.budget, "location": lead.location, "timeline": lead.timeline, "requirements": lead.requirements, "intent": lead.intent, "priority": lead.priority, "status": lead.status, "follow_up_at": lead.follow_up_at.isoformat() if lead.follow_up_at else None})
    if status_changed and lead.status == "qualified":
        queue_workflow_event(db, event_key=f"lead-qualified:{lead.id}:{lead.updated_at.isoformat()}", event_type="lead.qualified", data={"tenant_id": lead.tenant_id, "lead_id": lead.id, "employee_id": lead.employee_id, "customer_name": lead.customer_name, "phone": lead.phone, "email": lead.email, "property_type": lead.property_type, "bhk": lead.bhk, "budget": lead.budget, "location": lead.location, "timeline": lead.timeline, "requirements": lead.requirements, "intent": lead.intent, "priority": lead.priority, "status": lead.status})
    if follow_up_changed and lead.follow_up_at is not None:
        queue_workflow_event(db, event_key=f"lead-follow-up:{lead.id}:{lead.follow_up_at.isoformat()}", event_type="follow_up.scheduled", data={"tenant_id": lead.tenant_id, "lead_id": lead.id, "employee_id": lead.employee_id, "follow_up_at": lead.follow_up_at.isoformat()})


def _matches_form_payload(lead: Lead, values: dict) -> bool:
    return all(getattr(lead, field) == values[field] for field in _FORM_IDENTITY_FIELDS)


@router.post("", response_model=LeadRead, status_code=status.HTTP_201_CREATED)
def create_lead(lead_data: LeadCreate, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    employee = db.scalar(select(Employee).where(Employee.id == lead_data.employee_id, Employee.tenant_id == tenant_id))
    if employee is None or not employee.is_active:
        raise HTTPException(status_code=404, detail="Employee not found.")
    values = lead_data.model_dump(exclude={"employee_id", "conversation_id"})
    conversation_id = lead_data.conversation_id or f"manual-{uuid4().hex}"
    lead = db.scalar(select(Lead).where(Lead.tenant_id == tenant_id, Lead.employee_id == employee.id, Lead.conversation_id == conversation_id))
    try:
        created = lead is None
        if created:
            lead = Lead(tenant_id=tenant_id, employee_id=employee.id, conversation_id=conversation_id, **values)
            db.add(lead)
            _enqueue_lead_events(db, lead, created=True, status_changed=lead.status == "qualified", follow_up_changed=lead.follow_up_at is not None)
        elif conversation_id.startswith("lead-form-"):
            # Form submissions reuse this stable conversation ID across transport retries.
            # Return the existing record only when the submitted customer payload is unchanged.
            if not _matches_form_payload(lead, values):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Lead submission ID was already used with different form data.")
        db.commit()
        db.refresh(lead)
    except IntegrityError:
        db.rollback()
        if conversation_id.startswith("lead-form-"):
            existing = db.scalar(select(Lead).where(
                Lead.tenant_id == tenant_id,
                Lead.employee_id == employee.id,
                Lead.conversation_id == conversation_id,
            ))
            if existing is not None:
                if not _matches_form_payload(existing, values):
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Lead submission ID was already used with different form data.") from None
                return existing
        raise HTTPException(status_code=500, detail="Unable to save lead.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save lead.") from None
    return lead


@router.get("", response_model=LeadListResponse)
def list_leads(
    employee_id: int | None = Query(default=None, gt=0),
    status_filter: LeadStatus | None = Query(default=None, alias="status"),
    priority: LeadPriority | None = None,
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=150, ge=1, le=300),
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    statement = select(Lead).where(Lead.tenant_id == tenant_id).order_by(Lead.created_at.desc()).limit(limit)
    if employee_id is not None:
        statement = statement.where(Lead.employee_id == employee_id)
    if status_filter:
        statement = statement.where(Lead.status == status_filter)
    if priority:
        statement = statement.where(Lead.priority == priority)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(Lead.customer_name.ilike(term), Lead.phone.ilike(term), Lead.location.ilike(term), Lead.property_type.ilike(term), Lead.requirements.ilike(term)))
    return {"leads": db.scalars(statement).all()}


@router.get("/{lead_id}")
def get_lead(lead_id: int, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    lead = db.scalar(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == tenant_id))
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found.")
    calls = db.scalars(select(CallRecord).where(CallRecord.lead_id == lead.id, CallRecord.tenant_id == tenant_id).order_by(CallRecord.started_at.desc())).all()
    return {**LeadRead.model_validate(lead).model_dump(), "calls": [{"call_id": call.call_id, "started_at": call.started_at, "status": call.status, "summary": call.summary} for call in calls]}


@router.patch("/{lead_id}", response_model=LeadRead)
def update_lead(lead_id: int, changes: LeadUpdate, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    lead = db.scalar(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == tenant_id))
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found.")
    values = changes.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(status_code=400, detail="Provide at least one field to update.")
    if values.get("employee_id") is not None:
        employee = db.scalar(select(Employee).where(Employee.id == values["employee_id"], Employee.tenant_id == tenant_id))
        if employee is None or not employee.is_active:
            raise HTTPException(status_code=422, detail="Employee not found.")
    was_qualified = lead.status == "qualified"
    old_follow_up = lead.follow_up_at
    for key, value in values.items():
        setattr(lead, key, value)
    lead.updated_at = utc_now()
    _enqueue_lead_events(db, lead, created=False, status_changed=(not was_qualified and lead.status == "qualified"), follow_up_changed=("follow_up_at" in values and old_follow_up != lead.follow_up_at))
    try:
        db.commit()
        db.refresh(lead)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to update lead.") from None
    return lead
