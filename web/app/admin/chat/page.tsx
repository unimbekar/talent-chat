"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowUp, Square, SquarePen } from "lucide-react";

import { Button } from "@/components/ui/button";

type Turn = { role: "user" | "assistant"; content: string };

const STORE = "talent-admin-chat";

function load(): Turn[] {
  try {
    const raw = sessionStorage.getItem(STORE);
    const parsed = raw ? (JSON.parse(raw) as Turn[]) : [];
    return Array.isArray(parsed) ? parsed.filter((turn) => turn && (turn.role === "user" || turn.role === "assistant")) : [];
  } catch {
    return [];
  }
}

export default function ChatPage() {
  const router = useRouter();
  const [model, setModel] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const boxRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setTurns(load());
    let gone = false;
    fetch("/api/admin/chat")
      .then(async (response) => {
        if (response.status === 401) {
          router.push("/admin/login");
          return null;
        }
        return response.ok ? response.json() : null;
      })
      .then((data) => {
        if (!gone && data?.model) setModel(data.model);
      })
      .catch(() => undefined);
    return () => {
      gone = true;
    };
  }, [router]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [turns, busy]);

  function remember(next: Turn[]) {
    setTurns(next);
    try {
      sessionStorage.setItem(STORE, JSON.stringify(next.slice(-32)));
    } catch {
      // The conversation still shows for this visit.
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  function clearChat() {
    stop();
    remember([]);
    setError("");
    setDraft("");
  }

  async function send(event?: FormEvent) {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    const history = [...turns, { role: "user" as const, content: text }];
    remember([...history, { role: "assistant", content: "" }]);
    setDraft("");
    setError("");
    setBusy(true);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await fetch("/api/admin/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({ messages: history }),
        signal: controller.signal,
      });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok || !response.body) {
        setError("The model did not answer. Try again.");
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let reply = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let split = buffer.indexOf("\n\n");
        while (split >= 0) {
          const frame = buffer.slice(0, split);
          buffer = buffer.slice(split + 2);
          split = buffer.indexOf("\n\n");
          for (const line of frame.split("\n")) {
            if (!line.startsWith("data:")) continue;
            const eventData = JSON.parse(line.slice(5).trim()) as { type?: string; text?: string; message?: string; model?: string };
            if (eventData.type === "token" && eventData.text) {
              reply += eventData.text;
              const shown = reply;
              setTurns((current) => {
                const copy = current.slice();
                const last = copy[copy.length - 1];
                if (last?.role === "assistant") copy[copy.length - 1] = { role: "assistant", content: shown };
                return copy;
              });
            } else if (eventData.type === "error") {
              setError(eventData.message || "The model did not answer. Try again.");
            } else if (eventData.type === "done" && eventData.model) {
              setModel(eventData.model);
            }
          }
        }
      }
      if (!reply.trim()) setError("The model returned an empty reply. Try again.");
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) setError("The model did not answer. Try again.");
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  }

  return (
    <main className="mx-auto flex min-h-[70vh] w-full max-w-3xl flex-col">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="careers-kicker">Desk</p>
          <h1 className="page-title mt-2">Chat</h1>
          <p className="page-lead">Talk with the model the desk is running. This conversation does not search jobs or candidates.</p>
          {model && <p className="mt-2 font-mono text-xs text-ink/50">{model}</p>}
        </div>
        <Button type="button" variant="outline" size="sm" onClick={clearChat} disabled={turns.length === 0 && !draft}>
          <SquarePen />
          New chat
        </Button>
      </div>

      {error && (
        <p className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800" role="alert">
          {error}
        </p>
      )}

      <div className="mt-6 flex flex-1 flex-col gap-3">
        {turns.length === 0 && (
          <p className="rounded-2xl border border-dashed border-line px-4 py-8 text-center text-sm text-ink/55">
            Ask anything. Answers come from {model || "the selected model"} only.
          </p>
        )}
        {turns.map((turn, index) => (
          <div key={`${turn.role}-${index}`} className={turn.role === "user" ? "flex justify-end" : "flex justify-start"}>
            <div
              className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm leading-6 ${
                turn.role === "user" ? "bg-desk text-ink" : "border border-line bg-card text-ink"
              }`}
            >
              {turn.content || (busy && index === turns.length - 1 ? "…" : "")}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <form onSubmit={send} className="sticky bottom-[5.5rem] z-10 mt-4 bg-desk/90 pb-2 backdrop-blur lg:bottom-0">
        <div className="flex items-end gap-2 rounded-2xl border border-line bg-card p-2">
          <textarea
            ref={boxRef}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKey}
            rows={2}
            placeholder="Message the model"
            className="max-h-40 min-h-12 flex-1 resize-none bg-transparent px-2 py-2 text-sm leading-6 text-ink outline-none placeholder:text-ink/40"
            aria-label="Message"
          />
          {busy ? (
            <Button type="button" variant="outline" size="sm" onClick={stop} aria-label="Stop">
              <Square />
              Stop
            </Button>
          ) : (
            <Button type="submit" size="sm" disabled={!draft.trim()} aria-label="Send">
              <ArrowUp />
              Send
            </Button>
          )}
        </div>
        <p className="mt-2 text-xs text-ink/45">Enter sends. Shift+Enter adds a line.</p>
      </form>
    </main>
  );
}
