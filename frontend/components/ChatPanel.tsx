"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity } from "@/lib/format";
import type { ChatAction, ChatMessage } from "@/lib/types";

interface ChatPanelProps {
  /** Called after every assistant reply so the app can refresh portfolio/watchlist. */
  onReply?: (message: ChatMessage) => void;
}

export function ChatPanel({ onReply }: ChatPanelProps) {
  const [open, setOpen] = useState(true);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .chatHistory()
      .then(({ messages }) => {
        // Don't clobber anything sent while history was loading.
        if (!cancelled) setMessages((current) => (current.length ? current : messages));
      })
      .catch((err: Error) => !cancelled && setHistoryError(err.message));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, loading, open]);

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || loading) return;
    const local: ChatMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      content: text,
      actions: null,
      created_at: new Date().toISOString(),
    };
    setMessages((m) => [...m, local]);
    setDraft("");
    setLoading(true);
    try {
      const { message } = await api.sendChat(text);
      setMessages((m) => [...m, message]);
      onReply?.(message);
    } catch (err) {
      setMessages((m) => [
        ...m,
        {
          id: `error-${Date.now()}`,
          role: "assistant",
          content: `Message not delivered: ${err instanceof Error ? err.message : String(err)}`,
          actions: [],
          created_at: new Date().toISOString(),
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void send();
    }
  }

  return (
    <aside
      data-testid="chat-panel"
      data-open={open}
      className={`flex min-h-0 shrink-0 flex-col border-l border-rule bg-panel ${open ? "w-[300px] xl:w-[360px]" : "w-10"}`}
    >
      <header className="flex h-8 shrink-0 items-center justify-between border-b border-rule px-2">
        {open ? <h2 className="pl-1 text-[12px] font-semibold text-muted">FinAlly assistant</h2> : null}
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          aria-label={open ? "Collapse assistant" : "Open assistant"}
          className="px-1.5 text-[14px] text-muted hover:text-ink"
        >
          {open ? "»" : "«"}
        </button>
      </header>

      {open ? (
        <>
          <div ref={scrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-3">
            {historyError ? (
              <p className="text-[12px] text-down">Couldn’t load earlier messages: {historyError}</p>
            ) : null}
            {messages.length === 0 && !loading ? (
              <div className="space-y-2 text-[12px] text-muted">
                <p>Ask about your portfolio, or tell me to trade. For example:</p>
                <ul className="space-y-1 text-ink/80">
                  <li>“How concentrated is my portfolio?”</li>
                  <li>“Buy 5 NVDA”</li>
                  <li>“Add PYPL to my watchlist”</li>
                </ul>
              </div>
            ) : null}
            {messages.map((m) => (
              <ChatBubble key={m.id} message={m} />
            ))}
            {loading ? (
              <div data-testid="chat-loading" role="status" className="flex items-center gap-2 text-[12px] text-muted">
                <span className="flex gap-1" aria-hidden="true">
                  <span className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-info" />
                  <span className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-info [animation-delay:200ms]" />
                  <span className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-info [animation-delay:400ms]" />
                </span>
                Thinking…
              </div>
            ) : null}
          </div>
          <form onSubmit={send} className="flex shrink-0 items-end gap-2 border-t border-rule p-2">
            <textarea
              data-testid="chat-input"
              aria-label="Message the assistant"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={onKeyDown}
              rows={2}
              placeholder="Ask or instruct…"
              className="min-h-[40px] flex-1 resize-none border border-rule bg-canvas px-2 py-1.5 text-[13px] placeholder:text-faint focus:border-info focus:outline-none"
            />
            <button
              type="submit"
              data-testid="chat-send"
              disabled={loading || !draft.trim()}
              className="h-[40px] bg-commit px-3 text-[13px] font-semibold text-white hover:bg-commit-hover disabled:opacity-40"
            >
              Send
            </button>
          </form>
        </>
      ) : null}
    </aside>
  );
}

export function ChatBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return (
    <div data-testid="chat-message" data-role={message.role} className={isUser ? "flex justify-end" : ""}>
      <div
        className={
          isUser
            ? "max-w-[85%] border border-info/30 bg-info/10 px-2.5 py-1.5 text-[13px] whitespace-pre-wrap"
            : "text-[13px] leading-relaxed whitespace-pre-wrap text-ink"
        }
      >
        {message.content}
      </div>
      {message.actions && message.actions.length > 0 ? (
        <ul className="mt-1.5 space-y-1">
          {message.actions.map((a, i) => (
            <ActionResult key={i} action={a} />
          ))}
        </ul>
      ) : null}
    </div>
  );
}

const STATUS_STYLE: Record<ChatAction["status"], string> = {
  success: "border-up/40 text-up",
  failed: "border-down/50 text-down",
  not_attempted: "border-rule-strong text-faint",
};

const STATUS_MARK: Record<ChatAction["status"], string> = {
  success: "✓",
  failed: "✕",
  not_attempted: "–",
};

export function describeAction(a: ChatAction): string {
  if (a.type === "trade") {
    const verb = a.side === "buy" ? "Buy" : "Sell";
    const base = `${verb} ${formatQuantity(a.quantity)} ${a.ticker}`;
    if (a.status === "success") {
      return `${a.side === "buy" ? "Bought" : "Sold"} ${formatQuantity(a.quantity)} ${a.ticker}${
        a.price != null ? ` at ${formatPrice(a.price)}` : ""
      }`;
    }
    if (a.status === "failed") return `${base} failed${a.detail ? `: ${a.detail}` : ""}`;
    return `${base} not attempted${a.detail ? `: ${a.detail}` : " (an earlier trade failed)"}`;
  }
  const verb = a.action === "add" ? "Add" : "Remove";
  const target = `${a.ticker} ${a.action === "add" ? "to" : "from"} watchlist`;
  if (a.status === "success") return `${a.action === "add" ? "Added" : "Removed"} ${target}`;
  if (a.status === "failed") return `${verb} ${target} failed${a.detail ? `: ${a.detail}` : ""}`;
  return `${verb} ${target} not attempted`;
}

function ActionResult({ action }: { action: ChatAction }) {
  return (
    <li
      data-testid="chat-action"
      data-status={action.status}
      className={`flex items-start gap-1.5 border-l-2 bg-canvas/60 px-2 py-1 text-[12px] ${STATUS_STYLE[action.status]}`}
    >
      <span aria-hidden="true">{STATUS_MARK[action.status]}</span>
      <span>{describeAction(action)}</span>
    </li>
  );
}
