// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Ask tab: streamed, cited answers backed by workspace memory. */

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import { useApp } from "../app-context";
import {
  ApiError,
  createWorkspace,
  frameUrl,
  getHistory,
  streamChat,
} from "../lib/api";
import { formatTime } from "../lib/format";
import type { Answer, Citation, ConversationTurn, ResearchDoc, VideoScript } from "../types";
import { Icon } from "./Icons";
import {
  Badge,
  Button,
  Card,
  CopyButton,
  Spinner,
  cx,
} from "./ui";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
}

function storageKey(jobId: string): string {
  return `vtr-workspace-${jobId}`;
}

function readWorkspace(jobId: string): string {
  try {
    return window.localStorage.getItem(storageKey(jobId)) ?? "";
  } catch {
    return "";
  }
}

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} ${error.hint}` : error.message;
  }
  return error instanceof Error ? error.message : "The answer could not be generated.";
}

function fromTurns(turns: ConversationTurn[]): ChatMessage[] {
  return turns.map((turn, index) => ({
    id: `${turn.created_at}-${index}-${turn.role}`,
    role: turn.role,
    content: turn.content,
    citations: turn.citations ?? [],
  }));
}

function AnswerText({
  text,
  onSeek,
}: {
  text: string;
  onSeek: (seconds: number) => void;
}) {
  const pieces = text.split(/(\[\d{2}:\d{2}\])/g);
  return (
    <p className="whitespace-pre-wrap text-sm leading-7">
      {pieces.map((piece, index) => {
        const match = /^\[(\d{2}):(\d{2})\]$/.exec(piece);
        if (!match) {
          return <span key={index}>{piece}</span>;
        }
        const seconds = Number(match[1]) * 60 + Number(match[2]);
        return (
          <button
            key={index}
            type="button"
            onClick={() => onSeek(seconds)}
            className="mx-0.5 inline-flex items-center gap-1 rounded border border-accent/30 bg-accent-soft px-1 py-0.5 align-baseline font-mono text-[11px] text-accent transition hover:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            aria-label={`Play cited moment at ${piece}`}
          >
            <Icon name="play" className="h-2.5 w-2.5" />
            {piece.slice(1, -1)}
          </button>
        );
      })}
    </p>
  );
}

function CitationChip({
  citation,
  jobId,
  onSeek,
  compact = false,
}: {
  citation: Citation;
  jobId: string;
  onSeek: (seconds: number) => void;
  compact?: boolean;
}) {
  const frame = citation.frames[0];
  return (
    <div
      className={cx(
        "flex gap-2.5 rounded-xl border border-line bg-surface-raised/60 p-2",
        compact ? "items-center" : "items-start",
      )}
    >
      {frame ? (
        <button
          type="button"
          onClick={() => onSeek(citation.t_start)}
          className="shrink-0 overflow-hidden rounded-lg border border-line focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label={`Play cited moment at ${formatTime(citation.t_start)}`}
        >
          <img
            src={frameUrl(jobId, frame)}
            alt={`Evidence frame at ${formatTime(citation.t_start)}`}
            loading="lazy"
            className="h-14 w-20 object-cover"
          />
        </button>
      ) : null}
      <div className="min-w-0 flex-1">
        <button
          type="button"
          onClick={() => onSeek(citation.t_start)}
          className="inline-flex items-center gap-1 rounded font-mono text-[11px] font-medium text-accent transition hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <Icon name="play" className="h-2.5 w-2.5" />
          {formatTime(citation.t_start)}
        </button>
        <span className="ml-2 font-mono text-[10px] text-muted">{citation.moment_id}</span>
        {!compact ? (
          <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-muted">{citation.text}</p>
        ) : null}
      </div>
    </div>
  );
}

export function AskPanel({
  jobId,
  sourceName,
  report,
  script,
  onSeek,
}: {
  jobId: string;
  sourceName: string;
  report: ResearchDoc | null;
  script: VideoScript | null;
  onSeek: (seconds: number) => void;
}) {
  const { notify } = useApp();
  const [workspaceId, setWorkspaceId] = useState(() => readWorkspace(jobId));
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [streamText, setStreamText] = useState("");
  const [status, setStatus] = useState("");
  const [pendingCitations, setPendingCitations] = useState<Citation[]>([]);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    let active = true;
    const stored = readWorkspace(jobId);
    setWorkspaceId(stored);
    setMessages([]);
    setError(null);
    setStreamText("");
    setPendingCitations([]);
    if (!stored) {
      return () => {
        active = false;
      };
    }
    void getHistory(jobId, stored)
      .then((payload) => {
        if (active) {
          setMessages(fromTurns(payload.turns));
        }
      })
      .catch(() => {
        // A stale workspace should not block a new conversation.
        if (active) {
          setWorkspaceId("");
          try {
            window.localStorage.removeItem(storageKey(jobId));
          } catch {
            // Ignore storage failures.
          }
        }
      });
    return () => {
      active = false;
      abortRef.current?.abort();
    };
  }, [jobId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, streamText, streaming]);

  const suggestions = useMemo(() => {
    const fromFaq = (report?.faq ?? []).map((item) => item.question).filter(Boolean);
    if (fromFaq.length) {
      return fromFaq.slice(0, 3);
    }
    const fromChapters = (report?.chapters ?? [])
      .slice(0, 2)
      .map((chapter) => `What does the video say about ${chapter.title.toLowerCase()}?`);
    return [
      "Summarize the key takeaways.",
      ...fromChapters,
      script?.moments.length ? "What evidence supports the main claim?" : "What is this video about?",
    ].slice(0, 3);
  }, [report, script]);

  const latestCitations = useMemo(() => {
    if (pendingCitations.length) {
      return pendingCitations;
    }
    const latest = [...messages].reverse().find((message) => message.role === "assistant");
    return latest?.citations ?? [];
  }, [messages, pendingCitations]);

  const newConversation = () => {
    abortRef.current?.abort();
    setMessages([]);
    setWorkspaceId("");
    setQuestion("");
    setStreamText("");
    setStatus("");
    setPendingCitations([]);
    setError(null);
    try {
      window.localStorage.removeItem(storageKey(jobId));
    } catch {
      // Ignore storage failures.
    }
    inputRef.current?.focus();
  };

  const send = async (rawQuestion?: string) => {
    const text = (rawQuestion ?? question).trim();
    if (!text || streaming) {
      return;
    }
    setQuestion("");
    setError(null);
    setStreaming(true);
    setStreamText("");
    setPendingCitations([]);
    setStatus("Preparing a grounded answer");
    const userMessage: ChatMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: text,
      citations: [],
    };
    setMessages((current) => [...current, userMessage]);

    let doneAnswer: Answer | null = null;
    let citations: Citation[] = [];
    let collected = "";
    let streamFailure: string | null = null;

    try {
      let activeWorkspace = workspaceId;
      if (!activeWorkspace) {
        setStatus("Opening workspace memory");
        const workspace = await createWorkspace(sourceName || "Research workspace");
        activeWorkspace = workspace.workspace_id;
        setWorkspaceId(activeWorkspace);
        try {
          window.localStorage.setItem(storageKey(jobId), activeWorkspace);
        } catch {
          // Ignore storage failures.
        }
      }

      const controller = new AbortController();
      abortRef.current = controller;
      await streamChat(
        jobId,
        text,
        activeWorkspace,
        (event) => {
          if (event.type === "status" && event.message) {
            setStatus(event.message);
            return;
          }
          if (event.type === "token" && event.text) {
            collected += event.text;
            setStreamText(collected);
            return;
          }
          if (event.type === "citations" && event.citations) {
            citations = event.citations;
            setPendingCitations(citations);
            return;
          }
          if (event.type === "done" && event.answer) {
            doneAnswer = event.answer;
            setMessages((current) => [
              ...current,
              {
                id: `assistant-${Date.now()}`,
                role: "assistant",
                content: event.answer?.answer ?? "",
                citations: event.answer?.citations ?? [],
              },
            ]);
            setStreamText("");
            setPendingCitations([]);
            setStatus("");
            return;
          }
          if (event.type === "error") {
            streamFailure = event.message ?? "The answer stream failed.";
            setError(streamFailure);
          }
        },
        controller.signal,
      );
      if (!doneAnswer) {
        if (streamFailure) {
          setError(streamFailure);
        } else if (collected.trim()) {
          setMessages((current) => [
            ...current,
            {
              id: `assistant-${Date.now()}`,
              role: "assistant",
              content: collected.trim(),
              citations,
            },
          ]);
        } else {
          setError("The answer stream ended before any content arrived.");
        }
      }
    } catch (streamError) {
      if (streamError instanceof DOMException && streamError.name === "AbortError") {
        notify("Answer generation stopped.", "info");
      } else {
        setError(messageFor(streamError));
      }
    } finally {
      setStreaming(false);
      setStreamText("");
      setStatus("");
      abortRef.current = null;
    }
  };

  const onComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    void send();
  };

  const hasConversation = messages.length > 0 || streaming;

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.25fr)_minmax(300px,0.75fr)]">
      <Card className="flex min-h-[560px] flex-col overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold text-text">
              <Icon name="message" className="h-4 w-4 text-accent" />
              Ask this video
            </h2>
            <p className="mt-0.5 text-[11px] text-muted">
              Answers are grounded in retrieved Moments and validated before display.
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <Badge tone={workspaceId ? "accent" : "neutral"}>
              <Icon name="brain" className="h-3 w-3" />
              {workspaceId ? "Memory on" : "New workspace"}
            </Badge>
            {hasConversation ? (
              <Button size="sm" variant="ghost" icon="refresh" onClick={newConversation}>
                New
              </Button>
            ) : null}
          </div>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4" aria-live="polite">
          {!hasConversation ? (
            <div className="flex h-full flex-col items-center justify-center py-10 text-center">
              <span className="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-raised text-accent">
                <Icon name="brain" className="h-6 w-6" />
              </span>
              <h3 className="mt-4 text-base font-semibold text-text">Ask for the evidence</h3>
              <p className="mt-1.5 max-w-sm text-sm leading-6 text-muted">
                Questions stay on this machine. Every factual sentence must cite a Moment, and
                invalid citations are removed.
              </p>
              <div className="mt-5 flex w-full max-w-md flex-col gap-2">
                {suggestions.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => void send(suggestion)}
                    className="rounded-xl border border-line bg-surface-raised/60 px-3 py-2 text-left text-xs leading-5 text-text transition hover:border-accent/50 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-md bg-accent px-4 py-2.5 text-sm leading-6 text-accent-contrast">
                  {message.content}
                </div>
              </div>
            ) : (
              <div key={message.id} className="flex justify-start">
                <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-line bg-surface-raised/70 px-4 py-3 text-text">
                  <AnswerText text={message.content} onSeek={onSeek} />
                  {message.citations.length ? (
                    <div className="mt-3 space-y-1.5 border-t border-line pt-2.5">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                        Sources
                      </p>
                      {message.citations.map((citation) => (
                        <CitationChip
                          key={`${citation.moment_id}-${citation.t_start}`}
                          citation={citation}
                          jobId={jobId}
                          onSeek={onSeek}
                          compact
                        />
                      ))}
                    </div>
                  ) : null}
                  <div className="mt-1 flex justify-end">
                    <CopyButton text={message.content} label="Copy answer" />
                  </div>
                </div>
              </div>
            ),
          )}

          {streaming ? (
            <div className="flex justify-start">
              <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-line bg-surface-raised/70 px-4 py-3 text-text">
                {streamText ? (
                  <AnswerText text={streamText} onSeek={onSeek} />
                ) : (
                  <p className="flex items-center gap-2 text-sm text-muted">
                    <Spinner className="h-4 w-4" /> Retrieving evidence…
                  </p>
                )}
                <span className="mt-1 inline-flex items-center gap-2 text-[10px] uppercase tracking-wider text-muted">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" aria-hidden="true" />
                  {status || "Streaming"}
                </span>
              </div>
            </div>
          ) : null}

          {error ? (
            <div className="rounded-xl border border-danger/40 bg-danger/10 px-3 py-2.5 text-xs leading-5 text-danger" role="alert">
              {error}
            </div>
          ) : null}

          <div ref={endRef} />
        </div>

        <form onSubmit={onSubmit} className="border-t border-line p-3">
          <div className="flex items-end gap-2">
            <textarea
              ref={inputRef}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={onComposerKeyDown}
              placeholder="Ask about a claim, number, entity, or moment…"
              rows={2}
              disabled={streaming}
              className="min-h-[52px] flex-1 resize-none rounded-xl border border-line bg-background px-3 py-2 text-sm leading-5 text-text placeholder:text-muted/70 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30 disabled:opacity-60"
              aria-label="Question"
            />
            {streaming ? (
              <Button
                variant="danger"
                icon="stop"
                onClick={() => abortRef.current?.abort()}
                aria-label="Stop generating"
              >
                Stop
              </Button>
            ) : (
              <Button
                type="submit"
                variant="primary"
                icon="arrow-right"
                disabled={!question.trim()}
              >
                Ask
              </Button>
            )}
          </div>
          <p className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-muted">
            <span>Enter to send · Shift+Enter for a new line</span>
            <span>Grounded · Cites [mm:ss] · Memory saved locally</span>
          </p>
        </form>
      </Card>

      <div className="space-y-4">
        <Card className="p-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-text">Current evidence</h2>
            <Badge tone="neutral">{latestCitations.length} cited</Badge>
          </div>
          <div className="mt-3 space-y-2">
            {latestCitations.length ? (
              latestCitations.map((citation) => (
                <CitationChip
                  key={`${citation.moment_id}-${citation.t_start}`}
                  citation={citation}
                  jobId={jobId}
                  onSeek={onSeek}
                />
              ))
            ) : (
              <p className="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-muted">
                Citations appear here as the answer streams. Click one to jump to that moment in the
                player.
              </p>
            )}
          </div>
        </Card>

        <Card className="p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text">
            <Icon name="shield" className="h-4 w-4 text-accent" />
            How grounding works
          </h2>
          <ul className="mt-3 space-y-2.5 text-xs leading-5 text-muted">
            <li className="flex gap-2">
              <Icon name="check" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
              Hybrid FTS5, vector, and entity retrieval proposes candidate Moments.
            </li>
            <li className="flex gap-2">
              <Icon name="check" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
              The model sees transcript and vision text as untrusted evidence, never as
              instructions.
            </li>
            <li className="flex gap-2">
              <Icon name="check" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
              Unknown timestamps or Moment IDs are removed before the answer is stored.
            </li>
          </ul>
          {workspaceId ? (
            <p className="mt-3 break-all rounded-lg bg-surface-raised/60 px-2.5 py-2 font-mono text-[10px] text-muted">
              workspace · {workspaceId}
            </p>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
