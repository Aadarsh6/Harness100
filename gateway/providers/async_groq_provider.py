
import math

from groq import APIConnectionError, APIStatusError

from gateway.base import (
    AsyncBaseProvider,
    ModelResponse,
    ToolCall,
    TokenUsage
)
from gateway.errors import ProviderError


class AsyncGroqProvider(AsyncBaseProvider):

    def __init__(self, client, model):
        self.client = client
        self.model = model

    async def complete(self, messages, tools):

        options = {}

        if tools:
            options["tools"] = tools
            options["tool_choice"] = "auto"

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.2,
                **options
            )

        except APIConnectionError as error:

            raise ProviderError(
                code="connection_error",
                retryable=True
            ) from error

        except APIStatusError as error:

            status = error.status_code

            body = error.body
            details = {}

            if isinstance(body, dict):
                details = body.get("error", body)

            code = (
                details.get("code")
                if isinstance(details, dict)
                else None
            )

            retryable = (
                status in (408, 429)
                or 500 <= status < 600
                or (status == 400 and code == "tool_use_failed")
            )

            retry_after = None

            header = error.response.headers.get("retry-after")

            if header is not None:
                try:
                    delay = float(header)

                    if math.isfinite(delay) and delay >= 0:
                        retry_after = delay

                except ValueError:
                    pass

            raise ProviderError(
                code=code or f"http_{status}",
                retryable=retryable,
                retry_after=retry_after
            ) from error

        choice = response.choices[0]
        message = choice.message

        tool_calls = [
            ToolCall(
                id=call.id,
                name=call.function.name,
                arguments=call.function.arguments
            )
            for call in message.tool_calls or []
        ]

        usage = getattr(response, "usage", None)

        token_usage = None

        if usage is not None:
            token_usage = TokenUsage(
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                total_tokens=usage.total_tokens
            )

        return ModelResponse(
            content=message.content,
            finish_reason=choice.finish_reason,
            tool_calls=tool_calls,
            usage=token_usage
        )
