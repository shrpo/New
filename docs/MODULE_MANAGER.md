# Module Manager

## Overview

The Module Manager handles component lifecycle with:
- Dependency-aware initialization order
- Initialization lock preventing concurrent init
- Guaranteed rollback on failure (including `BaseException`)
- Graceful shutdown in reverse dependency order

## Module States

```
UNINITIALIZED → INITIALIZING → INITIALIZED → SHUTTING_DOWN → SHUTDOWN
                    ↓              ↓               ↓
                (rollback)    ERROR          (error)
```

## Initialization Lock

Prevents concurrent `initialize_all()` calls:

```python
class ModuleManager:
    def __init__(self, config: ModulesConfig):
        self._init_lock = asyncio.Lock()
        self._initialized = False
    
    async def initialize_all(self):
        async with self._init_lock:
            if self._initialized:
                return
            
            # Initialize in dependency order
            for module_id in self._get_init_order():
                await self._initialize_module(module_id)
            
            self._initialized = True
```

## Dependency Resolution

Topological sort for initialization order:

```python
def _get_initialization_order(self) -> list[str]:
    visited = set()
    order = []
    
    def visit(module_id):
        if module_id in visited:
            return
        visited.add(module_id)
        info = self._modules.get(module_id)
        if info:
            for dep in info.dependencies:
                if dep in self._modules:
                    visit(dep)
        order.append(module_id)
    
    for module_id in self._modules:
        visit(module_id)
    
    return order
```

Example:
```
module_a (no deps)
module_b (depends on a)
module_c (depends on b)

Init order: a → b → c
Shutdown order: c → b → a
```

## Guaranteed Rollback

Catches `BaseException` to handle `CancelledError`, `KeyboardInterrupt`, `SystemExit`:

```python
async def initialize_all(self):
    async with self._init_lock:
        initialized = []
        
        try:
            for module_id in order:
                await self._initialize_module(module_id)
                initialized.append(module_id)
            
            self._initialized = True
        
        except BaseException as e:  # Catches EVERYTHING
            # Rollback in reverse order
            await self._rollback_modules(initialized)
            raise
```

### Rollback Implementation

```python
async def _rollback_modules(self, initialized: list[str]):
    for module_id in reversed(initialized):
        info = self._modules.get(module_id)
        if not info:
            continue
        
        try:
            if info.state in (ModuleState.INITIALIZED, ModuleState.INITIALIZING):
                await asyncio.wait_for(
                    info.shutdown_fn(info.instance),
                    timeout=self._config.shutdown_timeout
                )
        except BaseException as e:
            logger.error(f"Rollback failed for {module_id}: {e}")
        
        self._registry.set_state(module_id, ModuleState.UNINITIALIZED)
```

## Partial Initialization Cleanup

Even if initialization fails mid-way, already-initialized modules are cleaned up:

```python
async def _initialize_module(self, module_id):
    info = self._registry.get(module_id)
    self._registry.set_state(module_id, ModuleState.INITIALIZING)
    
    try:
        await asyncio.wait_for(
            info.initialize_fn(info.instance),
            timeout=self._config.init_timeout
        )
        self._registry.set_state(module_id, ModuleState.INITIALIZED)
    except BaseException as e:
        self._registry.set_state(module_id, ModuleState.ERROR, e)
        raise
```

## Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `init_timeout` | 30.0 | Module init timeout (seconds) |
| `shutdown_timeout` | 10.0 | Module shutdown timeout (seconds) |
| `allow_concurrent_init` | False | Allow concurrent init (unsafe) |

## Registration

```python
manager.register(
    module_id="my_module",
    instance=MyModule(),
    initialize_fn=lambda m: m.initialize(),
    shutdown_fn=lambda m: m.shutdown(),
    dependencies=["other_module"]  # Optional
)
```

## Health Check

```python
def health_check(self) -> dict[str, bool]:
    return {
        module_id: info.state == ModuleState.INITIALIZED
        for module_id, info in self._registry.all_modules().items()
    }
```

## Testing Scenarios

1. **Basic init/shutdown**: Register → init_all → shutdown_all
2. **Dependencies**: A→B→C init order, C→B→A shutdown order
3. **Rollback on failure**: B fails → A rolled back
4. **Concurrent init lock**: Multiple `initialize_all()` → only one executes
5. **BaseException handling**: CancelledError during init → rollback
6. **Partial cleanup**: Module in INITIALIZING fails → cleaned up