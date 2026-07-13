# Project: Website RAG Chatbot

Build a RAG chatbot that answers questions based on the crawled content of a website. Two separate stacks: a **Python ETL** (crawler + processor) that fills the vector DB, and a **Node/Astro** web tier that serves the UI and RAG chat endpoint. Postgres + pgvector is the shared store.

## Tech stack

**ETL (Python) — `etl/`, run as the `crawler` and `processor` services:**
- Crawler: Playwright for Python (target site may have JS-rendered pages). Check for `sitemap.xml` first and prefer it over link-following.
- Extraction: trafilatura (Python) — strip boilerplate, keep main content.
- Chunking: header-aware splitting, ~200–500 tokens per chunk, ~15% overlap, using `tiktoken` for accurate token counts.
- Embeddings: **local** `intfloat/multilingual-e5-base` (768-dim) served by a TEI `embeddings` service (OpenAI-compatible); called via the `openai` Python SDK with `base_url=EMBEDDINGS_URL`. e5 requires prefixes: embed passages as `"passage: " + text`.
- DB writes: `psycopg` + `pgvector` (Python), upsert into the `chunks` table (`vector(768)`).

**Web tier (Node/Astro) — `ui/`, the `astro-ui` service:**
- Astro with `output: 'server'` and the Node adapter; TypeScript throughout.
- Retrieval: `pg` + `pgvector` (Node) vector search; query embedded via the same local TEI service (`openai` SDK, `base_url=EMBEDDINGS_URL`), embedding queries as `"query: " + text`.
- Generation: Claude API (`claude-sonnet-5`) via `@anthropic-ai/sdk`, streamed responses.
- Chat UI: a single interactive React island, loaded with `client:load`.

**Shared:** Postgres + pgvector via Docker (`vector(1536)` column). Each stack has its own dependency set (Python deps in the image; Node `node_modules` under `ui/`) — nothing shared.

## Environment variables

All secrets and site config live in `infra/.env` (never hardcoded). Create `infra/.env.example` with:

```
ANTHROPIC_API_KEY=
EMBEDDINGS_URL=http://localhost:8080/v1
POSTGRES_USER=rag
POSTGRES_PASSWORD=rag
POSTGRES_DB=rag
DATABASE_URL=postgresql://rag:rag@localhost:5432/rag
SITE_URL=
CRAWL_MAX_DEPTH=3
CRAWL_MAX_PAGES=0   # 0 = no cap (all in-domain pages)
```

Embeddings run locally (no `OPENAI_API_KEY` needed) via a TEI `embeddings` service; only Claude generation needs a key.

`SITE_URL` is the target website to crawl — read it from the environment in `etl/etl/crawl.py`, never hardcode it. Fail fast with a clear error if it's missing when the crawler runs.

## Folder structure

Monorepo (single `.gitignore` at root), two isolated stacks + infra. No shared dependencies.

```
ui/                        # Node/Astro web tier (its OWN package.json + node_modules)
  Dockerfile               # astro-ui image (node user); docker-entrypoint.sh
  astro.config.mjs
  tsconfig.json
  package.json             # Node deps: astro, react, @anthropic-ai/sdk, openai, pg, pgvector
  src/pages/api/           # chat.ts — the RAG endpoint
  src/pages/               # index.astro — chat UI page
  src/components/          # ChatWidget
  src/lib/                 # retrieval.ts, prompt.ts, types.ts — Node query-tier logic
etl/                       # Python ETL (its OWN pyproject.toml; deps installed in the image)
  Dockerfile               # rag-plexus-etl image (Playwright Chromium; appuser)
  pyproject.toml
  etl/                     # config.py, db.py, crawl.py, extract.py, chunk.py, embed.py, process.py
infra/                     # ops: compose, env, docs, pg init
  docker-compose.yml       # services: pg, embeddings (TEI), astro-ui, crawler, processor
  .env / .env.example      # secrets + config for tooling/containers
  docker/init-db/          # pgvector extension bootstrap
  docs/                    # documentation
data/                      # raw crawled pages, chunks.jsonl (gitignored, repo root; shared via volume)
```

Run inside the containers from the repo root: `docker compose -f infra/docker-compose.yml up astro-ui` for the web tier; `docker compose -f infra/docker-compose.yml run --rm crawler|processor` for the ETL.

## Build in phases

Work through each phase in order. Run and test what you build, then pause with a summary before starting the next phase. Ask before Phase 1 if anything about the target site's structure or my preferences is unclear.

### Phase 0 — Setup
Scaffold both stacks (`ui/` Astro + `etl/` Python), the 4-service compose, `infra/.env.example`, folder structure. Add `.env` to `.gitignore`. **(Done.)**

### Phase 1 — Crawler
Implement `etl/etl/crawl.py` (`crawler` service), reading the target URL from `SITE_URL`. Respect `robots.txt`, stay within the target domain, dedupe URLs, respect `CRAWL_MAX_DEPTH`/`CRAWL_MAX_PAGES`. Save raw HTML + URL + timestamp to `data/raw/`. Run `docker compose run --rm crawler` and show a summary of pages found.

### Phase 2 — Extraction + chunking
Implement `etl/etl/extract.py` (trafilatura) and `etl/etl/chunk.py`. Strip nav/footer/ads, keep main content only. Chunk with header-awareness, attach `{url, title, section, chunkIndex}` metadata. Output `data/chunks.jsonl`. Show 5 sample chunks to sanity-check quality before embedding. The `processor` must run extract+chunk **without** embedding (a `--steps` flag or equivalent) so this review gate works. Keep chunks well under the e5 **512-token** input limit (target ~200–450).

### Phase 3 — Embedding + vector store
Implement `etl/etl/embed.py`, wired into the `processor` service, to batch-embed chunks (via the local TEI service; prefix passages with `"passage: "`) and upsert into pg with metadata. Add a **cosine** pgvector index (`vector_cosine_ops`, HNSW) so retrieval uses `<=>`. Include a content hash per page so re-crawls only re-embed changed content (delete a page's old chunks before re-inserting). Run a test similarity query manually and show the results.

### Phase 4 — Retrieval + generation logic
Write `ui/src/lib/retrieval.ts` (embed query via the local TEI service, prefixing with `"query: "` → cosine `<=>` vector search top-k 6) and `ui/src/lib/prompt.ts` (system prompt instructing Claude to answer only from provided context, always cite source URLs, and explicitly say when the context doesn't cover the question). Combine into a `getAnswer(query)` function. (Confirm the Claude model id before wiring generation.)

### Phase 5 — API route
Write `ui/src/pages/api/chat.ts` as a POST endpoint using `getAnswer`, streaming the response back to the client. Add input validation and error handling. Test with `curl` before touching the UI.

### Phase 6 — Chat UI
Build the `ChatWidget` island: message list, input box, streaming response display, source links shown under each answer. Wire it into `index.astro`.

### Phase 7 — Refresh pipeline
Add a way to re-run the full pipeline (crawl → extract → chunk → embed) that skips unchanged pages via the content hash. A documented sequence of `docker compose run --rm crawler && … processor` (or a small helper script in `infra/`) is fine — doesn't need to be a hosted cron yet.

## Notes for the agent

- Never hardcode the site URL or any API keys anywhere in source — always read from the environment (`infra/.env`).
- Keep each phase's output reviewable (sample data, test queries, curl output) before moving to the next phase.
- Prefer simple, debuggable code over heavy framework abstraction (e.g. no LangChain/LlamaIndex needed — plain calls to the SDKs are enough at this scale).
