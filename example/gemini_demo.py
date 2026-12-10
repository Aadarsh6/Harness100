
import os
import json
import httpx2

from dotenv import load_dotenv
from openai import OpenAI, DefaultHttpx2Client

from gateway.providers.openai_provider import (
    OpenAICompatibleProvider
)

from gateway.gateway import LLMGateway

load_dotenv()


client = OpenAI(
    api_key=os.getenv("GEMINI_API_KEY"),
    base_url=(
        "https://generativelanguage.googleapis.com/"
        "v1beta/openai/"
    ),
    max_retries=0,
    timeout=30.0,
    http_client=DefaultHttpx2Client(
        transport=httpx2.HTTPTransport(
            local_address="0.0.0.0"
        ),
        timeout=httpx2.Timeout(
            30.0,
            connect=5.0
        )
    )
)

provider = OpenAICompatibleProvider(
    client=client,
    model=os.getenv("GEMINI_MODEL")
)

gateway = LLMGateway(
    provider=provider,
    max_attempts=3
)

response = gateway.complete(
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
print("Usage:", response.usage)

print("\n----- Gateway Metrics -----")
print(json.dumps(gateway.get_metrics(), indent=4))
