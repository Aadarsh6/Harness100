import inspect

from jsonschema import Draft202012Validator


class ToolRegistry:

    async def execute_async(self, name, arguments):

        result = self.execute(name, arguments)

        if inspect.isawaitable(result):

            return await result

        return result

    def __init__(self):
        self.functions = {}
        self.schemas = []
        self.validators = {}

    def register(self, function, description, parameters):

        name = function.__name__

        if name in self.functions:
            raise ValueError(f"Tool already registered: {name}")

        Draft202012Validator.check_schema(parameters)

        self.functions[name] = function

        self.validators[name] = Draft202012Validator(parameters)

        self.schemas.append({
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters
            }
        })

    def get_schemas(self):
        return self.schemas

    def execute(self, name, arguments):

        if name not in self.functions:
            raise ValueError(f"Unknown tool: {name}")

        self.validators[name].validate(arguments)

        function = self.functions[name]

        return function(**arguments)
