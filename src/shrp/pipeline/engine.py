"""SHRP Core - Inference Pipeline."""

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class PipelineStage:
    """A single pipeline stage."""
    name: str
    process_fn: callable
    input_key: str = "input"
    output_key: str = "output"


@dataclass
class PipelineResult:
    """Pipeline execution result."""
    success: bool
    data: dict[str, Any]
    errors: list[str] = None
    execution_time: float = 0.0


class PipelineStageBase(ABC):
    """Abstract pipeline stage."""
    
    @abstractmethod
    async def process(self, data: dict[str, Any]) -> dict[str, Any]:
        pass
    
    @abstractmethod
    async def initialize(self) -> None:
        pass
    
    @abstractmethod
    async def shutdown(self) -> None:
        pass


class InferencePipeline:
    """
    Multi-stage inference pipeline.
    """
    
    def __init__(self):
        self._stages: list[PipelineStage] = []
        self._initialized = False
    
    def add_stage(self, stage: PipelineStage) -> None:
        """Add a processing stage."""
        self._stages.append(stage)
    
    def add_stage_fn(
        self,
        name: str,
        fn: callable,
        input_key: str = "input",
        output_key: str = "output"
    ) -> None:
        """Add a stage from a function."""
        self._stages.append(PipelineStage(
            name=name,
            process_fn=fn,
            input_key=input_key,
            output_key=output_key
        ))
    
    async def initialize(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        logger.info(f"InferencePipeline initialized with {len(self._stages)} stages")
    
    async def shutdown(self) -> None:
        self._initialized = False
        logger.info("InferencePipeline shutdown")
    
    async def run(self, input_data: dict[str, Any]) -> PipelineResult:
        """Run the pipeline."""
        import time
        start = time.time()
        
        data = input_data.copy()
        errors = []
        
        for stage in self._stages:
            try:
                if asyncio.iscoroutinefunction(stage.process_fn):
                    result = await stage.process_fn(data.get(stage.input_key, data))
                else:
                    result = stage.process_fn(data.get(stage.input_key, data))
                
                data[stage.output_key] = result
                logger.debug(f"Pipeline stage '{stage.name}' completed")
            
            except Exception as e:
                error_msg = f"Stage '{stage.name}' failed: {e}"
                logger.error(error_msg)
                errors.append(error_msg)
                # Continue with partial results
        
        return PipelineResult(
            success=len(errors) == 0,
            data=data,
            errors=errors if errors else None,
            execution_time=time.time() - start
        )
    
    def health_check(self) -> bool:
        return self._initialized