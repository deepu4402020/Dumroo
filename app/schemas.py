from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .crypto import identity
from .models import Status

Label = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^\S(?:.*\S)?$")]


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Label
    owner_id: Label
    capabilities: list[Label] = Field(default_factory=list, max_length=50)
    public_key: str

    @field_validator("public_key")
    @classmethod
    def check_key(cls, value: str) -> str:
        identity(value)
        return value


class Profile(Registration):
    model_config = ConfigDict(from_attributes=True)
    agent_id: str
    permissions: list[str]
    reputation_score: float
    status: Status


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Assignment(Payload):
    worker_id: str
    verifier_id: str | None = None
    instructions: str = Field(min_length=1, max_length=50000)


class Artifact(Payload):
    artifact_hash: str = Field(pattern="^[0-9a-f]{64}$")


class Submission(Artifact):
    output: str = Field(min_length=1, max_length=100000)


class Decision(Artifact):
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S")


class Review(Payload):
    target_id: str
    points: float = Field(ge=-10, le=10, allow_inf_nan=False)
