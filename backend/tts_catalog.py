"""Model-specific Gnani Timbre voice catalog (Gnani docs, updated 2026-12-02)."""

TTS_VOICES = {
    "timbre-v2.5": {
        "English": ("Kaveri", "Trupti", "Devika", "Pranav", "Shlok", "Girish"),
        "Hindi": ("Nalini", "Bhavna", "Yashvi", "Urmila", "Jwala", "Chitra", "Ambuja", "Deepak", "Roopesh", "Vikrant", "Hemraj", "Jalaj", "Omkar"),
        "Hinglish": ("Poorvi",), "Tamil": ("Asmita", "Trisha", "Brinda", "Vedika", "Noopur"),
        "Telugu": ("Suhana", "Lehara", "Lavanya", "Yukti", "Varuni"), "Kannada": ("Saanvi", "Kavin"),
        "Malayalam": ("Reshma", "Riyaan"), "Marathi": ("Zahira", "Ishaan"),
        "Bengali": ("Kirra", "Dhruva"), "Gujarati": ("Falak", "Veera"), "Punjabi": ("Mehuli", "Zayan"),
    },
    "timbre-v3.0": {
        "All supported languages": ("Anitasingh", "Arko", "Avinash", "Chetana", "Devansh", "Harshad", "Kalpana", "Lakshmi", "Lakshmidevi", "Mahendra", "Manjunath", "Neelam", "Nitin", "Prakash", "Priyasharm", "Rahulmehta", "Rajeev", "Rajni", "Rakesh", "Rekha", "Riyaa", "Santosh", "Shivani", "Shruthi", "Shubham", "Sneha", "Sohini", "Sunaina", "Swathi", "Tarika", "Vasudha", "Vikramdasu", "Vinod", "Yashraj"),
    },
}

MODEL_LANGUAGE = {"timbre-v2.5": "en-IN", "timbre-v3.0": "All 10 supported languages"}
VOICE_LANGUAGE = {
    model: {voice: language for language, voices in groups.items() for voice in voices}
    for model, groups in TTS_VOICES.items()
}

def is_valid_tts_selection(model: str, voice: str) -> bool:
    """Return whether a voice is listed for the selected Gnani model."""
    return model in TTS_VOICES and voice in {
        voice_id for voices in TTS_VOICES[model].values() for voice_id in voices
    }

def tts_voice_options():
    return {
        "models": [
            {"id": model, "label": model.replace("timbre-", "Timbre "),
             "voices": [{"id": voice, "language": lang} for voice, lang in VOICE_LANGUAGE[model].items()]}
            for model in TTS_VOICES
        ]
    }

