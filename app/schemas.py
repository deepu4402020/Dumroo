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
