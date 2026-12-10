
import time

from gateway.base import BaseProvider
from gateway.errors import ProviderError
from gateway.metrics import GatewayMetrics


class LLMGateway(BaseProvider):

    def __init__(
        self,
        provider,
        max_attempts=3,
        rate_limiter=None,
        token_estimator=None,
        reconcile_usage=False
    ):

        if max_attempts < 1:
            raise ValueError(
                "max_attempts must be at least 1"
            )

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

        self.metrics = GatewayMetrics()

    def complete(self, messages, tools):

        for attempt in range(self.max_attempts):

            reservation = None

            # 1. Reserve quota

            if self.rate_limiter is not None:

                wait_start = time.perf_counter()

                try:

                    if self.token_estimator is None:

                        reservation = (
                            self.rate_limiter.acquire()
                        )

                    else:

                        estimated_tokens = (
                            self.token_estimator(
                                messages,
                                tools
                            )
                        )

                        reservation = (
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

                response = self.provider.complete(
                    messages=messages,
                    tools=tools
                )

            except ProviderError as error:

                self.metrics.failed_attempts += 1

                print("[GATEWAY] Error:", error.code)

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

                # 4. Optionally reconcile token usage

                if (
                    self.reconcile_usage
                    and reservation is not None
                    and response.usage is not None
                ):

                    self.rate_limiter.reconcile(
                        reservation,
                        response.usage.total_tokens
                    )

                return response

            finally:

                elapsed_ms = (
                    time.perf_counter() - start
                ) * 1000

                self.metrics.total_latency_ms += elapsed_ms

            # 5. Backoff before another attempt

            print(
                f"[GATEWAY] Retrying in {delay}s "
                f"(attempt {attempt + 2}/{self.max_attempts})"
            )

            time.sleep(delay)

    def get_metrics(self):

        return self.metrics.snapshot()
