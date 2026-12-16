
from dataclasses import dataclass
from collections.abc import Callable

from runtime.tools import ToolRegistry


@dataclass(frozen=True)
class AgentProfile:

    name: str

    version: int

    description: str

    default_instructions: str

    registry_factory: Callable[[], ToolRegistry]

    def __post_init__(self):

        if not self.name.strip():
            raise ValueError(
                "Profile name cannot be empty"
            )

        if type(self.version) is not int or self.version < 1:
            raise ValueError(
                "Profile version must be a positive integer"
            )

    def create_registry(self) -> ToolRegistry:

        return self.registry_factory()


class AgentProfileRegistry:

    def __init__(self):

        self._profiles: dict[
            tuple[str, int], AgentProfile
        ] = {}

    def register(self, profile: AgentProfile):

        key = (profile.name, profile.version)

        if key in self._profiles:

            raise ValueError(
                f"Profile already registered: {key}"
            )

        self._profiles[key] = profile

    def get(
        self,
        name: str,
        version: int
    ) -> AgentProfile:

        key = (name, version)

        if key not in self._profiles:

            raise KeyError(
                f"Unknown agent profile: {key}"
            )

        return self._profiles[key]

    def list_profiles(self) -> list[AgentProfile]:

        return list(self._profiles.values())
