"""SHRP Core - Decision System."""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from shrp.core.exceptions import DecisionBackendNotConfiguredError

logger = logging.getLogger(__name__)


@dataclass
class DecisionRequest:
    """Request for decision making."""

    context: dict[str, Any]
    options: list[str]
    criteria: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


@dataclass
class DecisionResult:
    """Result of decision making."""

    decision: str
    confidence: float
    reasoning: str | None = None
    metadata: dict[str, Any] | None = None


class DecisionBackend(ABC):
    """Abstract decision backend."""

    @abstractmethod
    async def decide(self, request: DecisionRequest) -> DecisionResult:
        pass


class RuleBasedBackend(DecisionBackend):
    """Simple rule-based backend that picks the first option."""

    async def decide(self, request: DecisionRequest) -> DecisionResult:
        return DecisionResult(
            decision=request.options[0],
            confidence=0.5,
            reasoning="rule-based: first option",
        )


class DecisionSystem:
    """Rule-based decision system."""

    def __init__(self) -> None:
        self._backend: DecisionBackend | None = RuleBasedBackend()
        self._initialized = False

    def set_backend(self, backend: DecisionBackend) -> None:
        """Set the decision backend."""
        self._backend = backend

    async def initialize(self) -> None:
        """Initialize the decision system."""
        self._initialized = True

    async def decide(self, request: DecisionRequest) -> DecisionResult:
        if not self._initialized:
            await self.initialize()

        if self._backend is None:
            raise DecisionBackendNotConfiguredError

        return await self._backend.decide(request)

    def health_check(self) -> bool:
        return self._initialized
