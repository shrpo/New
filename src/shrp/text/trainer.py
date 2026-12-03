"""SHRP Core - Text Trainer."""

import threading
from collections.abc import Callable
from typing import Any

import torch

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

    def train(self, progress_callback: Callable[[dict], None]) -> None:
        """Run training loop, calling progress_callback with {epoch, step, loss}."""
        if self.deterministic:
            torch.set_num_threads(1)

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

        try:
            epoch = 0
            step = 0
            while epoch < _MAX_EPOCHS:
                if self.cancel_event.is_set():
                    break
                ix = torch.randint(0, max(1, n - block_size), (batch_size,))
                x = torch.stack([data[i : i + block_size] for i in ix])
                y = torch.stack([data[i + 1 : i + block_size + 1] for i in ix])

                logits, loss = self.model(x, y)
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()

                step += 1
                progress_callback({"epoch": epoch, "step": step, "loss": loss.item()})
                epoch += 1
        finally:
            self.cancel_event.set()
