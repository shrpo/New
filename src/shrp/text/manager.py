"""SHRP Core - Text Manager."""

import threading
from pathlib import Path
from typing import Any
from uuid import UUID

from shrp.text.coroutines import generate_text, train_text
from shrp.text.dataset import TextDataset
from shrp.text.schemas import TrainRequest

_MAX_PROGRESS_ENTRIES = 100


class TextManager:
    """
    Text module manager.

    Manages dataset storage, checkpoints, and training lifecycle without
    importing torch at module top.
    """

    def __init__(self, storage_path: str | Path = "data/text") -> None:
        self._storage_path = Path(storage_path)
        self._initialized = False
        self._active_training: str | None = None
        self._progress: dict[str, dict] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._dataset: TextDataset | None = None
        self._registry: Any = None

    @property
    def storage_path(self) -> Path:
        """Return the storage path."""
        return self._storage_path

    @property
    def initialized(self) -> bool:
        """Return whether the manager is initialized."""
        return self._initialized

    async def initialize(self) -> None:
        """Initialize storage directories and dataset store."""
        if self._initialized:
            return

        self._storage_path.mkdir(parents=True, exist_ok=True)
        (self._storage_path / "datasets").mkdir(parents=True, exist_ok=True)
        (self._storage_path / "checkpoints").mkdir(parents=True, exist_ok=True)

        self._dataset = TextDataset(self._storage_path / "datasets")

        self._initialized = True

    async def register_coroutines(self, registry: Any, task_manager: Any) -> None:
        """Register text training coroutines with the coroutine registry."""
        self._registry = registry
        checkpoint_dir = self._storage_path / "checkpoints"

        async def train_wrapper(dataset_id: UUID, train_config: TrainRequest, task_id: str) -> dict:
            return await train_text(
                dataset_id=dataset_id,
                train_config=train_config,
                task_manager=task_manager,
                task_id=task_id,
                text_manager=self,
                dataset_store=self._dataset,
                checkpoint_dir=checkpoint_dir,
            )

        async def generate_wrapper(version_id: UUID, prompt: str, max_new_tokens: int) -> str:
            return await generate_text(
                version_id=version_id,
                prompt=prompt,
                max_new_tokens=max_new_tokens,
                text_manager=self,
                checkpoint_dir=checkpoint_dir,
            )

        registry.register(
            "train_text",
            train_wrapper,
            description="Train a char-level GPT model on a text dataset",
        )
        registry.register(
            "generate_text",
            generate_wrapper,
            description="Generate text from a trained model checkpoint",
        )

    async def shutdown(self) -> None:
        """Shutdown: cancel all running training, clear progress."""
        for event in self._cancel_events.values():
            event.set()
        self._progress.clear()
        self._active_training = None
        self._initialized = False

    def health_check(self) -> bool:
        """Return initialization status."""
        return self._initialized

    def get_progress(self, task_id: str) -> dict[str, Any] | None:
        """Return progress entry for a task, or None."""
        try:
            UUID(task_id)
        except (ValueError, AttributeError):
            return None
        return self._progress.get(task_id)

    def cancel_training(self, task_id: str) -> bool:
        """Signal cancellation for a training task. Returns True if event existed."""
        try:
            UUID(task_id)
        except (ValueError, AttributeError):
            return False
        event = self._cancel_events.get(task_id)
        if event is not None:
            event.set()
            return True
        return False

    def _record_progress(self, task_id: str, entry: dict[str, Any]) -> None:
        """Record progress entry with FIFO cap of 100."""
        self._progress[task_id] = entry
        if len(self._progress) > _MAX_PROGRESS_ENTRIES:
            oldest = next(iter(self._progress))
            del self._progress[oldest]
