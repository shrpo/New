"""SHRP Core - API Schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TaskSubmitRequest(BaseModel):
    """Request to submit a task."""

    coro_name: str = Field(..., description="Name of coroutine to execute")
    args: list[Any] = Field(default_factory=list)
    kwargs: dict[str, Any] = Field(default_factory=dict)
    task_id: str | None = None
    priority: int = Field(default=50, ge=0, le=200)
    timeout: float | None = Field(default=None, gt=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskSubmitResponse(BaseModel):
    """Response from task submission."""

    task_id: str
    status: str
    message: str = "Task submitted successfully"


class TaskStatusResponse(BaseModel):
    """Task status response."""

    task_id: str
    status: str
    result: Any | None = None
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    worker_id: str | None = None


class TaskResultResponse(BaseModel):
    """Task result response."""

    task_id: str
    status: str
    result: Any | None = None
    error: str | None = None
    execution_time: float = 0.0


class HealthResponse(BaseModel):
    """Health check response."""

    healthy: bool
    state: str
    components: dict[str, bool]
    details: dict[str, Any] = {}


class MemoryStoreRequest(BaseModel):
    """Request to store memory."""

    key: str
    value: Any
    tags: list[str] = []


class MemoryGetRequest(BaseModel):
    """Request to get memory."""

    key: str


class MemoryQueryRequest(BaseModel):
    """Request to query memory."""

    key: str | None = None
    tags: list[str] | None = None
    limit: int = Field(default=100, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


class MemoryEntryResponse(BaseModel):
    """Memory entry response."""

    id: str
    key: str
    value: Any
    tags: list[str]
    created_at: datetime
    updated_at: datetime


class DecisionRequest(BaseModel):
    """Decision request."""

    context: dict[str, Any]
    options: list[Any]
    criteria: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


class DecisionResponse(BaseModel):
    """Decision response."""

    decision: Any
    confidence: float
    reasoning: str = ""
    metadata: dict[str, Any] | None = None
