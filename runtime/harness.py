import json
from jsonschema import ValidationError


class Harness:

    def __init__(self, client, model, registry, max_steps=10):
        self.client = client
        self.model = model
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
            result = self.registry.execute(name, arguments)
    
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

    



    def run(self, task, instructions, verifier = None):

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

            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=self.registry.get_schemas(),
                tool_choice="auto",
                temperature=0.2
            )

            choice = response.choices[0]
            message = choice.message

            print("[DEBUG] Finish reason:", choice.finish_reason)
            print("[DEBUG] Tool calls:", len(message.tool_calls or []))

            if not message.tool_calls:

                output = message.content

                if choice.finish_reason != "stop" or not output:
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
                        print("[VERIFIER ERROR]", type(error).__name__)
                        status = "verification_error"

                return {
                    "status": status,
                    "output": output,
                    "steps": step + 1
                }

            messages.append(message)

            for tool_call in message.tool_calls:

                name = tool_call.function.name
                raw_arguments = tool_call.function.arguments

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

        return {
            "status": "max_steps_reached",
            "output": None,
            "steps": self.max_steps
        }
