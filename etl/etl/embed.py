"""Embed chunks with the local TEI service and upsert into pgvector.

* e5 requires prefixes — passages are embedded as ``"passage: " + text``.
* Per-page content-hash dedupe: a page is only re-embedded if its extracted
  content changed; on change, its old chunks are deleted before inserting.
"""
from __future__ import annotations

import json
import os
import time
from collections import OrderedDict

from openai import OpenAI

from . import db
from .config import Settings

EMBED_BATCH = 32  # TEI max_client_batch_size

_INSERT_SQL = (
    "INSERT INTO chunks (id, url, title, section, chunk_index, content_hash, text, embedding) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)"
)


def _client(settings: Settings) -> OpenAI:
    # TEI is keyless; the SDK still requires a non-empty api_key string.
    return OpenAI(base_url=settings.embeddings_url, api_key="not-needed")


def _to_vector_literal(embedding: list[float]) -> str:
    return "[" + ",".join(str(x) for x in embedding) + "]"


def embed_texts(client: OpenAI, model: str, texts: list[str], *, prefix: str) -> list[list[float]]:
    resp = client.embeddings.create(model=model, input=[f"{prefix}{t}" for t in texts])
    # TEI preserves input order.
    return [d.embedding for d in resp.data]


def _load_chunks(path: str) -> "OrderedDict[str, list[dict]]":
    if not os.path.exists(path):
        raise SystemExit(f"[embed] {path} not found — run the chunk step first.")
    by_url: "OrderedDict[str, list[dict]]" = OrderedDict()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            by_url.setdefault(r["url"], []).append(r)
    return by_url


def run(settings: Settings) -> None:
    t0 = time.time()
    conn = db.connect(settings.database_url)
    db.ensure_schema(conn)
    db.ensure_index(conn)

    by_url = _load_chunks(settings.chunks_path)
    total_chunks = sum(len(v) for v in by_url.values())

    # Content-hash dedupe: skip pages whose stored hash matches the current one.
    existing = {
        url: chash
        for url, chash in conn.execute("SELECT DISTINCT url, content_hash FROM chunks").fetchall()
    }
    pending_urls = [u for u, rs in by_url.items() if existing.get(u) != rs[0]["content_hash"]]
    skipped_urls = len(by_url) - len(pending_urls)

    pending = [r for u in pending_urls for r in by_url[u]]
    print(f"[embed] pages: {len(by_url)} | unchanged (skipped): {skipped_urls} | "
          f"to embed: {len(pending_urls)} pages / {len(pending)} chunks")

    # Embed pending chunks in batches.
    client = _client(settings)
    vec_by_id: dict[str, list[float]] = {}
    for i in range(0, len(pending), EMBED_BATCH):
        batch = pending[i : i + EMBED_BATCH]
        vectors = embed_texts(client, settings.embed_model, [r["text"] for r in batch], prefix="passage: ")
        for r, v in zip(batch, vectors):
            vec_by_id[r["id"]] = v
        print(f"[embed] embedded {min(i + EMBED_BATCH, len(pending))}/{len(pending)} chunks", end="\r")
    if pending:
        print()

    # Write per page (delete old + insert new) atomically.
    inserted = 0
    for u in pending_urls:
        rows = by_url[u]
        with conn.transaction():
            conn.execute("DELETE FROM chunks WHERE url = %s", (u,))
            for r in rows:
                conn.execute(
                    _INSERT_SQL,
                    (
                        r["id"], r["url"], r["title"], r["section"],
                        r["chunk_index"], r["content_hash"], r["text"],
                        _to_vector_literal(vec_by_id[r["id"]]),
                    ),
                )
                inserted += 1

    # Reconcile removed pages: delete pg chunks whose URL is no longer present in
    # chunks.jsonl (pages deleted from the site). chunks.jsonl is the full desired
    # state — the processor regenerates it from all raw pages each run.
    removed_pages = 0
    kept_urls = list(by_url.keys())
    if kept_urls:
        cur = conn.execute("DELETE FROM chunks WHERE NOT (url = ANY(%s))", (kept_urls,))
        removed_pages = cur.rowcount or 0

    (db_rows,) = conn.execute("SELECT count(*) FROM chunks").fetchone()
    print("\n[embed] ===== summary =====")
    print(f"[embed] chunks in jsonl : {total_chunks}")
    print(f"[embed] chunks inserted : {inserted}")
    print(f"[embed] chunks removed  : {removed_pages} (pages no longer on the site)")
    print(f"[embed] rows in pg      : {db_rows}")
    print(f"[embed] elapsed         : {time.time() - t0:.1f}s")

    # Test similarity queries so the phase output is reviewable.
    for q in ("Quelles actions de prévention la CPTS mène-t-elle ?",
              "Comment devenir adhérent de la CPTS ?"):
        similarity_query(conn, settings, client, q, k=3)


def similarity_query(conn, settings: Settings, client: OpenAI, query: str, k: int = 5) -> None:
    (qvec,) = embed_texts(client, settings.embed_model, [query], prefix="query: ")
    rows = conn.execute(
        "SELECT url, section, text, embedding <=> %s::vector AS distance "
        "FROM chunks ORDER BY distance LIMIT %s",
        (_to_vector_literal(qvec), k),
    ).fetchall()
    print(f"\n[embed] query: {query!r}")
    for url, section, text, distance in rows:
        snippet = " ".join(text.split())[:140]
        print(f"  • dist={distance:.4f} | {url}")
        print(f"    [{section}] {snippet}…")
