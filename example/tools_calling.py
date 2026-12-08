
import os
import json
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


# 1. Define the actual Python function

def get_task_status(task_id: str):
    tasks = {
        "101": "Running",
        "102": "Failed",
        "103": "Completed"
    }

    if task_id not in tasks:
        return {
            "success": False,
            "error": "Task not found",
            "task_id": task_id
        }

    return {
        "success": True,
        "task_id": task_id,
        "status": tasks[task_id]
    }

# 2. Register available functions

available_functions = {
    "get_task_status": get_task_status
}


# 3. Describe the tools to the LLM

tools = [
    {
        "type": "function",
        "function": {
            "name": "get_task_status",
            "description": "Get the current status of a task using its ID",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {
                        "type": "string",
                        "description": "The unique ID of the task"
                    }
                },
                "required": ["task_id"]
            }
        }
    }
]


# 4. Create conversation context

messages = [
    {
        "role": "user",
        "content": "Use the available tool to find the status of task 102."
    }
]


# 5. First LLM request

response = client.chat.completions.create(
    model=os.getenv("GROQ_MODEL"),
    messages=messages,
    tools=tools,
    tool_choice="auto"
)

message = response.choices[0].message


# 6. Handle tool requests

if message.tool_calls:

    messages.append(message)

    for tool_call in message.tool_calls:

        function_name = tool_call.function.name
        arguments = json.loads(tool_call.function.arguments)

        print("[LLM] Requested:", function_name)
        print("[LLM] Arguments:", arguments)

        if function_name not in available_functions:
            raise ValueError("Unknown function")

        function_to_call = available_functions[function_name]

        result = function_to_call(**arguments)

        print("[HARNESS] Executed:", function_name)
        print("[TOOL] Result:", result)

        messages.append({
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": json.dumps(result)
        })


    # 7. Second LLM request with tool results

    final_response = client.chat.completions.create(
        model=os.getenv("GROQ_MODEL"),
        messages=messages,
        tools=tools,
        tool_choice="none"
    )

    print("[LLM] Final answer:",
          final_response.choices[0].message.content)

else:
    print("[LLM]", message.content)
