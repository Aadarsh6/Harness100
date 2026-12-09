
import os

from dotenv import load_dotenv
from groq import Groq

from gateway.providers.groq_provider import GroqProvider

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

provider = GroqProvider(
    client=client,
    model=os.getenv("GROQ_MODEL")
)

response = provider.complete(
    messages=[
        {
            "role": "user",
            "content": "Explain TCP in one sentence."
        }
    ],
    tools=[]
)

print("Content:", response.content)
print("Finish reason:", response.finish_reason)
print("Tool calls:", response.tool_calls)
print("Response type:", type(response))
