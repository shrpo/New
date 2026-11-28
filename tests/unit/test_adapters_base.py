"""SHRP Core - Adapter Base Tests."""

import pytest

from shrp.adapters import Adapter, AdapterRegistry


class _TestAdapter(Adapter):
    """Concrete test adapter."""

    def __init__(self, adapter_id: str, config: dict | None = None) -> None:
        super().__init__(adapter_id, config)
        self.initialize_called = False
        self.shutdown_called = False
        self.execute_calls: list[tuple[object, dict]] = []

    async def initialize(self) -> None:
        self.initialize_called = True
        self._initialized = True

    async def shutdown(self) -> None:
        self.shutdown_called = True
        self._initialized = False

    async def execute(self, input_data: object, **kwargs: object) -> object:
        self.execute_calls.append((input_data, kwargs))
        return input_data


class _IncompleteAdapter(Adapter):
    """Adapter missing the execute abstract method."""

    async def initialize(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None


class TestAdapterAbstractMethods:
    """Test Adapter abstract interface."""

    def test_cannot_instantiate_abstract_adapter(self):
        """Adapter cannot be instantiated directly."""
        with pytest.raises(TypeError, match="abstract method"):
            Adapter("adapter-1")

    def test_subclass_must_implement_all_abstract_methods(self):
        """Subclasses missing an abstract method cannot be instantiated."""
        with pytest.raises(TypeError, match="abstract method"):
            _IncompleteAdapter("adapter-1")

    def test_concrete_adapter_can_be_instantiated(self):
        """A concrete subclass can be instantiated."""
        adapter = _TestAdapter("adapter-1")
        assert adapter.adapter_id == "adapter-1"
        assert adapter.config == {}
        assert adapter.is_initialized is False


class TestAdapterHealthCheck:
    """Test Adapter.health_check."""

    def test_health_check_false_before_initialize(self):
        """health_check returns False before initialize."""
        adapter = _TestAdapter("adapter-1")
        assert adapter.health_check() is False
        assert adapter.is_initialized is False

    def test_health_check_true_after_initialize(self):
        """health_check returns True after initialize sets _initialized."""
        adapter = _TestAdapter("adapter-1")
        adapter._initialized = True
        assert adapter.health_check() is True
        assert adapter.is_initialized is True


class TestAdapterRegistryRegisterUnregisterGetList:
    """Test AdapterRegistry register, unregister, get, list_adapters."""

    def test_register_and_get(self):
        """Registering an adapter makes it retrievable by ID."""
        registry = AdapterRegistry()
        adapter = _TestAdapter("adapter-1")
        registry.register(adapter)
        assert registry.get("adapter-1") is adapter

    def test_get_unknown_returns_none(self):
        """get returns None for an unregistered adapter ID."""
        registry = AdapterRegistry()
        assert registry.get("missing") is None

    def test_list_adapters(self):
        """list_adapters returns all registered adapter IDs."""
        registry = AdapterRegistry()
        assert registry.list_adapters() == []
        registry.register(_TestAdapter("adapter-1"))
        registry.register(_TestAdapter("adapter-2"))
        assert sorted(registry.list_adapters()) == ["adapter-1", "adapter-2"]

    def test_unregister_returns_true(self):
        """unregister removes the adapter and returns True."""
        registry = AdapterRegistry()
        adapter = _TestAdapter("adapter-1")
        registry.register(adapter)
        assert registry.unregister("adapter-1") is True
        assert registry.get("adapter-1") is None
        assert registry.list_adapters() == []

    def test_unregister_unknown_returns_false(self):
        """unregister returns False for an unknown adapter ID."""
        registry = AdapterRegistry()
        assert registry.unregister("missing") is False

    def test_duplicate_registration_raises(self):
        """Registering the same adapter ID twice raises ValueError."""
        registry = AdapterRegistry()
        registry.register(_TestAdapter("adapter-1"))
        with pytest.raises(ValueError, match="already registered"):
            registry.register(_TestAdapter("adapter-1"))


class TestAdapterRegistryInitializeShutdown:
    """Test AdapterRegistry initialize and shutdown."""

    @pytest.mark.asyncio
    async def test_initialize_calls_all_adapters(self):
        """initialize calls initialize on every registered adapter."""
        registry = AdapterRegistry()
        adapter_1 = _TestAdapter("adapter-1")
        adapter_2 = _TestAdapter("adapter-2")
        registry.register(adapter_1)
        registry.register(adapter_2)

        await registry.initialize()

        assert adapter_1.initialize_called
        assert adapter_2.initialize_called
        assert adapter_1.is_initialized
        assert adapter_2.is_initialized

    @pytest.mark.asyncio
    async def test_initialize_is_idempotent(self):
        """Calling initialize twice does not re-initialize adapters."""
        registry = AdapterRegistry()
        adapter = _TestAdapter("adapter-1")
        registry.register(adapter)

        await registry.initialize()
        await registry.initialize()

        assert adapter.initialize_called

    @pytest.mark.asyncio
    async def test_shutdown_calls_all_adapters(self):
        """shutdown calls shutdown on every registered adapter."""
        registry = AdapterRegistry()
        adapter_1 = _TestAdapter("adapter-1")
        adapter_2 = _TestAdapter("adapter-2")
        registry.register(adapter_1)
        registry.register(adapter_2)
        await registry.initialize()

        await registry.shutdown()

        assert adapter_1.shutdown_called
        assert adapter_2.shutdown_called
        assert not adapter_1.is_initialized
        assert not adapter_2.is_initialized

    @pytest.mark.asyncio
    async def test_shutdown_swallows_adapter_errors(self):
        """shutdown continues even if one adapter raises."""
        registry = AdapterRegistry()
        failing = _TestAdapter("failing")
        healthy = _TestAdapter("healthy")
        registry.register(failing)
        registry.register(healthy)
        await registry.initialize()

        async def boom() -> None:
            raise RuntimeError

        failing.shutdown = boom

        await registry.shutdown()

        assert healthy.shutdown_called

    @pytest.mark.asyncio
    async def test_initialize_registered_after_initialize_not_initialized(self):
        """Adapters registered after initialize are not auto-initialized."""
        registry = AdapterRegistry()
        await registry.initialize()
        adapter = _TestAdapter("adapter-1")
        registry.register(adapter)
        assert not adapter.initialize_called


class TestAdapterRegistryHealthCheck:
    """Test AdapterRegistry.health_check."""

    def test_health_check_false_before_initialize(self):
        """health_check returns False before registry initialize."""
        registry = AdapterRegistry()
        assert registry.health_check() is False

    @pytest.mark.asyncio
    async def test_health_check_true_after_initialize(self):
        """health_check returns True after initialize with healthy adapters."""
        registry = AdapterRegistry()
        registry.register(_TestAdapter("adapter-1"))
        registry.register(_TestAdapter("adapter-2"))
        await registry.initialize()
        assert registry.health_check() is True

    @pytest.mark.asyncio
    async def test_health_check_false_when_adapter_unhealthy(self):
        """health_check returns False if any adapter is unhealthy."""
        registry = AdapterRegistry()
        healthy = _TestAdapter("healthy")
        unhealthy = _TestAdapter("unhealthy")
        registry.register(healthy)
        registry.register(unhealthy)
        await registry.initialize()

        unhealthy._initialized = False

        assert registry.health_check() is False

    def test_health_check_false_empty_registry(self):
        """health_check returns False for an uninitialized empty registry."""
        registry = AdapterRegistry()
        assert registry.health_check() is False
