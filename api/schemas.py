from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict


class SessionCreate(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    task: str = Field(
        min_length=1,
        max_length=10000
    )

    instructions: str = Field(
        default="Use available tools when needed.",
        min_length=1,
        max_length=5000
    )

    max_steps: int = Field(
        default=10,
        ge=1,
        le=20,
        strict=True
    )


class SessionCreated(BaseModel):

    session_id: UUID

    status: str

    dispatch_status: Literal[
        "published",
        "publication_pending"
    ]