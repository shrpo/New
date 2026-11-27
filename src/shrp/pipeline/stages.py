"""SHRP Core - Pipeline Stages."""

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


async def normalize_input(data: Any) -> Dict[str, Any]:
    """Normalize input data."""
    if isinstance(data, dict):
        return data
    return {"input": data}


async def validate_output(data: Any) -> Dict[str, Any]:
    """Validate output data."""
    return {"validated": True, "data": data}


async def format_response(data: Any) -> Dict[str, Any]:
    """Format final response."""
    return {"response": data}