"""processor service entrypoint (Phases 2-3).

Extract (trafilatura) + chunk (tiktoken, header-aware) + embed (OpenAI) the raw
pages from data/raw/, then upsert into pg with a per-page content hash so
re-runs only re-embed changed content.

Skeleton for now — verifies pg connectivity and schema; full logic in Phases 2-3.
"""
from __future__ import annotations

from . import db
from .config import load_settings


def main() -> None:
    settings = load_settings()
    conn = db.connect(settings.database_url)
    db.ensure_schema(conn)
    (rows,) = conn.execute("SELECT count(*) FROM chunks").fetchone()
    print(f"[processor] connected to pg; 'chunks' table ready; rows={rows}")
    print(f"[processor] raw input dir : {settings.raw_dir}")
    print(f"[processor] chunks output : {settings.chunks_path}")
    print("[processor] scaffold OK — Phases 2-3 implement extract + chunk + embed.")


if __name__ == "__main__":
    main()
