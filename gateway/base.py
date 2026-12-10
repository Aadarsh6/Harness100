
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class TokenUsage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass
class ModelResponse:
    content: str | None
    finish_reason: str
    tool_calls: list[ToolCall]
    usage: TokenUsage | None = None
    assistant_message: dict | None = None

    def to_message(self):
        if self.assistant_message is not None:
            return self.assistant_message


        message = {
            "role": "assistant",
            "content": self.content
        }

        if self.tool_calls:
            message["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": call.arguments
                    }
                }
                for call in self.tool_calls
            ]

        return message


class BaseProvider(ABC):

    @abstractmethod
    def complete(self, messages, tools) -> ModelResponse:
        pass

class AsyncBaseProvider(ABC):

    @abstractmethod
    async def complete(
        self,
        messages,
        tools
    ) -> ModelResponse:

        raise NotImplementedError