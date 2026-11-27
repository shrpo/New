"""SHRP Core - Event Bus."""

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable, Awaitable
from uuid import uuid4

from ..core.exceptions import EventBusError

logger = logging.getLogger(__name__)


@dataclass
class Event:
    """Base event class."""
    event_type: str
    data: Any = None
    source: str = ""
    event_id: str = field(default_factory=lambda: str(uuid4()))
    
    def __post_init__(self):
        if not self.event_type:
            self.event_type = self.__class__.__name__


class Subscription:
    """Event subscription handle."""
    
    def __init__(self, event_type: str, handler: Callable[[Event], Awaitable[None]], sub_id: str):
        self.event_type = event_type
        self.handler = handler
        self.sub_id = sub_id
        self.active = True
    
    def __repr__(self):
        return f"Subscription({self.event_type}, {self.sub_id[:8]})"


class EventBus:
    """
    Async event bus with no error swallowing.
    
    Fixes from error log (Instincts findings):
    - No error swallowing - errors logged and re-raised
    - Request context cleanup
    """
    
    def __init__(self):
        self._handlers: dict[str, list[Subscription]] = defaultdict(list)
        self._sub_counter = 0
        self._running = False
        self._context_vars: dict[str, Any] = {}
    
    async def start(self) -> None:
        """Start the event bus."""
        self._running = True
        logger.info("EventBus started")
    
    async def shutdown(self) -> None:
        """Shutdown the event bus."""
        self._running = False
        # Clear all handlers
        self._handlers.clear()
        self._context_vars.clear()
        logger.info("EventBus shutdown")
    
    def subscribe(
        self,
        event_type: str,
        handler: Callable[[Event], Awaitable[None]]
    ) -> Subscription:
        """
        Subscribe to an event type.
        
        Returns:
            Subscription handle for unsubscribing.
        """
        self._sub_counter += 1
        sub_id = f"sub-{self._sub_counter}"
        
        subscription = Subscription(event_type, handler, sub_id)
        self._handlers[event_type].append(subscription)
        
        logger.debug(f"Subscribed {sub_id} to {event_type}")
        return subscription
    
    async def unsubscribe(self, subscription: Subscription) -> None:
        """Unsubscribe from an event type."""
        if subscription.active and subscription.event_type in self._handlers:
            try:
                self._handlers[subscription.event_type].remove(subscription)
                subscription.active = False
                logger.debug(f"Unsubscribed {subscription.sub_id} from {subscription.event_type}")
            except ValueError:
                pass
    
    async def publish(self, event: Event) -> None:
        """
        Publish an event to all subscribers.
        
        Errors are logged but NOT swallowed - they propagate for monitoring.
        """
        if not self._running:
            logger.warning(f"EventBus not running, dropping event: {event.event_type}")
            return
        
        handlers = self._handlers.get(event.event_type, []).copy()
        if not handlers:
            logger.debug(f"No handlers for event: {event.event_type}")
            return
        
        logger.debug(f"Publishing {event.event_type} to {len(handlers)} handlers")
        
        # Deliver to all handlers
        for subscription in handlers:
            if not subscription.active:
                continue
            
            try:
                await subscription.handler(event)
            except Exception as e:
                # Log but DON'T swallow - re-raise for monitoring
                logger.error(f"Handler {subscription.sub_id} failed for {event.event_type}: {e}")
                # Re-raise to allow monitoring systems to catch
                raise EventBusError(f"Handler failed: {e}") from e
    
    def set_context(self, key: str, value: Any) -> None:
        """Set request context variable."""
        self._context_vars[key] = value
    
    def get_context(self, key: str, default: Any = None) -> Any:
        """Get request context variable."""
        return self._context_vars.get(key, default)
    
    def clear_context(self) -> None:
        """Clear all request context variables."""
        self._context_vars.clear()
    
    def health_check(self) -> bool:
        return self._running