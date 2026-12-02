"""SHRP Core - Text Schemas Tests."""

import pytest
from pydantic import ValidationError

from shrp.text.schemas import GenerateRequest, TrainRequest


class TestTextSchemas:
    """Test text schema validation bounds."""

    def test_train_request_bounds(self):
        """Test TrainRequest rejects out-of-bounds fields."""
        valid = TrainRequest(dataset_id="00000000-0000-0000-0000-000000000000")
        assert valid.block_size == 64  # noqa: PLR2004

        with pytest.raises(ValidationError):
            TrainRequest(dataset_id="00000000-0000-0000-0000-000000000000", block_size=0)
        with pytest.raises(ValidationError):
            TrainRequest(dataset_id="00000000-0000-0000-0000-000000000000", block_size=513)
        with pytest.raises(ValidationError):
            TrainRequest(dataset_id="00000000-0000-0000-0000-000000000000", num_heads=0)
        with pytest.raises(ValidationError):
            TrainRequest(dataset_id="00000000-0000-0000-0000-000000000000", lr=0.0)
        with pytest.raises(ValidationError):
            TrainRequest(dataset_id="00000000-0000-0000-0000-000000000000", lr=1.5)

    def test_generate_request_bounds(self):
        """Test GenerateRequest rejects out-of-bounds fields."""
        valid = GenerateRequest(version_id="00000000-0000-0000-0000-000000000000", prompt="hi")
        assert valid.max_new_tokens == 50  # noqa: PLR2004

        with pytest.raises(ValidationError):
            GenerateRequest(
                version_id="00000000-0000-0000-0000-000000000000",
                prompt="hi",
                max_new_tokens=0,
            )
        with pytest.raises(ValidationError):
            GenerateRequest(
                version_id="00000000-0000-0000-0000-000000000000",
                prompt="hi",
                max_new_tokens=1001,
            )
