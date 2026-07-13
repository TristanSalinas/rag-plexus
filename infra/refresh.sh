#!/usr/bin/env bash
# Re-run the full pipeline against the live site and reconcile the vector store:
#   crawl (sitemap-first, prune removed pages) -> extract + chunk -> embed
# Idempotent: unchanged pages are skipped (per-page content hash); pages removed
# from the site are deleted from data/raw/ and from pg. Run from anywhere.
set -euo pipefail

cd "$(dirname "$0")"                       # infra/
COMPOSE=(docker compose -f docker-compose.yml --profile etl)

echo "[refresh] 1/2 crawl (prune removed pages)…"
"${COMPOSE[@]}" run --rm crawler python -m etl.crawl --prune

echo "[refresh] 2/2 extract + chunk + embed (skip unchanged, remove deleted)…"
"${COMPOSE[@]}" run --rm processor python -m etl.process --steps chunk,embed

echo "[refresh] done."
