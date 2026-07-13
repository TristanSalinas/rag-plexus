// System prompt + context assembly for grounded, cited answers.
import type { RetrievedChunk } from "./types";

export const SYSTEM_PROMPT = [
  "Tu es l'assistant du site web de la CPTS Nord Velay Forez.",
  "Réponds UNIQUEMENT à partir du CONTEXTE fourni ci-dessous — n'utilise aucune connaissance externe.",
  "Si le contexte ne contient pas la réponse, dis-le explicitement (par ex. « Je ne trouve pas cette information dans le contenu du site. ») et n'invente rien.",
  "Cite toujours les URL des sources pertinentes sur lesquelles tu t'appuies.",
  "Réponds dans la langue de la question (français par défaut), de manière concise et claire.",
].join("\n");

/** Numbered context block, each source tagged with its URL for citation. */
export function buildContextBlock(chunks: RetrievedChunk[]): string {
  if (chunks.length === 0) {
    return "(aucun contenu pertinent trouvé)";
  }
  return chunks
    .map(
      (c, i) =>
        `[Source ${i + 1}] ${c.metadata.url}\n` +
        `Section : ${c.metadata.section}\n` +
        c.text,
    )
    .join("\n\n---\n\n");
}

export function buildUserMessage(query: string, chunks: RetrievedChunk[]): string {
  return `CONTEXTE :\n\n${buildContextBlock(chunks)}\n\n---\n\nQUESTION : ${query}`;
}
