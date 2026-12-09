import json


class Harness:

    def __init__(self, client, model, registry, max_steps=10):
        self.client = client
        self.model = model
        self.registry = registry
        self.max_steps = max_steps

    def run(self, task, instructions):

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
                tool_choice="auto"
            )

            choice = response.choices[0]
            message = choice.message

            if not message.tool_calls:

                return {
                    "status": (
                        "finished"
                        if choice.finish_reason == "stop"
                        else "incomplete"
                    ),
                    "output": message.content,
                    "steps": step + 1
                }

            messages.append(message)

            for tool_call in message.tool_calls:

                name = tool_call.function.name
                arguments = json.loads(
                    tool_call.function.arguments
                )

                print("[LLM] Requested:", name)
                print("[LLM] Arguments:", arguments)

                result = self.registry.execute(
                    name,
                    arguments
                )

                print("[TOOL] Result:", result)

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result)
                })

        return {
            "status": "max_steps_reached",
            "output": None,
            "steps": self.max_steps
        }
