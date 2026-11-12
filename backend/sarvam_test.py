
import os
from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv()

api_key = os.getenv("SARVAM_API_KEY")

if not api_key:
    raise ValueError("SARVAM_API_KEY is missing from .env")

client = SarvamAI(
    api_subscription_key=api_key
)

response = client.chat.completions(
    model="sarvam-105b-conversations",
    messages=[
        {
            "role": "user",
            "content": (
                "A customer wants a 2 BHK flat in Gachibowli, "
                "Hyderabad, with a budget of 80 lakhs. "
                "Ask one useful follow-up question in Telugu."
            )
        }
    ],
    max_tokens=300
)

print("Sarvam AI response:")
print(response.choices[0].message.content)
