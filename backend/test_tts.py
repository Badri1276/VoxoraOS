
import os
import httpx
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("GNANI_API_KEY")

url = "https://api.vachana.ai/api/v1/tts/inference"

payload = {
    "text": "నమస్కారం సర్. మీరు హైదరాబాద్‌లో ఫ్లాట్ కోసం చూస్తున్నారా?",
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

headers = {
    "X-API-Key-ID": api_key,
    "Content-Type": "application/json"
}

response = httpx.post(url, json=payload, headers=headers, timeout=60)

print("Status:", response.status_code)
print("Content type:", response.headers.get("content-type"))
print("Audio size:", len(response.content), "bytes")
print("First 12 bytes:", response.content[:12])

response.raise_for_status()

if response.content[:4] != b"RIFF" or response.content[8:12] != b"WAVE":
    print("The response does not have a valid WAV header.")
else:
    output_path = Path("timbre_test.wav")
    output_path.write_bytes(response.content)
    print("WAV saved successfully:", output_path.resolve())

import struct

audio_data = bytearray(Path("timbre_test.wav").read_bytes())

# Correct the RIFF file-size field
struct.pack_into("<I", audio_data, 4, len(audio_data) - 8)

# Correct the PCM data-size field
struct.pack_into("<I", audio_data, 40, len(audio_data) - 44)

fixed_path = Path("timbre_test_fixed.wav")
fixed_path.write_bytes(audio_data)

print("Fixed WAV saved:", fixed_path.resolve())
print("Corrected header:", bytes(audio_data[:12]))