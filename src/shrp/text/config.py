"""SHRP Core - Text Module Configuration."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class TextConfig(BaseSettings):
    """Text module configuration."""

    model_config = SettingsConfigDict(
        env_prefix="SHRP_TEXT_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    storage_path: str = Field(default="data/text")
    max_text_size_mb: int = Field(default=1, gt=0)
    max_total_size_mb: int = Field(default=10, gt=0)
    default_block_size: int = Field(default=64, gt=0)
    default_embedding_dim: int = Field(default=32, gt=0)
    default_num_layers: int = Field(default=3, gt=0)
    default_num_heads: int = Field(default=4, gt=0)
    seed: int = Field(default=42)
    max_concurrent_training: int = Field(default=1, ge=1)
