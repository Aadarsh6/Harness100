
import time
import json

from collections import deque
from threading import Lock

from gateway.errors import ProviderError


def estimate_request_tokens(
    messages,
    tools,
    output_allowance=512
):

    payload = json.dumps(
        {
            "messages": messages,
            "tools": tools
        },
        ensure_ascii=False,
        separators=(",", ":")
    )

    input_bytes = len(
        payload.encode("utf-8")
    )

    estimated_input = (input_bytes + 2) // 3

    return estimated_input + output_allowance


class SlidingWindowRateLimiter:

    def __init__(
        self,
        max_requests,
        window_seconds=60,
        clock=time.monotonic,
        sleep=time.sleep,
        max_tokens=None
    ):

        if max_requests < 1:
            raise ValueError(
                "max_requests must be at least 1"
            )

        if window_seconds <= 0:
            raise ValueError(
                "window_seconds must be positive"
            )

        if max_tokens is not None and max_tokens < 1:
            raise ValueError(
                "max_tokens must be positive"
            )

        self.max_requests = max_requests
        self.max_tokens = max_tokens
        self.window_seconds = window_seconds

        self.timestamps = deque()
        self.token_costs = deque()

        self.tokens_in_window = 0

        self.lock = Lock()

        self.clock = clock
        self.sleep = sleep

    def acquire(self, estimated_tokens=None):

        cost = 0

        if self.max_tokens is not None:

            if (
                not isinstance(estimated_tokens, int)
                or estimated_tokens < 1
            ):
                raise ValueError(
                    "A positive token estimate is required"
                )

            if estimated_tokens > self.max_tokens:

                raise ProviderError(
                    code="token_budget_exceeded",
                    retryable=False
                )

            cost = estimated_tokens

        while True:

            with self.lock:

                now = self.clock()

                cutoff = now - self.window_seconds

                # Remove expired reservations

                while (
                    self.timestamps
                    and self.timestamps[0] <= cutoff
                ):

                    self.timestamps.popleft()

                    expired_cost = (
                        self.token_costs.popleft()
                    )

                    self.tokens_in_window -= expired_cost

                # Check both quotas

                request_available = (
                    len(self.timestamps)
                    < self.max_requests
                )

                tokens_available = (
                    self.max_tokens is None
                    or self.tokens_in_window + cost
                    <= self.max_tokens
                )

                # Reserve both atomically

                if request_available and tokens_available:

                    self.timestamps.append(now)

                    self.token_costs.append(cost)

                    self.tokens_in_window += cost

                    return

                wait_time = (
                    self.timestamps[0]
                    + self.window_seconds
                    - now
                )

            self.sleep(wait_time)
