"""SHRP Core - Text Dataset Store."""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

from shrp.text.schemas import TextListResponse


class InvalidUUIDError(ValueError):
    """Raised when a UUID string is invalid."""

    def __init__(self, entry_id: str) -> None:
        super().__init__(f"Invalid UUID: {entry_id}")


class TextEntryTooLargeError(ValueError):
    """Raised when a text entry exceeds the size limit."""

    def __init__(self, max_bytes: int) -> None:
        super().__init__(f"Text entry exceeds {max_bytes} bytes")


class TextTotalSizeExceededError(ValueError):
    """Raised when adding an entry would exceed the total size limit."""

    def __init__(self, max_bytes: int) -> None:
        super().__init__(f"Adding entry would exceed {max_bytes} bytes total limit")


class TextDataset:
    """Disk-backed CRUD store for text entries."""

    def __init__(self, storage_dir: str | Path) -> None:
        self._storage_dir = Path(storage_dir)
        self._lock = threading.RLock()

    def _file_path(self, entry_id: UUID) -> Path:
        """Return the file path for a UUID, rejecting path traversal."""
        return self._storage_dir / f"{entry_id}.json"

    def _parse_uuid(self, entry_id: str) -> UUID:
        """Parse a string as UUID, raising ValueError if invalid."""
        try:
            return UUID(entry_id)
        except (ValueError, AttributeError) as exc:
            raise InvalidUUIDError(entry_id) from exc

    def add(self, text: str) -> UUID:
        """Add a text entry. Validates per-entry 1 MB and total 10 MB limits."""
        max_entry_bytes = 1024 * 1024  # 1 MB
        max_total_bytes = 10 * 1024 * 1024  # 10 MB

        text_bytes = text.encode("utf-8")
        if len(text_bytes) > max_entry_bytes:
            raise TextEntryTooLargeError(max_entry_bytes)

        with self._lock:
            self._storage_dir.mkdir(parents=True, exist_ok=True)
            current_total = self.total_size_bytes()
            if current_total + len(text_bytes) > max_total_bytes:
                raise TextTotalSizeExceededError(max_total_bytes)

            entry_id = uuid4()
            entry = {
                "id": str(entry_id),
                "text": text,
                "created_at": datetime.now(tz=UTC).isoformat(),
            }
            file_path = self._file_path(entry_id)
            file_path.write_text(json.dumps(entry), encoding="utf-8")
            return entry_id

    def list(self) -> list[TextListResponse]:
        """List all entries (metadata only, no full text)."""
        with self._lock:
            results: list[TextListResponse] = []
            if not self._storage_dir.exists():
                return results
            for file_path in sorted(self._storage_dir.glob("*.json")):
                try:
                    data = json.loads(file_path.read_text(encoding="utf-8"))
                    entry_id = UUID(data["id"])
                    text = data.get("text", "")
                    results.append(
                        TextListResponse(
                            id=entry_id,
                            char_count=len(text),
                            created_at=datetime.fromisoformat(data["created_at"]),
                            preview=text[:80],
                        )
                    )
                except (json.JSONDecodeError, KeyError, ValueError):
                    continue
            return results

    def get(self, entry_id: str | UUID) -> str | None:
        """Read full text for an entry, or None if not found or invalid UUID."""
        entry_data = self._get_entry_data(entry_id)
        if entry_data is None:
            return None
        return entry_data.get("text")

    def _get_entry_data(self, entry_id: str | UUID) -> dict | None:
        """Read full entry data for an entry, or None if not found or invalid UUID."""
        if isinstance(entry_id, str):
            try:
                entry_id = self._parse_uuid(entry_id)
            except ValueError:
                return None
        file_path = self._file_path(entry_id)
        if not file_path.exists():
            return None
        try:
            return cast("dict[str, Any]", json.loads(file_path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, KeyError):
            return None

    def delete(self, entry_id: str | UUID) -> bool:
        """Delete an entry file. Returns True if deleted."""
        if isinstance(entry_id, str):
            try:
                entry_id = self._parse_uuid(entry_id)
            except ValueError:
                return False
        file_path = self._file_path(entry_id)
        if not file_path.exists():
            return False
        file_path.unlink()
        return True

    def total_size_bytes(self) -> int:
        """Sum of all dataset file sizes in bytes."""
        with self._lock:
            if not self._storage_dir.exists():
                return 0
            return sum(f.stat().st_size for f in self._storage_dir.glob("*.json") if f.is_file())
