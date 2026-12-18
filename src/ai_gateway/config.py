import os
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr, model_validator


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)
    screening: Literal["off", "input", "full"] = "off"
    feedback_enabled: bool = False
    mock_cache_entries: int = Field(default=0, ge=0, le=1024)
    metrics_host: Literal["127.0.0.1", "0.0.0.0"] = "127.0.0.1"
    metrics_port: int = Field(default=0, ge=0, le=65535)
    trace_endpoint: HttpUrl | None = None
    key: SecretStr | None = None
    database: SecretStr | None = None
    redis_url: SecretStr | None = None
    provider: Literal["mock", "vllm"] = "mock"
    endpoint: HttpUrl = HttpUrl("http://127.0.0.1:8001/v1")
    model: str = Field(default="mock-text", pattern=r"^\S+$", max_length=256)
    upstream_key: SecretStr | None = None
    timeout: float = Field(default=30, gt=0, le=600)
    max_attempts: int = Field(default=1, ge=1, le=4)
    retry_budget: int = Field(default=8, ge=0, le=1000)
    breaker_threshold: int = Field(default=5, ge=1, le=1000)
    breaker_cooldown: float = Field(default=10, gt=0, le=600)
    max_active: int = Field(default=64, ge=1, le=64)
    max_pending: int = Field(default=64, ge=0, le=4096)
    drain_seconds: float = Field(default=5, gt=0, le=60)
    body_limit: int = Field(default=1048576, gt=0, le=16777216)

    @property
    def ids(self) -> list[str]:
        return list(dict.fromkeys(["gateway-default", self.model]))

    @model_validator(mode="after")
    def validate_config(self) -> Self:
        if self.database is not None or self.redis_url is not None:
            if (
                not self.database
                or not self.redis_url
                or self.key is not None
                or not self.database.get_secret_value().startswith(
                    "postgresql+asyncpg://"
                )
                or not self.redis_url.get_secret_value().startswith(
                    ("redis://", "rediss://")
                )
            ):
                raise ValueError(
                    "Shared accounting requires both stores and no local key"
                )
        elif self.key is None:
            raise ValueError("Missing gateway key")
        url = self.endpoint
        if (
            url.username
            or url.password
            or url.query
            or url.fragment
            or not url.path
            or not url.path.rstrip("/").endswith("/v1")
        ):
            raise ValueError("Expected a clean /v1 base URL")
        for secret in (self.key, self.upstream_key):
            if secret is not None:
                raw = secret.get_secret_value()
                if not raw or not raw.isascii() or not raw.isprintable() or " " in raw:
                    raise ValueError("Invalid bearer key")
        if self.upstream_key is not None and self.upstream_key == self.key:
            raise ValueError("Separate upstream credential required")
        if self.provider == "mock" and self.upstream_key is not None:
            raise ValueError("Mock needs no upstream credential")
        if (
            self.provider == "vllm"
            and not {"model", "endpoint"} <= self.model_fields_set
        ):
            raise ValueError("Set UPSTREAM_URL and UPSTREAM_MODEL")
        return self

    @classmethod
    def load(cls) -> Self:
        fields = {
            "screening": "GATEWAY_SCREENING",
            "feedback_enabled": "GATEWAY_FEEDBACK",
            "mock_cache_entries": "MOCK_CACHE_ENTRIES",
            "metrics_host": "GATEWAY_METRICS_HOST",
            "metrics_port": "GATEWAY_METRICS_PORT",
            "trace_endpoint": "GATEWAY_TRACE_ENDPOINT",
            "key": "GATEWAY_KEY",
            "database": "GATEWAY_DATABASE_URL",
            "redis_url": "GATEWAY_REDIS_URL",
            "provider": "PROVIDER",
            "model": "UPSTREAM_MODEL",
            "endpoint": "UPSTREAM_URL",
            "upstream_key": "UPSTREAM_KEY",
            "timeout": "REQUEST_TIMEOUT",
            "max_attempts": "MAX_ATTEMPTS",
            "retry_budget": "RETRY_BUDGET",
            "breaker_threshold": "BREAKER_THRESHOLD",
            "breaker_cooldown": "BREAKER_COOLDOWN",
            "max_active": "MAX_ACTIVE",
            "max_pending": "MAX_PENDING",
            "drain_seconds": "DRAIN_SECONDS",
            "body_limit": "BODY_LIMIT",
        }
        return cls.model_validate(
            {k: os.environ[v] for k, v in fields.items() if v in os.environ}
        )
