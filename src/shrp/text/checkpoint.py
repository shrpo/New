"""SHRP Core - Text Checkpoint Save/Load."""

import json
from pathlib import Path
from uuid import UUID

import torch


class InvalidUUIDPathComponentError(ValueError):
    """Raised when a path component is not a valid UUID."""

    def __init__(self, component: str) -> None:
        super().__init__(f"Invalid UUID path component: {component}")


def save_checkpoint(
    model: torch.nn.Module,
    version_id: UUID,
    path: str | Path,
    config: object,
) -> None:
    """Save model state_dict and metadata to disk."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    torch.save(model.state_dict(), str(path))

    meta_path = path.with_suffix(".meta.json")
    meta = {
        "version_id": str(version_id),
        "vocab_size": getattr(config, "vocab_size", None),
        "block_size": getattr(config, "default_block_size", None),
        "embedding_dim": getattr(config, "default_embedding_dim", None),
        "num_layers": getattr(config, "default_num_layers", None),
        "num_heads": getattr(config, "default_num_heads", None),
    }
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def load_checkpoint(model: torch.nn.Module, path: str | Path) -> None:
    """Load model state_dict from disk."""
    path = Path(path)
    state_dict = torch.load(str(path), weights_only=True)
    model.load_state_dict(state_dict)


def validate_uuid_path_component(component: str) -> None:
    """Reject non-UUID path components."""
    try:
        UUID(component)
    except (ValueError, AttributeError) as exc:
        raise InvalidUUIDPathComponentError(component) from exc
