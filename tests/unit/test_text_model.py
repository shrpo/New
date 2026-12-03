"""SHRP Core - Text Model Tests."""

import pytest

pytest.importorskip("torch")

import torch

from shrp.text.model import CharGPT


class TestCharGPT:
    """Test CharGPT model."""

    def test_char_gpt_forward_backward(self):
        """Test forward pass and backward pass."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        idx = torch.randint(0, 50, (2, 10))
        targets = torch.randint(0, 50, (2, 10))
        logits, loss = model(idx, targets)
        assert logits.shape == (2, 10, 50)
        assert loss is not None
        loss.backward()
        assert model.token_embedding.weight.grad is not None

    def test_char_gpt_forward_no_targets(self):
        """Test forward pass without targets returns None loss."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        idx = torch.randint(0, 50, (2, 10))
        logits, loss = model(idx)
        assert logits.shape == (2, 10, 50)
        assert loss is None

    def test_char_gpt_deterministic(self):
        """Test that same seed produces same init weights."""
        model1 = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        model2 = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        for p1, p2 in zip(model1.parameters(), model2.parameters(), strict=True):
            assert torch.equal(p1, p2)

    def test_char_gpt_generate(self):
        """Test generate produces output of expected length."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        idx = torch.randint(0, 50, (1, 5))
        out = model.generate(idx, max_new_tokens=10)
        assert out.shape == (1, 15)
