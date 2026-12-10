
import os
import json
import httpx2
from dotenv import load_dotenv


from openai import OpenAI, DefaultHttpx2Client
from gateway.providers.openai_provider import (
    OpenAICompatibleProvider
)
from runtime.tools import ToolRegistry
from runtime.harness import Harness
from gateway.gateway import LLMGateway
from gateway.rate_limiter import (
    SlidingWindowRateLimiter, 
    estimate_request_tokens
    )
from gateway.base import BaseProvider
from gateway.errors import ProviderError
from gateway.failover import SessionFailoverProvider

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

class FaultyProvider(BaseProvider):

    def complete(self, messages, tools):

        print(
            "[FAULT INJECTION] Simulating HTTP 503"
        )

        raise ProviderError(
            code="http_503",
            retryable=True
        )


provider = OpenAICompatibleProvider(
    client=client,
    model=os.getenv("GEMINI_MODEL")
)

limiter = SlidingWindowRateLimiter(
    max_requests=2,
    max_tokens=6000,
    window_seconds=5
)

gateway = LLMGateway(
    provider=provider,
    max_attempts=3,
    rate_limiter=limiter,
    token_estimator=estimate_request_tokens,
    reconcile_usage=True
)

faulty_gateway = LLMGateway(
    provider=FaultyProvider(),
    max_attempts=3
)

failover = SessionFailoverProvider({
    "simulated_primary": faulty_gateway,
    "gemini": gateway
})


print("\n--- Gateway Configuration ---")

print("Max requests:", limiter.max_requests)
print("Max tokens:", limiter.max_tokens)
print("Window seconds:", limiter.window_seconds)
print("Reconciliation:", gateway.reconcile_usage)
print("Shared limiter:", gateway.rate_limiter is limiter)

harness = Harness(
    provider=failover,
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

print(
    "\nTokens accounted in local window:",
    limiter.tokens_in_window
)

print(
    "Active token reservations:",
    list(limiter.token_costs)
)

print("\n--- Gateway Metrics ---")

print(
    json.dumps(
        gateway.get_metrics(),
        indent=4
    )
)


print("\n--- Failover Metrics ---")

print(
    json.dumps(
        failover.get_metrics(),
        indent=4
    )
)

print("\n--- Primary Gateway Metrics ---")

print(
    json.dumps(
        faulty_gateway.get_metrics(),
        indent=4
    )
)

print("\n--- Backup Gateway Metrics ---")

print(
    json.dumps(
        gateway.get_metrics(),
        indent=4
    )
)

assert failover.active_provider == "gemini"

assert failover.fallback_count == 1

assert (
    faulty_gateway.get_metrics()["total_attempts"]
    == 3
)

assert (
    faulty_gateway.get_metrics()["failed_attempts"]
    == 3
)

print("\n[TEST] Live failover checks passed")