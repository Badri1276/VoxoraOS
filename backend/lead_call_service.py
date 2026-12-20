"""Durable, feature-gated lead-form calls over the existing LiveKit SIP path."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import or_, select, update

from automation_schema import E164
from call_recovery import _business_open
from database import SessionLocal
from livekit_sip_dispatch import LiveKitSIPDispatchError, dispatch_sip_participant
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

logger = logging.getLogger(__name__)
MAX_PRE_SIP_ATTEMPTS = 3
DISPATCH_STALE_AFTER = timedelta(minutes=2)
ACTIVE_STALE_AFTER = timedelta(hours=8)
LEAD_CALL_CONSENT_VERSION = "lead-call-v1"
LEAD_CALL_CONSENT_TEXT = "I consent to receive one automated phone call about this enquiry."
CONSENT_SOURCE = "authenticated_lead_call_api"


def lead_call_dispatch_enabled() -> bool:
    """Outbound dispatch is opt-in and remains off unless explicitly enabled."""
    return os.getenv("LEAD_CALL_DISPATCH_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def _sip_failure_reason(error: Exception) -> str | None:
    """Return a safe, bounded label for a definitive upstream SIP response."""
    code = getattr(error, "sip_status_code", None)
    if not isinstance(code, int):
        return None
    if code == 486:
        # LiveKit's default ringing-timeout response is also 486.
        return "sip_486_busy_or_ring_timeout"
    if code == 603:
        return "sip_603_rejected"
    if code == 408:
        return "sip_408_request_timeout"
    if code == 480:
        return "sip_480_unavailable"
    if 500 <= code <= 599:
        return f"sip_provider_failure_{code}"
    return f"sip_call_failed_{code}"


def _set_job_state(db, job: LeadCallJob, call: CallRecord | None, state: str, reason: str | None) -> None:
    now = utc_now()
    job.status = state
    job.reason = reason
    job.updated_at = now
    if state in {"failed", "blocked", "outcome_unknown", "incomplete"}:
        job.ended_at = now
    if call is not None:
        call.status = state
        call.outcome = state
        call.updated_at = now
        if state in {"failed", "blocked", "outcome_unknown", "incomplete"}:
            call.ended_at = now


def recover_stale_lead_call_jobs() -> None:
    """Recover safe pre-SIP claims and conservatively close ambiguous/stale calls."""
    now = utc_now()
    dispatch_cutoff = now - DISPATCH_STALE_AFTER
    active_cutoff = now - ACTIVE_STALE_AFTER
    with SessionLocal() as db:
        stale = db.scalars(select(LeadCallJob).where(
            LeadCallJob.status.in_(("dispatching", "dialing")),
            LeadCallJob.dispatch_started_at <= dispatch_cutoff,
        )).all()
        for job in stale:
            call = db.scalar(select(CallRecord).where(CallRecord.call_id == job.call_id))
            if job.status == "dispatching" and job.dispatch_phase != "sip_request_started":
                if job.attempts < MAX_PRE_SIP_ATTEMPTS:
                    job.status = "authorized"
                    job.reason = "recovered_pre_sip_dispatch"
                    job.retry_after = now + timedelta(seconds=10 * max(1, job.attempts))
                    job.dispatch_phase = None
                    job.dispatch_started_at = None
                    job.updated_at = now
                    if call is not None:
                        call.status = "authorized"
                        call.outcome = None
                        call.updated_at = now
                else:
                    _set_job_state(db, job, call, "failed", "pre_sip_retries_exhausted")
            else:
                # A SIP API request may have succeeded even if its response was lost.
                _set_job_state(db, job, call, "outcome_unknown", "dispatch_result_not_observed")

        stale_active = db.scalars(select(LeadCallJob).where(
            LeadCallJob.status == "active",
            LeadCallJob.updated_at <= active_cutoff,
        )).all()
        for job in stale_active:
            call = db.scalar(select(CallRecord).where(CallRecord.call_id == job.call_id))
            _set_job_state(db, job, call, "incomplete", "worker_lifecycle_not_observed")
        if stale or stale_active:
            db.commit()


async def dispatch_due_lead_calls(limit: int = 10) -> None:
    """Dispatch authorized jobs only when the explicit feature gate is enabled."""
    recover_stale_lead_call_jobs()
    if not lead_call_dispatch_enabled():
        return
    now = utc_now()
    with SessionLocal() as db:
        job_ids = list(db.scalars(select(LeadCallJob.id).where(
            LeadCallJob.status == "authorized",
            or_(LeadCallJob.retry_after.is_(None), LeadCallJob.retry_after <= now),
        ).order_by(LeadCallJob.created_at).limit(limit)).all())
    for job_id in job_ids:
        await _dispatch_one(job_id)


async def _dispatch_one(job_id: int) -> None:
    from livekit import api

    if not lead_call_dispatch_enabled():
        return
    now = utc_now()
    with SessionLocal() as db:
        claimed = db.execute(update(LeadCallJob).where(
            LeadCallJob.id == job_id,
            LeadCallJob.status == "authorized",
            or_(LeadCallJob.retry_after.is_(None), LeadCallJob.retry_after <= now),
        ).values(
            status="dispatching",
            dispatch_phase="room",
            attempts=LeadCallJob.attempts + 1,
            dispatch_started_at=now,
            retry_after=None,
            updated_at=now,
        ))
        if claimed.rowcount != 1:
            db.rollback()
            return
        job = db.get(LeadCallJob, job_id)
        auth = db.get(LeadCallAuthorization, job.authorization_id)
        call = db.scalar(select(CallRecord).where(CallRecord.call_id == job.call_id))
        policy = db.get(CallRecoveryPolicy, job.tenant_id)
        employee = db.scalar(select(Employee).where(
            Employee.id == job.employee_id,
            Employee.tenant_id == job.tenant_id,
            Employee.is_active.is_(True),
        ))
        lead = db.scalar(select(Lead).where(
            Lead.id == job.lead_id,
            Lead.tenant_id == job.tenant_id,
            Lead.employee_id == job.employee_id,
        ))
        dnc = db.scalar(select(CallRecoveryConsent).where(
            CallRecoveryConsent.tenant_id == job.tenant_id,
            CallRecoveryConsent.phone == job.destination_phone,
            CallRecoveryConsent.do_not_call.is_(True),
        ))
        if not E164.fullmatch(job.destination_phone):
            _set_job_state(db, job, call, "blocked", "invalid_destination_phone")
            db.commit()
            return
        if not (
            auth
            and auth.tenant_id == job.tenant_id
            and auth.lead_id == job.lead_id
            and auth.employee_id == job.employee_id
            and auth.call_id == job.call_id
            and auth.authorization_status == "authorized"
            and auth.consent_granted
            and auth.consent_text == LEAD_CALL_CONSENT_TEXT
            and auth.consent_version == LEAD_CALL_CONSENT_VERSION
            and auth.destination_phone == job.destination_phone
            and call
            and call.call_id == job.call_id
            and call.tenant_id == job.tenant_id
            and call.lead_id == job.lead_id
            and call.employee_id == job.employee_id
            and call.status == "authorized"
            and lead
            and lead.id == auth.lead_id
            and lead.tenant_id == job.tenant_id
            and lead.employee_id == job.employee_id
            and lead.phone == job.destination_phone
            and employee
            and employee.id == auth.employee_id
            and employee.tenant_id == job.tenant_id
            and policy
            and policy.lead_outbound_enabled
            and policy.sip_trunk_id
            and policy.outbound_caller_id
            and E164.fullmatch(policy.outbound_caller_id)
            and not dnc
            and _business_open(policy, now)
        ):
            _set_job_state(db, job, call, "blocked", "authorization_or_policy_changed_before_dispatch")
            db.commit()
            return

        livekit_url = os.getenv("LIVEKIT_URL", "")
        api_key = os.getenv("LIVEKIT_API_KEY", "")
        api_secret = os.getenv("LIVEKIT_API_SECRET", "")
        if not (livekit_url and api_key and api_secret):
            _set_job_state(db, job, call, "blocked", "livekit_configuration_missing")
            db.commit()
            return

        job.room_name = f"voxora-lead-{uuid4().hex}"
        job.participant_identity = f"lead-customer-{job.id}"
        job.dispatch_phase = "room"
        job.dispatch_started_at = now
        job.updated_at = now
        tenant_id = job.tenant_id
        employee_id = job.employee_id
        lead_id = job.lead_id
        call_id = job.call_id
        phone = job.destination_phone
        caller_id = policy.outbound_caller_id
        trunk_id = policy.sip_trunk_id
        room_name = job.room_name
        participant_identity = job.participant_identity
        request_id = auth.request_id
        customer_name = lead.customer_name
        enquiry = lead.requirements or ""
        db.commit()

    metadata = json.dumps({
        "tenant_id": tenant_id,
        "employee_id": employee_id,
        "lead_id": lead_id,
        "call_id": call_id,
        "direction": "lead_form",
        "authorization_id": request_id,
        "customer_name": customer_name,
        "customer_phone": phone,
        "enquiry": enquiry,
    }, separators=(",", ":"))
    participant_metadata = json.dumps({
        "tenant_id": tenant_id,
        "employee_id": employee_id,
        "lead_id": lead_id,
        "call_id": call_id,
        "direction": "lead_form",
        "authorization_id": request_id,
    }, separators=(",", ":"))

    sip_request_started = False

    def mark_sip_request_started() -> None:
        nonlocal sip_request_started
        with SessionLocal() as db:
            job = db.get(LeadCallJob, job_id)
            if job is None or job.status != "dispatching":
                raise RuntimeError("Lead-call job is no longer dispatchable")
            auth = db.get(LeadCallAuthorization, job.authorization_id)
            call = db.scalar(select(CallRecord).where(
                CallRecord.call_id == call_id,
                CallRecord.tenant_id == tenant_id,
            ))
            lead = db.scalar(select(Lead).where(
                Lead.id == lead_id,
                Lead.tenant_id == tenant_id,
                Lead.employee_id == employee_id,
            ))
            employee = db.scalar(select(Employee).where(
                Employee.id == employee_id,
                Employee.tenant_id == tenant_id,
                Employee.is_active.is_(True),
            ))
            policy = db.get(CallRecoveryPolicy, tenant_id)
            dnc = db.scalar(select(CallRecoveryConsent).where(
                CallRecoveryConsent.tenant_id == tenant_id,
                CallRecoveryConsent.phone == phone,
                CallRecoveryConsent.do_not_call.is_(True),
            ))
            still_authorized = (
                lead_call_dispatch_enabled()
                and auth is not None
                and auth.tenant_id == tenant_id
                and auth.lead_id == lead_id
                and auth.employee_id == employee_id
                and auth.call_id == call_id
                and auth.authorization_status == "authorized"
                and auth.consent_granted
                and auth.consent_text == LEAD_CALL_CONSENT_TEXT
                and auth.consent_version == LEAD_CALL_CONSENT_VERSION
                and auth.destination_phone == phone
                and call is not None
                and call.status == "authorized"
                and lead is not None
                and lead.phone == phone
                and employee is not None
                and policy is not None
                and policy.lead_outbound_enabled
                and policy.sip_trunk_id == trunk_id
                and policy.outbound_caller_id == caller_id
                and E164.fullmatch(phone)
                and E164.fullmatch(caller_id)
                and not dnc
                and _business_open(policy, utc_now())
                and job.tenant_id == tenant_id
                and job.employee_id == employee_id
                and job.lead_id == lead_id
                and job.call_id == call_id
                and job.destination_phone == phone
                and job.room_name == room_name
                and job.participant_identity == participant_identity
            )
            if not still_authorized:
                _set_job_state(db, job, call, "blocked", "authorization_or_policy_changed_before_sip")
                db.commit()
                raise RuntimeError("Lead-call authorization or SIP configuration changed before dialing")
            job.dispatch_phase = "sip_request_started"
            job.updated_at = utc_now()
            db.commit()
            sip_request_started = True

    phase = "room"
    try:
        async with api.LiveKitAPI(livekit_url, api_key, api_secret) as lk:
            participant = await dispatch_sip_participant(
                livekit_api=lk,
                agent_name=os.getenv("LIVEKIT_AGENT_NAME", "voxora-employee"),
                deployment=os.getenv("LIVEKIT_AGENT_DEPLOYMENT", "").strip(),
                room_name=room_name,
                metadata=metadata,
                trunk_id=trunk_id,
                caller_id=caller_id,
                destination=phone,
                participant_identity=participant_identity,
                participant_metadata=participant_metadata,
                wait_until_answered=True,
                before_sip=mark_sip_request_started,
            )
    except LiveKitSIPDispatchError as exc:
        phase = exc.phase
        with SessionLocal() as db:
            job = db.get(LeadCallJob, job_id)
            call = db.scalar(select(CallRecord).where(CallRecord.call_id == call_id))
            if job and job.status == "dispatching":
                if phase == "sip":
                    sip_reason = _sip_failure_reason(exc.__cause__ or exc)
                    if sip_reason:
                        _set_job_state(db, job, call, "failed", sip_reason)
                    else:
                        # A transport/API timeout can happen after LiveKit has
                        # accepted the dial. Never retry an ambiguous SIP result.
                        _set_job_state(db, job, call, "outcome_unknown", "livekit_dial_result_unknown")
                elif job.attempts < MAX_PRE_SIP_ATTEMPTS:
                    job.status = "authorized"
                    job.dispatch_phase = None
                    job.dispatch_started_at = None
                    job.reason = "livekit_pre_sip_retry"
                    job.retry_after = utc_now() + timedelta(seconds=10 * job.attempts)
                    job.updated_at = utc_now()
                    if call:
                        call.status = "authorized"
                        call.outcome = None
                        call.updated_at = utc_now()
                else:
                    _set_job_state(db, job, call, "failed", "livekit_pre_sip_retries_exhausted")
                db.commit()
        cause = exc.__cause__ or exc
        error_code = getattr(cause, "code", None)
        error_status = getattr(cause, "status", None)
        error_message = getattr(cause, "message", None)
        safe_detail = " ".join(
            str(value) for value in (error_code, error_status, error_message)
            if value is not None
        )[:300]
        logger.warning(
            "lead_call_dispatch_failed job_id=%d phase=%s error_type=%s detail=%s",
            job_id,
            phase,
            type(cause).__name__,
            safe_detail or "provider_error_without_detail",
        )
        return
    except Exception:
        with SessionLocal() as db:
            job = db.get(LeadCallJob, job_id)
            call = db.scalar(select(CallRecord).where(CallRecord.call_id == call_id))
            if job and job.status == "dispatching":
                if sip_request_started:
                    _set_job_state(db, job, call, "outcome_unknown", "livekit_dial_result_unknown")
                elif job.attempts < MAX_PRE_SIP_ATTEMPTS:
                    job.status = "authorized"
                    job.dispatch_phase = None
                    job.dispatch_started_at = None
                    job.reason = "livekit_setup_retry"
                    job.retry_after = utc_now() + timedelta(seconds=10 * job.attempts)
                    job.updated_at = utc_now()
                    if call:
                        call.status = "authorized"
                        call.outcome = None
                        call.updated_at = utc_now()
                else:
                    _set_job_state(db, job, call, "failed", "livekit_setup_retries_exhausted")
                db.commit()
        logger.warning(
            "lead_call_dispatch_failed job_id=%d phase=setup error_type=%s detail=%s",
            job_id,
            type(exc).__name__,
            str(exc).replace("\n", " ")[:300] or "setup_error_without_detail",
        )
        return

    with SessionLocal() as db:
        job = db.get(LeadCallJob, job_id)
        call = db.scalar(select(CallRecord).where(CallRecord.call_id == call_id))
        if job and job.status == "dispatching":
            job.status = "dialing"
            job.dispatch_phase = "dialing"
            job.sip_call_id = getattr(participant, "sip_call_id", None) or None
            job.dispatch_started_at = utc_now()
            job.reason = None
            job.updated_at = utc_now()
            if call:
                call.status = "dialing"
                call.updated_at = utc_now()
            db.commit()


async def lead_call_dispatch_loop() -> None:
    """Persisted jobs survive restarts; dispatch remains explicitly opt-in."""
    while True:
        try:
            await dispatch_due_lead_calls()
        except Exception:
            logger.warning("lead_call_dispatch_poll_failed")
        await asyncio.sleep(2)
