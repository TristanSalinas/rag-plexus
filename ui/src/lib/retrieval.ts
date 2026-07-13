// Retrieval: embed the query (local TEI) then cosine `<=>` vector search in pg.
import type { RetrievedChunk } from "./types";
import { getPool } from "./db";
import { embedQuery, toVectorLiteral } from "./embeddings";

export const TOP_K = 6;

export async function retrieve(query: string, k: number = TOP_K): Promise<RetrievedChunk[]> {
  const embedding = await embedQuery(query);
  const { rows } = await getPool().query(
    `SELECT url, title, section, chunk_index, content_hash, text,
            embedding <=> $1::vector AS distance
       FROM chunks
   ORDER BY distance
      LIMIT $2`,
    [toVectorLiteral(embedding), k],
  );
  return rows.map((r) => ({
    text: r.text,
    distance: Number(r.distance),
    metadata: {
      url: r.url,
      title: r.title,
      section: r.section,
      chunkIndex: r.chunk_index,
      contentHash: r.content_hash,
    },
  }));
}
