"""SHRP Core - Text Module API Routes."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

from shrp.text.dataset import TextDataset
from shrp.text.manager import TextManager
from shrp.text.schemas import (
    TextDeleteResponse,
    TextEntryCreate,
    TextEntryResponse,
    TextListResponse,
)

router = APIRouter()

_dataset: list[TextDataset | None] = [None]
_manager: list[TextManager | None] = [None]


def set_components(dataset: TextDataset, manager: TextManager) -> None:
    """Set shared components (called by engine)."""
    _dataset[0] = dataset
    _manager[0] = manager


def _get_dataset() -> TextDataset:
    if _dataset[0] is None:
        raise HTTPException(status_code=503, detail="Text dataset not available")
    return _dataset[0]


def _get_manager() -> TextManager:
    if _manager[0] is None:
        raise HTTPException(status_code=503, detail="Text manager not available")
    return _manager[0]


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


@router.get("/text/", response_class=HTMLResponse)
async def text_page() -> HTMLResponse:
    """Serve the text module HTML page (Phase 6)."""
    raise HTTPException(status_code=501, detail="HTML page deferred to Phase 6")
