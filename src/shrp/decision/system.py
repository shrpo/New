"""SHRP Core - Decision System."""

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class DecisionRequest:
    """Request for decision making."""
    context: dict[str, Any]
    options: list[Any]
    criteria: dict[str, Any] = None
    metadata: dict[str, Any] = None


@dataclass
class DecisionResult:
    """Result of decision making."""
    decision: Any
    confidence: float
    reasoning: str = ""
    metadata: dict[str, Any] = None


class DecisionBackend(ABC):
    """Abstract decision backend."""
    
    @abstractmethod
    async def decide(self, request: DecisionRequest) -> DecisionResult:
        pass
    
    @abstractmethod
    async def initialize(self) -> None:
        pass
    
    @abstractmethod
    async def shutdown(self) -> None:
        pass


class RuleBasedBackend(DecisionBackend):
    """Simple rule-based decision backend."""
    
    def __init__(self, rules: dict[str, Any] = None):
        self._rules = rules or {}
    
    async def initialize(self) -> None:
        logger.info("RuleBasedBackend initialized")
    
    async def shutdown(self) -> None:
        logger.info("RuleBasedBackend shutdown")
    
    async def decide(self, request: DecisionRequest) -> DecisionResult:
        # Simple first-option logic for now
        if request.options:
            return DecisionResult(
                decision=request.options[0],
                confidence=0.5,
                reasoning="Default rule-based selection (first option)",
                metadata={"backend": "rule_based"}
            )
        return DecisionResult(
            decision=None,
            confidence=0.0,
            reasoning="No options provided",
            metadata={"backend": "rule_based"}
        )


class DecisionSystem:
    """
    Decision system with pluggable backends.
    """
    
    def __init__(self):
        self._backend: Optional[DecisionBackend] = None
        self._initialized = False
    
    def set_backend(self, backend: DecisionBackend) -> None:
        """Set the decision backend."""
        self._backend = backend
    
    async def initialize(self) -> None:
        if self._initialized:
            return
        
        if self._backend is None:
            self._backend = RuleBasedBackend()
        
        await self._backend.initialize()
        self._initialized = True
        logger.info("DecisionSystem initialized")
    
    async def shutdown(self) -> None:
        if self._backend:
            await self._backend.shutdown()
        self._initialized = False
        logger.info("DecisionSystem shutdown")
    
    async def decide(self, request: DecisionRequest) -> DecisionResult:
        if not self._initialized:
            await self.initialize()
        
        if self._backend is None:
            raise RuntimeError("No decision backend configured")
        
        return await self._backend.decide(request)
    
    def health_check(self) -> bool:
        return self._initialized