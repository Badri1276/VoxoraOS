"""Workflow configuration, outbox history, and authenticated n8n callbacks."""

from __future__ import annotations

import hashlib
import hmac
import json
import os

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Literal

from database import get_db
from models import Lead, WorkflowEvent, WorkflowSetting, utc_now
from tenant_security import tenant_id_for_request
from workflow_service import (
    EVENT_TO_SLUG,
    TEMPLATES,
    claim_missed_call_event,
    dispatch_workflow_event,
    set_template_enabled,
)

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


class ToggleRequest(BaseModel):
    enabled: bool


class FollowUpDueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_key: str = Field(min_length=1, max_length=180)
    lead_id: int = Field(gt=0)
    tenant_id: str = Field(default="default", min_length=1, max_length=80)


class MissedCallIdempotencyClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=1, max_length=80)
    event_key: str = Field(min_length=1, max_length=180)
    event_type: Literal["call.missed"]


def _event_view(event: WorkflowEvent) -> dict:
    return {
        "id": event.id,
        "event_key": event.event_key,
        "tenant_id": event.tenant_id,
        "event_type": event.event_type,
        "status": event.status,
        "attempts": event.attempts,
        "response_code": event.response_code,
        "last_error": event.last_error,
        "created_at": event.created_at,
        "updated_at": event.updated_at,
        "delivered_at": event.delivered_at,
    }


@router.get("")
def get_workflow_overview(
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    settings = {item.slug: item.enabled for item in db.scalars(select(WorkflowSetting)).all()}
    templates = [
        {
            **item,
            "enabled": settings.get(item["slug"], True),
            "setup_status": "ready_to_configure" if os.getenv("N8N_WEBHOOK_URL") and os.getenv("N8N_WEBHOOK_SECRET") else "configuration_required",
            "is_imported": False,
        }
        for item in TEMPLATES
    ]
    return {
        "connection": {
            "configured": bool(os.getenv("N8N_WEBHOOK_URL") and os.getenv("N8N_WEBHOOK_SECRET")),
            "url_configured": bool(os.getenv("N8N_WEBHOOK_URL")),
            "signing_secret_configured": bool(os.getenv("N8N_WEBHOOK_SECRET")),
            "mode": "signed_webhook" if os.getenv("N8N_WEBHOOK_URL") and os.getenv("N8N_WEBHOOK_SECRET") else "not_configured",
        },
        "templates": templates,
    }


@router.get("/executions")
def list_workflow_executions(limit: int = 50, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    if not 1 <= limit <= 200:
        raise HTTPException(status_code=422, detail="Limit must be between 1 and 200.")
    events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.tenant_id == tenant_id).order_by(WorkflowEvent.created_at.desc()).limit(limit)).all()
    return {"executions": [_event_view(event) for event in events]}


@router.patch("/{slug}")
def update_workflow_enabled(
    slug: str,
    changes: ToggleRequest,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    # Workflow template switches are platform-wide until settings become
    # tenant-scoped. Keep their current default-tenant-only ownership model.
    if tenant_id != "default":
        raise HTTPException(status_code=403, detail="Workflow settings are managed by the platform tenant.")
    if not set_template_enabled(db, slug, changes.enabled):
        raise HTTPException(status_code=404, detail="Workflow template not found.")
    return {"slug": slug, "enabled": changes.enabled}


@router.post("/executions/{event_id}/retry", status_code=202)
async def retry_workflow_event(event_id: int, background_tasks: BackgroundTasks, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    event = db.scalar(select(WorkflowEvent).where(WorkflowEvent.id == event_id, WorkflowEvent.tenant_id == tenant_id))
    if event is None:
        raise HTTPException(status_code=404, detail="Workflow event not found.")
    if event.status == "delivered":
        raise HTTPException(status_code=409, detail="This webhook was already accepted.")
    slug = EVENT_TO_SLUG.get(event.event_type)
    setting = db.get(WorkflowSetting, slug) if slug else None
    if event.status == "disabled" and setting is not None and not setting.enabled:
        raise HTTPException(status_code=409, detail="Enable this workflow before retrying its event.")
    event.status = "pending"
    event.last_error = None
    event.updated_at = utc_now()
    db.commit()
    background_tasks.add_task(dispatch_workflow_event, event_id)
    return {"id": event_id, "status": "pending"}


@router.post("/inbound/follow-up-due", status_code=202)
async def receive_follow_up_due(
    request: Request,
    payload: FollowUpDueRequest,
    db: Session = Depends(get_db),
    signature: str | None = Header(default=None, alias="X-Voxora-Signature"),
):
    """Accept a scheduled follow-up callback from n8n; reject unsigned requests."""
    secret = os.getenv("N8N_WEBHOOK_SECRET", "")
    raw = await request.body()
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest() if secret else ""
    if not secret or not signature or not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid workflow signature.")
    lead = db.scalar(
        select(Lead).where(Lead.id == payload.lead_id, Lead.tenant_id == payload.tenant_id)
    )
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found.")
    follow_up_at = lead.follow_up_at
    if follow_up_at is not None and follow_up_at.tzinfo is None:
        follow_up_at = follow_up_at.replace(tzinfo=utc_now().tzinfo)
    if follow_up_at is None or follow_up_at > utc_now():
        raise HTTPException(status_code=409, detail="The lead follow-up is not due.")
    scoped_key = f"{payload.tenant_id}:{payload.event_key}"
    existing = db.scalar(select(WorkflowEvent).where(WorkflowEvent.event_key == scoped_key))
    if existing is not None:
        return {"id": existing.id, "status": existing.status, "duplicate": True}
    event = WorkflowEvent(
        tenant_id=payload.tenant_id,
        event_key=scoped_key,
        event_type="follow_up.due",
        payload=json.dumps({"schema_version": "1.0", "event_id": scoped_key, "event_key": scoped_key, "tenant_id": payload.tenant_id, "event_type": "follow_up.due", "occurred_at": utc_now().isoformat(), "source": "n8n", "data": {"lead_id": lead.id, "employee_id": lead.employee_id}}, separators=(",", ":")),
        status="received",
        attempts=1,
        delivered_at=utc_now(),
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return {"id": event.id, "status": event.status, "duplicate": False}


@router.post("/inbound/missed-call-idempotency/claim")
async def claim_missed_call_idempotency(
    request: Request,
    payload: MissedCallIdempotencyClaimRequest,
    db: Session = Depends(get_db),
    signature: str | None = Header(default=None, alias="X-Voxora-Signature"),
):
    """Atomically grant the single 24-hour notification claim to signed n8n calls."""
    secret = os.getenv("N8N_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(status_code=503, detail="Workflow signing is not configured.")
    raw = await request.body()
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid workflow signature.")

    claimed = claim_missed_call_event(
        db,
        tenant_id=payload.tenant_id,
        event_key=payload.event_key,
    )
    return {
        "claimed": claimed,
        "duplicate": not claimed,
        "tenant_id": payload.tenant_id,
        "event_key": payload.event_key,
    }
