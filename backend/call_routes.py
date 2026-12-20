"""Searchable call activity and call detail APIs."""

from __future__ import annotations

import json
import re
import os
from datetime import date, datetime, time, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from automation_schema import is_valid_e164_phone
from database import get_db, SessionLocal
from models import CallRecord, Employee, Lead, CallRecoveryConsent, CallRecoveryJob, CallRecoveryPolicy
from models import utc_now
from call_service import finalize_call_record, summarize_turns
from workflow_service import CALL_RECOVERY_EVENT_FIELD_KEYS, build_call_event_data, queue_workflow_event
from tenant_security import tenant_id_for_request
from call_recovery import E164

router = APIRouter(prefix="/api/calls", tags=["calls"])
_CALLBACK = re.compile(r"\b(call me back|callback|call back|phone me|ring me)\b", re.I)
_APPOINTMENT = re.compile(r"\b(appointment|schedule a visit|book a visit|meet(?:ing)? with)\b", re.I)


class CallStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_id: str = Field(min_length=1, max_length=120)
    employee_id: int = Field(gt=0)
    started_at: datetime | None = None
    customer_phone: str | None = Field(default=None, max_length=30)
    customer_name: str | None = Field(default=None, max_length=100)


class TranscriptTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=5000)


class CallFinishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: int = Field(gt=0)
    status: Literal["completed", "interrupted", "failed", "missed", "incomplete"]
    transcript: list[TranscriptTurn] = Field(default_factory=list, max_length=400)


class RecoveryPolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    # Optional on updates so recovery-policy edits do not silently change lead-call consent.
    lead_outbound_enabled: bool | None = None
    timezone: str = Field(min_length=1, max_length=80)
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], max_length=7)
    start_local: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_local: str = Field(default="17:00", pattern=r"^(?:([01]\d|2[0-3]):[0-5]\d|24:00)$")
    sip_trunk_id: str | None = Field(default=None, max_length=180)
    outbound_caller_id: str | None = Field(default=None, max_length=30)
    sms_sender_number: str | None = Field(default=None, max_length=30)
    business_name: str | None = Field(default=None, max_length=120)
    alert_email: str | None = Field(default=None, max_length=254)
    booking_url: str | None = Field(default=None, max_length=500)


class RecoveryConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(min_length=9, max_length=30)
    sms_consent: bool = False
    callback_consent: bool = False
    do_not_call: bool = False
    consent_source: str = Field(min_length=1, max_length=200)


@router.put("/recovery/policy")
def update_recovery_policy(request: RecoveryPolicyRequest, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    try:
        ZoneInfo(request.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(status_code=422, detail="timezone must be a valid IANA timezone.") from None
    if len(set(request.weekdays)) != len(request.weekdays) or any(day not in range(7) for day in request.weekdays):
        raise HTTPException(status_code=422, detail="weekdays must contain unique values from 0 (Monday) through 6 (Sunday).")
    if request.end_local != "24:00" and request.start_local >= request.end_local:
        raise HTTPException(status_code=422, detail="start_local must be earlier than end_local.")
    if request.outbound_caller_id and not E164.fullmatch(request.outbound_caller_id):
        raise HTTPException(status_code=422, detail="outbound_caller_id must be an authorized E.164 number.")
    if request.sms_sender_number and not E164.fullmatch(request.sms_sender_number):
        raise HTTPException(status_code=422, detail="sms_sender_number must be an authorized E.164 number.")
    if request.alert_email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", request.alert_email):
        raise HTTPException(status_code=422, detail="alert_email must be a valid email address.")
    if request.booking_url:
        parsed = urlparse(request.booking_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise HTTPException(status_code=422, detail="booking_url must use HTTPS.")
    policy = db.get(CallRecoveryPolicy, tenant_id)
    if policy is None:
        policy = CallRecoveryPolicy(tenant_id=tenant_id, timezone=request.timezone)
        db.add(policy)
    policy.enabled = request.enabled
    if request.lead_outbound_enabled is not None:
        policy.lead_outbound_enabled = request.lead_outbound_enabled
    policy.timezone = request.timezone
    policy.weekdays = ",".join(str(day) for day in sorted(request.weekdays))
    policy.start_local = request.start_local
    policy.end_local = request.end_local
    policy.sip_trunk_id = request.sip_trunk_id
    policy.outbound_caller_id = request.outbound_caller_id
    policy.sms_sender_number = request.sms_sender_number
    policy.business_name = request.business_name.strip() if request.business_name else None
    policy.alert_email = request.alert_email.strip() if request.alert_email else None
    policy.booking_url = request.booking_url
    db.commit()
    return {"tenant_id": tenant_id, "enabled": policy.enabled,
            "lead_outbound_enabled": policy.lead_outbound_enabled, "timezone": policy.timezone,
            "weekdays": request.weekdays, "start_local": policy.start_local,
            "end_local": policy.end_local, "sip_configured": bool(policy.sip_trunk_id and policy.outbound_caller_id),
            "sms_sender_configured": bool(policy.sms_sender_number), "alert_email_configured": bool(policy.alert_email)}


@router.put("/recovery/consent")
def upsert_recovery_consent(request: RecoveryConsentRequest, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    phone = request.phone.strip()
    if not E164.fullmatch(phone):
        raise HTTPException(status_code=422, detail="phone must be in E.164 format.")
    consent = db.scalar(select(CallRecoveryConsent).where(
        CallRecoveryConsent.tenant_id == tenant_id, CallRecoveryConsent.phone == phone
    ))
    if consent is None:
        consent = CallRecoveryConsent(tenant_id=tenant_id, phone=phone, consent_source=request.consent_source)
        db.add(consent)
    consent.sms_consent = request.sms_consent
    consent.callback_consent = request.callback_consent
    consent.do_not_call = request.do_not_call
    consent.consent_source = request.consent_source
    db.commit()
    return {"tenant_id": tenant_id, "phone": phone, "sms_consent": consent.sms_consent,
            "callback_consent": consent.callback_consent, "do_not_call": consent.do_not_call}


@router.get("/recovery/jobs")
def list_recovery_jobs(limit: int = Query(default=100, ge=1, le=250), tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    jobs = db.scalars(select(CallRecoveryJob).where(CallRecoveryJob.tenant_id == tenant_id)
                      .order_by(CallRecoveryJob.updated_at.desc()).limit(limit)).all()
    return {"jobs": [{"id": job.id, "call_id": job.call_id, "status": job.status,
                       "reason": job.reason, "scheduled_at": job.scheduled_at,
                       "started_at": job.started_at, "ended_at": job.ended_at,
                       "outcome": job.outcome, "attempts": job.attempts} for job in jobs]}


@router.post("/livekit/webhook", status_code=204)
async def livekit_callback_webhook(request: Request, authorization: str | None = Header(default=None)):
    """Verify LiveKit's signed webhook and record outbound room lifecycle outcomes."""
    from livekit import api
    api_key, api_secret = os.getenv("LIVEKIT_API_KEY", ""), os.getenv("LIVEKIT_API_SECRET", "")
    if not api_key or not api_secret or not authorization:
        raise HTTPException(status_code=401, detail="Invalid LiveKit webhook.")
    raw = await request.body()
    try:
        receiver = api.WebhookReceiver(api.TokenVerifier(api_key, api_secret))
        event = receiver.receive(raw.decode("utf-8"), authorization)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid LiveKit webhook.") from None
    room_name = event.room.name if event.room else ""
    if not room_name.startswith("voxora-recovery-"):
        return Response(status_code=204)
    with SessionLocal() as session:
        job = session.scalar(select(CallRecoveryJob).where(CallRecoveryJob.room_name == room_name))
        if job is None:
            return Response(status_code=204)
        event_name = event.event
        participant_identity = event.participant.identity if event.participant else ""
        if event_name == "participant_joined" and participant_identity.startswith("recovery-customer-"):
            job.status = "active"
            job.outcome = "customer_connected"
        elif event_name in {"participant_left", "room_finished"}:
            job.status = "completed"
            job.outcome = event_name
            job.ended_at = utc_now()
        job.updated_at = utc_now()
        session.commit()
    return Response(status_code=204)


def _view(call: CallRecord, employee_name: str, lead: Lead | None, *, detail: bool = False) -> dict:
    result = {
        "id": call.id,
        "call_id": call.call_id,
        "employee_id": call.employee_id,
        "employee_name": employee_name,
        "lead_id": call.lead_id,
        "customer_name": call.customer_name,
        "customer_phone": call.customer_phone,
        "started_at": call.started_at,
        "ended_at": call.ended_at,
        "duration_seconds": call.duration_seconds,
        "status": call.status,
        "outcome": call.outcome,
        "summary": call.summary,
        "created_at": call.created_at,
        "lead": None if lead is None else {
            "id": lead.id,
            "status": lead.status,
            "priority": lead.priority,
            "follow_up_at": lead.follow_up_at,
            "requirements": lead.requirements,
        },
    }
    if detail:
        result["transcript"] = call.transcript
        result["requirements"] = call.requirements
    return result


@router.post("/start", status_code=201)
def start_call(request: CallStartRequest, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    employee = db.scalar(select(Employee).where(Employee.id == request.employee_id, Employee.tenant_id == tenant_id))
    if employee is None or not employee.is_active:
        raise HTTPException(status_code=404, detail="Employee not found.")
    if request.customer_phone and not E164.fullmatch(request.customer_phone.strip()):
        raise HTTPException(status_code=422, detail="customer_phone must be in E.164 format.")
    call = db.scalar(select(CallRecord).where(CallRecord.call_id == request.call_id, CallRecord.tenant_id == tenant_id))
    if call is not None:
        if call.employee_id != request.employee_id:
            raise HTTPException(status_code=409, detail="Call ID is already associated with another employee.")
        if call.customer_phone is None and request.customer_phone:
            call.customer_phone = request.customer_phone.strip()
        if call.customer_name is None and request.customer_name:
            call.customer_name = request.customer_name.strip()
        db.commit()
        return {"call_id": call.call_id, "status": call.status, "duplicate": True}
    call = CallRecord(tenant_id=tenant_id, call_id=request.call_id, employee_id=request.employee_id,
                      customer_phone=request.customer_phone.strip() if request.customer_phone else None,
                      customer_name=request.customer_name.strip() if request.customer_name else None,
                      started_at=request.started_at or utc_now(), status="in_progress")
    db.add(call)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to start call record.") from None
    return {"call_id": call.call_id, "status": call.status, "duplicate": False}


@router.post("/{call_id}/finish")
def finish_call(call_id: str, request: CallFinishRequest, background_tasks: BackgroundTasks, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    call = db.scalar(select(CallRecord).where(CallRecord.call_id == call_id, CallRecord.tenant_id == tenant_id))
    if call is None:
        raise HTTPException(status_code=404, detail="Call record not found.")
    if call.employee_id != request.employee_id:
        raise HTTPException(status_code=409, detail="Call is associated with another employee.")
    if call.ended_at is not None:
        return {"call_id": call.call_id, "status": call.status, "duplicate": True}
    ended_at = utc_now()
    start = call.started_at.replace(tzinfo=timezone.utc) if call.started_at.tzinfo is None else call.started_at
    turns = [turn.model_dump() for turn in request.transcript]
    caller_text = " ".join(turn["content"] for turn in turns if turn["role"] == "user")
    call.ended_at = ended_at
    call.duration_seconds = max(0, int((ended_at - start).total_seconds()))
    call.status = request.status
    call.transcript = json.dumps(turns, ensure_ascii=False, separators=(",", ":")) if turns else None
    call.summary = summarize_turns(turns)
    call.outcome = "callback_requested" if _CALLBACK.search(caller_text) else "appointment_requested" if _APPOINTMENT.search(caller_text) else request.status
    missed_phone_valid = request.status != "missed" or is_valid_e164_phone(call.customer_phone)
    recovery_fields = None
    if missed_phone_valid:
        event_type = "call.missed" if request.status == "missed" else "call.failed" if request.status in {"failed", "interrupted", "incomplete"} else "call.completed"
        if request.status == "missed":
            event_data = build_call_event_data(
                db,
                tenant_id=tenant_id,
                call_id=call_id,
                employee_id=call.employee_id,
                status=request.status,
                phone=call.customer_phone,
                duration_seconds=call.duration_seconds,
                lead_id=call.lead_id,
                customer_name=call.customer_name,
            )
            recovery_fields = {
                key: event_data[key]
                for key in CALL_RECOVERY_EVENT_FIELD_KEYS
            }
        else:
            event_data = {
                "tenant_id": tenant_id,
                "call_id": call_id,
                "employee_id": call.employee_id,
                "status": request.status,
                "duration_seconds": call.duration_seconds,
            }
        queue_workflow_event(db, event_key=f"call:{call_id}:{event_type}", event_type=event_type, data=event_data)
        if call.outcome == "callback_requested":
            queue_workflow_event(db, event_key=f"call:{call_id}:callback", event_type="callback.requested", data={"tenant_id": tenant_id, "call_id": call_id, "employee_id": call.employee_id})
        if call.outcome == "appointment_requested":
            queue_workflow_event(db, event_key=f"call:{call_id}:appointment", event_type="appointment.requested", data={"tenant_id": tenant_id, "call_id": call_id, "employee_id": call.employee_id})
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to finish call record.") from None
    background_tasks.add_task(
        finalize_call_record,
        call_id=call.call_id,
        employee_id=call.employee_id,
        started_at=start,
        status=call.status,
        messages=turns,
        error_occurred=request.status in {"failed", "interrupted"},
        recovery_fields=recovery_fields,
    )
    return {"call_id": call.call_id, "status": call.status, "duplicate": False}


@router.get("")
def list_calls(
    employee_id: int | None = Query(default=None, gt=0),
    status: str | None = Query(default=None, pattern="^(in_progress|completed|interrupted|failed|missed|incomplete)$"),
    outcome: str | None = Query(default=None, max_length=80),
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=250),
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    statement = (
        select(CallRecord, Employee.name, Lead)
        .join(Employee, Employee.id == CallRecord.employee_id)
        .outerjoin(Lead, Lead.id == CallRecord.lead_id)
        .where(CallRecord.tenant_id == tenant_id, Employee.tenant_id == tenant_id)
        .order_by(CallRecord.started_at.desc())
        .limit(limit)
    )
    if employee_id is not None:
        statement = statement.where(CallRecord.employee_id == employee_id)
    if status:
        statement = statement.where(CallRecord.status == status)
    if outcome:
        statement = statement.where(CallRecord.outcome == outcome)
    if date_from:
        statement = statement.where(CallRecord.started_at >= datetime.combine(date_from, time.min, timezone.utc))
    if date_to:
        statement = statement.where(CallRecord.started_at < datetime.combine(date_to.fromordinal(date_to.toordinal() + 1), time.min, timezone.utc))
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(CallRecord.call_id.ilike(term), CallRecord.customer_name.ilike(term), CallRecord.customer_phone.ilike(term), CallRecord.summary.ilike(term)))
    rows = db.execute(statement).all()
    return {"calls": [_view(call, employee_name, lead) for call, employee_name, lead in rows]}


@router.get("/{call_id}")
def get_call(call_id: str, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    row = db.execute(
        select(CallRecord, Employee.name, Lead)
        .join(Employee, Employee.id == CallRecord.employee_id)
        .outerjoin(Lead, Lead.id == CallRecord.lead_id)
        .where(CallRecord.call_id == call_id, CallRecord.tenant_id == tenant_id, Employee.tenant_id == tenant_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Call record not found.")
    return _view(row[0], row[1], row[2], detail=True)
