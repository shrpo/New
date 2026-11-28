"""SHRP Core - Decision Models."""

from dataclasses import dataclass
from typing import Any


@dataclass
class DecisionRequest:
    """Request for decision making."""

    context: dict[str, Any]
    options: list[Any]
    criteria: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


@dataclass
class DecisionResult:
    """Result of decision making."""

    decision: Any
    confidence: float
    reasoning: str = ""
    metadata: dict[str, Any] | None = None
