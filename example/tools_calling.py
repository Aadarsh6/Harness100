import os 
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq(api_key = os.getenv("GROQ_API_KEY"))

# response = client.chat.completions.create(
#     model = os.getenv("GROQ_MODEL"),
#     messages =[
#         {
#             "role": "user",
#             "content": "What is an AI agent?"
#         }
#     ]
# )
# 

def get_Task_status(taskId: str):
    tasks = {
        "101": "Running",
        "102": "Failed",
        "103": "Completed",
    }

    return tasks.get(taskId, "Not Found")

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

messages = [
    {
        "role": "user",
        "content": "Use the available tool to find the status of task 102."
    }
]

response = client.chat.completions.create(
    model = os.getenv("GROQ_MODEL"),
    messages = messages,
    tools = tools,
    tool_choice = "auto"
)

    

# print(response.choices[0].message.content)
print(response.model_dump_json(indent=2))