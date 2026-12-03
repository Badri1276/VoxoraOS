"""Post-session call persistence and non-blocking business event creation."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from sqlalchemy import select

from automation_schema import is_valid_e164_phone
from database import SessionLocal
from lead_service import extract_lead_from_conversation, save_or_update_lead
from models import CallRecord, Employee, Lead, utc_now
from workflow_service import CALL_RECOVERY_EVENT_FIELD_KEYS, build_call_event_data, queue_workflow_event
from call_recovery import schedule_missed_call_recovery

logger = logging.getLogger(__name__)

_CALLBACK = re.compile(r"\b(call me back|callback|call back|phone me|ring me)\b", re.I)
_APPOINTMENT = re.compile(r"\b(appointment|schedule a visit|book a visit|meet(?:ing)? with)\b", re.I)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def summarize_turns(messages: list[dict[str, str]]) -> str | None:
    """Create a grounded extractive synopsis; never add facts absent from turns."""
    user_turns = [m.get("content", "").strip() for m in messages if m.get("role") == "user" and m.get("content", "").strip()]
    assistant_turns = [m.get("content", "").strip() for m in messages if m.get("role") == "assistant" and m.get("content", "").strip()]
    if not user_turns:
        return None
    caller = " ".join(user_turns)[:650]
    response = " ".join(assistant_turns[-2:])[:400]
    return f"Caller: {caller}" + (f" Employee response: {response}" if response else "")


def start_call_record(call_id: str, employee_id: int, started_at: datetime | None = None) -> None:
    with SessionLocal() as db:
        employee = db.get(Employee, employee_id)
        if employee is None:
            return
        call = db.scalar(select(CallRecord).where(CallRecord.call_id == call_id))
        if call is None:
            db.add(CallRecord(call_id=call_id, employee_id=employee_id, started_at=started_at or utc_now(), status="in_progress"))
            db.commit()


def finalize_call_record(
    *,
    call_id: str,
    employee_id: int,
    started_at: datetime,
    status: str,
    messages: list[dict[str, str]],
    error_occurred: bool = False,
    recovery_fields: dict | None = None,
) -> int | None:
    """Persist session output and related lead in one post-call task."""
    allowed = {"completed", "interrupted", "failed", "missed", "incomplete"}
    if status not in allowed:
        status = "failed" if error_occurred else "incomplete"
    clean_messages = [
        {"role": message.get("role", ""), "content": message.get("content", "")}
        for message in messages
        if message.get("role") in {"user", "assistant"} and isinstance(message.get("content"), str)
    ]
    transcript = json.dumps(clean_messages, ensure_ascii=False, separators=(",", ":")) if clean_messages else None
    user_text = " ".join(item["content"] for item in clean_messages if item["role"] == "user")

    with SessionLocal() as db:
        employee = db.get(Employee, employee_id)
        if employee is None:
            logger.warning("call_persistence_skipped reason=employee_missing")
            return None
        call = db.scalar(select(CallRecord).where(CallRecord.call_id == call_id))
        if call is None:
            call = CallRecord(
                tenant_id=employee.tenant_id,
                call_id=call_id,
                employee_id=employee_id,
                started_at=started_at,
            )
            db.add(call)
            db.flush()
        elif call.employee_id != employee_id or call.tenant_id != employee.tenant_id:
            logger.warning("call_persistence_skipped reason=call_scope_mismatch")
            return None
        ended_at = utc_now()
        call.ended_at = ended_at
        call.duration_seconds = max(0, int((ended_at - _as_utc(started_at)).total_seconds()))
        call.status = status
        call.transcript = transcript
        call.summary = summarize_turns(clean_messages)
        call.outcome = "callback_requested" if _CALLBACK.search(user_text) else "appointment_requested" if _APPOINTMENT.search(user_text) else status

        lead = None
        if user_text:
            try:
                import os
                api_key = os.getenv("SARVAM_API_KEY")
                if api_key:
                    extracted = extract_lead_from_conversation(clean_messages, api_key, os.getenv("SARVAM_MODEL", "sarvam-105b-conversations"))
                    if extracted is not None:
                        if extracted.conversation_summary and extracted.conversation_summary.strip():
                            call.summary = extracted.conversation_summary.strip()
                        lead = save_or_update_lead(db, employee, call_id, extracted)
            except Exception as exc:
                # A provider failure never changes the call outcome or transcript.
                logger.warning(
                    "post_call_lead_extraction_failed error_type=%s",
                    type(exc).__name__,
                )
        if lead is not None:
            call.lead_id = lead.id
            call.customer_name = lead.customer_name
            call.customer_phone = lead.phone
            call.requirements = lead.requirements
            queue_workflow_event(
                db,
                event_key=f"lead-created:{lead.id}",
                event_type="lead.created",
                data={"tenant_id": lead.tenant_id, "lead_id": lead.id, "employee_id": lead.employee_id, "customer_name": lead.customer_name, "phone": lead.phone, "property_type": lead.property_type, "bhk": lead.bhk, "location": lead.location, "budget": lead.budget, "timeline": lead.timeline, "requirements": lead.requirements, "intent": lead.intent, "priority": lead.priority},
            )

        # Resolve the linked lead within the call's tenant before copying any
        # additional business details into workflow payloads.
        associated_lead = None
        if call.lead_id is not None:
            associated_lead = db.scalar(
                select(Lead).where(
                    Lead.id == call.lead_id,
                    Lead.tenant_id == call.tenant_id,
                )
            )
        customer_name = call.customer_name or (associated_lead.customer_name if associated_lead else None)
        customer_phone = call.customer_phone or (associated_lead.phone if associated_lead else None)
        lead_details = {
            "email": associated_lead.email if associated_lead else None,
            "intent": associated_lead.intent if associated_lead else None,
            "requirements": call.requirements or (associated_lead.requirements if associated_lead else None),
            "property_type": associated_lead.property_type if associated_lead else None,
            "bhk": associated_lead.bhk if associated_lead else None,
            "location": associated_lead.location if associated_lead else None,
            "budget": associated_lead.budget if associated_lead else None,
            "timeline": associated_lead.timeline if associated_lead else None,
        }

        call_event_type = "call.missed" if status == "missed" else "call.failed" if status in {"failed", "interrupted", "incomplete"} else "call.completed"
        missed_phone_valid = status != "missed" or is_valid_e164_phone(customer_phone)
        call_event_data = build_call_event_data(
            db,
            tenant_id=call.tenant_id,
            call_id=call_id,
            employee_id=employee_id,
            status=status,
            phone=customer_phone,
            duration_seconds=call.duration_seconds,
            lead_id=call.lead_id,
            customer_name=customer_name,
            extra_fields=lead_details,
            recovery_fields=recovery_fields,
        )
        recovery_permissions = {
            key: call_event_data[key]
            for key in CALL_RECOVERY_EVENT_FIELD_KEYS
        }
        if missed_phone_valid:
            queue_workflow_event(
                db,
                event_key=f"call:{call_id}:{call_event_type}",
                event_type=call_event_type,
                data=call_event_data,
            )
        if status == "missed" and missed_phone_valid:
            schedule_missed_call_recovery(
                db, tenant_id=call.tenant_id,
                event_key=f"{call.tenant_id}:call:{call_id}:call.missed",
                call_id=call_id, employee_id=employee_id, phone=customer_phone,
            )
        if call.outcome == "callback_requested" and missed_phone_valid:
            queue_workflow_event(db, event_key=f"call:{call_id}:callback", event_type="callback.requested", data={"tenant_id": call.tenant_id, "call_id": call_id, "employee_id": employee_id, "lead_id": call.lead_id, "customer_name": customer_name, "phone": customer_phone, **lead_details, **recovery_permissions})
        if call.outcome == "appointment_requested" and missed_phone_valid:
            # Appointment dates/times are intentionally omitted: this data
            # model does not persist a confirmed requested slot.
            queue_workflow_event(db, event_key=f"call:{call_id}:appointment", event_type="appointment.requested", data={"tenant_id": call.tenant_id, "call_id": call_id, "employee_id": employee_id, "lead_id": call.lead_id, "customer_name": customer_name, "phone": customer_phone, **lead_details})
        db.commit()
        call_record_id = call.id

    # The FastAPI outbox loop delivers these events after this transaction.
    # No webhook or provider network call runs in the LiveKit session path.
    logger.info("call_persisted status=%s turns=%d", status, len(clean_messages))
    return call_record_id
