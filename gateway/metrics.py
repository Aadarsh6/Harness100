
from dataclasses import dataclass, asdict


@dataclass
class GatewayMetrics:

    total_attempts: int = 0
    successful_attempts: int = 0
    failed_attempts: int = 0
    retries: int = 0

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    responses_with_usage: int = 0

    total_latency_ms: float = 0.0
    rate_limit_wait_ms: float = 0.0

    def snapshot(self):

        data = asdict(self)

        data["average_latency_ms"] = (
            round(
                self.total_latency_ms / self.total_attempts,
                2
            )
            if self.total_attempts else 0.0
        )

        data["success_rate"] = (
            round(
                self.successful_attempts
                / self.total_attempts * 100,
                2
            )
            if self.total_attempts else 0.0
        )

        return data
