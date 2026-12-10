
import math

from openai import (
    APIConnectionError,
    APIStatusError
)

from gateway.base import (
    AsyncBaseProvider,
    ModelResponse,
    ToolCall,
    TokenUsage
)

from gateway.errors import ProviderError


class AsyncOpenAICompatibleProvider(
    AsyncBaseProvider
):

    def __init__(self, client, model):

        self.client = client
        self.model = model

    async def complete(self, messages, tools):

        options = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2
        }

        if tools:

            options["tools"] = tools
            options["tool_choice"] = "auto"

        try:

            response = await (
                self.client.chat.completions.create(
                    **options
                )
            )

        except APIConnectionError as error:

            raise ProviderError(
                code="connection_error",
                retryable=True
            ) from error

        except APIStatusError as error:

            status = error.status_code

            retryable = (
                status in (408, 429)
                or 500 <= status < 600
            )

            retry_after = None

            header = error.response.headers.get(
                "retry-after"
            )

            if header is not None:

                try:

                    value = float(header)

                    if (
                        math.isfinite(value)
                        and value >= 0
                    ):
                        retry_after = value

                except (ValueError, TypeError):
                    pass

            raise ProviderError(
                code=f"http_{status}",
                retryable=retryable,
                retry_after=retry_after
            ) from error

        if not response.choices:

            raise ProviderError(
                code="empty_choices",
                retryable=True
            )

        choice = response.choices[0]

        message = choice.message

        tool_calls = []

        for call in message.tool_calls or []:

            tool_calls.append(
                ToolCall(
                    id=call.id,
                    name=call.function.name,
                    arguments=call.function.arguments
                )
            )

        usage = None

        if response.usage is not None:

            usage = TokenUsage(
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens
            )

        assistant_message = {
            "role": "assistant",
            "content": message.content
        }

        raw_message = message.model_dump(
            exclude_none=True
        )

        if "extra_content" in raw_message:

            assistant_message["extra_content"] = (
                raw_message["extra_content"]
            )

        if message.tool_calls:

            assistant_message["tool_calls"] = [
                call.model_dump(exclude_none=True)
                for call in message.tool_calls
            ]

        return ModelResponse(
            content=message.content,
            finish_reason=choice.finish_reason,
            tool_calls=tool_calls,
            usage=usage,
            assistant_message=assistant_message
        )
