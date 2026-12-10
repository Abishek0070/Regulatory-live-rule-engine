from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class TestDecision(str, Enum):
    MATCH = "MATCH"
    NO_MATCH = "NO_MATCH"


class ActionOutcome(BaseModel):
    action_type: str = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
