// POST /api/chat — RAG endpoint. Retrieves context, then streams a grounded
// answer as newline-delimited JSON (NDJSON):
//   {"type":"sources","sources":[{url,title,section,distance}, ...]}
//   {"type":"delta","text":"..."}          (many)
//   {"type":"done"}
//   {"type":"error","error":"..."}
import type { APIRoute } from "astro";
import { retrieve } from "../../lib/retrieval";
import { generate } from "../../lib/rag";

export const prerender = false;

const MAX_MESSAGE_LEN = 2000;

function jsonError(status: number, error: string): Response {
  return new Response(JSON.stringify({ error }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export const POST: APIRoute = async ({ request }) => {
  // --- input validation ---
  if (!request.headers.get("content-type")?.includes("application/json")) {
    return jsonError(415, "Content-Type must be application/json");
  }
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return jsonError(400, "Invalid JSON body");
  }
  const raw = (body as { message?: unknown } | null)?.message;
  const message = typeof raw === "string" ? raw.trim() : "";
  if (!message) {
    return jsonError(400, "`message` is required and must be a non-empty string");
  }
  if (message.length > MAX_MESSAGE_LEN) {
    return jsonError(400, `\`message\` too long (max ${MAX_MESSAGE_LEN} characters)`);
  }

  // --- retrieval (before opening the stream, so failures return a clean status) ---
  let sources;
  try {
    sources = await retrieve(message);
  } catch (err) {
    console.error("[api/chat] retrieval failed:", err);
    return jsonError(503, "Retrieval failed (is the database / embeddings service up?)");
  }

  // --- stream the answer as NDJSON ---
  const encoder = new TextEncoder();
  const readable = new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (obj: unknown) => controller.enqueue(encoder.encode(JSON.stringify(obj) + "\n"));
      try {
        send({
          type: "sources",
          sources: sources.map((s) => ({
            url: s.metadata.url,
            title: s.metadata.title,
            section: s.metadata.section,
            distance: s.distance,
          })),
        });

        const stream = generate(message, sources);
        stream.on("text", (text: string) => send({ type: "delta", text }));
        await stream.finalMessage();

        send({ type: "done" });
      } catch (err) {
        console.error("[api/chat] generation failed:", err);
        send({ type: "error", error: err instanceof Error ? err.message : "generation failed" });
      } finally {
        controller.close();
      }
    },
  });

  return new Response(readable, {
    headers: {
      "Content-Type": "application/x-ndjson; charset=utf-8",
      "Cache-Control": "no-cache",
    },
  });
};
