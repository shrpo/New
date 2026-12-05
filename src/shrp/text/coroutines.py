"""SHRP Core - Text Training Coroutines."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from shrp.text.manager import TextManager

from shrp.text.schemas import TrainRequest
from shrp.text.validation import validate_uuid


class CheckpointNotFoundError(FileNotFoundError):
    """Raised when a checkpoint is not found."""

    def __init__(self, version_id: UUID) -> None:
        super().__init__(f"Checkpoint not found: {version_id}")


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
    validate_uuid(str(dataset_id))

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

        from shrp.text.trainer import run_training  # noqa: PLC0415

        def callback(progress: dict) -> None:
            text_manager._progress[task_id] = {
                "status": "running",
                "epoch": progress["epoch"],
                "step": progress["step"],
                "loss": progress["loss"],
                "total_epochs": progress.get("total_epochs"),
                "total_steps": progress.get("total_steps"),
                "steps_per_epoch": progress.get("steps_per_epoch"),
                "loss_history": progress.get("loss_history", []),
                "elapsed_seconds": progress.get("elapsed_seconds"),
                "stopped_by_time_limit": progress.get("stopped_by_time_limit", False),
            }

        result = run_training(
            text=text,
            train_config=train_config,
            checkpoint_dir=checkpoint_dir,
            cancel_event=cancel_event,
            progress_callback=callback,
        )
        existing = text_manager._progress.get(task_id, {})
        merged = dict(existing)
        merged.update(result)
        if "loss_history" in result:
            merged["loss_history"] = result["loss_history"]
        if "loss" in result:
            merged["loss"] = result["loss"]
        if "total_epochs" in result:
            merged["total_epochs"] = result["total_epochs"]
        if "stopped_by_time_limit" in result:
            merged["stopped_by_time_limit"] = result["stopped_by_time_limit"]
        text_manager._progress[task_id] = merged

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
    validate_uuid(str(version_id))

    checkpoint_path = checkpoint_dir / f"{version_id}.pt"
    if not checkpoint_path.exists():
        raise CheckpointNotFoundError(version_id)

    def _generate() -> str:
        from shrp.text.checkpoint import generate_from_checkpoint  # noqa: PLC0415

        return generate_from_checkpoint(
            checkpoint_path=checkpoint_path,
            prompt=prompt,
            max_new_tokens=max_new_tokens,
        )

    return await asyncio.to_thread(_generate)
