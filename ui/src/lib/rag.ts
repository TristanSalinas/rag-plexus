// getAnswer: retrieve context, then stream a grounded answer from Claude.
import Anthropic from "@anthropic-ai/sdk";
import { Observable, of, concat, type Subscription } from "rxjs";
import type { Answer, ChatEvent, RetrievedChunk } from "./types";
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

/** Start a streamed Claude completion for a query given already-retrieved context. */
export function generate(
  query: string,
  sources: RetrievedChunk[],
): Answer["stream"] {
  return getAnthropic().messages.stream({
    model: MODEL,
    max_tokens: MAX_TOKENS,
    // Sonnet 5: disable thinking so tokens
    // stream immediately
    thinking: { type: "disabled" },
    system: SYSTEM_PROMPT,
    messages: [{ role: "user", content: buildUserMessage(query, sources) }],
  });
}

export async function getAnswer(query: string): Promise<Answer> {
  const sources = await retrieve(query, TOP_K);
  return { sources, stream: generate(query, sources) };
}

/**
 * The answer as a stream of NDJSON events: a `sources` event, then `delta`
 * events as Claude generates, then `done`. Unsubscribing aborts the Claude
 * request (e.g. when the client disconnects).
 */
export function answer$(
  query: string,
  sources: RetrievedChunk[],
): Observable<ChatEvent> {
  const head$ = of<ChatEvent>({
    type: "sources",
    sources: sources.map((s) => ({
      url: s.metadata.url,
      title: s.metadata.title,
      section: s.metadata.section,
      distance: s.distance,
    })),
  });

  const gen$ = new Observable<ChatEvent>((subscriber) => {
    const stream = generate(query, sources);
    stream.on("text", (text: string) =>
      subscriber.next({ type: "delta", text }),
    );
    stream
      .finalMessage()
      .then(() => {
        subscriber.next({ type: "done" });
        subscriber.complete();
      })
      .catch((err: unknown) => subscriber.error(err));
    return () => {
      stream.abort();
    };
  });

  return concat(head$, gen$);
}

/** Bridge the answer Observable to a web ReadableStream of NDJSON bytes. */
export function answerStream(
  query: string,
  sources: RetrievedChunk[],
): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  let sub: Subscription | undefined;
  return new ReadableStream<Uint8Array>({
    start(controller) {
      sub = answer$(query, sources).subscribe({
        next: (evt) =>
          controller.enqueue(encoder.encode(JSON.stringify(evt) + "\n")),
        error: (err: unknown) => {
          const error =
            err instanceof Error ? err.message : "generation failed";
          controller.enqueue(
            encoder.encode(JSON.stringify({ type: "error", error }) + "\n"),
          );
          controller.close();
        },
        complete: () => controller.close(),
      });
    },
    cancel() {
      sub?.unsubscribe();
    },
  });
}
