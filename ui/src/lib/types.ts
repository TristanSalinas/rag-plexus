// Types for the Node query tier (retrieval, prompt, chat API, UI). The ETL that
// produces these rows is a separate Python service (etl/); the shared contract
// is the pg `chunks` table schema, kept in sync with etl/db.py.
import type Anthropic from "@anthropic-ai/sdk";

/** Provenance metadata attached to every stored chunk (written by the pipeline,
 *  read back by retrieval so the app can cite sources). */
export interface ChunkMetadata {
  url: string;
  title: string;
  /** Nearest preceding header the chunk falls under. */
  section: string;
  chunkIndex: number;
  contentHash: string;
}

/** A retrieval hit returned from the vector store. */
export interface RetrievedChunk {
  text: string;
  metadata: ChunkMetadata;
  /** Cosine distance (lower = closer) as returned by pgvector. */
  distance: number;
}

/** Source as sent over the wire to the client (flattened subset of a chunk). */
export interface WireSource {
  url: string;
  title: string;
  section: string;
  distance: number;
}

/** NDJSON event contract for /api/chat, shared by the server and the client. */
export type ChatEvent =
  | { type: "sources"; sources: WireSource[] }
  | { type: "delta"; text: string }
  | { type: "done" }
  | { type: "error"; error: string };

/** Server side: retrieved context + the live Claude message stream. */
export interface Answer {
  sources: RetrievedChunk[];
  stream: ReturnType<Anthropic["messages"]["stream"]>;
}

/** UI side: one chat message. */
export interface Message {
  role: "user" | "assistant";
  content: string;
  sources?: WireSource[];
  error?: string;
}
