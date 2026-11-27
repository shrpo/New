"""SHRP Core - API Routes."""

from fastapi import APIRouter, HTTPException, BackgroundTasks
from typing import Any, Dict, List

from .schemas import (
    TaskSubmitRequest, TaskSubmitResponse, TaskStatusResponse,
    TaskResultResponse, HealthResponse, MemoryStoreRequest,
    MemoryGetRequest, MemoryQueryRequest, MemoryEntryResponse,
    DecisionRequest, DecisionResponse,
)

router = APIRouter()

# These will be set by the server
engine = None


def set_engine(e):
    global engine
    engine = e


@router.post("/tasks", response_model=TaskSubmitResponse)
async def submit_task(request: TaskSubmitRequest):
    """Submit a task for execution."""
    if not engine or not engine.is_running:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    task_manager = engine.get_component("tasks")
    if not task_manager:
        raise HTTPException(status_code=503, detail="Task manager not available")
    
    # For now, we can't execute arbitrary coroutines from HTTP
    # This would need a registered coroutine registry
    # Return error for now
    raise HTTPException(
        status_code=501,
        detail="Direct coroutine execution not implemented. Use registered tasks."
    )


@router.get("/tasks/{task_id}", response_model=TaskStatusResponse)
async def get_task_status(task_id: str):
    """Get task status."""
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    task_manager = engine.get_component("tasks")
    if not task_manager:
        raise HTTPException(status_code=503, detail="Task manager not available")
    
    task_info = task_manager.get_task(task_id)
    if not task_info:
        raise HTTPException(status_code=404, detail="Task not found")
    
    return TaskStatusResponse(
        task_id=task_info.task.task_id,
        status=task_info.status.value,
        result=task_info.result,
        error=str(task_info.error) if task_info.error else None,
        created_at=task_info.task.created_at,
        started_at=task_info.started_at,
        completed_at=task_info.completed_at,
        worker_id=task_info.worker_id,
    )


@router.get("/tasks/{task_id}/result", response_model=TaskResultResponse)
async def get_task_result(task_id: str):
    """Get task result."""
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    task_manager = engine.get_component("tasks")
    if not task_manager:
        raise HTTPException(status_code=503, detail="Task manager not available")
    
    result = task_manager.get_result(task_id)
    task_info = task_manager.get_task(task_id)
    
    if not task_info:
        raise HTTPException(status_code=404, detail="Task not found")
    
    return TaskResultResponse(
        task_id=task_id,
        status=task_info.status.value,
        result=result,
        error=str(task_info.error) if task_info.error else None,
        execution_time=0.0,  # Would need to track this
    )


@router.post("/memory", response_model=MemoryEntryResponse)
async def store_memory(request: MemoryStoreRequest):
    """Store a memory entry."""
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    memory = engine.get_component("memory")
    if not memory:
        raise HTTPException(status_code=503, detail="Memory manager not available")
    
    from ..memory.models import MemoryEntry
    from uuid import uuid4
    from datetime import datetime
    
    entry = MemoryEntry(
        id=str(uuid4()),
        key=request.key,
        value=request.value,
        tags=request.tags,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    
    await memory.store(entry)
    
    return MemoryEntryResponse(
        id=entry.id,
        key=entry.key,
        value=entry.value,
        tags=entry.tags,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


@router.get("/memory/{key}", response_model=MemoryEntryResponse)
async def get_memory(key: str):
    """Get a memory entry by key."""
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    memory = engine.get_component("memory")
    if not memory:
        raise HTTPException(status_code=503, detail="Memory manager not available")
    
    entry = await memory.get(key)
    if not entry:
        raise HTTPException(status_code=404, detail="Memory not found")
    
    return MemoryEntryResponse(
        id=entry.id,
        key=entry.key,
        value=entry.value,
        tags=entry.tags,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


@router.post("/memory/query", response_model=List[MemoryEntryResponse])
async def query_memory(request: MemoryQueryRequest):
    """Query memory entries."""
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    memory = engine.get_component("memory")
    if not memory:
        raise HTTPException(status_code=503, detail="Memory manager not available")
    
    from ..memory.models import MemoryQuery
    
    query = MemoryQuery(
        key=request.key,
        tags=request.tags,
        limit=request.limit,
        offset=request.offset,
    )
    
    entries = await memory.query(query)
    
    return [
        MemoryEntryResponse(
            id=e.id,
            key=e.key,
            value=e.value,
            tags=e.tags,
            created_at=e.created_at,
            updated_at=e.updated_at,
        )
        for e in entries
    ]


@router.post("/decision", response_model=DecisionResponse)
async def make_decision(request: DecisionRequest):
    """Make a decision."""
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    decision = engine.get_component("decision")
    if not decision:
        raise HTTPException(status_code=503, detail="Decision system not available")
    
    from ..decision.models import DecisionRequest as DecisionRequestModel
    
    req = DecisionRequestModel(
        context=request.context,
        options=request.options,
        criteria=request.criteria,
        metadata=request.metadata,
    )
    
    result = await decision.decide(req)
    
    return DecisionResponse(
        decision=result.decision,
        confidence=result.confidence,
        reasoning=result.reasoning,
        metadata=result.metadata,
    )


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    if not engine:
        return HealthResponse(
            healthy=False,
            state="uninitialized",
            components={},
            details={"error": "Engine not initialized"}
        )
    
    health = engine.health_check()
    return HealthResponse(
        healthy=health.healthy,
        state=health.state.value,
        components=health.components,
        details=health.details,
    )


@router.get("/stats")
async def get_stats():
    """Get system statistics."""
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not running")
    
    stats = {}
    
    task_manager = engine.get_component("tasks")
    if task_manager:
        stats["tasks"] = {
            "queue": task_manager.queue_stats,
            "results": task_manager.result_store_stats,
            "workers": task_manager.worker_stats,
        }
    
    memory = engine.get_component("memory")
    if memory:
        stats["memory"] = {
            "count": await memory.count(),
        }
    
    return stats