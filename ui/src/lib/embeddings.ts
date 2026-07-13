// Query embedding via the local TEI service (OpenAI-compatible), matching the
// ingest side (etl/embed.py). Same model, and the e5 "query: " prefix — queries
// MUST use "query: " where passages used "passage: ".
import OpenAI from "openai";

const EMBED_MODEL = "intfloat/multilingual-e5-base";

let client: OpenAI | null = null;

function getClient(): OpenAI {
  if (!client) {
    const baseURL = process.env.EMBEDDINGS_URL;
    if (!baseURL) {
      throw new Error("EMBEDDINGS_URL is not set");
    }
    // TEI is keyless; the SDK still requires a non-empty api key string.
    client = new OpenAI({ baseURL, apiKey: "not-needed" });
  }
  return client;
}

export async function embedQuery(text: string): Promise<number[]> {
  const resp = await getClient().embeddings.create({
    model: EMBED_MODEL,
    input: `query: ${text}`,
  });
  return resp.data[0].embedding as number[];
}

/** pgvector text literal, e.g. "[0.1,0.2,...]", for a `$1::vector` cast. */
export function toVectorLiteral(vector: number[]): string {
  return `[${vector.join(",")}]`;
}
