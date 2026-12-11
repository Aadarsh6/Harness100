
import asyncio
import time

from collections import deque

from gateway.errors import ProviderError
from gateway.rate_limiter import Reservation


class AsyncSlidingWindowRateLimiter:

    def __init__(
        self,
        max_requests,
        window_seconds=60,
        clock=time.monotonic,
        sleep=asyncio.sleep,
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

        self.lock = asyncio.Lock()

        self.clock = clock
        self.sleep = sleep

    def _remove_expired(self, now):

        cutoff = now - self.window_seconds

        while (
            self._reservations
            and self._reservations[0].timestamp <= cutoff
        ):

            expired = self._reservations.popleft()

            self.tokens_in_window -= expired.tokens

    async def acquire(self, estimated_tokens=None):

        cost = 0

        if self.max_tokens is not None:

            if (
                not isinstance(estimated_tokens, int)
                or isinstance(estimated_tokens, bool)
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

            async with self.lock:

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

            # Suspend coroutine without holding lock

            await self.sleep(wait_time)

    async def reconcile(
        self,
        reservation,
        actual_tokens
    ):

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

        async with self.lock:

            self._remove_expired(self.clock())

            if reservation not in self._reservations:
                return False

            if reservation.settled:
                return False

            difference = (
                actual_tokens - reservation.tokens
            )

            self.tokens_in_window += difference

            reservation.tokens = actual_tokens

            reservation.settled = True

            return True

    async def snapshot(self):

        async with self.lock:

            self._remove_expired(self.clock())

            return {
                "max_requests": self.max_requests,
                "max_tokens": self.max_tokens,
                "window_seconds": self.window_seconds,
                "requests_in_window": len(
                    self._reservations
                ),
                "tokens_in_window": self.tokens_in_window,
                "timestamps": [
                    reservation.timestamp
                    for reservation in self._reservations
                ],
                "token_costs": [
                    reservation.tokens
                    for reservation in self._reservations
                ]
            }
