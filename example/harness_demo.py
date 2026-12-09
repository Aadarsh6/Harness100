
import os
from dotenv import load_dotenv
from groq import Groq

from runtime.tools import ToolRegistry
from runtime.harness import Harness

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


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


harness = Harness(
    client=client,
    model=os.getenv("GROQ_MODEL"),
    registry=registry,
    max_steps=10
)

result = harness.run(
    task="Find the product and current shipment location of order 501.",
    instructions=(
        "You are an order tracking assistant. "
        "Use available tools and do not invent information."
    )
)

print("\nFinal result:", result)
