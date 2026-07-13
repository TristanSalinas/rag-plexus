"""Postgres + pgvector access for the ETL.

The `chunks` table schema here is the shared contract consumed by the Node
query tier (ui/src/lib) at retrieval time — keep the two in sync.
"""
from __future__ import annotations

import psycopg
from pgvector.psycopg import register_vector

# Must match the embedding model dimension (intfloat/multilingual-e5-base = 768)
# and Settings.embed_dim.
EMBED_DIM = 768

_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS chunks (
    id            TEXT PRIMARY KEY,
    url           TEXT NOT NULL,
    title         TEXT NOT NULL DEFAULT '',
    section       TEXT NOT NULL DEFAULT '',
    chunk_index   INTEGER NOT NULL,
    content_hash  TEXT NOT NULL,
    text          TEXT NOT NULL,
    embedding     vector({EMBED_DIM}) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_content_hash_idx ON chunks (content_hash);
CREATE INDEX IF NOT EXISTS chunks_url_idx ON chunks (url);
"""


def connect(database_url: str) -> psycopg.Connection:
    """Open an autocommit connection with the vector type registered.

    Ensures the pgvector extension exists first so `register_vector` can resolve
    the `vector` type even on a database that wasn't bootstrapped by init-db.
    """
    conn = psycopg.connect(database_url, autocommit=True)
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    register_vector(conn)
    return conn


def ensure_schema(conn: psycopg.Connection) -> None:
    conn.execute(_TABLE_SQL)


def ensure_index(conn: psycopg.Connection) -> None:
    """Cosine HNSW index for approximate nearest-neighbour search (e5 -> cosine,
    queried with the `<=>` operator)."""
    conn.execute(
        "CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw "
        "ON chunks USING hnsw (embedding vector_cosine_ops)"
    )
