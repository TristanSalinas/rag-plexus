"""processor service entrypoint.

Runs the offline pipeline stages after crawling:
  * chunk : extract (trafilatura) + chunk (tiktoken) raw pages -> data/chunks.jsonl
  * embed : embed chunks (local TEI) + upsert into pg   [Phase 3]

Select stages with --steps (default: chunk,embed). The `chunk` stage does NOT
touch pg/embeddings, so the extract+chunk output can be reviewed before embedding.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import statistics
import time

from . import chunk as chunker
from . import embed as embedder
from . import extract
from .config import Settings, load_settings


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def run_chunk(settings: Settings) -> None:
    raw_files = sorted(glob.glob(os.path.join(settings.raw_dir, "*.json")))
    if not raw_files:
        raise SystemExit(f"[processor] no raw pages in {settings.raw_dir} — run the crawler first.")

    os.makedirs(settings.data_dir, exist_ok=True)
    pages = skipped = total_chunks = 0
    tok_counts: list[int] = []
    t0 = time.time()

    print(f"[processor] chunking {len(raw_files)} raw pages -> {settings.chunks_path}")
    with open(settings.chunks_path, "w", encoding="utf-8") as out:
        for path in raw_files:
            rec = json.load(open(path, encoding="utf-8"))
            extracted = extract.extract_content(rec["html"], rec["url"])
            if not extracted:
                skipped += 1
                continue
            pages += 1
            chash = _content_hash(extracted["content"])
            records = chunker.chunk_page(
                url=rec["url"],
                title=extracted["title"],
                content=extracted["content"],
                content_hash=chash,
            )
            for r in records:
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
                tok_counts.append(chunker.count_tokens(r["text"]))
            total_chunks += len(records)

    print("\n[processor] ===== chunk summary =====")
    print(f"[processor] pages extracted : {pages}")
    print(f"[processor] pages skipped   : {skipped} (no extractable content)")
    print(f"[processor] chunks written  : {total_chunks} -> {settings.chunks_path}")
    if tok_counts:
        tok_counts.sort()
        print(f"[processor] chunks/page avg : {total_chunks / max(pages, 1):.1f}")
        print(f"[processor] tokens/chunk    : "
              f"min={tok_counts[0]} median={int(statistics.median(tok_counts))} "
              f"max={tok_counts[-1]} (cap {chunker.CHUNK_MAX_TOKENS})")
        over = sum(1 for t in tok_counts if t > 512)
        print(f"[processor] chunks over 512 : {over}")
    print(f"[processor] elapsed         : {time.time() - t0:.1f}s")


def run_embed(settings: Settings) -> None:
    embedder.run(settings)


def run_query(settings: Settings, query: str) -> None:
    from . import db
    conn = db.connect(settings.database_url)
    embedder.similarity_query(conn, settings, embedder._client(settings), query, k=6)


def main() -> None:
    parser = argparse.ArgumentParser(prog="etl.process")
    parser.add_argument(
        "--steps",
        default="chunk,embed",
        help="comma-separated: chunk,embed (default: chunk,embed)",
    )
    parser.add_argument(
        "--query",
        help="run an ad-hoc similarity search against pg and exit",
    )
    args = parser.parse_args()

    settings = load_settings()
    if args.query:
        run_query(settings, args.query)
        return

    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    if "chunk" in steps:
        run_chunk(settings)
    if "embed" in steps:
        run_embed(settings)


if __name__ == "__main__":
    main()
