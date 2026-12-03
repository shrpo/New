"""SHRP Core - Torch-Free UUID Validation."""

from uuid import UUID


class InvalidUUIDError(ValueError):
    """Raised when a UUID string is invalid."""

    def __init__(self, component: str) -> None:
        super().__init__(f"Invalid UUID: {component}")


def validate_uuid(component: str) -> None:
    """Validate a UUID string, raising InvalidUUIDError if invalid."""
    try:
        UUID(component)
    except (ValueError, AttributeError) as exc:
        raise InvalidUUIDError(component) from exc
