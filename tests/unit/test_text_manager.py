"""SHRP Core - Text Manager Tests."""

import sys

import pytest

from shrp.text import TextConfig, TextManager


class TestTextManager:
    """Test TextManager operations."""

    @pytest.mark.asyncio
    async def test_text_manager_init_shutdown(self, tmp_path):
        """Test text manager init creates dirs under tmp_path, then shutdown."""
        storage = tmp_path / "text_data"
        manager = TextManager(storage)

        await manager.initialize()
        assert manager.initialized
        assert storage.is_dir()
        assert (storage / "datasets").is_dir()
        assert (storage / "checkpoints").is_dir()

        await manager.shutdown()
        assert not manager.initialized
        assert manager._active_training is None

    @pytest.mark.asyncio
    async def test_text_manager_no_torch_import(self):
        """Test that importing manager module does not require torch."""
        for mod in ("shrp.text.manager", "shrp.text"):
            sys.modules.pop(mod, None)

        import shrp.text.manager  # noqa: PLC0415

        assert shrp.text.manager is not None
        assert not hasattr(shrp.text.manager, "torch")

    def test_text_config_uses_tmp_path(self, test_config, temp_dir):
        """Test that test_config.text.storage_path is under tmp_path, not data/."""
        storage = test_config.text.storage_path
        assert storage.startswith(str(temp_dir))
        assert not storage.startswith("data")


class TestTextConfig:
    """Test TextConfig."""

    def test_text_config_defaults(self):
        """Test TextConfig default values."""
        config = TextConfig()
        assert config.storage_path == "data/text"  # noqa: PLR2004
        assert config.max_text_size_mb == 1  # noqa: PLR2004
        assert config.max_total_size_mb == 10  # noqa: PLR2004
        assert config.default_block_size == 64  # noqa: PLR2004
        assert config.default_embedding_dim == 32  # noqa: PLR2004
        assert config.default_num_layers == 3  # noqa: PLR2004
        assert config.default_num_heads == 4  # noqa: PLR2004
        assert config.seed == 42  # noqa: PLR2004
        assert config.max_concurrent_training == 1  # noqa: PLR2004
