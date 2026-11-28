"""Tests for Worker and WorkerPool."""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock

from shrp.tasks.worker import Worker, WorkerPool
from shrp.tasks.queue import PriorityQueue
from shrp.tasks.models import Task, TaskInfo, TaskStatus, Priority
from shrp.tasks.result_store import ResultStore
