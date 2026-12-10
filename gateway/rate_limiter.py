
import time
import json

from dataclasses import dataclass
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


@dataclass(eq=False)
class Reservation:

    timestamp: float
    tokens: int
    settled: bool = False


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

        self._reservations = deque()

        self.tokens_in_window = 0

        self.lock = Lock()

        self.clock = clock
        self.sleep = sleep

    @property
    def timestamps(self):

        with self.lock:

            return deque(
                reservation.timestamp
                for reservation in self._reservations
            )

    @property
    def token_costs(self):

        with self.lock:

            return deque(
                reservation.tokens
                for reservation in self._reservations
            )

    def _remove_expired(self, now):

        cutoff = now - self.window_seconds

        while (
            self._reservations
            and self._reservations[0].timestamp <= cutoff
        ):

            expired = self._reservations.popleft()

            self.tokens_in_window -= expired.tokens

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

                self._remove_expired(now)

                request_available = (
                    len(self._reservations)
                    < self.max_requests
                )

                tokens_available = (
                    self.max_tokens is None
                    or self.tokens_in_window + cost
                    <= self.max_tokens
                )

                if request_available and tokens_available:

                    reservation = Reservation(
                        timestamp=now,
                        tokens=cost
                    )

                    self._reservations.append(
                        reservation
                    )

                    self.tokens_in_window += cost

                    return reservation

                wait_time = (
                    self._reservations[0].timestamp
                    + self.window_seconds
                    - now
                )

            self.sleep(wait_time)

    def reconcile(self, reservation, actual_tokens):

        if self.max_tokens is None:
            return False

        if (
            not isinstance(actual_tokens, int)
            or isinstance(actual_tokens, bool)
            or actual_tokens < 0
        ):
            raise ValueError(
                "actual_tokens must be a non-negative integer"
            )

        with self.lock:

            self._remove_expired(self.clock())

            # Ignore expired or foreign reservations

            if reservation not in self._reservations:
                return False

            # Prevent duplicate reconciliation

            if reservation.settled:
                return False

            difference = (
                actual_tokens - reservation.tokens
            )

            self.tokens_in_window += difference

            reservation.tokens = actual_tokens

            reservation.settled = True

            return True
