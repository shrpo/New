"""SHRP Core - Text Module Schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class TextEntryCreate(BaseModel):
    """Request to create a text entry."""

    text: str = Field(..., max_length=1024 * 1024, description="Text content, max 1 MB")


class TextEntryResponse(BaseModel):
    """Response for a single text entry (full text)."""

    id: UUID
    text: str
    char_count: int
    created_at: datetime


class TextListResponse(BaseModel):
    """Response for text entry list (metadata only, no full text)."""

    id: UUID
    char_count: int
    created_at: datetime
    preview: str


class TextDeleteResponse(BaseModel):
    """Response for text entry deletion."""

    id: UUID
    deleted: bool


class TrainRequest(BaseModel):
    """Request to train a char-level GPT model."""

    dataset_id: UUID
    block_size: int = Field(default=64, ge=1, le=512)
    embedding_dim: int = Field(default=32, ge=8, le=256)
    num_layers: int = Field(default=3, ge=1, le=12)
    num_heads: int = Field(default=4, ge=1, le=16)
    epochs: int = Field(default=1, ge=1, le=100)
    lr: float = Field(default=0.001, gt=0, le=1.0)
    time_limit: int = Field(default=600, ge=1, le=3600, description="Max training time in seconds")


class TrainResponse(BaseModel):
    """Response from training submission."""

    task_id: str


class GenerateRequest(BaseModel):
    """Request to generate text from a trained model."""

    version_id: UUID
    prompt: str = Field(..., max_length=1024)
    max_new_tokens: int = Field(default=50, ge=1, le=1000)


class GenerateResponse(BaseModel):
    """Response from text generation."""

    generated_text: str
