from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict


class SessionCreate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    task: Literal["Calculate sum from 0 to 100"]

    instructions: Literal["Use calculate_sum tool"] = (
        "Use calculate_sum tool"
    )

    max_steps: int = Field(
        default=10,
        ge=2,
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