"""Environment-driven configuration for the ETL. Never hardcode secrets/URLs."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _get(name: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(name, default)
    if required and not value:
        raise SystemExit(
            f"[config] Missing required environment variable: {name}. "
            f"Set it in infra/.env."
        )
    return value or ""


@dataclass(frozen=True)
class Settings:
    database_url: str
    openai_api_key: str
    site_url: str
    crawl_max_depth: int
    crawl_max_pages: int
    data_dir: str
    embed_model: str = "text-embedding-3-small"
    embed_dim: int = 1536

    @property
    def raw_dir(self) -> str:
        return os.path.join(self.data_dir, "raw")

    @property
    def chunks_path(self) -> str:
        return os.path.join(self.data_dir, "chunks.jsonl")


def load_settings(*, require_site: bool = False, require_openai: bool = False) -> Settings:
    """Load settings from the environment.

    `require_site` / `require_openai` fail fast for the steps that need them
    (crawler needs SITE_URL; embed needs OPENAI_API_KEY).
    """
    return Settings(
        database_url=_get("DATABASE_URL", required=True),
        openai_api_key=_get("OPENAI_API_KEY", required=require_openai),
        site_url=_get("SITE_URL", required=require_site),
        crawl_max_depth=int(_get("CRAWL_MAX_DEPTH", "3")),
        crawl_max_pages=int(_get("CRAWL_MAX_PAGES", "200")),
        data_dir=_get("DATA_DIR", "/data"),
    )
