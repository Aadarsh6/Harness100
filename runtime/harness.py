
import json

from jsonschema import ValidationError

from gateway.base import BaseProvider
from gateway.errors import ProviderError


class Harness:

    def __init__(
        self,
        provider: BaseProvider,
        registry,
        max_steps=10
    ):
        self.provider = provider
        self.registry = registry
        self.max_steps = max_steps

    def _execute_tool(self, name, raw_arguments):

        try:
            arguments = json.loads(raw_arguments)

        except json.JSONDecodeError:
            return json.dumps({
                "success": False,
                "error": "Invalid JSON arguments"
            })

        if not isinstance(arguments, dict):
            return json.dumps({
                "success": False,
                "error": "Arguments must be a JSON object"
            })

        try:

            result = self.registry.execute(
                name,
                arguments
            )

            return json.dumps(result)

        except ValidationError as error:

            return json.dumps({
                "success": False,
                "error": "Argument validation failed",
                "details": error.message
            })

        except Exception as error:

            print("[TOOL ERROR]", type(error).__name__)

            return json.dumps({
                "success": False,
                "error": "Tool execution failed",
                "error_type": type(error).__name__
            })

    def run(self, task, instructions, verifier=None):

        messages = [
            {
                "role": "system",
                "content": instructions
            },
            {
                "role": "user",
                "content": task
            }
        ]

        for step in range(self.max_steps):

            print(f"\n[HARNESS] Step {step + 1}")

            # 1. Request a response through the provider

            try:

                response = self.provider.complete(
                    messages=messages,
                    tools=self.registry.get_schemas()
                )

            except ProviderError as error:

                return {
                    "status": "provider_error",
                    "output": None,
                    "steps": step + 1,
                    "error": error.code
                }

            print(
                "[DEBUG] Finish reason:",
                response.finish_reason
            )

            print(
                "[DEBUG] Tool calls:",
                len(response.tool_calls)
            )

            # 2. Handle final responses

            if not response.tool_calls:

                output = response.content

                if response.finish_reason != "stop" or not output:

                    status = "incomplete"

                elif verifier is None:

                    status = "finished"

                else:

                    try:

                        if verifier(output):
                            status = "verified"
                        else:
                            status = "verification_failed"

                    except Exception as error:

                        print(
                            "[VERIFIER ERROR]",
                            type(error).__name__
                        )

                        status = "verification_error"

                return {
                    "status": status,
                    "output": output,
                    "steps": step + 1
                }

            # 3. Preserve the assistant's tool request

            messages.append(response.to_message())

            # 4. Execute requested tools

            for tool_call in response.tool_calls:

                name = tool_call.name

                raw_arguments = tool_call.arguments

                print("[LLM] Requested:", name)
                print("[LLM] Arguments:", raw_arguments)

                result = self._execute_tool(
                    name,
                    raw_arguments
                )

                print("[TOOL] Result:", result)

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result
                })

        # 5. Execution budget exhausted

        return {
            "status": "max_steps_reached",
            "output": None,
            "steps": self.max_steps
        }
