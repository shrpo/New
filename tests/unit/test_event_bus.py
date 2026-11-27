"""SHRP Core - Event Bus Tests."""

import asyncio
import pytest

from shrp.events import EventBus, Event
from shrp.core.exceptions import EventBusError


class TestEventBus:
    """Test EventBus functionality."""
    
    @pytest.mark.asyncio
    async def test_publish_subscribe(self):
        """Test basic publish/subscribe."""
        bus = EventBus()
        await bus.start()
        
        received = []
        
        async def handler(event):
            received.append(event)
        
        sub = bus.subscribe("test.event", handler)
        
        event = Event(event_type="test.event", data={"value": 42})
        await bus.publish(event)
        
        await asyncio.sleep(0.01)
        
        assert len(received) == 1
        assert received[0].data["value"] == 42
        
        await bus.unsubscribe(sub)
        await bus.shutdown()
    
    @pytest.mark.asyncio
    async def test_multiple_subscribers(self):
        """Test multiple subscribers receive event."""
        bus = EventBus()
        await bus.start()
        
        received1 = []
        received2 = []
        
        async def handler1(event):
            received1.append(event)
        
        async def handler2(event):
            received2.append(event)
        
        bus.subscribe("multi.event", handler1)
        bus.subscribe("multi.event", handler2)
        
        await bus.publish(Event(event_type="multi.event", data="test"))
        await asyncio.sleep(0.01)
        
        assert len(received1) == 1
        assert len(received2) == 1
        
        await bus.shutdown()
    
    @pytest.mark.asyncio
    async def test_error_not_swallowed(self):
        """Test errors in handlers are not swallowed."""
        bus = EventBus()
        await bus.start()
        
        async def failing_handler(event):
            raise ValueError("Handler error")
        
        bus.subscribe("error.event", failing_handler)
        
        # Should raise EventBusError
        with pytest.raises(EventBusError):
            await bus.publish(Event(event_type="error.event"))
        
        await bus.shutdown()
    
    @pytest.mark.asyncio
    async def test_context_management(self):
        """Test request context management."""
        bus = EventBus()
        await bus.start()
        
        bus.set_context("request_id", "req-123")
        bus.set_context("user_id", "user-456")
        
        assert bus.get_context("request_id") == "req-123"
        assert bus.get_context("user_id") == "user-456"
        assert bus.get_context("missing", "default") == "default"
        
        bus.clear_context()
        assert bus.get_context("request_id") is None
        
        await bus.shutdown()
    
    @pytest.mark.asyncio
    async def test_unsubscribe(self):
        """Test unsubscription works."""
        bus = EventBus()
        await bus.start()
        
        received = []
        
        async def handler(event):
            received.append(event)
        
        sub = bus.subscribe("unsub.event", handler)
        await bus.publish(Event(event_type="unsub.event"))
        await asyncio.sleep(0.01)
        assert len(received) == 1
        
        await bus.unsubscribe(sub)
        await bus.publish(Event(event_type="unsub.event"))
        await asyncio.sleep(0.01)
        assert len(received) == 1  # No new event received
        
        await bus.shutdown()