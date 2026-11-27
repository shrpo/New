"""SHRP Core - API Schemas."""

from pydantic import BaseModel, Field
from typing import Any, Optional, List
from datetime import datetime


class TaskSubmitRequest(BaseModel):
    """Request to submit a task."""
    coro_name: str = Field(..., description="Name of coroutine to execute")
    args: list[Any] = Field(default_factory=list)
    kwargs: dict[str, Any] = Field(default_factory=dict)
    task_id: Optional[str] = None
    priority: int = Field(default=50, ge=0, le=200)
    timeout: Optional[float] = Field(default=None, gt=0)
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
    result: Optional[Any] = None
    error: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    worker_id: Optional[str] = None


class TaskResultResponse(BaseModel):
    """Task result response."""
    task_id: str
    status: str
    result: Optional[Any] = None
    error: Optional[str] = None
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
    tags: List[str] = []


class MemoryGetRequest(BaseModel):
    """Request to get memory."""
    key: str


class MemoryQueryRequest(BaseModel):
    """Request to query memory."""
    key: Optional[str] = None
    tags: Optional[List[str]] = None
    limit: int = Field(default=100, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


class MemoryEntryResponse(BaseModel):
    """Memory entry response."""
    id: str
    key: str
    value: Any
    tags: List[str]
    created_at: datetime
    updated_at: datetime


class DecisionRequest(BaseModel):
    """Decision request."""
    context: dict[str, Any]
    options: List[Any]
    criteria: Optional[dict[str, Any]] = None
    metadata: Optional[dict[str, Any]] = None


class DecisionResponse(BaseModel):
    """Decision response."""
    decision: Any
    confidence: float
    reasoning: str = ""
    metadata: Optional[dict[str, Any]] = None