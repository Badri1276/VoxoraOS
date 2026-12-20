"""HTTP routes for creating and listing persisted AI employees."""

import logging
import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sarvamai import AsyncSarvamAI

from database import get_db
from models import Employee
from schemas import EmployeeCreate, EmployeeUpdate,EmployeeListResponse, EmployeeRead
from tenant_security import tenant_id_for_request
from tts_catalog import TTS_VOICES, is_valid_tts_selection, tts_voice_options

router = APIRouter(prefix="/api/employees", tags=["employees"])
logger = logging.getLogger(__name__)


def validate_tts_selection(model: str, voice: str) -> None:
    if not is_valid_tts_selection(model, voice):
        raise HTTPException(
            status_code=422,
            detail=f"Voice '{voice}' is not supported by model '{model}'. Choose a voice listed for that model.",
        )


def validate_stt_model(model: str) -> None:
    if model not in {"prisma-v2.5", "prisma-v3.0"}:
        raise HTTPException(status_code=422, detail=f"Unsupported Gnani STT model '{model}'. Choose prisma-v2.5 or prisma-v3.0.")


def model_for_voice(voice: str) -> str:
    for model, groups in TTS_VOICES.items():
        if any(voice in voices for voices in groups.values()):
            return model
    raise HTTPException(status_code=422, detail="Voice is not available for a supported TTS model.")


@router.get("/tts-options")
def get_tts_options(tenant_id: str = Depends(tenant_id_for_request)):
    return tts_voice_options()


class EmployeeDraftRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    prompt: str = Field(min_length=10, max_length=4000)


class EmployeeDraftResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=80)
    role: str = Field(min_length=1, max_length=100)
    instructions: str = Field(min_length=1, max_length=5000)
    language: Literal[
        "en-IN", "hi-IN", "bn-IN", "mr-IN", "gu-IN",
        "pa-IN", "kn-IN", "te-IN", "ta-IN", "ml-IN",
    ]
    code_mixing: bool


@router.post("/draft", response_model=EmployeeDraftResponse)
async def draft_employee(
    draft_request: EmployeeDraftRequest,
    request: Request,
    tenant_id: str = Depends(tenant_id_for_request),
):
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI employee drafting is not configured.",
        )

    logger.info("employee_draft requested prompt_characters=%d", len(draft_request.prompt))
    client = AsyncSarvamAI(
        api_subscription_key=api_key,
        httpx_client=request.app.state.http_client,
    )
    try:
        response = await client.chat.completions(
            model="sarvam-105b-conversations",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Create a practical voice employee configuration from the "
                        "business description. Return only a JSON object with keys "
                        "name, role, instructions, language, and code_mixing. "
                        "Set name to null unless the user provided a name. Write "
                        "concise, actionable voice instructions grounded only in "
                        "the user's description; do not invent products, prices, "
                        "policies, or capabilities. Choose language from en-IN, "
                        "hi-IN, bn-IN, mr-IN, gu-IN, pa-IN, kn-IN, te-IN, ta-IN, "
                        "ml-IN. Use en-IN if no language is specified. Set "
                        "code_mixing true only when requested or clearly implied."
                    ),
                },
                {"role": "user", "content": draft_request.prompt},
            ],
            temperature=0.2,
            max_tokens=500,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        if not content:
            raise ValueError("Sarvam returned an empty employee draft.")
        employee_draft = EmployeeDraftResponse.model_validate_json(content)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("employee_draft failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not draft employee settings. Please try again or fill them in manually.",
        ) from None

    logger.info(
        "employee_draft completed role_characters=%d instruction_characters=%d",
        len(employee_draft.role),
        len(employee_draft.instructions),
    )
    return employee_draft


@router.post(
    "", response_model=EmployeeRead, status_code=status.HTTP_201_CREATED
)
def create_employee(employee_data: EmployeeCreate, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    data = employee_data.model_dump()
    data["tts_model"] = data["tts_model"] or model_for_voice(data["voice"])
    validate_tts_selection(data["tts_model"], data["voice"])
    validate_stt_model(data["stt_model"])
    employee = Employee(tenant_id=tenant_id, **data)
    try:
        db.add(employee)
        db.commit()
        db.refresh(employee)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save employee.",
        ) from None

    return employee


@router.get("", response_model=EmployeeListResponse)
def list_employees(tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    try:
        employees = db.scalars(
            select(Employee).order_by(
                Employee.created_at.desc(), Employee.id.desc()
            ).where(Employee.is_active.is_(True), Employee.tenant_id == tenant_id)
        ).all()
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve employees.",
        ) from None

    return {"employees": employees}


@router.patch("/{employee_id}", response_model=EmployeeRead)
def update_employee(
    employee_id: int,
    employee_data: EmployeeUpdate,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    employee = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.tenant_id == tenant_id))

    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    if not employee.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    update_data = employee_data.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields provided for update.",
        )

    validate_tts_selection(update_data.get("tts_model", employee.tts_model), update_data.get("voice", employee.voice))
    validate_stt_model(update_data.get("stt_model", employee.stt_model))

    for field, value in update_data.items():
        setattr(employee, field, value)

    try:
        db.commit()
        db.refresh(employee)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update employee.",
        ) from None

    return employee


@router.delete("/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_employee(employee_id: int, tenant_id: str = Depends(tenant_id_for_request), db: Session = Depends(get_db)):
    """Remove an employee from active use while retaining historical records."""
    employee = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.tenant_id == tenant_id))
    if employee is None or not employee.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    employee.is_active = False
    employee.knowledge_sources.clear()
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to delete employee.",
        ) from None
