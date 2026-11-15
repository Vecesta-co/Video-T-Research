// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Evidence tab: hybrid search plus every Moment with its frames and vision text. */

import { memo, useEffect, useMemo, useRef, useState } from "react";

import { ApiError, frameUrl, searchEvidence } from "../lib/api";
import { formatTime, percent, titleCase } from "../lib/format";
import type { Moment, SearchHit, VideoScript } from "../types";
import { Icon } from "./Icons";
import { Badge, Button, Card, EmptyState, ProgressBar, Spinner, TimestampButton } from "./ui";

/** Cards rendered before the user asks for more; keeps 2,000-Moment jobs fast. */
const PAGE_SIZE = 50;

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} ${error.hint}` : error.message;
  }
  return error instanceof Error ? error.message : "Search failed.";
}

function FrameStrip({
  jobId,
  frames,
  fallbackTime,
  frameTimes,
  onSeek,
}: {
  jobId: string;
  frames: string[];
  fallbackTime: number;
  frameTimes: Map<string, number>;
  onSeek: (seconds: number) => void;
}) {
  if (!frames.length) {
    return null;
  }
  return (
    <div className="flex gap-2 overflow-x-auto pb-1">
      {frames.slice(0, 4).map((frame) => (
        <button
          key={frame}
          type="button"
          onClick={() => onSeek(frameTimes.get(frame) ?? fallbackTime)}
          className="group shrink-0 overflow-hidden rounded-lg border border-line focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label={`Jump to frame at ${formatTime(frameTimes.get(frame) ?? fallbackTime)}`}
        >
          <img
            src={frameUrl(jobId, frame)}
            alt={`Evidence frame from ${formatTime(frameTimes.get(frame) ?? fallbackTime)}`}
            loading="lazy"
            className="h-20 w-32 object-cover transition duration-300 group-hover:scale-[1.04]"
            onError={(event) => {
              event.currentTarget.style.visibility = "hidden";
            }}
          />
        </button>
      ))}
    </div>
  );
}

const MomentCard = memo(function MomentCard({
  moment,
  jobId,
  frameTimes,
  onSeek,
}: {
  moment: Moment;
  jobId: string;
  frameTimes: Map<string, number>;
  onSeek: (seconds: number) => void;
}) {
  return (
    <Card as="article" className="moment-card p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <TimestampButton
            seconds={moment.t_start}
            onSeek={onSeek}
            label={`Play moment starting ${formatTime(moment.t_start)}`}
          />
          <span className="font-mono text-[11px] text-muted">
            {formatTime(moment.t_start)} – {formatTime(moment.t_end)}
          </span>
          <span className="font-mono text-[10px] text-muted/70">{moment.moment_id}</span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {moment.vision?.content_type && moment.vision.content_type !== "unknown" ? (
            <Badge tone="neutral">{titleCase(moment.vision.content_type)}</Badge>
          ) : null}
          {moment.frames.length ? (
            <Badge tone="neutral">
              <Icon name="film" className="h-3 w-3" />
              {moment.frames.length}
            </Badge>
          ) : null}
        </div>
      </div>

      <p className="mt-3 text-sm leading-6 text-text/90">
        {moment.transcript || (
          <span className="italic text-muted">Visual-only moment — no speech detected.</span>
        )}
      </p>

      {moment.vision?.description ? (
        <p className="mt-2 flex items-start gap-2 text-xs leading-5 text-muted">
          <Icon name="eye" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
          <span>{moment.vision.description}</span>
        </p>
      ) : null}

      {moment.vision?.on_screen_text ? (
        <p className="mt-2 rounded-lg border border-line bg-surface-raised/50 px-3 py-2 font-mono text-[11px] leading-5 text-text/80">
          <span className="mr-2 text-[10px] uppercase tracking-wider text-muted">On screen</span>
          {moment.vision.on_screen_text}
        </p>
      ) : null}

      {moment.vision?.entities?.length ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {moment.vision.entities.map((entity) => (
            <Badge key={entity} tone="neutral">
              <Icon name="hash" className="h-2.5 w-2.5" />
              {entity}
            </Badge>
          ))}
        </div>
      ) : null}

      <div className="mt-3">
        <FrameStrip
          jobId={jobId}
          frames={moment.frames}
          fallbackTime={moment.t_start}
          frameTimes={frameTimes}
          onSeek={onSeek}
        />
      </div>
    </Card>
  );
});

function HitCard({
  hit,
  jobId,
  frameTimes,
  onSeek,
}: {
  hit: SearchHit;
  jobId: string;
  frameTimes: Map<string, number>;
  onSeek: (seconds: number) => void;
}) {
  return (
    <Card as="article" className="p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <TimestampButton seconds={hit.t_start} onSeek={onSeek} />
          <span className="font-mono text-[11px] text-muted">{hit.moment_id}</span>
          {hit.content_type && hit.content_type !== "unknown" ? (
            <Badge tone="neutral">{titleCase(hit.content_type)}</Badge>
          ) : null}
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] uppercase tracking-wider text-muted">Rank</span>
          <span className="font-mono text-[11px] text-accent">{percent(Math.min(1, hit.score * 3))}</span>
        </div>
      </div>
      <p className="mt-3 text-sm leading-6 text-text/90">{hit.text}</p>
      <div className="mt-3">
        <FrameStrip
          jobId={jobId}
          frames={hit.frames}
          fallbackTime={hit.t_start}
          frameTimes={frameTimes}
          onSeek={onSeek}
        />
      </div>
    </Card>
  );
}

export function EvidencePanel({
  jobId,
  script,
  frameTimes,
  onSeek,
}: {
  jobId: string;
  script: VideoScript;
  frameTimes: Map<string, number>;
  onSeek: (seconds: number) => void;
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchHit[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setVisibleCount(PAGE_SIZE);
  }, [script]);

  useEffect(() => {
    const focus = () => inputRef.current?.focus();
    window.addEventListener("vtr:focus-search", focus);
    return () => window.removeEventListener("vtr:focus-search", focus);
  }, []);

  const suggestions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const moment of script.moments) {
      for (const entity of moment.vision?.entities ?? []) {
        const cleaned = entity.trim();
        if (cleaned.length > 2) {
          counts.set(cleaned, (counts.get(cleaned) ?? 0) + 1);
        }
      }
    }
    return [...counts.entries()]
      .sort((left, right) => right[1] - left[1])
      .slice(0, 6)
      .map(([entity]) => entity);
  }, [script.moments]);

  const runSearch = async (term: string) => {
    const cleaned = term.trim();
    if (!cleaned) {
      setResults(null);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const payload = await searchEvidence(cleaned, jobId);
      setResults(payload.results);
    } catch (searchError) {
      setError(messageFor(searchError));
      setResults([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <Card className="p-4 sm:p-5">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void runSearch(query);
          }}
          className="flex flex-col gap-2 sm:flex-row"
        >
          <div className="relative min-w-0 flex-1">
            <Icon
              name="search"
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            />
            <input
              ref={inputRef}
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search transcript, on-screen text, entities…"
              className="w-full rounded-lg border border-line bg-background py-2 pl-9 pr-3 text-sm text-text placeholder:text-muted/70 shadow-sm transition focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30"
              aria-label="Search evidence"
            />
          </div>
          <div className="flex gap-2">
            <Button type="submit" variant="primary" icon="search" loading={loading}>
              Search
            </Button>
            {results !== null ? (
              <Button
                variant="ghost"
                onClick={() => {
                  setQuery("");
                  setResults(null);
                  setError(null);
                }}
              >
                Clear
              </Button>
            ) : null}
          </div>
        </form>
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[10px] uppercase tracking-wider text-muted">Try</span>
          {(suggestions.length ? suggestions : ["summary", "decision", "risk"]).map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              onClick={() => {
                setQuery(suggestion);
                void runSearch(suggestion);
              }}
              className="rounded-full border border-line bg-surface-raised px-2 py-0.5 text-[11px] text-muted transition hover:border-accent/50 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {suggestion}
            </button>
          ))}
          <span className="ml-auto hidden text-[10px] text-muted sm:inline">
            <kbd className="rounded border border-line bg-surface-raised px-1 py-0.5 font-mono">/</kbd>{" "}
            focus · FTS5 + vectors + entities
          </span>
        </div>
      </Card>

      {error ? (
        <div className="rounded-xl border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-danger" role="alert">
          {error}
        </div>
      ) : null}

      {loading ? (
        <div className="flex items-center justify-center gap-2 rounded-2xl border border-line bg-surface/50 py-14 text-sm text-muted">
          <Spinner className="h-5 w-5" /> Ranking moments…
        </div>
      ) : results !== null ? (
        <section aria-label="Search results" className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-text">
              {results.length} result{results.length === 1 ? "" : "s"} for “{query.trim()}”
            </h2>
            <Badge tone="accent">Hybrid retrieval</Badge>
          </div>
          {results.length ? (
            results.map((hit) => (
              <HitCard
                key={`${hit.job_id}-${hit.moment_id}`}
                hit={hit}
                jobId={jobId}
                frameTimes={frameTimes}
                onSeek={onSeek}
              />
            ))
          ) : (
            <EmptyState
              icon="search"
              title="No evidence matched"
              description="Try a broader phrase, an entity name, or a number that appears in the video."
            />
          )}
        </section>
      ) : (
        <section aria-label="All moments" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-text">
              {script.moments.length}{" "}
              {script.moments.length === 1 ? "Moment" : "Moments"} across{" "}
              {formatTime(script.duration)}
            </h2>
            <div className="flex gap-1.5">
              <Badge tone="neutral">{script.language?.toUpperCase() ?? "Unknown language"}</Badge>
              <Badge tone="neutral">20–60 s units</Badge>
            </div>
          </div>
          <ProgressBar
            value={script.moments.length ? 1 : 0}
            className="opacity-60"
            label="Moments extracted"
          />
          {script.moments.length ? (
            <>
              {script.moments.slice(0, visibleCount).map((moment) => (
                <MomentCard
                  key={moment.moment_id}
                  moment={moment}
                  jobId={jobId}
                  frameTimes={frameTimes}
                  onSeek={onSeek}
                />
              ))}
              {visibleCount < script.moments.length ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface/50 px-4 py-3">
                  <p className="text-xs text-muted">
                    Showing {Math.min(visibleCount, script.moments.length)} of{" "}
                    {script.moments.length} Moments. Frames load lazily as you scroll.
                  </p>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon="chevron-down"
                    onClick={() => setVisibleCount((count) => count + PAGE_SIZE)}
                  >
                    Show {Math.min(PAGE_SIZE, script.moments.length - visibleCount)} more
                  </Button>
                </div>
              ) : null}
            </>
          ) : (
            <EmptyState
              icon="film"
              title="No Moments yet"
              description="This job has a Script but no evidence units. Resume the pipeline to rebuild them."
            />
          )}
        </section>
      )}
    </div>
  );
}
