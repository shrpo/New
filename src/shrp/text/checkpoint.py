"""SHRP Core - Text Checkpoint Save/Load."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, cast
from uuid import UUID

from shrp.text.validation import validate_uuid

if TYPE_CHECKING:
    import torch

_TORCH_NOT_INSTALLED_MSG = "torch is not installed; pip install -e .[training]"


class PromptCharNotInVocabError(ValueError):
    """Raised when a prompt character is not in the model vocabulary."""

    def __init__(self, ch: str) -> None:
        super().__init__(f"Prompt character not in vocab: {ch!r}")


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
    final_loss: float | None = None,
) -> None:
    """Save model state_dict and metadata to disk."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    import torch  # noqa: PLC0415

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
        "final_loss": final_loss,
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
    import torch  # noqa: PLC0415

    state_dict = torch.load(str(path), weights_only=True)
    model.load_state_dict(state_dict)


def validate_uuid_path_component(component: str) -> None:
    """Reject non-UUID path components."""
    validate_uuid(component)


def generate_from_checkpoint(  # noqa: PLR0913
    checkpoint_path: str | Path,
    prompt: str,
    max_new_tokens: int,
) -> str:
    """Generate text from a trained checkpoint file on disk."""
    try:
        from shrp.text.model import CharGPT  # noqa: PLC0415
    except ImportError:
        raise RuntimeError(_TORCH_NOT_INSTALLED_MSG) from None

    import torch  # noqa: PLC0415

    checkpoint_path = Path(checkpoint_path)
    meta_path = checkpoint_path.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    vocab_size = meta.get("vocab_size", 50)
    block_size = meta.get("block_size", 16)

    model = CharGPT(
        vocab_size=vocab_size,
        block_size=block_size,
        embedding_dim=meta.get("embedding_dim", 8),
        num_layers=meta.get("num_layers", 1),
        num_heads=meta.get("num_heads", 2),
        seed=42,
    )

    load_checkpoint(model, str(checkpoint_path))
    model.eval()

    vocab_chars = meta.get("vocab_chars") or [chr(i) for i in range(vocab_size)]
    stoi = {ch: i for i, ch in enumerate(vocab_chars)}

    for ch in prompt:
        if ch not in stoi:
            raise PromptCharNotInVocabError(ch)

    idx = torch.tensor([[stoi[ch] for ch in prompt]], dtype=torch.long)
    out = model.generate(idx, max_new_tokens=max_new_tokens, temperature=1.0)
    itos = dict(enumerate(vocab_chars))
    return "".join(itos[int(t)] for t in out[0].tolist())
