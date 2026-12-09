
from gateway.base import BaseProvider, ModelResponse, ToolCall


class GroqProvider(BaseProvider):

    def __init__(self, client, model):
        self.client = client
        self.model = model

    def complete(self, messages, tools):

        options = {}

        if tools:
            options["tools"] = tools
            options["tool_choice"] = "auto"

        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.2,
            **options
        )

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

        return ModelResponse(
            content=message.content,
            finish_reason=choice.finish_reason,
            tool_calls=tool_calls
        )
