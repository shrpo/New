"""SHRP Core - Text Checkpoint Save/Load."""

import json
from pathlib import Path
from typing import cast
from uuid import UUID

import torch


class InvalidUUIDPathComponentError(ValueError):
    """Raised when a path component is not a valid UUID."""

    def __init__(self, component: str) -> None:
        super().__init__(f"Invalid UUID path component: {component}")


def save_checkpoint(  # noqa: PLR0913, PLR0917
    model: torch.nn.Module,
    version_id: UUID,
    path: str | Path,
    config: object,
    vocab_size: int | None = None,
    block_size: int | None = None,
    embedding_dim: int | None = None,
    num_layers: int | None = None,
    num_heads: int | None = None,
    vocab_chars: list[str] | None = None,
) -> None:
    """Save model state_dict and metadata to disk."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    torch.save(model.state_dict(), str(path))

    meta_path = path.with_suffix(".meta.json")
    vs = vocab_size if vocab_size is not None else getattr(config, "vocab_size", None)  # noqa: E501
    bs = (
        block_size
        if block_size is not None
        else _config_attr(config, "default_block_size", "block_size")
    )  # noqa: E501
    ed = (
        embedding_dim
        if embedding_dim is not None
        else _config_attr(config, "default_embedding_dim", "embedding_dim")
    )  # noqa: E501
    nl = (
        num_layers
        if num_layers is not None
        else _config_attr(config, "default_num_layers", "num_layers")
    )  # noqa: E501
    nh = (
        num_heads
        if num_heads is not None
        else _config_attr(config, "default_num_heads", "num_heads")
    )  # noqa: E501
    meta = {
        "version_id": str(version_id),
        "vocab_size": vs,
        "block_size": bs,
        "embedding_dim": ed,
        "num_layers": nl,
        "num_heads": nh,
        "vocab_chars": vocab_chars,
    }
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def _config_attr(config: object, *names: str) -> object | None:
    """Return the first non-None attribute from config matching any name."""
    for name in names:
        value = getattr(config, name, None)
        if value is not None:
            return cast(object, value)
    return None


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
