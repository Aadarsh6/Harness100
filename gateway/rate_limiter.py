
import time

from collections import deque
from threading import Lock


class SlidingWindowRateLimiter:

    def __init__(
        self,
        max_requests,
        window_seconds=60,
        clock=time.monotonic,
        sleep=time.sleep
    ):

        if max_requests < 1:
            raise ValueError(
                "max_requests must be at least 1"
            )

        if window_seconds <= 0:
            raise ValueError(
                "window_seconds must be positive"
            )

        self.max_requests = max_requests
        self.window_seconds = window_seconds

        self.timestamps = deque()

        self.lock = Lock()

        self.clock = clock
        self.sleep = sleep

    def acquire(self):

        while True:  #!After waiting, another thread might acquire the newly available slot before us. Therefore, we cannot assume that waking up means a slot is available. We must check again.

            with self.lock:

                now = self.clock()

                cutoff = now - self.window_seconds

                # Remove expired requests

                while (
                    self.timestamps
                    and self.timestamps[0] <= cutoff
                ):
                    self.timestamps.popleft()

                # Reserve an available request slot

                if len(self.timestamps) < self.max_requests:

                    self.timestamps.append(now)

                    return

                # Calculate when the oldest request expires

                wait_time = (
                    self.timestamps[0]
                    + self.window_seconds
                    - now
                )

            # Release the lock before waiting

            self.sleep(wait_time)
