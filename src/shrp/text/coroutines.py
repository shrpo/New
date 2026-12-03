"""SHRP Core - Text Training Coroutines."""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from shrp.text.manager import TextManager

from shrp.text.schemas import TrainRequest

_TORCH_NOT_INSTALLED_MSG = "torch is not installed; pip install -e .[training]"


class CheckpointNotFoundError(FileNotFoundError):
    """Raised when a checkpoint is not found."""

    def __init__(self, version_id: UUID) -> None:
        super().__init__(f"Checkpoint not found: {version_id}")


class PromptCharNotInVocabError(ValueError):
    """Raised when a prompt character is not in the model vocabulary."""

    def __init__(self, ch: str) -> None:
        super().__init__(f"Prompt character not in vocab: {ch!r}")


def _validate_uuid(component: str) -> None:
    """Validate a UUID string, raising ValueError if invalid."""
    try:
        UUID(component)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"Invalid UUID: {component}") from exc  # noqa: TRY003


async def train_text(  # noqa: PLR0913, PLR0917
    dataset_id: UUID,
    train_config: TrainRequest,
    task_manager: Any,  # noqa: ARG001
    task_id: str,
    text_manager: TextManager,
    dataset_store: Any,
    checkpoint_dir: Path,
) -> dict:
    """Train a char-level GPT model on a dataset."""
    _validate_uuid(str(dataset_id))

    cancel_event = threading.Event()
    if task_id in text_manager._cancel_events:
        cancel_event = text_manager._cancel_events[task_id]
    else:
        text_manager._cancel_events[task_id] = cancel_event
    text_manager._active_training = task_id

    text_manager._progress[task_id] = {"status": "running", "step": 0, "loss": None}

    def _train() -> None:
        text = dataset_store.get(str(dataset_id))
        if text is None:
            text_manager._progress[task_id] = {
                "status": "failed",
                "error": f"Dataset not found: {dataset_id}",
            }
            return

        if cancel_event.is_set():
            text_manager._progress[task_id] = {"status": "cancelled"}
            return

        try:
            import torch  # noqa: F401, PLC0415, I001
            from shrp.text.checkpoint import save_checkpoint  # noqa: PLC0415
            from shrp.text.model import CharGPT  # noqa: PLC0415
            from shrp.text.trainer import TextTrainer  # noqa: PLC0415
        except ImportError:
            text_manager._progress[task_id] = {
                "status": "failed",
                "error": _TORCH_NOT_INSTALLED_MSG,
            }
            return

        vocab = sorted(set(text))
        model = CharGPT(
            vocab_size=len(vocab),
            block_size=train_config.block_size,
            embedding_dim=train_config.embedding_dim,
            num_layers=train_config.num_layers,
            num_heads=train_config.num_heads,
            seed=42,
        )

        class _TrainConfig:
            seed = 42
            default_block_size = train_config.block_size

        trainer = TextTrainer(
            model=model,
            dataset_text=text,
            config=_TrainConfig(),
            cancel_event=cancel_event,
            deterministic=True,
        )

        def callback(progress: dict) -> None:
            text_manager._progress[task_id] = {
                "status": "running",
                "epoch": progress["epoch"],
                "step": progress["step"],
                "loss": progress["loss"],
            }

        trainer.train(callback)

        version_id = uuid.uuid4()
        checkpoint_path = checkpoint_dir / f"{version_id}.pt"
        save_checkpoint(
            model,
            version_id,
            checkpoint_path,
            train_config,
            vocab_size=len(vocab),
            block_size=train_config.block_size,
            embedding_dim=train_config.embedding_dim,
            num_layers=train_config.num_layers,
            num_heads=train_config.num_heads,
            vocab_chars=vocab,
        )

        text_manager._progress[task_id] = {
            "status": "completed",
            "version_id": str(version_id),
        }

    try:
        await asyncio.to_thread(_train)
    finally:
        cancel_event.set()
        text_manager._active_training = None

    return text_manager._progress.get(task_id, {})


async def generate_text(  # noqa: PLR0913
    version_id: UUID,
    prompt: str,
    max_new_tokens: int,
    text_manager: TextManager,  # noqa: ARG001
    checkpoint_dir: Path,
) -> str:
    """Generate text from a trained model checkpoint."""
    _validate_uuid(str(version_id))

    checkpoint_path = checkpoint_dir / f"{version_id}.pt"
    if not checkpoint_path.exists():
        raise CheckpointNotFoundError(version_id)

    def _generate() -> str:
        try:
            import torch  # noqa: F401, PLC0415, I001
            from shrp.text.checkpoint import load_checkpoint  # noqa: PLC0415
        except ImportError:
            raise RuntimeError(_TORCH_NOT_INSTALLED_MSG) from None

        meta_path = checkpoint_path.with_suffix(".meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        vocab_size = meta.get("vocab_size", 50)
        block_size = meta.get("block_size", 16)

        from shrp.text.model import CharGPT  # noqa: PLC0415

        model = CharGPT(
            vocab_size=vocab_size,
            block_size=block_size,
            embedding_dim=meta.get("embedding_dim", 8),
            num_layers=meta.get("num_layers", 1),
            num_heads=meta.get("num_heads", 2),
            seed=42,
        )

        load_checkpoint(model, str(checkpoint_path))

        vocab_chars = meta.get("vocab_chars") or [chr(i) for i in range(vocab_size)]
        stoi = {ch: i for i, ch in enumerate(vocab_chars)}

        for ch in prompt:
            if ch not in stoi:
                raise PromptCharNotInVocabError(ch)

        idx = torch.tensor([[stoi[ch] for ch in prompt]], dtype=torch.long)
        out = model.generate(idx, max_new_tokens=max_new_tokens, temperature=1.0)
        itos = dict(enumerate(vocab_chars))
        return "".join(itos[int(t)] for t in out[0].tolist())

    return await asyncio.to_thread(_generate)
