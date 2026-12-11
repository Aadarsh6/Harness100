
import asyncio
import time

from gateway.base import AsyncBaseProvider
from gateway.errors import ProviderError
from gateway.metrics import GatewayMetrics


class AsyncLLMGateway(AsyncBaseProvider):

    def __init__(
        self,
        provider,
        max_attempts=3,
        rate_limiter=None,
        token_estimator=None,
        reconcile_usage=False,
        max_concurrency=5,
        sleep=asyncio.sleep
    ):

        if max_attempts < 1:
            raise ValueError("Invalid max_attempts")

        if max_concurrency < 1:
            raise ValueError("Invalid max_concurrency")

        if reconcile_usage and (
            rate_limiter is None
            or token_estimator is None
        ):
            raise ValueError(
                "Reconciliation requires a limiter "
                "and token estimator"
            )

        self.provider = provider
        self.max_attempts = max_attempts

        self.rate_limiter = rate_limiter
        self.token_estimator = token_estimator
        self.reconcile_usage = reconcile_usage

        self.semaphore = asyncio.Semaphore(
            max_concurrency
        )

        self.sleep = sleep

        self.metrics = GatewayMetrics()

    async def complete(self, messages, tools):

        for attempt in range(self.max_attempts):

            reservation = None

            async with self.semaphore:

                # 1. Acquire quota

                if self.rate_limiter is not None:

                    wait_start = time.perf_counter()

                    try:

                        if self.token_estimator is None:

                            reservation = await (
                                self.rate_limiter.acquire()
                            )

                        else:

                            estimated_tokens = (
                                self.token_estimator(
                                    messages,
                                    tools
                                )
                            )

                            reservation = await (
                                self.rate_limiter.acquire(
                                    estimated_tokens=estimated_tokens
                                )
                            )

                    finally:

                        self.metrics.rate_limit_wait_ms += (
                            time.perf_counter() - wait_start
                        ) * 1000

                # 2. Record attempt

                self.metrics.total_attempts += 1

                if attempt > 0:
                    self.metrics.retries += 1

                start = time.perf_counter()

                # 3. Execute provider request

                try:

                    try:

                        response = await self.provider.complete(
                            messages=messages,
                            tools=tools
                        )

                    finally:

                        self.metrics.total_latency_ms += (
                            time.perf_counter() - start
                        ) * 1000

                except asyncio.CancelledError:

                    self.metrics.failed_attempts += 1

                    raise

                except ProviderError as error:

                    self.metrics.failed_attempts += 1

                    print(
                        "[ASYNC GATEWAY] Error:",
                        error.code
                    )

                    last_attempt = (
                        attempt == self.max_attempts - 1
                    )

                    if not error.retryable or last_attempt:
                        raise

                    delay = 2 ** attempt

                    if error.retry_after is not None:

                        delay = max(
                            delay,
                            error.retry_after
                        )

                    if delay > 30:
                        raise

                except Exception:

                    self.metrics.failed_attempts += 1

                    raise

                else:

                    # 4. Record successful response

                    self.metrics.successful_attempts += 1

                    if response.usage is not None:

                        self.metrics.responses_with_usage += 1

                        self.metrics.prompt_tokens += (
                            response.usage.prompt_tokens
                        )

                        self.metrics.completion_tokens += (
                            response.usage.completion_tokens
                        )

                        self.metrics.total_tokens += (
                            response.usage.total_tokens
                        )

                    # 5. Reconcile token usage

                    if (
                        self.reconcile_usage
                        and reservation is not None
                        and response.usage is not None
                    ):

                        await self.rate_limiter.reconcile(
                            reservation,
                            response.usage.total_tokens
                        )

                    return response

            # 6. Backoff outside the semaphore

            print(
                f"[ASYNC GATEWAY] Retrying in {delay}s "
                f"(attempt {attempt + 2}/{self.max_attempts})"
            )

            await self.sleep(delay)

    def get_metrics(self):

        return self.metrics.snapshot()
