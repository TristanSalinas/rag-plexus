// Browser-side helper: POST to /api/chat and expose the NDJSON stream as an
// RxJS Observable of parsed events. Unsubscribing aborts the fetch.
import { Observable } from "rxjs";

export interface Source {
  url: string;
  title: string;
  section: string;
  distance: number;
}

export type ChatEvent =
  | { type: "sources"; sources: Source[] }
  | { type: "delta"; text: string }
  | { type: "done" }
  | { type: "error"; error: string };

export function chatStream$(message: string): Observable<ChatEvent> {
  return new Observable<ChatEvent>((subscriber) => {
    const controller = new AbortController();

    (async () => {
      try {
        const resp = await fetch("/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ message }),
          signal: controller.signal,
        });

        if (!resp.ok || !resp.body) {
          const err = await resp.json().catch(() => ({ error: `HTTP ${resp.status}` }));
          subscriber.next({ type: "error", error: err.error ?? `HTTP ${resp.status}` });
          subscriber.complete();
          return;
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          let nl: number;
          while ((nl = buf.indexOf("\n")) >= 0) {
            const line = buf.slice(0, nl);
            buf = buf.slice(nl + 1);
            if (line.trim()) subscriber.next(JSON.parse(line) as ChatEvent);
          }
        }
        subscriber.complete();
      } catch (err) {
        if (controller.signal.aborted) subscriber.complete();
        else subscriber.error(err);
      }
    })();

    return () => controller.abort();
  });
}
