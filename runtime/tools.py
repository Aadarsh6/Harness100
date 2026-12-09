
class ToolRegistry:

    def __init__(self):
        self.functions = {}
        self.schemas = []

    def register(self, function, description, parameters):

        name = function.__name__

        if name in self.functions:
            raise ValueError(f"Tool already registered: {name}")

        self.functions[name] = function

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

        function = self.functions[name]

        return function(**arguments)
