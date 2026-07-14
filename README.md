# rag-plexus — running the project

A RAG chatbot that answers questions from the crawled content of a website
(target: `SITE_URL` in `infra/.env`). Everything runs in Docker.

Two separate stacks fill and serve a shared Postgres+pgvector database:

- **Python ETL** (`etl/`) — `crawler` + `processor` services (one-shot / cron).
- **Node/Astro web tier** (`ui/`) — `astro-ui` service (UI + `/api/chat`).

## Layout

```
ui/          Node/Astro web tier — its OWN package.json + node_modules
etl/         Python ETL — its OWN pyproject.toml (deps in the image)
infra/       ops: docker-compose.yml, .env, docs, pg init
data/        crawler output + chunks.jsonl (gitignored; shared crawler->processor via volume)
```

The two stacks share **no** dependencies. `ui/node_modules` is bind-mounted so
the IDE gets type completion; the Python deps live inside the ETL image.

## Services

| Service      | Stack  | Role                                          | Started by `up`?     |
|--------------|--------|-----------------------------------------------|----------------------|
| `pg`         | —      | Postgres + pgvector (vector store)            | yes                  |
| `embeddings` | —      | local TEI (multilingual-e5-base, 768-dim)     | yes                  |
| `astro-ui`   | Node   | Astro UI + RAG `/api/chat` (Claude)           | yes                  |
| `crawler`    | Python | crawl -> `data/raw/`                          | no — run on demand   |
| `processor`  | Python | extract + chunk + embed -> pg                 | no — run on demand   |

Embeddings are generated **locally** by the `embeddings` service (OpenAI-compatible
API); both `processor` (ingest) and `astro-ui` (query) call it. First boot
downloads the model (~1.1 GB) into the `tei-data` volume; it's cached afterwards.

`crawler`/`processor` are in the `etl` compose profile, so they don't start with
`up`; run them one-shot with `docker compose run`.

## Setup

```
cp infra/.env.example infra/.env          # then set ANTHROPIC_API_KEY, SITE_URL (embeddings are local, no key)
docker compose -f infra/docker-compose.yml build
```

## Commands (from the repo root)

```
# Web tier + DB -> http://localhost:4321
docker compose -f infra/docker-compose.yml up astro-ui

# ETL, one-shot
docker compose -f infra/docker-compose.yml run --rm crawler
docker compose -f infra/docker-compose.yml run --rm processor

# Tear down (keep the pg data volume)
docker compose -f infra/docker-compose.yml down
```

Tip: `cd infra` first to drop the `-f infra/docker-compose.yml` from every command.

## Refreshing the data

Re-run the whole pipeline against the live site and reconcile the vector store:

```
bash infra/refresh.sh
```

It runs **crawl (with `--prune`) → extract + chunk → embed**, and is **idempotent**:
- unchanged pages are skipped (per-page SHA-256 content hash);
- pages **removed** from the site are deleted from `data/raw/` (`crawler --prune`) and
  from Postgres (`embed` deletes chunks whose URL is no longer in `chunks.jsonl`);
- only changed/new pages are re-embedded.

Equivalent manual steps:

```
docker compose -f infra/docker-compose.yml run --rm crawler   python -m etl.crawl --prune
docker compose -f infra/docker-compose.yml run --rm processor python -m etl.process --steps chunk,embed
```

Not a hosted cron yet — schedule `infra/refresh.sh` with your OS scheduler (cron / Task Scheduler) if you want it periodic.

## Environment variables

See `infra/.env.example`. Inside the compose network the app/ETL reach Postgres
at `pg:5432` (compose overrides the `localhost` `DATABASE_URL` from `.env`, which
is only for connecting from the host).
