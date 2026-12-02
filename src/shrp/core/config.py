"""SHRP Core - Configuration Management."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from shrp.text.config import TextConfig


class EngineConfig(BaseSettings):
    """Core engine configuration."""

    model_config = SettingsConfigDict(env_prefix="SHRP_ENGINE_", extra="ignore")

    shutdown_timeout: float = Field(default=30.0, gt=0)
    reinitialize_allowed: bool = Field(default=False)
    health_check_interval: float = Field(default=10.0, gt=0)


class MemoryConfig(BaseSettings):
    """Memory manager configuration."""

    model_config = SettingsConfigDict(env_prefix="SHRP_MEMORY_", extra="ignore")

    database_path: str = Field(default="data/shrp_memory.db")
    connection_pool_size: int = Field(default=5, ge=1, le=20)
    transaction_timeout: float = Field(default=5.0, gt=0)
    result_ttl: float = Field(default=3600.0, gt=0)
    max_results: int = Field(default=10000, gt=0)


class ModulesConfig(BaseSettings):
    """Module manager configuration."""

    model_config = SettingsConfigDict(env_prefix="SHRP_MODULES_", extra="ignore")

    init_timeout: float = Field(default=30.0, gt=0)
    shutdown_timeout: float = Field(default=10.0, gt=0)
    allow_concurrent_init: bool = Field(default=False)


class RegistryConfig(BaseSettings):
    """Coroutine registry configuration."""

    model_config = SettingsConfigDict(env_prefix="SHRP_TASKS_REGISTRY_", extra="ignore")

    enabled: bool = Field(default=True)
    strict_signatures: bool = Field(default=True)
    default_timeout: float | None = Field(default=None, gt=0)


class TasksConfig(BaseSettings):
    """Task manager configuration."""

    model_config = SettingsConfigDict(env_prefix="SHRP_TASKS_", extra="ignore")

    max_workers: int = Field(default=4, ge=1, le=64)
    queue_size: int = Field(default=100, ge=1, le=10000)
    default_task_timeout: float = Field(default=60.0, gt=0)
    result_ttl: float = Field(default=3600.0, gt=0)
    max_results: int = Field(default=10000, gt=0)
    registry_config: RegistryConfig = Field(default_factory=RegistryConfig)


class APIConfig(BaseSettings):
    """API server configuration."""

    model_config = SettingsConfigDict(env_prefix="SHRP_API_", extra="ignore")

    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8080, ge=1, le=65535)
    workers: int = Field(default=1, ge=1, le=16)
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])


class Config(BaseSettings):
    """Main configuration aggregator."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )

    engine: EngineConfig = Field(default_factory=EngineConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    modules: ModulesConfig = Field(default_factory=ModulesConfig)
    tasks: TasksConfig = Field(default_factory=TasksConfig)
    api: APIConfig = Field(default_factory=APIConfig)
    text: TextConfig = Field(default_factory=TextConfig)

    @classmethod
    def load(cls) -> "Config":
        """Load configuration from environment and .env file."""
        return cls()
