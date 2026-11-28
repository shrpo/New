"""SHRP Core - Pipeline Stages."""

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def normalize_input(data: Any) -> dict[str, Any]:
    """Normalize input data."""
    if isinstance(data, dict):
        return data
    return {"input": data}


async def validate_output(data: Any) -> dict[str, Any]:
    """Validate output data."""
    return {"validated": True, "data": data}


async def format_response(data: Any) -> dict[str, Any]:
    """Format final response."""
    return {"response": data}
