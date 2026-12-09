
import os
import json
from dotenv import load_dotenv
from groq import Groq

from runtime.tools import ToolRegistry
from runtime.harness import Harness
from gateway.providers.groq_provider import GroqProvider
from gateway.gateway import LLMGateway

load_dotenv()

client = Groq(
    api_key=os.getenv("GROQ_API_KEY"),
    max_retries=0,
    timeout=20.0
)


def get_order(order_id: str):
    return {
        "order_id": order_id,
        "product": "Keyboard",
        "tracking_id": "TR-582"
    }


def track_shipment(tracking_id: str):
    return {
        "tracking_id": tracking_id,
        "status": "In transit",
        "location": "Delhi"
    }


registry = ToolRegistry()

registry.register(
    function=get_order,
    description="Get order details using an order ID",
    parameters={
        "type": "object",
        "properties": {
            "order_id": {"type": "string"}
        },
        "required": ["order_id"]
    }
)

registry.register(
    function=track_shipment,
    description="Track a shipment using its tracking ID",
    parameters={
        "type": "object",
        "properties": {
            "tracking_id": {"type": "string"}
        },
        "required": ["tracking_id"]
    }
)


provider = GroqProvider(
    client=client,
    model=os.getenv("GROQ_MODEL")
)

gateway = LLMGateway(
    provider=provider,
    max_attempts=3
)

harness = Harness(
    provider=gateway,
    registry=registry,
    max_steps=10
)

def verify_order(output):

    expected = {
        "product": "Keyboard",
        "location": "Delhi"
    }

    try:
        actual = json.loads(output)
    except json.JSONDecodeError:
        return False

    return actual == expected


result = harness.run(
    task="Find the product and current shipment location of order 501.",
    instructions=(
        "You are an order tracking assistant. "
        "Use available tools and do not invent information. "
        "Return only a valid JSON object containing "
        "the keys product and location. "
        "Do not use Markdown or code fences."
    ),
    verifier=verify_order
)

print("\nFinal result:", result)

print("\n--- Gateway Metrics ---")

print(
    json.dumps(
        gateway.get_metrics(),
        indent=4
    )
)