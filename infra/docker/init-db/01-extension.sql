-- Enable pgvector. Runs once on first DB init; embed.ts also ensures the schema
-- idempotently at runtime, so this is just a convenience for a clean bootstrap.
CREATE EXTENSION IF NOT EXISTS vector;
