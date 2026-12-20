"""Tenant-authenticated lead-form outbound call authorization and lifecycle APIs."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from automation_schema import E164
from call_recovery import _business_open
from database import get_db
from lead_call_service import CONSENT_SOURCE, LEAD_CALL_CONSENT_TEXT, LEAD_CALL_CONSENT_VERSION, lead_call_dispatch_enabled
from models import (
    CallRecord,
    CallRecoveryConsent,
    CallRecoveryPolicy,
    Employee,
    Lead,
    LeadCallAuthorization,
    LeadCallJob,
    utc_now,
)
from tenant_security import tenant_id_for_request

router = APIRouter(prefix="/api/lead-call-requests", tags=["lead calls"])


class ConsentEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    granted: bool
    text: str = Field(default="", max_length=500)
    version: str = Field(default="", max_length=32)


class LeadCallRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lead_id: int = Field(gt=0)
    employee_id: int = Field(gt=0)
    consent: ConsentEvidence | None = None


class LeadCallStartedBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room_name: str = Field(min_length=1, max_length=180)
    participant_identity: str = Field(min_length=1, max_length=180)
    sip_call_id: str | None = Field(default=None, max_length=180)


class LeadCallFinishedBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["completed", "failed", "interrupted", "incomplete"]
    reason: str | None = Field(default=None, max_length=120)


def _payload_hash(request: LeadCallRequestBody) -> str:
    canonical = json.dumps(request.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _response(auth: LeadCallAuthorization, job: LeadCallJob | None, *, duplicate: bool) -> dict:
    return {
        "request_id": auth.request_id,
        "call_id": auth.call_id,
        "authorization_outcome": auth.authorization_status,
        "authorization_reason": auth.authorization_reason,
        "state": job.status if job else auth.authorization_status,
        "consent_captured_at": auth.consent_captured_at,
        "room_name": job.room_name if job else None,
        "participant_identity": job.participant_identity if job else None,
        "sip_call_id": job.sip_call_id if job else None,
        "dispatch_enabled": lead_call_dispatch_enabled(),
        "duplicate": duplicate,
    }


def _load_existing(db: Session, tenant_id: str, key: str) -> tuple[LeadCallAuthorization | None, LeadCallJob | None]:
    auth = db.scalar(select(LeadCallAuthorization).where(
        LeadCallAuthorization.tenant_id == tenant_id,
        LeadCallAuthorization.idempotency_key == key,
    ))
    job = db.scalar(select(LeadCallJob).where(LeadCallJob.authorization_id == auth.id)) if auth else None
    return auth, job


def _http_status(auth: LeadCallAuthorization) -> int:
    if auth.authorization_status == "authorized":
        return status.HTTP_200_OK
    if auth.authorization_reason in {"invalid_or_missing_e164_phone"}:
        return 422
    if auth.authorization_reason in {"livekit_configuration_missing"}:
        return status.HTTP_503_SERVICE_UNAVAILABLE
    if auth.authorization_reason in {"lead_outbound_disabled", "outbound_sip_not_configured", "employee_not_assigned_to_lead"}:
        return status.HTTP_409_CONFLICT
    return status.HTTP_403_FORBIDDEN


def lead_call_tenant_id(
    tenant_id: str | None = Header(default=None, alias="X-Voxora-Tenant-Id"),
    tenant_key: str | None = Header(default=None, alias="X-Voxora-Tenant-Key"),
) -> str:
    """Apply the shared tenant policy, including the default development fallback."""
    return tenant_id_for_request(tenant_id, tenant_key)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_lead_call_request(
    request: LeadCallRequestBody,
    response: Response,
    idempotency_key: UUID = Header(alias="Idempotency-Key"),
    tenant_id: str = Depends(lead_call_tenant_id),
    db: Session = Depends(get_db),
):
    """Record consent and authorize a lead call; dispatch is handled separately."""
    key = str(idempotency_key)
    fingerprint = _payload_hash(request)
    existing, existing_job = _load_existing(db, tenant_id, key)
    if existing is not None:
        if existing.payload_hash != fingerprint:
            raise HTTPException(status_code=409, detail="Idempotency key was already used with a different payload.")
        response.status_code = _http_status(existing)
        result = _response(existing, existing_job, duplicate=True)
        if response.status_code >= 400:
            return jsonable_encoder(result)
        return result

    lead = db.scalar(select(Lead).where(Lead.id == request.lead_id, Lead.tenant_id == tenant_id))
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found.")
    employee = db.scalar(select(Employee).where(
        Employee.id == request.employee_id,
        Employee.tenant_id == tenant_id,
    ))
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found.")

    now = utc_now()
    evidence = request.consent
    consent_granted = bool(evidence and evidence.granted)
    consent_text = evidence.text if evidence else ""
    consent_version = evidence.version if evidence else ""
    phone = (lead.phone or "").strip()
    reason = None
    if not consent_granted or consent_text != LEAD_CALL_CONSENT_TEXT or consent_version != LEAD_CALL_CONSENT_VERSION:
        reason = "explicit_consent_missing_or_invalid"
    elif not employee.is_active:
        reason = "employee_inactive"
    elif lead.employee_id != employee.id:
        reason = "employee_not_assigned_to_lead"
    elif not E164.fullmatch(phone):
        reason = "invalid_or_missing_e164_phone"
    else:
        dnc = db.scalar(select(CallRecoveryConsent).where(
            CallRecoveryConsent.tenant_id == tenant_id,
            CallRecoveryConsent.phone == phone,
            CallRecoveryConsent.do_not_call.is_(True),
        ))
        policy = db.get(CallRecoveryPolicy, tenant_id)
        if dnc:
            reason = "do_not_call"
        elif policy is None or not policy.lead_outbound_enabled:
            reason = "lead_outbound_disabled"
        elif not _business_open(policy, now):
            reason = "outside_calling_hours"
        elif not policy.sip_trunk_id or not policy.outbound_caller_id or not E164.fullmatch(policy.outbound_caller_id):
            reason = "outbound_sip_not_configured"
        elif not all(os.getenv(name, "").strip() for name in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")):
            reason = "livekit_configuration_missing"

    call_id = f"lead-{uuid4().hex}" if reason is None else None
    auth = LeadCallAuthorization(
        request_id=str(uuid4()),
        tenant_id=tenant_id,
        idempotency_key=key,
        payload_hash=fingerprint,
        lead_id=lead.id,
        employee_id=employee.id,
        call_id=call_id,
        customer_name=lead.customer_name,
        destination_phone=phone,
        enquiry_snapshot=lead.requirements,
        consent_granted=consent_granted,
        consent_captured_at=now,
        consent_source=CONSENT_SOURCE,
        consent_text=consent_text,
        consent_version=consent_version,
        authorization_status="denied" if reason else "authorized",
        authorization_reason=reason,
        created_at=now,
    )
    try:
        if reason is None:
            call = CallRecord(
                tenant_id=tenant_id,
                call_id=call_id,
                employee_id=employee.id,
                lead_id=lead.id,
                customer_name=lead.customer_name,
                customer_phone=phone,
                requirements=lead.requirements,
                started_at=now,
                status="authorized",
            )
            db.add(call)
            db.flush()
        db.add(auth)
        db.flush()
        job = None
        if reason is None:
            job = LeadCallJob(
                authorization_id=auth.id,
                tenant_id=tenant_id,
                call_id=call_id,
                lead_id=lead.id,
                employee_id=employee.id,
                destination_phone=phone,
                status="authorized",
                created_at=now,
                updated_at=now,
            )
            db.add(job)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing, existing_job = _load_existing(db, tenant_id, key)
        if existing is None:
            raise HTTPException(status_code=409, detail="Unable to reserve this lead-call request.") from None
        if existing.payload_hash != fingerprint:
            raise HTTPException(status_code=409, detail="Idempotency key was already used with a different payload.") from None
        auth, job = existing, existing_job
        response.status_code = _http_status(auth)
        result = _response(auth, job, duplicate=True)
        if response.status_code >= 400:
            return jsonable_encoder(result)
        return result
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to persist the lead-call authorization.") from None

    response.status_code = status.HTTP_201_CREATED if reason is None else _http_status(auth)
    result = _response(auth, job, duplicate=False)
    if response.status_code >= 400:
        return jsonable_encoder(result)
    return result


@router.get("/{request_id}")
def get_lead_call_request(
    request_id: UUID,
    tenant_id: str = Depends(lead_call_tenant_id),
    db: Session = Depends(get_db),
):
    auth = db.scalar(select(LeadCallAuthorization).where(
        LeadCallAuthorization.request_id == str(request_id),
        LeadCallAuthorization.tenant_id == tenant_id,
    ))
    if auth is None:
        raise HTTPException(status_code=404, detail="Lead-call request not found.")
    job = db.scalar(select(LeadCallJob).where(LeadCallJob.authorization_id == auth.id))
    return _response(auth, job, duplicate=False)


@router.post("/{request_id}/started")
def mark_lead_call_started(
    request_id: UUID,
    request: LeadCallStartedBody,
    tenant_id: str = Depends(lead_call_tenant_id),
    db: Session = Depends(get_db),
):
    auth = db.scalar(select(LeadCallAuthorization).where(
        LeadCallAuthorization.request_id == str(request_id),
        LeadCallAuthorization.tenant_id == tenant_id,
        LeadCallAuthorization.authorization_status == "authorized",
    ))
    job = db.scalar(select(LeadCallJob).where(LeadCallJob.authorization_id == auth.id)) if auth else None
    if auth is None or job is None:
        raise HTTPException(status_code=404, detail="Authorized lead-call request not found.")
    if job.room_name != request.room_name or job.participant_identity != request.participant_identity:
        raise HTTPException(status_code=409, detail="LiveKit room or participant does not match this request.")
    if job.status == "active":
        return {"request_id": auth.request_id, "call_id": auth.call_id, "state": job.status, "duplicate": True}
    if job.status not in {"dispatching", "dialing"}:
        raise HTTPException(status_code=409, detail="Lead-call job is not awaiting a participant.")
    call = db.scalar(select(CallRecord).where(CallRecord.call_id == auth.call_id, CallRecord.tenant_id == tenant_id))
    if call is None:
        raise HTTPException(status_code=409, detail="Call record is missing.")
    now = utc_now()
    job.status = "active"
    job.dispatch_phase = "active"
    job.started_at = now
    job.sip_call_id = request.sip_call_id
    job.reason = None
    job.updated_at = now
    call.started_at = now
    call.status = "in_progress"
    call.outcome = None
    call.updated_at = now
    db.commit()
    return {"request_id": auth.request_id, "call_id": auth.call_id, "state": job.status, "duplicate": False}


@router.post("/{request_id}/finished")
def mark_lead_call_finished(
    request_id: UUID,
    request: LeadCallFinishedBody,
    tenant_id: str = Depends(lead_call_tenant_id),
    db: Session = Depends(get_db),
):
    auth = db.scalar(select(LeadCallAuthorization).where(
        LeadCallAuthorization.request_id == str(request_id),
        LeadCallAuthorization.tenant_id == tenant_id,
        LeadCallAuthorization.authorization_status == "authorized",
    ))
    job = db.scalar(select(LeadCallJob).where(LeadCallJob.authorization_id == auth.id)) if auth else None
    if auth is None or job is None:
        raise HTTPException(status_code=404, detail="Authorized lead-call request not found.")
    if job.status in {"completed", "failed", "interrupted", "incomplete", "outcome_unknown", "blocked"}:
        return {"request_id": auth.request_id, "call_id": auth.call_id, "state": job.status, "duplicate": True}
    if request.status == "completed" and job.status != "active":
        raise HTTPException(status_code=409, detail="A call cannot be completed before the SIP participant joined.")
    call = db.scalar(select(CallRecord).where(CallRecord.call_id == auth.call_id, CallRecord.tenant_id == tenant_id))
    if call is None:
        raise HTTPException(status_code=409, detail="Call record is missing.")
    now = utc_now()
    job.status = request.status
    job.reason = request.reason
    job.ended_at = now
    job.updated_at = now
    call.ended_at = now
    call.status = request.status
    call.outcome = request.status
    call.updated_at = now
    if job.started_at:
        started = job.started_at.replace(tzinfo=now.tzinfo) if job.started_at.tzinfo is None else job.started_at
        call.duration_seconds = max(0, int((now - started).total_seconds()))
    db.commit()
    return {"request_id": auth.request_id, "call_id": auth.call_id, "state": job.status, "duplicate": False}
