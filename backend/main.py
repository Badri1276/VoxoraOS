
import os
from contextlib import asynccontextmanager

import httpx
from sarvamai import SarvamAI
from pydantic import BaseModel
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form,HTTPException, UploadFile, Response
from database import create_database
from employee_routes import router as employee_router
import models  # Register SQLAlchemy models before create_all runs.

# Load environment variables from .env
load_dotenv()

GNANI_API_KEY = os.getenv("GNANI_API_KEY")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
SARVAM_MODEL = "sarvam-105b-conversations"
PRISMA_MODEL = os.getenv("PRISMA_MODEL", "prisma-v3.0")

@asynccontextmanager
async def lifespan(_app):
    create_database()
    yield


app = FastAPI(title="VoxoraOS API", lifespan=lifespan)
app.include_router(employee_router)


@app.get("/")
def home():
    return {
        "message": "VoxoraOS backend is running!"
    }


@app.post("/api/voice/transcribe")
async def transcribe_audio(audio: UploadFile = File(...)):

    if not GNANI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gnani API key is missing. Check your .env file."
        )

    audio_bytes = await audio.read()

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

conversation_store = {}

class SpeakRequest(BaseModel):
    text: str

@app.post("/api/voice/speak")
async def generate_speech(speak_request: SpeakRequest):
    if not GNANI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gnani API key is missing."
        )

    payload = {
        "text": speak_request.text,
        "model": "timbre-v3.0",
        "audio_config": {
            "sample_rate": 48000,
            "num_channels": 1,
            "sample_width": 2,
            "encoding": "linear_pcm",
            "container": "wav"
        },
        "voice": "Shivani",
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
async def voice_echo(audio: UploadFile = File(...)):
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

            tts_response = await client.post(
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
def agent_respond(request: AgentRequest):

    if not SARVAM_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Sarvam API key is missing."
        )

    conversation_id = request.conversation_id

    # Create a new conversation if it doesn't exist
    if conversation_id not in conversation_store:
        conversation_store[conversation_id] = [
            {
                "role": "system",
                "content": (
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
            }
        ]

    messages = conversation_store[conversation_id]

    # Add the latest customer message
    messages.append({
        "role": "user",
        "content": request.message
    })

    try:
        client = SarvamAI(
            api_subscription_key=SARVAM_API_KEY
        )

        response = client.chat.completions(
            model=SARVAM_MODEL,
            messages=messages,
            max_tokens=300
        )

        answer = response.choices[0].message.content

        # Save the AI response in conversation memory
        messages.append({
            "role": "assistant",
            "content": answer
        })

        return {
            "success": True,
            "conversation_id": conversation_id,
            "ai_response": answer,
            "conversation_turns": (len(messages) - 1) // 2
        }

    except Exception as error:
        # Remove the latest customer message if the API call fails
        messages.pop()

        raise HTTPException(
            status_code=502,
            detail=f"Sarvam error: {str(error)}"
        )



@app.post("/api/voice/conversation")
async def voice_conversation(
    conversation_id: str = Form(...),
    audio: UploadFile = File(...)
):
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
        async with httpx.AsyncClient(timeout=60.0) as http_client:

            stt_response = await http_client.post(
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

            transcript = stt_response.json().get("transcript", "").strip()

            if not transcript:
                raise HTTPException(
                    status_code=502,
                    detail="Prisma returned an empty transcript."
                )

            # 2. SARVAM: Generate an intelligent response
            if conversation_id not in conversation_store:
                conversation_store[conversation_id] = [
                    {
                        "role": "system",
                        "content": (
                            "You are VoxoraOS, a professional multilingual "
                            "real estate sales assistant in Hyderabad. "
                            "Understand Telugu-English mixed conversations. "
                            "Remember customer requirements. "
                            "Ask one relevant question at a time. "
                            "Keep responses short and natural for phone calls. "
                            "Never invent property availability or prices."
                        )
                    }
                ]

            messages = conversation_store[conversation_id]

            messages.append({
                "role": "user",
                "content": transcript
            })

            try:
                sarvam_client = SarvamAI(
                    api_subscription_key=SARVAM_API_KEY
                )

                sarvam_response = sarvam_client.chat.completions(
                    model=SARVAM_MODEL,
                    messages=messages,
                    max_tokens=200
                )

                ai_answer = (
                    sarvam_response.choices[0].message.content
                )

                if not ai_answer:
                    raise ValueError("Sarvam returned an empty response.")

                # 3. TIMBRE: Convert AI response into speech
                tts_payload = {
                    "text": ai_answer,
                    "model": "timbre-v2.5",
                    "voice": "Nalini",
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

                if not tts_response.content:
                    raise HTTPException(
                        status_code=502,
                        detail="Timbre returned empty audio."
                    )

                # Save both sides of the conversation
                messages.append({
                    "role": "assistant",
                    "content": ai_answer
                })

                return Response(
                    content=tts_response.content,
                    media_type="audio/wav",
                    headers={
                        "Content-Disposition":
                            'attachment; filename="voxoraos_reply.wav"'
                    }
                )

            except Exception:
                # Remove the user message if processing fails
                messages.pop()
                raise

    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Gnani connection error: {str(error)}"
        )
