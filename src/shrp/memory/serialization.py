"""SHRP Core - Safe JSON Serialization."""

import json
from datetime import datetime
from typing import Any
from uuid import UUID


class SafeJSONEncoder(json.JSONEncoder):
    """JSON encoder that handles common non-serializable types."""
    
    def default(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, set):
            return list(obj)
        if isinstance(obj, tuple):
            return list(obj)
        if isinstance(obj, bytes):
            return obj.decode("utf-8", errors="replace")
        # Handle objects with __dict__
        if hasattr(obj, "__dict__"):
            return obj.__dict__
        # Fallback to string representation
        return str(obj)


def safe_json_dumps(obj: Any, **kwargs: Any) -> str:
    """Serialize to JSON with safe encoder."""
    return json.dumps(obj, cls=SafeJSONEncoder, **kwargs)


def safe_json_loads(s: str, **kwargs: Any) -> Any:
    """Deserialize from JSON."""
    return json.loads(s, **kwargs)