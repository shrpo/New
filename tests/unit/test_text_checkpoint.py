"""SHRP Core - Text Checkpoint Tests."""

import json
from uuid import uuid4

import pytest

pytest.importorskip("torch")

import torch

from shrp.text.checkpoint import (
    InvalidUUIDPathComponentError,
    load_checkpoint,
    save_checkpoint,
    validate_uuid_path_component,
)
from shrp.text.model import CharGPT


class FakeConfig:
    vocab_size = 50
    default_block_size = 16
    default_embedding_dim = 8
    default_num_layers = 1
    default_num_heads = 2


class TestTextCheckpoint:
    """Test checkpoint save/load."""

    def test_checkpoint_save_load(self, tmp_path):
        """Test saving and loading a checkpoint."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        version_id = uuid4()
        path = tmp_path / "test.pt"

        save_checkpoint(model, version_id, path, FakeConfig())
        assert path.exists()
        meta_path = path.with_suffix(".meta.json")
        assert meta_path.exists()

        model2 = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=99
        )
        load_checkpoint(model2, str(path))

        for p1, p2 in zip(model.parameters(), model2.parameters(), strict=True):
            assert torch.equal(p1, p2)

    def test_checkpoint_rejects_non_uuid_path(self):
        """Test that validate_uuid_path_component rejects non-UUID strings."""
        with pytest.raises(InvalidUUIDPathComponentError):
            validate_uuid_path_component("not-a-uuid")

        with pytest.raises(InvalidUUIDPathComponentError):
            validate_uuid_path_component("")

        validate_uuid_path_component(str(uuid4()))

    def test_checkpoint_meta_json(self, tmp_path):
        """Test that meta.json contains version_id and config fields."""
        model = CharGPT(
            vocab_size=50, block_size=16, embedding_dim=8, num_layers=1, num_heads=2, seed=42
        )
        version_id = uuid4()
        path = tmp_path / "test.pt"

        save_checkpoint(model, version_id, path, FakeConfig())
        meta_path = path.with_suffix(".meta.json")

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert meta["version_id"] == str(version_id)
        assert meta["vocab_size"] == 50  # noqa: PLR2004
        assert meta["block_size"] == 16  # noqa: PLR2004
