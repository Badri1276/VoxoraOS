"""Durable, consent-gated missed-call callback scheduling via LiveKit SIP."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_, select, update

from database import SessionLocal
from models import CallRecord, CallRecoveryConsent, CallRecoveryJob, CallRecoveryPolicy, Employee, utc_now
from automation_schema import E164
from livekit_sip_dispatch import LiveKitSIPDispatchError, dispatch_sip_participant

logger = logging.getLogger(__name__)
def _business_open(policy: CallRecoveryPolicy, when: datetime) -> bool:
    try:
        zone = ZoneInfo(policy.timezone)
        local = when.astimezone(zone)
        days = {int(day) for day in policy.weekdays.split(",") if day.strip()}
        start = time.fromisoformat(policy.start_local)
        end_of_day = policy.end_local == "24:00"
        end = None if end_of_day else time.fromisoformat(policy.end_local)
    except (ValueError, ZoneInfoNotFoundError):
        return False
    local_time = local.timetz().replace(tzinfo=None)
    return local.weekday() in days and start <= local_time and (end is None or local_time < end)


def schedule_missed_call_recovery(db, *, tenant_id: str, event_key: str, call_id: str,
                                  employee_id: int, phone: str | None) -> CallRecoveryJob | None:
    """Insert one job per canonical missed event; never schedule without explicit permission."""
    job_key = hashlib.sha256(event_key.encode("utf-8")).hexdigest()
    prior = db.scalar(select(CallRecoveryJob).where(
        CallRecoveryJob.tenant_id == tenant_id, CallRecoveryJob.event_key == job_key
    ))
    if prior is not None:
        return prior
    normalized_phone = (phone or "").strip()
    policy = db.get(CallRecoveryPolicy, tenant_id)
    consent = db.scalar(select(CallRecoveryConsent).where(
        CallRecoveryConsent.tenant_id == tenant_id, CallRecoveryConsent.phone == normalized_phone
    )) if normalized_phone else None
    employee = db.scalar(select(Employee).where(
        Employee.id == employee_id, Employee.tenant_id == tenant_id, Employee.is_active.is_(True)
    ))
    reason = None
    if not E164.fullmatch(normalized_phone):
        reason = "invalid_or_missing_e164_phone"
    elif consent is None or not consent.callback_consent:
        reason = "callback_consent_missing"
    elif consent.do_not_call:
        reason = "do_not_call"
    elif policy is None or not policy.enabled:
        reason = "recovery_policy_disabled"
    elif not policy.sip_trunk_id or not policy.outbound_caller_id or not E164.fullmatch(policy.outbound_caller_id):
        reason = "authorized_sip_configuration_missing"
    elif not employee:
        reason = "active_voice_employee_missing"
    elif not _business_open(policy, utc_now()):
        reason = "outside_business_calling_hours"
    job = CallRecoveryJob(
        tenant_id=tenant_id, event_key=job_key, call_id=call_id, employee_id=employee_id,
        phone=normalized_phone or "unavailable", status="blocked" if reason else "queued",
        reason=reason, scheduled_at=None if reason else utc_now() + timedelta(seconds=35),
    )
    db.add(job)
    db.flush()
    return job


async def dispatch_due_callbacks(limit: int = 10) -> None:
    """Claim due jobs atomically; one call attempt only, to avoid duplicate live calls."""
    now = utc_now()
    with SessionLocal() as db:
        job_ids = list(db.scalars(select(CallRecoveryJob.id).where(
            CallRecoveryJob.status == "queued", CallRecoveryJob.scheduled_at <= now
        ).order_by(CallRecoveryJob.scheduled_at).limit(limit)).all())
    for job_id in job_ids:
        await _dispatch_one(job_id)


async def _dispatch_one(job_id: int) -> None:
    from livekit import api

    livekit_url = os.getenv("LIVEKIT_URL", "")
    api_key = os.getenv("LIVEKIT_API_KEY", "")
    api_secret = os.getenv("LIVEKIT_API_SECRET", "")
    agent_name = os.getenv("LIVEKIT_AGENT_NAME", "voxora-employee")
    with SessionLocal() as db:
        claim = db.execute(update(CallRecoveryJob).where(
            CallRecoveryJob.id == job_id, CallRecoveryJob.status == "queued"
        ).values(status="dispatching", attempts=CallRecoveryJob.attempts + 1, updated_at=utc_now()))
        if claim.rowcount != 1:
            db.rollback()
            return
        job = db.get(CallRecoveryJob, job_id)
        policy = db.get(CallRecoveryPolicy, job.tenant_id)
        consent = db.scalar(select(CallRecoveryConsent).where(
            CallRecoveryConsent.tenant_id == job.tenant_id, CallRecoveryConsent.phone == job.phone
        ))
        employee = db.scalar(select(Employee).where(
            Employee.id == job.employee_id, Employee.tenant_id == job.tenant_id, Employee.is_active.is_(True)
        ))
        if not isinstance(job.phone, str) or not E164.fullmatch(job.phone):
            job.status = "blocked"
            job.reason = "invalid_or_missing_e164_phone"
            job.updated_at = utc_now()
            db.commit()
            return
        if not (livekit_url and api_key and api_secret and policy and policy.enabled and
                policy.sip_trunk_id and policy.outbound_caller_id and consent and
                consent.callback_consent and not consent.do_not_call and employee and
                _business_open(policy, utc_now())):
            job.status = "blocked"
            job.reason = "configuration_or_permission_changed_before_dial"
            job.updated_at = utc_now()
            db.commit()
            return
        job.room_name = f"voxora-recovery-{uuid4().hex}"
        job.started_at = utc_now()
        job.updated_at = utc_now()
        tenant_id, employee_id, phone = job.tenant_id, job.employee_id, job.phone
        trunk_id, caller_id, room_name = policy.sip_trunk_id, policy.outbound_caller_id, job.room_name
        call_id = job.call_id
        customer_name = db.scalar(select(CallRecord.customer_name).where(
            CallRecord.tenant_id == tenant_id, CallRecord.call_id == call_id
        ))
        db.commit()

    phase = "room"
    try:
        async with api.LiveKitAPI(livekit_url, api_key, api_secret) as lk:
            metadata = json.dumps({
                "employee_id": employee_id, "tenant_id": tenant_id,
                "direction": "outbound_recovery", "call_id": call_id,
                "customer_name": customer_name, "customer_phone": phone,
            }, separators=(",", ":"))
            await dispatch_sip_participant(
                livekit_api=lk,
                agent_name=agent_name,
                room_name=room_name,
                metadata=metadata,
                trunk_id=trunk_id,
                caller_id=caller_id,
                destination=phone,
                participant_identity=f"recovery-customer-{job_id}",
            )
            # Treat an error during API-client cleanup as post-SIP and ambiguous too.
            phase = "sip"
    except LiveKitSIPDispatchError as exc:
        phase = exc.phase
        with SessionLocal() as db:
            job = db.get(CallRecoveryJob, job_id)
            if job and job.status == "dispatching":
                if phase == "sip":
                    # A SIP timeout may follow provider acceptance; never redial automatically.
                    job.status = "outcome_unknown"
                    job.reason = "livekit_dial_result_unknown"
                elif job.attempts < 3:
                    job.status = "queued"
                    job.reason = "livekit_pre_dial_retry"
                    job.scheduled_at = utc_now() + timedelta(seconds=10 * job.attempts)
                else:
                    job.status = "failed"
                    job.reason = "livekit_pre_dial_retries_exhausted"
                job.updated_at = utc_now()
                db.commit()
        logger.warning("missed_call_callback_dispatch_uncertain job_id=%d", job_id)
        return
    except Exception:
        with SessionLocal() as db:
            job = db.get(CallRecoveryJob, job_id)
            if job and job.status == "dispatching":
                if phase == "sip":
                    # The SIP API may have accepted the call before the client observed an error.
                    # Do not retry automatically: a second attempt could call the customer twice.
                    job.status = "outcome_unknown"
                    job.reason = "livekit_dial_result_unknown"
                elif job.attempts < 3:
                    job.status = "queued"
                    job.reason = "livekit_pre_dial_retry"
                    job.scheduled_at = utc_now() + timedelta(seconds=10 * job.attempts)
                else:
                    job.status = "failed"
                    job.reason = "livekit_pre_dial_retries_exhausted"
                job.updated_at = utc_now()
                db.commit()
        logger.warning("missed_call_callback_dispatch_uncertain job_id=%d", job_id)
        return
    with SessionLocal() as db:
        job = db.get(CallRecoveryJob, job_id)
        if job and job.status == "dispatching":
            job.status = "dialing"
            job.reason = None
            job.updated_at = utc_now()
            db.commit()


async def callback_dispatch_loop() -> None:
    while True:
        try:
            await dispatch_due_callbacks()
        except Exception:
            logger.warning("missed_call_callback_poll_failed")
        await asyncio.sleep(2)
