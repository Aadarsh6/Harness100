import os
import time
import httpx

from dotenv import load_dotenv

load_dotenv()

key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL")

if not key or not model:
    raise ValueError("Missing Gemini API key or model")

url = (
    "https://generativelanguage.googleapis.com"
    "/v1beta/openai/chat/completions"
)

start = time.perf_counter()


def trace(event_name, info):
    elapsed = time.perf_counter() - start

    print(
        f"[{elapsed:.2f}s] {event_name}",
        flush=True
    )


print("Model:", model)
print("Sending request...", flush=True)

try:
    with httpx.Client(
        timeout=httpx.Timeout(15.0, connect=5.0)
    ) as client:

        response = client.request(
            "POST",
            url,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json"
            },
            json={
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": "Say hello."
                    }
                ]
            },
            extensions={"trace": trace}
        )

        print("Status:", response.status_code)
        print("Response:", response.text)

except httpx.RequestError as error:

    print("Error type:", type(error).__name__)
    print("Error:", str(error))

finally:

    print(
        "Total elapsed:",
        round(time.perf_counter() - start, 2),
        "seconds"
    )