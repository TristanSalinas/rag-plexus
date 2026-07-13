// getAnswer: retrieve context, then stream a grounded answer from Claude.
import Anthropic from "@anthropic-ai/sdk";
import type { RetrievedChunk } from "./types";
import { retrieve, TOP_K } from "./retrieval";
import { SYSTEM_PROMPT, buildUserMessage } from "./prompt";

const MODEL = "claude-sonnet-5";
const MAX_TOKENS = 1024;

let anthropic: Anthropic | null = null;

function getAnthropic(): Anthropic {
  if (!anthropic) {
    if (!process.env.ANTHROPIC_API_KEY) {
      throw new Error("ANTHROPIC_API_KEY is not set");
    }
    anthropic = new Anthropic(); // reads ANTHROPIC_API_KEY from the environment
  }
  return anthropic;
}

export interface Answer {
  /** Retrieved chunks used as context, for showing source links in the UI. */
  sources: RetrievedChunk[];
  /** Live Claude message stream; the API route pipes its text to the client. */
  stream: ReturnType<Anthropic["messages"]["stream"]>;
}

/** Start a streamed Claude completion for a query given already-retrieved context. */
export function generate(query: string, sources: RetrievedChunk[]): Answer["stream"] {
  return getAnthropic().messages.stream({
    model: MODEL,
    max_tokens: MAX_TOKENS,
    // Sonnet 5: no temperature/top_p (400 if sent); disable thinking so tokens
    // stream immediately (omitting `thinking` would enable adaptive thinking).
    thinking: { type: "disabled" },
    system: SYSTEM_PROMPT,
    messages: [{ role: "user", content: buildUserMessage(query, sources) }],
  });
}

export async function getAnswer(query: string): Promise<Answer> {
  const sources = await retrieve(query, TOP_K);
  return { sources, stream: generate(query, sources) };
}
