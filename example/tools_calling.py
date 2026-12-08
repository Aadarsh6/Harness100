
import os
import json
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


# 1. Define the actual Python function


def get_task_status(task_id: str):
    tasks = {
        "101": {"status": "Running", "worker_id": "W-01"},
        "102": {"status": "Failed", "worker_id": "W-07"},
        "103": {"status": "Completed", "worker_id": "W-03"}
    }

    if task_id not in tasks:
        return {
            "success": False,
            "error": "Task not found"
        }

    return {
        "success": True,
        "task_id": task_id,
        **tasks[task_id]   ## this ** is doing same work as JS ... spread operator
    }


def get_worker_info(worker_id: str):
    workers = {
        "W-01": {"status": "Online", "memory_mb": 512},
        "W-07": {"status": "Offline", "memory_mb": 256},
        "W-03": {"status": "Online", "memory_mb": 1024}
    }

    if worker_id not in workers:
        return {
            "success": False,
            "error": "Worker not found"
        }

    return {
        "success": True,
        "worker_id": worker_id,
        **workers[worker_id]  
    }
# 2. Register available functions

available_functions = {
    "get_task_status": get_task_status,
    "get_worker_info": get_worker_info
}


# 3. Describe the tools to the LLM

tools = [
    {
        "type": "function",
        "function": {
            "name": "get_task_status",
            "description": "Get the status and assigned worker ID of a task",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {
                        "type": "string"
                    }
                },
                "required": ["task_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_worker_info",
            "description": "Get a worker's status and allocated memory",
            "parameters": {
                "type": "object",
                "properties": {
                    "worker_id": {
                        "type": "string"
                    }
                },
                "required": ["worker_id"]
            }
        }
    }
]


# 4. Create conversation context


messages = [
    {
        "role": "system",
        "content": (
            "Use available tools to answer questions. "
            "Do not invent task or worker information. "
            "Base your answers on actual tool results."
        )
    },
    {
        "role": "user",
        "content": (
            "Find the status of task 102 and tell me "
            "which worker was assigned to it, its status "
            "and how much memory it has."
        )
    }
]

MAX_STEPS = 10

for step in range(MAX_STEPS):

    print(f"\n[HARNESS] Step {step + 1}")

    response = client.chat.completions.create(
        model=os.getenv("GROQ_MODEL"),
        messages=messages,
        tools=tools,
        tool_choice="auto"
    )

    message = response.choices[0].message

    if not message.tool_calls:
        print("[LLM] Final answer:", message.content)
        break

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

        print("[TOOL] Result:", result)

        messages.append({
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": json.dumps(result)
        })

else:
    print("[HARNESS] Maximum steps reached.")


