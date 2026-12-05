"""SHRP Core - Text Module API Routes."""

import asyncio
import contextlib
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

from shrp.text.coroutines import CheckpointNotFoundError
from shrp.text.coroutines import train_text as train_coro
from shrp.text.dataset import TextDataset
from shrp.text.manager import TextManager
from shrp.text.schemas import (
    GenerateRequest,
    GenerateResponse,
    TextDeleteResponse,
    TextEntryCreate,
    TextEntryResponse,
    TextListResponse,
    TrainRequest,
    TrainResponse,
)
from shrp.text.validation import validate_uuid

router = APIRouter()

_dataset: list[TextDataset | None] = [None]
_manager: list[TextManager | None] = [None]
_task_manager: list[Any] = [None]


def set_components(
    dataset: TextDataset | None, manager: TextManager | None, task_manager: Any = None
) -> None:
    """Set shared components (called by engine)."""
    _dataset[0] = dataset
    _manager[0] = manager
    if task_manager is not None:
        _task_manager[0] = task_manager


def _get_dataset() -> TextDataset:
    if _dataset[0] is None:
        raise HTTPException(status_code=503, detail="Text dataset not available")
    return _dataset[0]


def _get_manager() -> TextManager:
    if _manager[0] is None:
        raise HTTPException(status_code=503, detail="Text manager not available")
    return _manager[0]


def _get_task_manager() -> Any:
    if _task_manager[0] is None:
        raise HTTPException(status_code=503, detail="Task manager not available")
    return _task_manager[0]


@router.post("/text/datasets", response_model=TextEntryResponse)
async def create_dataset(request: TextEntryCreate) -> TextEntryResponse:
    """Add a text dataset entry."""
    dataset = _get_dataset()
    entry_id = dataset.add(request.text)
    entries = dataset.list()
    for e in entries:
        if e.id == entry_id:
            text = dataset.get(str(entry_id)) or ""
            return TextEntryResponse(
                id=entry_id,
                text=text,
                char_count=len(text),
                created_at=e.created_at,
            )
    raise HTTPException(status_code=500, detail="Entry not found after creation")


@router.get("/text/datasets", response_model=list[TextListResponse])
async def list_datasets() -> list[TextListResponse]:
    """List all text dataset entries (metadata only)."""
    dataset = _get_dataset()
    entries = dataset.list()
    return [
        TextListResponse(
            id=e.id,
            char_count=e.char_count,
            created_at=e.created_at,
            preview=e.preview,
        )
        for e in entries
    ]


@router.get("/text/datasets/{entry_id}", response_model=TextEntryResponse)
async def get_dataset(entry_id: UUID) -> TextEntryResponse:
    """Get full text for a dataset entry."""
    dataset = _get_dataset()
    text = dataset.get(str(entry_id))
    if text is None:
        raise HTTPException(status_code=404, detail="Text entry not found")
    entries = dataset.list()
    created_at: datetime | None = None
    for e in entries:
        if e.id == entry_id:
            created_at = e.created_at
            break
    if created_at is None:
        raise HTTPException(status_code=404, detail="Text entry not found")
    return TextEntryResponse(
        id=entry_id,
        text=text,
        char_count=len(text),
        created_at=created_at,
    )


@router.delete("/text/datasets/{entry_id}", response_model=TextDeleteResponse)
async def delete_dataset(entry_id: UUID) -> TextDeleteResponse:
    """Delete a dataset entry."""
    dataset = _get_dataset()
    deleted = dataset.delete(str(entry_id))
    if not deleted:
        raise HTTPException(status_code=404, detail="Text entry not found")
    return TextDeleteResponse(id=entry_id, deleted=True)


def _check_torch() -> None:
    """Raise 503 if torch is not available."""
    try:
        import torch  # noqa: PLC0415, F401
    except (ImportError, ModuleNotFoundError):
        raise HTTPException(
            status_code=503,
            detail="torch is not installed; pip install -e .[training]",
        ) from None


@router.post("/text/train", response_model=TrainResponse)
async def train_text(request: TrainRequest) -> TrainResponse:
    """Submit a training task. Only one training can run at a time."""
    manager = _get_manager()
    task_manager = _get_task_manager()

    _check_torch()

    if manager._active_training is not None:
        raise HTTPException(status_code=409, detail="Training already in progress")

    task_id = str(uuid4())
    manager._active_training = task_id

    try:
        coro = train_coro(
            dataset_id=request.dataset_id,
            train_config=request,
            task_manager=task_manager,
            task_id=task_id,
            text_manager=manager,
            dataset_store=manager._dataset,
            checkpoint_dir=manager.storage_path / "checkpoints",
        )

        await task_manager.submit(coro, task_id=task_id, task_timeout=3600.0)
    except Exception:
        manager._active_training = None
        raise

    return TrainResponse(task_id=task_id)


@router.get("/text/train/{task_id}/progress")
async def train_progress(task_id: str) -> dict:
    """Get training progress for a task."""
    validate_uuid(task_id)
    manager = _get_manager()
    progress = manager.get_progress(task_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return progress


@router.post("/text/train/{task_id}/cancel")
async def train_cancel(task_id: str) -> dict:
    """Cancel a training task."""
    validate_uuid(task_id)
    manager = _get_manager()
    cancelled = manager.cancel_training(task_id)
    if not cancelled:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"cancelled": True}


@router.post("/text/generate", response_model=GenerateResponse)
async def generate_text(request: GenerateRequest) -> GenerateResponse:
    """Generate text from a trained model checkpoint."""
    # Lazy import to avoid torch dependency at module level
    from shrp.text.checkpoint import (  # noqa: PLC0415
        PromptCharNotInVocabError,
        generate_from_checkpoint,
    )

    _check_torch()

    validate_uuid(str(request.version_id))
    manager = _get_manager()

    try:
        generated = await asyncio.to_thread(
            generate_from_checkpoint,
            checkpoint_path=manager.storage_path / "checkpoints" / f"{request.version_id}.pt",
            prompt=request.prompt,
            max_new_tokens=request.max_new_tokens,
        )
    except CheckpointNotFoundError:
        raise HTTPException(status_code=404, detail="Checkpoint not found") from None
    except PromptCharNotInVocabError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None

    return GenerateResponse(generated_text=generated)


@router.get("/text/versions")
async def list_versions() -> list[dict]:
    """List all trained model versions with metadata."""
    manager = _get_manager()
    checkpoint_dir = manager.storage_path / "checkpoints"
    versions = []
    if checkpoint_dir.exists():
        for meta_path in sorted(checkpoint_dir.glob("*.meta.json")):
            try:
                import json  # noqa: PLC0415

                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                version_id = meta.get("version_id")
                if version_id is None:
                    continue
                pt_path = checkpoint_dir / f"{version_id}.pt"
                if not pt_path.exists():
                    continue
                created_at = None
                with contextlib.suppress(OSError):
                    created_at = pt_path.stat().st_mtime
                versions.append(
                    {
                        "version_id": version_id,
                        "created_at": created_at,
                        "final_loss": meta.get("final_loss"),
                        "dataset_id": None,
                    }
                )
            except Exception:
                continue
    return versions


@router.get("/text/", response_class=HTMLResponse)
async def text_page() -> HTMLResponse:
    """Serve the text module HTML page (Phase 6)."""
    html_path = Path(__file__).parent / "static" / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
