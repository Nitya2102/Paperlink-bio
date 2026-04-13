"""
A2A (Agent-to-Agent) Protocol Implementation
Google A2A-style message passing between agents.
Every message and response is logged to Supabase for the Agent Debate Panel.
"""

from __future__ import annotations
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Optional


@dataclass
class A2AMessage:
    """A task message sent from one agent to another."""
    sender: str
    recipient: str
    task: str
    payload: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    run_id: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "A2AMessage":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class A2AResponse:
    """A response from an agent after processing a task."""
    correlation_id: str
    sender: str
    status: str  # 'success' | 'error' | 'partial'
    result: Any = None
    error: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "A2AResponse":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    @property
    def is_success(self) -> bool:
        return self.status == "success"
