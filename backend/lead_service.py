
"""Extract and persist leads from VoxoraOS conversations."""

import json
import logging

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from models import Employee, Lead
from sarvamai import SarvamAI

logger = logging.getLogger(__name__)


class ExtractedLead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    property_type: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=150)
    bhk: int | None = Field(default=None, gt=0, le=20)
    budget: str | None = Field(default=None, max_length=100)
    timeline: str | None = Field(default=None, max_length=100)
    requirements: str | None = Field(default=None, max_length=5000)
    intent: str | None = Field(default=None, max_length=80)
    conversation_summary: str | None = Field(default=None, max_length=1200)


def extract_lead_from_conversation(
    messages: list[dict[str, str]],
    api_key: str,
    model: str,
) -> ExtractedLead | None:
    """Extract only customer-provided details from conversation history."""

    customer_messages = [
        message["content"]
        for message in messages
        if message.get("role") == "user"
    ]

    if not customer_messages:
        return None

    extraction_prompt = """
You extract structured customer lead information for a business CRM.

Read the customer messages below and return ONLY one valid JSON object.
Do not include Markdown, explanations, or code fences.

Required JSON keys:
{
  "customer_name": null,
  "phone": null,
  "property_type": null,
  "location": null,
  "bhk": null,
  "budget": null,
  "timeline": null,
  "requirements": null,
  "intent": null,
  "conversation_summary": null
}

Rules:
- Extract only information explicitly provided by the customer.
- Do not infer or invent missing information.
- Use null when a field has not been provided.
- Keep phone numbers as strings.
- BHK must be an integer or null.
- Combine all known customer requirements into a concise string.
- Record customer intent only when explicit (for example, buying, renting, selling, callback, or appointment); otherwise use null.
- Provide a short conversation_summary using only facts stated in the conversation. Do not claim that an appointment, callback, notification, or external action was completed unless the transcript confirms it.
- Consider all customer messages, not just the latest one.
- Ignore details suggested only by the assistant.
- Preserve the customer's original meaning.

Customer messages:
""" + json.dumps(customer_messages, ensure_ascii=False) + "\n\nConversation turns for the summary only (do not use assistant suggestions as customer facts):\n" + json.dumps(messages, ensure_ascii=False)

    client = SarvamAI(api_subscription_key=api_key)

    response = client.chat.completions(
        model=model,
        messages=[
            {
                "role": "system",
                "content": "You are a precise JSON data extraction service. Never invent facts.",
            },
            {
                "role": "user",
                "content": extraction_prompt,
            },
        ],
        max_tokens=400,
    )

    content = response.choices[0].message.content

    if not content:
        return None

    content = content.strip()

    # Tolerate JSON returned inside Markdown code fences.
    if content.startswith("```"):
        content = content.split("\n", 1)[-1]
        content = content.rsplit("```", 1)[0].strip()

    try:
        extracted = ExtractedLead.model_validate_json(content)
    except ValidationError:
        logger.warning("Sarvam returned invalid lead extraction JSON.")
        return None

    return extracted


def save_or_update_lead(
    db: Session,
    employee: Employee,
    conversation_id: str,
    extracted: ExtractedLead,
) -> Lead | None:
    """Create one lead per employee/conversation or update its known fields."""

    lead_data = extracted.model_dump(exclude_none=True, exclude={"conversation_summary"})

    # Avoid creating empty records.
    if not lead_data:
        return None

    try:
        lead = db.scalar(
            select(Lead).where(
                Lead.employee_id == employee.id,
                Lead.conversation_id == conversation_id,
            )
        )

        if lead is None:
            lead = Lead(
                employee_id=employee.id,
                conversation_id=conversation_id,
                **lead_data,
            )
            db.add(lead)
        else:
            for field, value in lead_data.items():
                setattr(lead, field, value)

        db.commit()
        db.refresh(lead)
        return lead

    except SQLAlchemyError as exc:
        db.rollback()
        # SQLAlchemy exception messages may contain SQL parameters such as
        # customer contact fields. Log only the exception class.
        logger.warning("lead_save_failed error_type=%s", type(exc).__name__)
        return None
