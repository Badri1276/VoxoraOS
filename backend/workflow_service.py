"""Durable, retry-safe FastAPI to n8n webhook delivery."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
from datetime import datetime, timedelta
from urllib.parse import urlparse

import httpx
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import SessionLocal
from models import (
    CallRecoveryConsent,
    CallRecoveryPolicy,
    WorkflowEvent,
    WorkflowEventClaim,
    WorkflowSetting,
    utc_now,
)
from automation_schema import build_event, is_valid_e164_phone

logger = logging.getLogger(__name__)

TEMPLATES = (
    {"slug": "new-lead-follow-up", "name": "New Lead Follow-up", "description": "Notify your team or CRM when a lead is captured.", "event_type": "lead.created"},
    {"slug": "missed-call-recovery", "name": "Missed Call Recovery", "description": "Start a recovery workflow for calls that did not connect.", "event_type": "call.missed"},
    {"slug": "appointment-reminder", "name": "Appointment Reminders", "description": "Schedule reminders after a caller requests an appointment.", "event_type": "appointment.requested"},
    {"slug": "qualified-lead-crm-sync", "name": "CRM Synchronization", "description": "Sync lead and call state to a CRM.", "event_type": "lead.qualified"},
    {"slug": "customer-callback-notification", "name": "Callback Notifications", "description": "Notify your team when a customer explicitly asks for a callback.", "event_type": "callback.requested"},
    {"slug": "ai-lead-qualification", "name": "AI Lead Qualification", "description": "Score and route a newly captured lead with an AI step.", "event_type": "lead.qualification.requested"},
    {"slug": "automated-meeting-scheduling", "name": "Automated Meeting Scheduling", "description": "Find an available slot and create a meeting.", "event_type": "meeting.requested"},
    {"slug": "ai-deal-momentum", "name": "AI Deal Momentum", "description": "Detect stalled deals and create next-step tasks.", "event_type": "deal.momentum.requested"},
    {"slug": "crm-data-quality", "name": "CRM Data Quality", "description": "Validate required CRM fields and flag records for review.", "event_type": "crm.data_quality.requested"},
    {"slug": "company-enrichment-lead-scoring", "name": "Company Enrichment and Lead Scoring", "description": "Enrich a company and calculate a deterministic lead score.", "event_type": "lead.enrichment.requested"},
    {"slug": "ai-call-analysis-crm-enrichment", "name": "AI Call Analysis and CRM Enrichment", "description": "Summarize a call and write approved insights to the CRM.", "event_type": "call.analysis.requested"},
)
SLUG_TO_EVENT = {item["slug"]: item["event_type"] for item in TEMPLATES}
EVENT_TO_SLUG = {item["event_type"]: item["slug"] for item in TEMPLATES}
EVENT_TO_SLUG.update({"follow_up.due": "appointment-reminder", "follow_up.scheduled": "appointment-reminder"})
EVENT_TO_SLUG["call.failed"] = "missed-call-recovery"
SUPPORTED_EVENTS = set(EVENT_TO_SLUG) | {"call.completed"}
IDEMPOTENCY_TTL = timedelta(hours=24)
CALL_RECOVERY_EVENT_FIELD_KEYS = (
    "sms_consent", "callback_consent", "do_not_call", "recovery_enabled",
    "business_hours", "business_name", "sms_sender_number", "alert_email", "booking_url",
)


def build_call_event_data(
    db: Session,
    *,
    tenant_id: str,
    call_id: str,
    employee_id: int,
    status: str,
    phone: str | None,
    duration_seconds: int | None = None,
    lead_id: int | None = None,
    customer_name: str | None = None,
    extra_fields: dict | None = None,
    recovery_fields: dict | None = None,
) -> dict:
    """Build the canonical call event data, including tenant-scoped recovery policy.

    Callers that already built these fields can pass them through a second
    producer path to avoid repeating the tenant-scoped lookups. Otherwise a
    missing consent or policy remains explicitly fail-closed/unconfigured.
    """
    normalized_phone = phone.strip() if isinstance(phone, str) else phone
    if recovery_fields is None:
        consent = db.scalar(
            select(CallRecoveryConsent).where(
                CallRecoveryConsent.tenant_id == tenant_id,
                CallRecoveryConsent.phone == normalized_phone,
            )
        ) if normalized_phone else None
        policy = db.get(CallRecoveryPolicy, tenant_id)
        recovery_fields = {
            "sms_consent": bool(consent and consent.sms_consent and not consent.do_not_call),
            "callback_consent": bool(consent and consent.callback_consent and not consent.do_not_call),
            "do_not_call": bool(consent and consent.do_not_call),
            "recovery_enabled": bool(policy and policy.enabled),
            "business_hours": None if policy is None else {
                "timezone": policy.timezone,
                "weekdays": [int(day) for day in policy.weekdays.split(",") if day.strip()],
                "start_local": policy.start_local,
                "end_local": policy.end_local,
            },
            "business_name": policy.business_name if policy else None,
            "sms_sender_number": policy.sms_sender_number if policy else None,
            "alert_email": policy.alert_email if policy else None,
            "booking_url": policy.booking_url if policy else None,
        }
    elif any(key not in recovery_fields for key in CALL_RECOVERY_EVENT_FIELD_KEYS):
        raise ValueError("Prebuilt recovery fields are incomplete.")

    data = {
        **(extra_fields or {}),
        "tenant_id": tenant_id,
        "call_id": call_id,
        "employee_id": employee_id,
        "status": status,
        "duration_seconds": duration_seconds,
        "lead_id": lead_id,
        "customer_name": customer_name,
        "phone": normalized_phone,
        **{key: recovery_fields[key] for key in CALL_RECOVERY_EVENT_FIELD_KEYS},
    }
    return data


def claim_missed_call_event(db: Session, *, tenant_id: str, event_key: str) -> bool:
    """Atomically reserve one tenant/event key for 24 hours before notifications.

    The composite database constraint is the concurrency boundary. A duplicate insert
    loses the race and returns False; it can never proceed as the winning claim.
    """
    now = utc_now()
    db.execute(delete(WorkflowEventClaim).where(
        WorkflowEventClaim.claimed_at <= now - IDEMPOTENCY_TTL
    ))
    try:
        with db.begin_nested():
            db.add(WorkflowEventClaim(
                tenant_id=tenant_id,
                event_key=event_key,
                claimed_at=now,
            ))
            db.flush()
    except IntegrityError:
        # The unique (tenant_id, event_key) index means another request already won.
        # Commit expired-row cleanup while keeping the failed insert rolled back.
        db.commit()
        return False
    db.commit()
    return True


def queue_workflow_event(
    db: Session,
    *,
    event_key: str,
    event_type: str,
    data: dict,
) -> int | None:
    """Insert one event in the same transaction as its call/lead mutation."""
    if event_type not in SUPPORTED_EVENTS:
        return None
    if event_type == "call.missed":
        phone = data.get("phone")
        if not is_valid_e164_phone(phone):
            return None
        data = {**data, "phone": phone.strip()}
    tenant_id = str(data.get("tenant_id", "default"))
    scoped_key = f"{tenant_id}:{event_key}"
    slug = EVENT_TO_SLUG.get(event_type)
    event = db.scalar(select(WorkflowEvent).where(WorkflowEvent.event_key == scoped_key))
    if event is not None:
        if event.status not in {"delivered", "received"}:
            try:
                envelope = json.loads(event.payload)
                merged = envelope.get("data", {})
                merged.update({key: value for key, value in data.items() if value is not None})
                envelope["data"] = merged
                event.payload = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
                event.updated_at = utc_now()
            except (TypeError, ValueError):
                pass
        return event.id
    setting = db.get(WorkflowSetting, slug) if slug else None
    enabled = setting.enabled if setting is not None else True
    event = WorkflowEvent(
        tenant_id=tenant_id,
        event_key=scoped_key,
        event_type=event_type,
        payload="{}",
        status="pending" if enabled else "disabled",
    )
    db.add(event)
    db.flush()
    event.payload = json.dumps(
        build_event(event_type=event_type, event_key=scoped_key, event_id=str(event.id),
                    tenant_id=tenant_id, data=data),
        ensure_ascii=False, separators=(",", ":"),
    )
    return event.id


def set_template_enabled(db: Session, slug: str, enabled: bool) -> bool:
    if slug not in {item["slug"] for item in TEMPLATES}:
        return False
    setting = db.get(WorkflowSetting, slug)
    if setting is None:
        setting = WorkflowSetting(slug=slug, enabled=enabled)
        db.add(setting)
    else:
        setting.enabled = enabled
        setting.updated_at = utc_now()
    db.commit()
    return True


async def dispatch_workflow_event(event_id: int) -> None:
    """Deliver with a stable idempotency key and short bounded retries."""
    webhook_url = os.getenv("N8N_WEBHOOK_URL", "").strip()
    secret = os.getenv("N8N_WEBHOOK_SECRET", "")
    with SessionLocal() as db:
        event = db.get(WorkflowEvent, event_id)
        if event is None or event.status in {"delivered", "disabled", "received"}:
            return
        slug = EVENT_TO_SLUG.get(event.event_type)
        setting = db.get(WorkflowSetting, slug) if slug else None
        if setting is not None and not setting.enabled:
            event.status = "disabled"
            event.updated_at = utc_now()
            db.commit()
            return
        if not webhook_url or not secret:
            event.status = "waiting_configuration"
            event.last_error = "Configure N8N_WEBHOOK_URL and N8N_WEBHOOK_SECRET."
            event.updated_at = utc_now()
            db.commit()
            return
        stale_before = utc_now() - timedelta(minutes=5)
        claim = db.execute(
            update(WorkflowEvent)
            .where(
                WorkflowEvent.id == event_id,
                or_(
                    WorkflowEvent.status.in_(("pending", "waiting_configuration")),
                    (WorkflowEvent.status == "dispatching") & (WorkflowEvent.updated_at < stale_before),
                ),
            )
            .values(status="dispatching", last_error=None, updated_at=utc_now())
        )
        if claim.rowcount != 1:
            db.rollback()
            return
        body = event.payload.encode("utf-8")
        signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        key = event.event_key
        db.commit()

    parsed_url = urlparse(webhook_url)
    local_http = parsed_url.scheme == "http" and parsed_url.hostname in {"localhost", "127.0.0.1", "::1"}
    safe_url = (parsed_url.scheme == "https" or local_http) and bool(parsed_url.hostname) and not parsed_url.username and not parsed_url.password
    if not safe_url:
        result_status, response_code, error = "failed", None, "Webhook URL must use HTTPS (HTTP is allowed only for localhost)."
    else:
        result_status, response_code, error = "failed", None, "Webhook delivery failed after retries."
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0), follow_redirects=False) as client:
            for attempt in range(3):
                with SessionLocal() as db:
                    event = db.get(WorkflowEvent, event_id)
                    if event is None:
                        return
                    event.attempts += 1
                    event.updated_at = utc_now()
                    db.commit()
                try:
                    response = await client.post(
                        webhook_url,
                        content=body,
                        headers={
                            "Content-Type": "application/json",
                            "X-Voxora-Signature": f"sha256={signature}",
                            "Idempotency-Key": key,
                        },
                    )
                    response_code = response.status_code
                    if 200 <= response.status_code < 300:
                        result_status, error = "delivered", None
                        break
                    error = f"Webhook returned HTTP {response.status_code}."
                except httpx.TimeoutException:
                    error = "Webhook request timed out."
                except httpx.RequestError:
                    error = "Webhook endpoint could not be reached."
                if attempt < 2:
                    await asyncio.sleep(0.25 * (2**attempt))

    with SessionLocal() as db:
        event = db.get(WorkflowEvent, event_id)
        if event is None:
            return
        event.status = result_status
        event.response_code = response_code
        event.last_error = error
        event.updated_at = utc_now()
        if result_status == "delivered":
            event.delivered_at = utc_now()
        db.commit()
    if result_status == "failed":
        logger.warning("workflow_webhook_delivery_failed event_id=%d", event_id)


async def dispatch_pending_workflow_events(limit: int = 20) -> None:
    """Retry durable pending items after process restart/configuration changes."""
    with SessionLocal() as db:
        configured = bool(os.getenv("N8N_WEBHOOK_URL") and os.getenv("N8N_WEBHOOK_SECRET"))
        conditions = [WorkflowEvent.status == "pending"]
        if configured:
            conditions.extend([
                WorkflowEvent.status == "waiting_configuration",
                (WorkflowEvent.status == "dispatching") & (WorkflowEvent.updated_at < utc_now() - timedelta(minutes=5)),
            ])
        pending = list(db.scalars(
            select(WorkflowEvent.id)
            .where(or_(*conditions))
            .order_by(WorkflowEvent.created_at)
            .limit(limit)
        ).all())
    for event_id in pending:
        await dispatch_workflow_event(event_id)

