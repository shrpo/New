"""SHRP Core - Text Coroutines Tests."""

import pytest

pytest.importorskip("torch")

import threading
from uuid import uuid4

from shrp.text.coroutines import CheckpointNotFoundError, generate_text, train_text
from shrp.text.manager import TextManager


class FakeTrainConfig:
    block_size = 8
    embedding_dim = 4
    num_layers = 1
    num_heads = 2


class TestTextCoroutines:
    """Test text training coroutines."""

    @pytest.mark.asyncio
    async def test_train_text_coroutine(self, tmp_path):
        """Test train_text coroutine completes training."""
        dataset_text = "hello world hello world hello world"
        dataset_id = uuid4()
        task_id = str(uuid4())
        checkpoint_dir = tmp_path / "checkpoints"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)

        class FakeDatasetStore:
            def get(self, _entry_id: str):
                return dataset_text

        text_manager = TextManager(tmp_path / "text_data")
        await text_manager.initialize()

        result = await train_text(
            dataset_id=dataset_id,
            train_config=FakeTrainConfig(),
            task_manager=None,
            task_id=task_id,
            text_manager=text_manager,
            dataset_store=FakeDatasetStore(),
            checkpoint_dir=checkpoint_dir,
        )

        assert result is not None
        assert result["status"] == "completed"
        assert "version_id" in result
        assert text_manager._active_training is None

    @pytest.mark.asyncio
    async def test_cancel_training_stops_thread(self, tmp_path):
        """Test that cancelling stops the training thread."""
        dataset_text = "hello world hello world hello world"
        dataset_id = uuid4()
        task_id = str(uuid4())
        checkpoint_dir = tmp_path / "checkpoints"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)

        class FakeDatasetStore:
            def get(self, _entry_id: str):
                return dataset_text

        text_manager = TextManager(tmp_path / "text_data")
        await text_manager.initialize()

        cancel_event = threading.Event()
        text_manager._cancel_events[task_id] = cancel_event
        text_manager._active_training = task_id

        # Cancel immediately
        cancel_event.set()

        result = await train_text(
            dataset_id=dataset_id,
            train_config=FakeTrainConfig(),
            task_manager=None,
            task_id=task_id,
            text_manager=text_manager,
            dataset_store=FakeDatasetStore(),
            checkpoint_dir=checkpoint_dir,
        )

        assert result["status"] == "cancelled"
        assert text_manager._active_training is None

    @pytest.mark.asyncio
    async def test_cancelled_is_normal_status(self, tmp_path):
        """Test that cancelled is a normal (non-crash) status."""
        dataset_text = "x" * 100
        dataset_id = uuid4()
        task_id = str(uuid4())
        checkpoint_dir = tmp_path / "checkpoints"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)

        class FakeDatasetStore:
            def get(self, _entry_id: str):
                return dataset_text

        text_manager = TextManager(tmp_path / "text_data")
        await text_manager.initialize()

        cancel_event = threading.Event()
        text_manager._cancel_events[task_id] = cancel_event
        text_manager._active_training = task_id
        cancel_event.set()

        result = await train_text(
            dataset_id=dataset_id,
            train_config=FakeTrainConfig(),
            task_manager=None,
            task_id=task_id,
            text_manager=text_manager,
            dataset_store=FakeDatasetStore(),
            checkpoint_dir=checkpoint_dir,
        )

        assert result["status"] == "cancelled"
        assert "error" not in result

    @pytest.mark.asyncio
    async def test_train_text_dataset_not_found(self, tmp_path):
        """Test train_text handles missing dataset gracefully."""
        dataset_id = uuid4()
        task_id = str(uuid4())
        checkpoint_dir = tmp_path / "checkpoints"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)

        class FakeDatasetStore:
            def get(self, _entry_id: str):
                return None

        text_manager = TextManager(tmp_path / "text_data")
        await text_manager.initialize()

        result = await train_text(
            dataset_id=dataset_id,
            train_config=FakeTrainConfig(),
            task_manager=None,
            task_id=task_id,
            text_manager=text_manager,
            dataset_store=FakeDatasetStore(),
            checkpoint_dir=checkpoint_dir,
        )

        assert result["status"] == "failed"
        assert text_manager._active_training is None

    @pytest.mark.asyncio
    async def test_generate_text_checkpoint_not_found(self, tmp_path):
        """Test generate_text raises CheckpointNotFoundError for a missing checkpoint."""
        version_id = uuid4()
        checkpoint_dir = tmp_path / "checkpoints"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)

        text_manager = TextManager(tmp_path / "text_data")
        await text_manager.initialize()

        with pytest.raises(CheckpointNotFoundError):
            await generate_text(
                version_id=version_id,
                prompt="hi",
                max_new_tokens=1,
                text_manager=text_manager,
                checkpoint_dir=checkpoint_dir,
            )
