# SHRP Core Text Module

## Overview

The text module provides a complete pipeline for training a small character-level GPT model from scratch and generating text. No pretrained models, no external NLP libraries — just PyTorch (optional dependency).

## Architecture

```
src/shrp/text/
├── __init__.py          # Exports TextManager, TextConfig
├── config.py            # TextConfig (pydantic settings)
├── manager.py           # TextManager (lifecycle, progress, cancel)
├── dataset.py           # TextDataset (disk-backed CRUD)
├── schemas.py           # Pydantic request/response models
├── routes.py            # FastAPI router
├── model.py             # CharGPT (torch-dependent, omitted from no-torch coverage)
├── trainer.py           # TextTrainer (torch-dependent)
├── checkpoint.py        # save/load checkpoint (torch-dependent)
├── coroutines.py        # async training/generation coroutines
├── validation.py        # torch-free UUID validation
└── static/
    └── index.html       # HTML page (Data/Train/Try sections)
```

## API Endpoints

### Datasets
- `POST /api/v1/text/datasets` — Add text dataset
- `GET /api/v1/text/datasets` — List datasets (metadata only)
- `GET /api/v1/text/datasets/{id}` — Get dataset text
- `DELETE /api/v1/text/datasets/{id}` — Delete dataset

### Training
- `POST /api/v1/text/train` — Submit training task (409 if already training)
- `GET /api/v1/text/train/{task_id}/progress` — Get training progress
- `POST /api/v1/text/train/{task_id}/cancel` — Cancel training

### Generation
- `POST /api/v1/text/generate` — Generate text from checkpoint

### HTML Page
- `GET /text/` — Static HTML page

## Torch Optional Dependency

Torch is an optional dependency (`[training]` extra). The module is designed to be importable without torch:

```bash
pip install -e ".[training]"  # Install with torch
```

Without torch:
- Dataset CRUD, routes, manager, validation work normally
- Training and generation endpoints return 503 with message: "torch is not installed; pip install -e .[training]"
- Coverage is maintained at >=90% in both modes via `.coveragerc-no-torch`

## Limitations

- Char-level GPT, ~10k-100k params
- Can memorize short sequences, cannot learn general language
- CPU-only, training takes seconds to minutes depending on data size
- One training at a time (active training slot)
- No pretrained models, no external NLP libraries
- Datasets stored in `data/text/` (git-ignored)
