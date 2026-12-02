"""SHRP Core - Text Package."""

from .config import TextConfig
from .dataset import TextDataset
from .manager import TextManager
from .schemas import (
    GenerateRequest,
    GenerateResponse,
    TextDeleteResponse,
    TextEntryCreate,
    TextEntryResponse,
    TextListResponse,
    TrainRequest,
    TrainResponse,
)

__all__ = [
    "TextConfig",
    "TextDataset",
    "TextManager",
    "GenerateRequest",
    "GenerateResponse",
    "TextDeleteResponse",
    "TextEntryCreate",
    "TextEntryResponse",
    "TextListResponse",
    "TrainRequest",
    "TrainResponse",
]
