from datetime import datetime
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

    instructions: str | None = Field(
        default=None,
        min_length=1,
        max_length=5000
    )

    agent_type: str = Field(
        default="calculator",
        min_length=1,
        max_length=100
    )

    agent_version: int = Field(
        default=1,
        strict=True,
        ge=1,
        le=2_147_483_647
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


SessionStatus = Literal[
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled"
]


class SessionSummary(BaseModel):

    session_id: UUID

    task: str

    status: SessionStatus

    agent_type: str

    agent_version: int

    completed_steps: int

    max_steps: int

    provider_name: str | None

    version: int

    fencing_token: int

    created_at: datetime

    updated_at: datetime


class SessionCursor(BaseModel):

    created_at: datetime

    session_id: UUID


class SessionPage(BaseModel):

    items: list[SessionSummary]

    has_more: bool

    next_cursor: SessionCursor | None


class AgentProfileInfo(BaseModel):

    name: str
    version: int
    description: str
    default_instructions: str