"""SHRP Core - Adapter Base."""

import asyncio
import logging
from abc import ABC, abstractmethod
from typing import Any, Optional

logger = logging.getLogger(__name__)


class Adapter(ABC):
    """Base adapter interface."""
    
    def __init__(self, adapter_id: str, config: dict[str, Any] = None):
        self.adapter_id = adapter_id
        self.config = config or {}
        self._initialized = False
    
    @abstractmethod
    async def initialize(self) -> None:
        pass
    
    @abstractmethod
    async def shutdown(self) -> None:
        pass
    
    @abstractmethod
    async def execute(self, input_data: Any, **kwargs) -> Any:
        pass
    
    def health_check(self) -> bool:
        return self._initialized
    
    @property
    def is_initialized(self) -> bool:
        return self._initialized


class AdapterRegistry:
    """Registry for managing adapters."""
    
    def __init__(self):
        self._adapters: dict[str, Adapter] = {}
        self._initialized = False
    
    def register(self, adapter: Adapter) -> None:
        """Register an adapter."""
        if adapter.adapter_id in self._adapters:
            raise ValueError(f"Adapter {adapter.adapter_id} already registered")
        self._adapters[adapter.adapter_id] = adapter
        logger.info(f"Registered adapter: {adapter.adapter_id}")
    
    def unregister(self, adapter_id: str) -> bool:
        """Unregister an adapter."""
        if adapter_id in self._adapters:
            del self._adapters[adapter_id]
            return True
        return False
    
    def get(self, adapter_id: str) -> Optional[Adapter]:
        """Get an adapter by ID."""
        return self._adapters.get(adapter_id)
    
    def list_adapters(self) -> list[str]:
        """List all registered adapter IDs."""
        return list(self._adapters.keys())
    
    async def initialize(self) -> None:
        if self._initialized:
            return
        
        for adapter in self._adapters.values():
            await adapter.initialize()
        
        self._initialized = True
        logger.info(f"AdapterRegistry initialized with {len(self._adapters)} adapters")
    
    async def shutdown(self) -> None:
        for adapter in self._adapters.values():
            try:
                await adapter.shutdown()
            except Exception as e:
                logger.error(f"Error shutting down adapter {adapter.adapter_id}: {e}")
        
        self._initialized = False
        logger.info("AdapterRegistry shutdown")
    
    def health_check(self) -> bool:
        return self._initialized and all(a.health_check() for a in self._adapters.values())