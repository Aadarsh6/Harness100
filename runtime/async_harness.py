
import json

from jsonschema import ValidationError

from gateway.base import AsyncBaseProvider
from gateway.errors import ProviderError


class AsyncHarness:

    def __init__(
        self,
        provider: AsyncBaseProvider,
        registry,
        max_steps=10
    ):

        if max_steps < 1:
            raise ValueError(
                "max_steps must be positive"
            )

        self.provider = provider
        self.registry = registry
        self.max_steps = max_steps

    async def _execute_tool(self, name, raw_arguments):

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

            result = await self.registry.execute_async(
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

            return json.dumps({
                "success": False,
                "error": "Tool execution failed",
                "error_type": type(error).__name__
            })

    async def run(
        self,
        task,
        instructions,
        verifier=None
    ):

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

            print(
                f"\n[ASYNC HARNESS] Step {step + 1}"
            )

            # 1. Request model response

            try:

                response = await self.provider.complete(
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

            # 2. Handle final response

            if not response.tool_calls:

                output = response.content

                if (
                    response.finish_reason != "stop"
                    or not output
                ):

                    status = "incomplete"

                elif verifier is None:

                    status = "finished"

                else:

                    try:

                        status = (
                            "verified"
                            if verifier(output)
                            else "verification_failed"
                        )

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

            # 3. Preserve assistant response

            messages.append(
                response.to_message()
            )

            # 4. Execute requested tools

            for tool_call in response.tool_calls:

                print(
                    "[LLM] Requested:",
                    tool_call.name
                )

                result = await self._execute_tool(
                    tool_call.name,
                    tool_call.arguments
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
