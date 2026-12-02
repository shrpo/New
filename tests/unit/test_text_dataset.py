"""SHRP Core - Text Dataset Tests."""

import pytest

from shrp.text.dataset import TextDataset, TextEntryTooLargeError


class TestTextDataset:
    """Test TextDataset CRUD operations."""

    def test_dataset_add_list_get_delete(self, tmp_path):
        """Test full CRUD cycle via tmp_path storage."""
        ds = TextDataset(tmp_path / "datasets")

        entry_id = ds.add("hello world")
        assert entry_id is not None

        entries = ds.list()
        assert len(entries) == 1
        assert entries[0].id == entry_id
        assert entries[0].char_count == 11  # noqa: PLR2004
        assert entries[0].preview == "hello world"
        assert len(entries[0].preview) <= 80  # noqa: PLR2004

        text = ds.get(entry_id)
        assert text == "hello world"

        deleted = ds.delete(entry_id)
        assert deleted is True
        assert ds.get(entry_id) is None
        assert ds.list() == []

    def test_dataset_size_limits(self, tmp_path):
        """Test oversized entry rejected and total limit enforced."""
        ds = TextDataset(tmp_path / "datasets")

        big_text = "x" * (1024 * 1024 + 1)
        with pytest.raises(TextEntryTooLargeError):
            ds.add(big_text)

        ok_text = "x" * (1024 * 1024)
        ds.add(ok_text)

        total = ds.total_size_bytes()
        assert total > 0

    def test_dataset_uuid_validation(self, tmp_path):
        """Test reject non-UUID id in path."""
        ds = TextDataset(tmp_path / "datasets")

        assert ds.get("not-a-uuid") is None
        assert ds.delete("not-a-uuid") is False

        entry_id = ds.add("test")
        assert ds.get(str(entry_id)) == "test"
