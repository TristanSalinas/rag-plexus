// Types for the Node query tier (retrieval, prompt, chat API). The ETL that
// produces these rows is a separate Python service (etl/); the shared contract
// is the pg `chunks` table schema, kept in sync with etl/db.py.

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
