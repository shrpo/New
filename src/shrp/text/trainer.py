"""SHRP Core - Text Trainer."""

from __future__ import annotations

import math
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import torch

from shrp.text.checkpoint import save_checkpoint

_TORCH_NOT_INSTALLED_MSG = "torch is not installed; pip install -e .[training]"

_MAX_EPOCHS = 3


class TextTooShortError(ValueError):
    """Raised when the dataset text is shorter than block_size + 1."""

    def __init__(self, needed: int, got: int) -> None:
        super().__init__(f"Text too short: need at least {needed} chars, got {got}")


class TextTrainer:
    """Trains a CharGPT model on a text dataset."""

    def __init__(
        self,
        model: torch.nn.Module,
        dataset_text: str,
        config: Any,
        cancel_event: threading.Event,
        deterministic: bool = False,
    ) -> None:
        self.model = model
        self.dataset_text = dataset_text
        self.config = config
        self.cancel_event = cancel_event
        self.deterministic = deterministic
        self.time_limit = getattr(config, "time_limit", 600)
        if not isinstance(self.time_limit, int) or self.time_limit < 1:
            self.time_limit = 600

    def train(self, progress_callback: Callable[[dict], None]) -> None:  # noqa: PLR0915
        """Run training loop, calling progress_callback with {epoch, step, loss}."""
        torch.manual_seed(self.config.seed)

        vocab = sorted(set(self.dataset_text))
        stoi = {ch: i for i, ch in enumerate(vocab)}

        block_size = getattr(self.config, "default_block_size", 64)
        batch_size = 16

        data = torch.tensor([stoi[ch] for ch in self.dataset_text], dtype=torch.long)
        n = len(data)

        if n < block_size + 1:
            raise TextTooShortError(block_size + 1, n)

        optimizer = torch.optim.Adam(self.model.parameters(), lr=0.001)

        total_epochs = getattr(self.config, "epochs", _MAX_EPOCHS)
        if not isinstance(total_epochs, int) or total_epochs < 1:
            total_epochs = _MAX_EPOCHS

        # One epoch = one pass over all training windows
        n_windows = max(1, n - block_size)
        steps_per_epoch = math.ceil(n_windows / batch_size)
        total_steps = steps_per_epoch * total_epochs

        self.loss_history: list[float] = []
        loss_history = self.loss_history
        self.start_time = time.time()
        start_time = self.start_time

        self.cancelled = False
        self.stopped_by_time_limit = False
        try:
            global_step = 0
            for epoch in range(total_epochs):
                if self.cancel_event.is_set():
                    self.cancelled = True
                    break
                if time.time() - start_time >= self.time_limit:
                    self.stopped_by_time_limit = True
                    break
                for _s in range(steps_per_epoch):
                    if self.cancel_event.is_set():
                        self.cancelled = True
                        break
                    if time.time() - start_time >= self.time_limit:
                        self.stopped_by_time_limit = True
                        break
                    ix = torch.randint(0, n_windows, (batch_size,))
                    x = torch.stack([data[i : i + block_size] for i in ix])
                    y = torch.stack([data[i + 1 : i + block_size + 1] for i in ix])

                    logits, loss = self.model(x, y)
                    if self.cancel_event.is_set():
                        self.cancelled = True
                        break
                    optimizer.zero_grad()
                    loss.backward()
                    optimizer.step()

                    global_step += 1
                    loss_val = loss.item()
                    loss_history.append(loss_val)
                    self.loss_history = loss_history
                    elapsed = time.time() - start_time
                    progress_callback(
                        {
                            "epoch": epoch,
                            "step": global_step,
                            "loss": loss_val,
                            "total_epochs": total_epochs,
                            "total_steps": total_steps,
                            "steps_per_epoch": steps_per_epoch,
                            "loss_history": list(loss_history),
                            "elapsed_seconds": round(elapsed, 3),
                            "stopped_by_time_limit": self.stopped_by_time_limit,
                        }
                    )
                if self.cancelled:
                    break
        finally:
            self.cancel_event.set()


def run_training(  # noqa: PLR0913
    text: str,
    train_config: Any,
    checkpoint_dir: str | Path,
    cancel_event: threading.Event,
    progress_callback: Callable[[dict], None],
) -> dict:
    """Run the torch training loop and save a checkpoint.

    Returns a status dict: {"status": "completed", "version_id": str}
    or {"status": "cancelled"}.
    """
    from shrp.text.model import CharGPT  # noqa: PLC0415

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
        epochs = getattr(train_config, "epochs", 3)
        time_limit = getattr(train_config, "time_limit", 600)

    trainer = TextTrainer(
        model=model,
        dataset_text=text,
        config=_TrainConfig(),
        cancel_event=cancel_event,
        deterministic=True,
    )

    trainer.train(progress_callback)

    if getattr(trainer, "cancelled", False):
        return {"status": "cancelled"}

    stopped_by_time = getattr(trainer, "stopped_by_time_limit", False)

    version_id = uuid.uuid4()
    checkpoint_path = Path(checkpoint_dir) / f"{version_id}.pt"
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
        final_loss=trainer.loss_history[-1] if trainer.loss_history else None,
    )

    loss_history = getattr(trainer, "loss_history", [])
    return {
        "status": "completed",
        "version_id": str(version_id),
        "loss": loss_history[-1] if loss_history else None,
        "loss_history": loss_history,
        "total_epochs": getattr(trainer.config, "epochs", 3),
        "elapsed_seconds": round(time.time() - trainer.start_time, 3),
        "stopped_by_time_limit": stopped_by_time,
    }
