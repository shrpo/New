"""SHRP Core - Text Trainer Tests."""

import pytest

pytest.importorskip("torch")

import threading

from shrp.text.model import CharGPT
from shrp.text.trainer import TextTooShortError, TextTrainer


class FakeConfig:
    seed = 42
    default_block_size = 16


class TestTextTrainer:
    """Test TextTrainer."""

    def test_trainer_cancel(self):
        """Test that cancel_event stops training."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        cancel_event = threading.Event()
        callback_calls = []

        def callback(progress):
            callback_calls.append(progress)

        trainer = TextTrainer(
            model=model,
            dataset_text="hello world hello world",
            config=FakeConfig(),
            cancel_event=cancel_event,
            deterministic=True,
        )
        trainer.train(callback)

        assert cancel_event.is_set()
        assert len(callback_calls) > 0

    def test_trainer_progress_callback(self):
        """Test that progress callback receives epoch, step, loss."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        cancel_event = threading.Event()
        progress = []

        def callback(p):
            progress.append(p)

        trainer = TextTrainer(
            model=model,
            dataset_text="hello world hello world",  # 22 chars >= block_size + 1 = 17
            config=FakeConfig(),
            cancel_event=cancel_event,
            deterministic=True,
        )
        trainer.train(callback)

        assert len(progress) > 0
        assert "epoch" in progress[0]
        assert "step" in progress[0]
        assert "loss" in progress[0]

    def test_trainer_exact_block_size_plus_one(self):
        """Test text of exactly block_size + 1 chars trains without shape mismatch."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        cancel_event = threading.Event()
        progress = []

        def callback(p):
            progress.append(p)

        text = "a" * 17  # exactly block_size + 1
        trainer = TextTrainer(
            model=model,
            dataset_text=text,
            config=FakeConfig(),
            cancel_event=cancel_event,
            deterministic=True,
        )
        trainer.train(callback)

        assert len(progress) > 0

    def test_trainer_text_too_short_raises(self):
        """Test text shorter than block_size + 1 raises a clear ValueError."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        cancel_event = threading.Event()

        trainer = TextTrainer(
            model=model,
            dataset_text="hi",  # 2 chars < block_size + 1 = 17
            config=FakeConfig(),
            cancel_event=cancel_event,
            deterministic=True,
        )

        with pytest.raises(TextTooShortError, match="Text too short"):
            trainer.train(lambda _: None)
