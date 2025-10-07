from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator


class Settings(BaseModel):
    """Strongly typed runtime configuration derived from environment variables."""

    env: Literal["production", "development"] = "development"
    version: str = Field(default="0.1.0", description="Service semantic version")

    bybit_api_key: Optional[str] = Field(default=None, alias="BYBIT_API_KEY")
    bybit_api_secret: Optional[str] = Field(default=None, alias="BYBIT_API_SECRET")
    binance_api_key: Optional[str] = Field(default=None, alias="BINANCE_API_KEY")
    binance_api_secret: Optional[str] = Field(default=None, alias="BINANCE_API_SECRET")
    cmc_api_key: Optional[str] = Field(default=None, alias="CMC_API_KEY")

    blob_base_url: Optional[str] = Field(default=None, alias="BLOB_BASE_URL")
    blob_access_key: Optional[str] = Field(default=None, alias="BLOB_ACCESS_KEY")
    blob_secret_key: Optional[str] = Field(default=None, alias="BLOB_SECRET_KEY")
    blob_bucket: Optional[str] = Field(default=None, alias="BLOB_BUCKET")

    hmac_shared_secret: str = Field(alias="HMAC_SHARED_SECRET")
    allowed_origins: List[str] = Field(default_factory=list, alias="ALLOWED_ORIGINS")

    http_proxy: Optional[str] = Field(default=None, alias="HTTP_PROXY")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    local_blob_root: Path = Field(
        default=Path(".var/blob-store"),
        description="Filesystem location used when running locally.",
    )

    request_timeout_seconds: int = 15
    request_retries: int = 3

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: Optional[str | list[str]]) -> List[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [item.strip() for item in value if item and item.strip()]
        return [item.strip() for item in value.split(",") if item and item.strip()]

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    class Config:
        populate_by_name = True
        extra = "ignore"


ENV_FILE = Path(".env")


def _inject_env_from_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings from environment once and memoize the result."""

    _inject_env_from_file(ENV_FILE)
    data = {
        "env": os.getenv("ENV", "development"),
        "BYBIT_API_KEY": os.getenv("BYBIT_API_KEY"),
        "BYBIT_API_SECRET": os.getenv("BYBIT_API_SECRET"),
        "BINANCE_API_KEY": os.getenv("BINANCE_API_KEY"),
        "BINANCE_API_SECRET": os.getenv("BINANCE_API_SECRET"),
        "CMC_API_KEY": os.getenv("CMC_API_KEY"),
        "BLOB_BASE_URL": os.getenv("BLOB_BASE_URL"),
        "BLOB_ACCESS_KEY": os.getenv("BLOB_ACCESS_KEY"),
        "BLOB_SECRET_KEY": os.getenv("BLOB_SECRET_KEY"),
        "BLOB_BUCKET": os.getenv("BLOB_BUCKET"),
        "HMAC_SHARED_SECRET": os.getenv("HMAC_SHARED_SECRET", ""),
        "ALLOWED_ORIGINS": os.getenv("ALLOWED_ORIGINS", ""),
        "HTTP_PROXY": os.getenv("HTTP_PROXY"),
        "LOG_LEVEL": os.getenv("LOG_LEVEL", "INFO"),
    }
    if not data["HMAC_SHARED_SECRET"]:
        raise RuntimeError("HMAC_SHARED_SECRET must be configured")
    try:
        settings = Settings(**data)
    except ValidationError as exc:  # pragma: no cover - fail fast in production
        raise RuntimeError(f"Invalid configuration: {exc}") from exc
    settings.local_blob_root.mkdir(parents=True, exist_ok=True)
    return settings


__all__ = ["Settings", "get_settings"]

