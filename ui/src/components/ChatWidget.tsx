import { useState, useRef, useEffect, type KeyboardEvent } from "react";
import type { Subscription } from "rxjs";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { chatStream$, type Source } from "../lib/chat-stream";

interface Message {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  error?: string;
}

/** Unique sources by URL, preserving order (already sorted best-first). */
function uniqueSources(sources: Source[]): Source[] {
  const seen = new Set<string>();
  const out: Source[] = [];
  for (const s of sources) {
    if (seen.has(s.url)) continue;
    seen.add(s.url);
    out.push(s);
  }
  return out;
}

export default function ChatWidget() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const subRef = useRef<Subscription | null>(null);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [messages]);

  // Cancel any in-flight stream when the component unmounts.
  useEffect(() => () => subRef.current?.unsubscribe(), []);

  function updateLast(fn: (m: Message) => Message) {
    setMessages((ms) => {
      const copy = ms.slice();
      copy[copy.length - 1] = fn(copy[copy.length - 1]);
      return copy;
    });
  }

  function send(e: { preventDefault: () => void }) {
    e.preventDefault();
    const q = input.trim();
    if (!q || busy) return;
    setInput("");
    setBusy(true);
    setMessages((m) => [
      ...m,
      { role: "user", content: q },
      { role: "assistant", content: "" },
    ]);

    subRef.current?.unsubscribe();
    subRef.current = chatStream$(q).subscribe({
      next: (evt) => {
        if (evt.type === "sources")
          updateLast((m) => ({ ...m, sources: evt.sources }));
        else if (evt.type === "delta")
          updateLast((m) => ({ ...m, content: m.content + evt.text }));
        else if (evt.type === "error")
          updateLast((m) => ({ ...m, error: evt.error }));
      },
      error: (err) => {
        updateLast((m) => ({
          ...m,
          error: err instanceof Error ? err.message : "Erreur réseau",
        }));
        setBusy(false);
      },
      complete: () => setBusy(false),
    });
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(e);
    }
  }

  return (
    <div className="chat">
      <div className="chat__messages" ref={listRef}>
        {messages.length === 0 && (
          <p className="chat__empty">
            Posez une question sur la CPTS Nord Velay Forez — ses missions,
            projets, actualités, adhésion…
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg msg--${m.role}`}>
            <div className="msg__bubble">
              {m.role === "assistant" ? (
                m.content ? (
                  <div className="md">
                    <ReactMarkdown
                      remarkPlugins={[remarkGfm]}
                      components={{
                        a: (props) => (
                          <a
                            href={props.href}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            {props.children}
                          </a>
                        ),
                      }}
                    >
                      {m.content}
                    </ReactMarkdown>
                  </div>
                ) : m.error ? null : (
                  <span className="msg__typing">…</span>
                )
              ) : (
                <span className="msg__text">{m.content}</span>
              )}
              {m.error && <span className="msg__error">⚠ {m.error}</span>}
            </div>
            {m.role === "assistant" && m.sources && m.sources.length > 0 && (
              <ul className="msg__sources">
                {uniqueSources(m.sources).map((s) => (
                  <li key={s.url}>
                    <a href={s.url} target="_blank" rel="noopener noreferrer">
                      {s.title || s.url}
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>

      <form className="chat__form" onSubmit={send}>
        <textarea
          className="chat__input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Votre question…"
          rows={1}
          disabled={busy}
        />
        <button
          className="chat__send"
          type="submit"
          disabled={busy || !input.trim()}
        >
          {busy ? "…" : "Envoyer"}
        </button>
      </form>
    </div>
  );
}
