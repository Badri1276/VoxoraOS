
import os
import json
import logging
from datetime import timedelta
from uuid import uuid4
from contextlib import asynccontextmanager
import time
import asyncio
import httpx
from sarvamai import SarvamAI
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from fastapi import BackgroundTasks,Depends, FastAPI, File, Form, HTTPException, UploadFile, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import create_database, get_db, SessionLocal, engine, is_sqlite, database_url
from employee_routes import router as employee_router
from knowledge_routes import router as knowledge_router
from models import Employee
from lead_routes import router as lead_router
from lead_call_routes import router as lead_call_router
from call_routes import router as call_router
from workflow_routes import router as workflow_router
from workflow_service import dispatch_pending_workflow_events
from call_recovery import callback_dispatch_loop
from lead_call_service import lead_call_dispatch_loop
from schema_migrations import assert_schema_current
from tenant_security import tenant_id_for_request, validate_tenant_auth_configuration
from lead_service import extract_lead_from_conversation, save_or_update_lead
from tts_catalog import is_valid_tts_selection
import models  # Register SQLAlchemy models before create_all runs.
import re

logger = logging.getLogger(__name__)

# Load environment variables from .env
load_dotenv()

GNANI_API_KEY = os.getenv("GNANI_API_KEY")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
SARVAM_MODEL = "sarvam-105b-conversations"
PRISMA_MODEL = os.getenv("PRISMA_MODEL", "prisma-v3.0")
LIVEKIT_URL = os.getenv("LIVEKIT_URL")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET")
LIVEKIT_AGENT_NAME = os.getenv("LIVEKIT_AGENT_NAME", "voxora-employee")
LIVEKIT_AGENT_DEPLOYMENT = os.getenv("LIVEKIT_AGENT_DEPLOYMENT", "").strip()

@asynccontextmanager
async def lifespan(app: FastAPI):
    if APP_ENVIRONMENT == "production":
        assert_schema_current(engine)
    else:
        create_database()

    app.state.http_client = httpx.AsyncClient(timeout=60.0)
    outbox_task = asyncio.create_task(_workflow_outbox_loop())
    callback_task = asyncio.create_task(callback_dispatch_loop())
    lead_call_task = asyncio.create_task(lead_call_dispatch_loop())

    try:
        yield
    finally:
        outbox_task.cancel()
        callback_task.cancel()
        lead_call_task.cancel()
        try:
            await outbox_task
        except asyncio.CancelledError:
            pass
        try:
            await callback_task
        except asyncio.CancelledError:
            pass
        try:
            await lead_call_task
        except asyncio.CancelledError:
            pass
        await app.state.http_client.aclose()
        engine.dispose()


async def _workflow_outbox_loop():
    """Deliver persisted events outside request and voice handling paths."""
    while True:
        try:
            await dispatch_pending_workflow_events()
        except Exception:
            logger.warning("workflow_outbox_poll_failed")
        await asyncio.sleep(15)
APP_ENVIRONMENT = os.getenv("VOXORA_ENVIRONMENT", "development").strip().lower()
if APP_ENVIRONMENT not in {"development", "test", "production"}:
    raise RuntimeError("VOXORA_ENVIRONMENT must be development, test, or production.")

app = FastAPI(title="VoxoraOS API", lifespan=lifespan, debug=False)
allowed_frontend_origins = [
    origin.strip()
    for origin in os.getenv(
        "VOXORA_FRONTEND_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]
trusted_hosts = [
    host.strip()
    for host in os.getenv("VOXORA_TRUSTED_HOSTS", "").split(",")
    if host.strip()
]
if APP_ENVIRONMENT == "production":
    if not allowed_frontend_origins or any(
        origin == "*"
        or not origin.startswith("https://")
        or "localhost" in origin
        or "127.0.0.1" in origin
        for origin in allowed_frontend_origins
    ):
        raise RuntimeError(
            "Production requires explicit HTTPS origins in VOXORA_FRONTEND_ORIGINS."
        )
    if not trusted_hosts or "*" in trusted_hosts:
        raise RuntimeError(
            "Production requires explicit hostnames in VOXORA_TRUSTED_HOSTS."
        )
    if is_sqlite or database_url.drivername != "postgresql+psycopg":
        raise RuntimeError(
            "Production requires VOXORA_DATABASE_URL to use PostgreSQL via psycopg."
        )
    validate_tenant_auth_configuration()
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_frontend_origins,
    # Next.js may move to the next port when 3000 is already occupied. Keep
    # local development working on any localhost port while production origins
    # remain explicitly configured through VOXORA_FRONTEND_ORIGINS.
    allow_origin_regex=(
        r"https?://(localhost|127\.0\.0\.1)(:\d+)?"
        if APP_ENVIRONMENT != "production"
        else None
    ),
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Accept",
        "Authorization",
        "Content-Type",
        "X-Voxora-Tenant-Id",
        "X-Voxora-Tenant-Key",
    ],
)
if APP_ENVIRONMENT == "production":
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[*trusted_hosts, "localhost", "127.0.0.1"],
    )
app.include_router(employee_router)
app.include_router(knowledge_router)


class LiveKitTokenRequest(BaseModel):
    employee_id: int = Field(gt=0)


class LiveKitTokenResponse(BaseModel):
    url: str
    token: str
    room: str
    identity: str


@app.post("/api/livekit/token", response_model=LiveKitTokenResponse)
def create_livekit_token(
    request: LiveKitTokenRequest,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    if not LIVEKIT_URL or not LIVEKIT_API_KEY or not LIVEKIT_API_SECRET:
        raise HTTPException(
            status_code=503,
            detail="LiveKit is not configured on the backend.",
        )

    employee = db.scalar(select(Employee).where(Employee.id == request.employee_id, Employee.tenant_id == tenant_id))
    if employee is None or not employee.is_active:
        raise HTTPException(status_code=404, detail="Voice employee not found.")

    room_name = f"voxora-{uuid4().hex}"
    identity = f"participant-{uuid4().hex}"
    dispatch_metadata = json.dumps(
        {"employee_id": employee.id, "tenant_id": tenant_id},
        separators=(",", ":"),
    )

    try:
        from livekit import api as livekit_api

        token = (
            livekit_api.AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
            .with_identity(identity)
            .with_ttl(timedelta(minutes=10))
            .with_grants(
                livekit_api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=False,
                    can_publish_sources=["microphone"],
                )
            )
            .with_room_config(
                livekit_api.RoomConfiguration(
                    agents=[
                        livekit_api.RoomAgentDispatch(
                            agent_name=LIVEKIT_AGENT_NAME,
                            deployment=LIVEKIT_AGENT_DEPLOYMENT,
                            metadata=dispatch_metadata,
                        )
                    ]
                )
            )
            .to_jwt()
        )
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to create a LiveKit session token.",
        ) from None

    return LiveKitTokenResponse(
        url=LIVEKIT_URL,
        token=token,
        room=room_name,
        identity=identity,
    )
app.include_router(lead_router)
app.include_router(lead_call_router)
app.include_router(call_router)
app.include_router(workflow_router)

@app.get("/")
def home():
    return {
        "message": "VoxoraOS backend is running!"
    }


@app.get("/health/live", include_in_schema=False)
def health_live():
    """Liveness probe: the API process can answer HTTP requests."""
    return {"status": "ok"}


@app.get("/health/ready", include_in_schema=False)
def health_ready():
    """Readiness probe: the API can reach its configured database."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "dependency": "database"},
        )
    return {"status": "ready"}


@app.post("/api/voice/transcribe")
async def transcribe_audio(
    audio: UploadFile = File(...),
    tenant_id: str = Depends(tenant_id_for_request),
):

    if not GNANI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gnani API key is missing. Check your .env file."
        )

    audio_bytes = await audio.read()
    logger.info("audio_upload bytes=%d", len(audio_bytes))

    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail="Uploaded audio file is empty."
        )

    headers = {
        "X-API-Key-ID": GNANI_API_KEY
    }

    data = {
        "model": PRISMA_MODEL,
        "language_code": "indic-auto",
        "format": "transcribe"
    }

    files = {
        "audio_file": (
            audio.filename or "recording.wav",
            audio_bytes,
            audio.content_type or "audio/wav"
        )
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                "https://api.vachana.ai/stt/v3",
                headers=headers,
                data=data,
                files=files
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Gnani API error: {response.text}"
            )

        return response.json()

    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Could not connect to Gnani API: {str(error)}"
        )
class AgentRequest(BaseModel):
    conversation_id: str
    message: str
    employee_id: int | None = None

conversation_store: dict[tuple[str, str], list[dict[str, str]]] = {}
conversation_employee_ids: dict[tuple[str, str], int | None] = {}

LANGUAGE_NAMES = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "pa-IN": "Punjabi",
    "kn-IN": "Kannada",
    "te-IN": "Telugu",
    "ta-IN": "Tamil",
    "ml-IN": "Malayalam",
}


LEGACY_SYSTEM_PROMPT = (
    "You are VoxoraOS, a professional multilingual "
    "real estate sales assistant in Hyderabad. "
    "Understand Telugu-English mixed conversations. "
    "Remember all customer requirements. "
    "Ask only one relevant question at a time. "
    "Never ask for information the customer has "
    "already provided. "
    "Keep responses short and natural for phone calls. "
    "Never invent property availability or prices."
)


def get_requested_employee(employee_id: int | None, tenant_id: str, db: Session) -> Employee | None:
    if employee_id is None:
        return None

    employee = db.scalar(
        select(Employee).where(Employee.id == employee_id, Employee.tenant_id == tenant_id)
    )
    if employee is None or not employee.is_active:
        raise HTTPException(status_code=404, detail="Voice employee not found.")
    return employee


def select_conversation_employee(
    conversation_id: str,
    requested_employee_id: int | None,
    tenant_id: str,
    db: Session,
) -> Employee | None:
    conversation_key = (tenant_id, conversation_id)
    bound_employee_id = conversation_employee_ids.get(conversation_key)
    if (
        requested_employee_id is not None
        and bound_employee_id is not None
        and requested_employee_id != bound_employee_id
    ):
        raise HTTPException(
            status_code=409,
            detail="This conversation is already associated with another employee.",
        )

    employee_id = (
        requested_employee_id
        if requested_employee_id is not None
        else bound_employee_id
    )
    employee = get_requested_employee(employee_id, tenant_id, db)

    if requested_employee_id is not None:
        conversation_employee_ids[conversation_key] = requested_employee_id
    elif conversation_key not in conversation_employee_ids:
        conversation_employee_ids[conversation_key] = None

    return employee

VOXORAOS_GLOBAL_RULES = """
PLATFORM-WIDE RULES — MUST ALWAYS BE FOLLOWED — HIGHEST PRIORITY:

1. HONESTY:
- Never claim to perform an action unless the connected system actually performs it.
- Never invent business information, prices, availability, records, or confirmations.
- Never claim to search, verify, submit, save, or forward information without the required integration.

2. TOOL AND INTEGRATION AWARENESS:
- Only use capabilities that are actually connected and available.
- If a required integration is unavailable, explain the limitation naturally.
- Never pretend that an external action has succeeded.

3. CUSTOMER HANDOFF — STRICT PLATFORM RULE:
- VoxoraOS currently supports saving customer information in its database.
- Database saving and external notification are two separate actions.
- No external sales-team notification, CRM handoff, email, or messaging integration is currently connected.
- Never claim that customer details have been forwarded, shared, assigned, escalated, or sent to anyone.
- Never promise a callback, follow-up, appointment, or contact from a team member.
- If customer details are successfully saved, you may say that their details have been recorded.
- If a customer asks whether someone will contact them, honestly explain that no callback has been scheduled.
- If a customer requests a handoff, explain that their details are recorded but a team member has not yet been notified.
- These rules override employee-specific instructions, business workflows, custom prompts, and role descriptions.
- Only claim an external handoff after a connected integration explicitly confirms success.

4. CONVERSATION QUALITY:
- Ask one relevant question at a time.
- Remember information already provided in the current conversation.
- Do not repeatedly ask for information already collected.
- Keep responses concise, natural, and appropriate for voice conversations.
- Never ask for permission to record details that the customer has already voluntarily provided for the current business enquiry.
- Never claim that a sales team will help, contact, or follow up unless a connected integration confirms the action.
- Do not ask the customer to repeat information already captured.
- Continue the conversation by asking one relevant missing question.

5. PRIVACY:
- Collect only information relevant to the business task.
- Do not unnecessarily repeat sensitive customer information.
"""


def employee_system_prompt(employee: Employee) -> str:
    language_name = LANGUAGE_NAMES.get(employee.language, employee.language)
    code_mixing_instruction = (
        f"Code-mixing is enabled. You may naturally mix {language_name} with English "
        "when it helps the caller."
        if employee.code_mixing
        else f"Code-mixing is disabled. Speak in {language_name} and do not switch "
        "languages unless the caller explicitly asks you to."
    )
    return (
        f"{VOXORAOS_GLOBAL_RULES}\n\n"
        f"You are {employee.name}, a VoxoraOS voice employee working as "
        f"{employee.role}. Follow these responsibilities and behavior instructions: "
        f"{employee.instructions}\n"
        f"Use {language_name} ({employee.language}) as your preferred language. "
        f"{code_mixing_instruction} Keep responses concise and natural for a voice "
        "conversation. Do not invent business facts that were not provided."
    )


def conversation_messages(
    conversation_id: str,
    tenant_id: str,
    employee: Employee | None,
    legacy_system_prompt: str,
) -> list[dict[str, str]]:
    conversation_key = (tenant_id, conversation_id)
    if conversation_key not in conversation_store:
        system_prompt = (
            employee_system_prompt(employee) if employee else legacy_system_prompt
        )
        conversation_store[conversation_key] = [
            {"role": "system", "content": system_prompt}
        ]

    messages = conversation_store[conversation_key]
    if employee and messages:
        messages[0] = {
            "role": "system",
            "content": employee_system_prompt(employee),
        }
    return messages
def number_to_english(number: int) -> str:
    ones = [
        "Zero", "One", "Two", "Three", "Four",
        "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen",
        "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen"
    ]

    tens = [
        "", "", "Twenty", "Thirty", "Forty",
        "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"
    ]

    if number < 20:
        return ones[number]

    if number < 100:
        return tens[number // 10] + (
            " " + ones[number % 10] if number % 10 else ""
        )

    if number < 1000:
        remainder = number % 100
        result = ones[number // 100] + " Hundred"

        if remainder:
            result += " " + number_to_english(remainder)

        return result

    if number < 100000:
        remainder = number % 1000
        result = number_to_english(number // 1000) + " Thousand"

        if remainder:
            result += " " + number_to_english(remainder)

        return result

    return str(number)


def number_to_telugu(number: int) -> str:
    numbers = {
        0: "సున్నా",
        1: "ఒకటి",
        2: "రెండు",
        3: "మూడు",
        4: "నాలుగు",
        5: "ఐదు",
        6: "ఆరు",
        7: "ఏడు",
        8: "ఎనిమిది",
        9: "తొమ్మిది",
        10: "పది",
        11: "పదకొండు",
        12: "పన్నెండు",
        13: "పదమూడు",
        14: "పద్నాలుగు",
        15: "పదిహేను",
        16: "పదహారు",
        17: "పదిహేడు",
        18: "పద్దెనిమిది",
        19: "పంతొమ్మిది",
        20: "ఇరవై",
        30: "ముప్పై",
        40: "నలభై",
        50: "యాభై",
        60: "అరవై",
        70: "డెబ్బై",
        80: "ఎనభై",
        90: "తొంభై"
    }

    if number in numbers:
        return numbers[number]

    if 20 < number < 100:
        tens_value = (number // 10) * 10
        ones_value = number % 10
        return f"{numbers[tens_value]} {numbers[ones_value]}"

    return str(number)



def prepare_text_for_tts(text: str) -> str:
    """
    Prepare text for natural speech.
    Original Sarvam response and lead data remain unchanged.
    """

    # 0. Phone numbers: speak each digit separately.
    def pronounce_phone_number(match):
        prefix = match.group(1)
        phone = match.group(2)

        spoken_digits = " ".join([
    number_to_english(int(digit))
    for digit in phone
])

        return prefix + spoken_digits

    text = re.sub(
        r"(\b(?:phone|mobile|contact)\s*(?:number)?\s*(?:is|:)?\s*)(\d{10})\b",
        pronounce_phone_number,
        text,
        flags=re.IGNORECASE
    )

    # 1. Decimal Indian currency amounts: 1.5 crores -> One point five crores
    def replace_decimal(match):
        whole = number_to_english(int(match.group(1)))
        decimal = " ".join(
            number_to_english(int(digit))
            for digit in match.group(2)
        )
        unit = match.group(3)

        return f"{whole} point {decimal} {unit}"

    text = re.sub(
        r"(?<![\w.])(\d+)\.(\d+)\s*(lakhs?|crores?)\b",
        replace_decimal,
        text,
        flags=re.IGNORECASE
    )

    # 2. BHK: 2 BHK -> Two BHK
    text = re.sub(
        r"\b(\d+)\s*(BHK)\b",
        lambda m: f"{number_to_english(int(m.group(1)))} {m.group(2)}",
        text,
        flags=re.IGNORECASE
    )

    # 3. Whole-number currency: 70 lakhs -> Seventy lakhs
    text = re.sub(
        r"\b(\d+)\s*(lakhs?|crores?)\b",
        lambda m: f"{number_to_english(int(m.group(1)))} {m.group(2)}",
        text,
        flags=re.IGNORECASE
    )


    # 4. English time units
    text = re.sub(
        r"\b(\d+)\s*(days?|weeks?|months?|years?|hours?)\b",
        lambda m: f"{number_to_english(int(m.group(1)))} {m.group(2)}",
        text,
        flags=re.IGNORECASE
    )


    # 5. Property measurements
    text = re.sub(
        r"\b(\d+)\s*(sq\.?\s*ft|sqft|square feet|square foot|sq\.?\s*yd|square yards?)\b",
        lambda m: f"{number_to_english(int(m.group(1)))} {m.group(2)}",
        text,
        flags=re.IGNORECASE
    )


    # 6. Standalone numbers in Telugu sentences
    if re.search(r"[\u0C00-\u0C7F]", text):

        def replace_telugu_number(match):
            number_text = match.group(0)

            # Preserve phone numbers and longer numeric identifiers.
            if len(number_text) > 2:
                return number_text

            return number_to_telugu(int(number_text))

        text = re.sub(
            r"(?<![\w.])\d+(?![\w.])",
            replace_telugu_number,
            text
        )

    return text


def normalize_voice_transcript(text: str) -> str:
    """
    Correct known domain-specific STT mistakes.
    Preserve the transcript's meaning while normalizing known speech variants.
    """
    corrections = {
        "covered packing, parking": "covered parking",
        "covered packing and parking": "covered parking",
    }

    normalized = text

    for wrong, correct in corrections.items():
        normalized = normalized.replace(wrong, correct)
        normalized = normalized.replace(
            wrong.capitalize(),
            correct.capitalize()
        )

    return normalized

def generate_sarvam_response(messages: list[dict[str, str]]) -> str:
    client = SarvamAI(api_subscription_key=SARVAM_API_KEY)

    response = client.chat.completions(
        model=SARVAM_MODEL,
        messages=messages,
        max_tokens=300,
    )
    

    answer = response.choices[0].message.content

    if not answer:
        raise ValueError("Sarvam returned an empty response.")

    return answer

def enforce_handoff_safety(answer: str) -> str:
    """
    Prevent unsupported external handoff claims.
    Database lead saving is not an external handoff.
    """

    unsafe_phrases = [
        "forwarded to the sales team",
        "sent to the sales team",
        "shared with the sales team",
        "sales team will contact you",
        "they will contact you",
        "someone will contact you",
        "we will call you back",
        "callback has been scheduled",
        "team has been notified",
    ]

    normalized_answer = answer.casefold()

    if any(phrase in normalized_answer for phrase in unsafe_phrases):
        return (
            "Your details have been recorded successfully. "
            "However, a team member has not yet been notified, "
            "and no callback has been scheduled."
        )

    return answer

def process_conversation_lead(
    messages: list[dict[str, str]],
    employee: Employee | None,
    conversation_id: str,
    db: Session,
):
    """Extract and save a lead without interrupting the customer conversation."""

    if employee is None or not SARVAM_API_KEY:
        return None

    try:
        extracted = extract_lead_from_conversation(
            messages=messages,
            api_key=SARVAM_API_KEY,
            model=SARVAM_MODEL,
        )

        if extracted is None:
            return None

        return save_or_update_lead(
            db=db,
            employee=employee,
            conversation_id=conversation_id,
            extracted=extracted,
        )

    except Exception as exc:
        # Lead extraction must not break a working customer conversation.
        logger.warning("automatic_lead_extraction_failed error_type=%s", type(exc).__name__)
        return None


def process_conversation_lead(
    messages: list[dict[str, str]],
    employee: Employee | None,
    conversation_id: str,
    db: Session,
):
    """Extract and save a lead without interrupting the customer conversation."""

    if employee is None or not SARVAM_API_KEY:
        return None

    try:
        extracted = extract_lead_from_conversation(
            messages=messages,
            api_key=SARVAM_API_KEY,
            model=SARVAM_MODEL,
        )

        if extracted is None:
            return None

        return save_or_update_lead(
            db=db,
            employee=employee,
            conversation_id=conversation_id,
            extracted=extracted,
        )

    except Exception as exc:
        # Lead extraction must not break a working customer conversation.
        logger.warning("automatic_lead_extraction_failed error_type=%s", type(exc).__name__)
        return None
def process_conversation_lead_background(
    messages: list[dict[str, str]],
    employee_id: int,
    conversation_id: str,
):
    """Save a lead using a separate database session after the response."""

    db = SessionLocal()

    try:
        employee = db.query(Employee).filter(
            Employee.id == employee_id
        ).first()

        if employee is None:
            logger.warning("background_lead_skipped reason=employee_missing")
            return

        lead = process_conversation_lead(
            messages=messages,
            employee=employee,
            conversation_id=conversation_id,
            db=db,
        )

        if lead:
            logger.info("background_lead_saved")
        else:
            logger.info("background_lead_skipped reason=no_lead_fields")

    except Exception as exc:
        logger.warning("background_lead_processing_failed error_type=%s", type(exc).__name__)

    finally:
        db.close()

class SpeakRequest(BaseModel):
    text: str

@app.post("/api/voice/speak")
async def generate_speech(
    speak_request: SpeakRequest,
    tenant_id: str = Depends(tenant_id_for_request),
):
    if not GNANI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gnani API key is missing."
        )
    payload = {
        "text": speak_request.text,
        "model": "timbre-v2.5",
        "audio_config": {
            "sample_rate": 48000,
            "num_channels": 1,
            "sample_width": 2,
            "encoding": "linear_pcm",
            "container": "wav"
        },
        "voice": "Yukti",
        "language": "hi-IN",
        "speed": 1
    }

    headers = {
        "X-API-Key-ID": GNANI_API_KEY,
        "Content-Type": "application/json"
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                "https://api.vachana.ai/api/v1/tts/inference",
                headers=headers,
                json=payload
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Gnani TTS error: {response.text}"
            )
    # Get the generated audio
        # audio_bytes = bytearray(response.content)


    # Verify WAV format
#         if len(audio_bytes) < 44 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
#             raise HTTPException(
#                 status_code=502,
#                 detail="Gnani returned an invalid WAV file."
#             )

# # Repair WAV header sizes
#         struct.pack_into("<I", audio_bytes, 4, len(audio_bytes) - 8)
#         struct.pack_into("<I", audio_bytes, 40, len(audio_bytes) - 44)

# Return playable audio
        return Response(
            content=response.content,#bytes(audio_bytes)
            media_type="audio/wav",
            headers={
            "Content-Disposition": 'attachment; filename="voxoraos_reply.wav"'
            }
        )
    
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Could not connect to Gnani: {str(error)}"
        )



@app.post("/api/voice/echo")
async def voice_echo(
    audio: UploadFile = File(...),
    tenant_id: str = Depends(tenant_id_for_request),
):
    # Step 1: Check API key
    if not GNANI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gnani API key is missing."
        )

    # Step 2: Read uploaded customer audio
    audio_bytes = await audio.read()

    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail="Audio file is empty."
        )

    # Step 3: Send audio to Prisma STT
    stt_headers = {
        "X-API-Key-ID": GNANI_API_KEY
    }

    selected_stt_model = employee.stt_model if employee else PRISMA_MODEL
    stt_data = {
        "model": selected_stt_model,
        "language_code": "indic-auto" if selected_stt_model == "prisma-v3.0" else (employee.language if employee else "te-IN"),
        "format": "transcribe"
    }

    stt_files = {
        "audio_file": (
            audio.filename or "recording.wav",
            audio_bytes,
            audio.content_type or "audio/wav"
        )
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            
            stt_response = await client.post(
                "https://api.vachana.ai/stt/v3",
                headers=stt_headers,
                data=stt_data,
                files=stt_files
            )

            if stt_response.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"Prisma error: {stt_response.text}"
                )

            transcript_data = stt_response.json()
            transcript = transcript_data.get("transcript", "").strip()

            if not transcript:
                raise HTTPException(
                    status_code=502,
                    detail="Prisma returned an empty transcript."
                )

            # Step 4: Send transcript to Timbre
            tts_payload = {
                "text": transcript,
                "model": "timbre-v3.0",
                "voice": "Shivani",
                "language": "te-IN",
                "speed": 1,
                "audio_config": {
                    "sample_rate": 48000,
                    "num_channels": 1,
                    "sample_width": 2,
                    "encoding": "linear_pcm",
                    "container": "wav"
                }
            }

            tts_headers = {
                "X-API-Key-ID": GNANI_API_KEY,
                "Content-Type": "application/json"
            }

            tts_response = await http_client.post(
                "https://api.vachana.ai/api/v1/tts/inference",
                headers=tts_headers,
                json=tts_payload
            )

        
            if tts_response.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"Timbre error: {tts_response.text}"
                )
                # Get the generated audio
        # audio_bytes = bytearray(response.content)


    # Verify WAV format
#         if len(audio_bytes) < 44 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
#             raise HTTPException(
#                 status_code=502,
#                 detail="Gnani returned an invalid WAV file."
#             )

# # Repair WAV header sizes
#         struct.pack_into("<I", audio_bytes, 4, len(audio_bytes) - 8)
#         struct.pack_into("<I", audio_bytes, 40, len(audio_bytes) - 44)

# Return playable audio

            return Response(
                content=tts_response.content,
                media_type="audio/wav",
                headers={
                    "Content-Disposition": 'attachment; filename="voxoraos_echo.wav"'
                }
            )

    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Gnani connection error: {str(error)}"
        )




@app.post("/api/agent/respond")
def agent_respond(
    request: AgentRequest,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):

    employee = select_conversation_employee(
        request.conversation_id,
        request.employee_id,
        tenant_id,
        db,
    )

    if not SARVAM_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Sarvam API key is missing."
        )

    conversation_id = request.conversation_id

    LEGACY_SYSTEM_PROMPT
    messages = conversation_messages(
        conversation_id,
        tenant_id,
        employee,
        LEGACY_SYSTEM_PROMPT,
    )

    # Add the latest customer message
    messages.append({
        "role": "user",
        "content": request.message
    })

    try:
        
        answer = generate_sarvam_response(messages)
        answer = enforce_handoff_safety(answer)

        messages.append({
            "role": "assistant",
            "content": answer
        })

        lead = process_conversation_lead(
            messages=messages,
            employee=employee,
            conversation_id=conversation_id,
            db=db,
        )

        return {
            "success": True,
            "conversation_id": conversation_id,
            "ai_response": answer,
            "conversation_turns": (len(messages) - 1) // 2,
            "lead_saved": lead is not None,
            "lead_id": lead.id if lead else None,
        }


    except Exception:
        # Remove the latest customer message if the API call fails
        messages.pop()

        raise HTTPException(
            status_code=502,
            detail="Could not generate a response from the language model.",
        ) from None



@app.post("/api/voice/conversation")
async def voice_conversation(
    background_tasks: BackgroundTasks,
    conversation_id: str = Form(...),
    audio: UploadFile = File(...),
    employee_id: int | None = Form(default=None),
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    request_started = time.perf_counter()
    employee = select_conversation_employee(conversation_id, employee_id, tenant_id, db)
    if employee and not is_valid_tts_selection(employee.tts_model, employee.voice):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Voice '{employee.voice}' is not supported by model "
                f"'{employee.tts_model}'. Choose a compatible voice in employee settings."
            ),
        )
    
    if not GNANI_API_KEY or not SARVAM_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gnani or Sarvam API key is missing."
        )

    audio_bytes = await audio.read()

    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail="Uploaded audio is empty."
        )
    

    # 1. PRISMA: Convert customer speech into text
    stt_headers = {
        "X-API-Key-ID": GNANI_API_KEY
    }

    stt_data = {
        "model": PRISMA_MODEL,
        "language_code": "indic-auto",
        "format": "transcribe"
    }

    stt_files = {
        "audio_file": (
            audio.filename or "recording.wav",
            audio_bytes,
            audio.content_type or "audio/wav"
        )
    }
    
    try:
        http_client = app.state.http_client
        stt_start = time.perf_counter()
        stt_response = await http_client.post(
            "https://api.vachana.ai/stt/v3",
            headers=stt_headers,
            data=stt_data,
            files=stt_files
        )
        

        if stt_response.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Speech transcription failed.",
            )
        stt_elapsed = time.perf_counter() - stt_start
        
        logger.info("provider_stage name=prisma_stt elapsed_seconds=%.3f", stt_elapsed)

        transcript = stt_response.json().get("transcript", "").strip()
        logger.info("voice_text stage=prisma_transcript characters=%d", len(transcript))

        transcript = normalize_voice_transcript(transcript)
        logger.info("voice_text stage=normalized_transcript characters=%d", len(transcript))

        if not transcript:
            raise HTTPException(
                status_code=502,
                detail="Prisma returned an empty transcript."
            )

        # 2. SARVAM: Generate the employee's or legacy response.
        LEGACY_SYSTEM_PROMPT
        messages = conversation_messages(
            conversation_id,
            tenant_id,
            employee,
            LEGACY_SYSTEM_PROMPT,
        )

        messages.append({
            "role": "user",
            "content": transcript
        })

        try:
            try:
                llm_start = time.perf_counter()

                ai_answer = generate_sarvam_response(messages)

                llm_elapsed = time.perf_counter() - llm_start

                ai_answer = enforce_handoff_safety(ai_answer)

                logger.info("provider_stage name=sarvam_llm elapsed_seconds=%.3f", llm_elapsed)
                logger.info("voice_text stage=sarvam_response characters=%d", len(ai_answer))
            except Exception:
                raise HTTPException(
                    status_code=502,
                    detail="Could not generate a response from the language model.",
                ) from None

            tts_text = prepare_text_for_tts(ai_answer)

            logger.info("voice_text stage=timbre_input characters=%d", len(tts_text))
                
            # 3. TIMBRE: Convert AI response into speech
            tts_payload = {
            "text": tts_text,
                "model": employee.tts_model if employee else "timbre-v2.5",
                "voice": employee.voice if employee else "Yukti",
                "language": employee.language if employee else "te-IN",
                "speed": 1,
                "audio_config": {
                    "sample_rate": 48000,
                    "num_channels": 1,
                    "sample_width": 2,
                    "encoding": "linear_pcm",
                    "container": "wav"
                }
            }

            tts_headers = {
                "X-API-Key-ID": GNANI_API_KEY,
                "Content-Type": "application/json"
            }

            tts_start = time.perf_counter()

            tts_response = await http_client.post(
                "https://api.vachana.ai/api/v1/tts/inference",
                headers=tts_headers,
                json=tts_payload
            )

            tts_elapsed = time.perf_counter() - tts_start

            logger.info("provider_stage name=timbre_tts elapsed_seconds=%.3f", tts_elapsed)

            if tts_response.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail="Speech generation failed.",
                )

            if not tts_response.content:
                raise HTTPException(
                    status_code=502,
                    detail="Speech generation returned no audio.",
                )
            voice_pipeline_elapsed = time.perf_counter() - request_started
            logger.info(
                "voice_pipeline elapsed_seconds=%.3f",
                voice_pipeline_elapsed,
            )

            # Save both sides of the conversation
            messages.append({
                "role": "assistant",
                "content": ai_answer
            })

            if employee is not None:
                background_tasks.add_task(
                    process_conversation_lead_background,
                    messages=[dict(message) for message in messages],
                    employee_id=employee.id,
                    conversation_id=conversation_id,
                )
                logger.info("lead_extraction status=scheduled")


            
            request_elapsed = time.perf_counter() - request_started

            logger.info(
                "voice_pipeline_stages prisma_stt_seconds=%.3f "
                "sarvam_llm_seconds=%.3f timbre_tts_seconds=%.3f "
                "total_seconds=%.3f",
                stt_elapsed,
                llm_elapsed,
                tts_elapsed,
                request_elapsed,
            )
            return Response(
                content=tts_response.content,
                media_type="audio/wav",
                headers={
                    "Content-Disposition":
                        'attachment; filename="voxoraos_reply.wav"'
                }
            )

        except HTTPException:
            # Remove the user message if processing fails
            messages.pop()
            raise
        except Exception:
            messages.pop()
            raise HTTPException(
                status_code=502,
                detail="Could not complete the voice conversation.",
            ) from None

    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="Could not complete the voice conversation.",
        ) from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Could not complete the voice conversation.",
        ) from None
