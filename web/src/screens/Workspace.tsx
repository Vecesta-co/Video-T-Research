// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Workspace screen: video, report, evidence, grounded chat, and mind map. */

import { lazy, memo, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useApp } from "../app-context";
import {
  ApiError,
  frameUrl,
  getEntities,
  getFrames,
  getJob,
  getReport,
  getScript,
  videoUrl,
} from "../lib/api";
import { formatBytes, formatDuration, formatTime, titleCase } from "../lib/format";
import { navigate } from "../lib/router";
import type {
  EntitiesPayload,
  FrameManifest,
  Job,
  Moment,
  ResearchDoc,
  VideoScript,
} from "../types";
import { AskPanel } from "../components/AskPanel";
import { EvidencePanel } from "../components/EvidencePanel";
import { Icon, type IconName } from "../components/Icons";
import { ReportView } from "../components/ReportView";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  JobStatusBadge,
  Spinner,
  TimestampButton,
  cx,
} from "../components/ui";

type Tab = "report" | "evidence" | "ask" | "map";

function MindMapLoading() {
  return (
    <div
      className="flex items-center justify-center gap-3 py-16 text-sm text-muted"
      aria-busy="true"
    >
      <Spinner />
      <span>Loading mind map…</span>
    </div>
  );
}

function MindMapLoadError() {
  return (
    <div
      className="rounded-lg border border-danger/40 bg-danger/10 p-4 text-sm text-danger"
      role="alert"
    >
      The mind map could not be loaded. Refresh the page to try again.
    </div>
  );
}

const LazyMindMap = lazy(() =>
  import("../components/MindMap")
    .then(({ MindMap }) => ({ default: MindMap }))
    .catch(() => ({ default: MindMapLoadError })),
);

const TABS: Array<{ id: Tab; label: string; icon: IconName }> = [
  { id: "report", label: "Report", icon: "book" },
  { id: "evidence", label: "Evidence", icon: "search" },
  { id: "ask", label: "Ask", icon: "message" },
  { id: "map", label: "Map", icon: "map" },
];

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} ${error.hint}` : error.message;
  }
  return error instanceof Error ? error.message : "Could not load this research.";
}

function mindMapMarkdown(report: ResearchDoc | null): string {
  if (!report) {
    return "";
  }
  const existing = report.mind_map.trim();
  if (existing) {
    return existing;
  }
  const lines = [`# ${report.title}`, ""];
  for (const chapter of report.chapters) {
    lines.push(`## ${chapter.title}`);
    if (chapter.key_points.length) {
      for (const point of chapter.key_points.slice(0, 5)) {
        lines.push(`- ${point}`);
      }
    } else {
      lines.push(`- ${chapter.summary}`);
    }
  }
  return lines.join("\n");
}

const EMPTY_MOMENTS: Moment[] = [];

/**
 * The timeline is memoized because a long video can contain thousands of
 * Moments. Without this, every tab switch re-renders two buttons per Moment.
 */
const MomentTimeline = memo(function MomentTimeline({
  moments,
  duration,
  onSeek,
}: {
  moments: Moment[];
  duration: number;
  onSeek: (seconds: number) => void;
}) {
  return (
    <>
      <div className="relative mt-2 h-7 overflow-hidden rounded-md border border-line bg-surface-raised">
        {moments.length ? (
          moments.map((moment) => {
            const left = duration > 0 ? (moment.t_start / duration) * 100 : 0;
            const width = duration > 0 ? ((moment.t_end - moment.t_start) / duration) * 100 : 0;
            return (
              <button
                key={moment.moment_id}
                type="button"
                onClick={() => onSeek(moment.t_start)}
                style={{ left: `${left}%`, width: `${Math.max(width, 0.5)}%` }}
                className="absolute inset-y-0 border-r border-background/80 bg-accent/15 transition hover:bg-accent/40 focus-visible:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
                title={`${formatTime(moment.t_start)} · ${moment.moment_id}`}
                aria-label={`Play moment at ${formatTime(moment.t_start)}`}
              />
            );
          })
        ) : (
          <span className="absolute inset-0 grid place-items-center text-[10px] text-muted">
            Moments appear after transcription
          </span>
        )}
      </div>
      {moments.length ? (
        <div className="mt-2 flex gap-1.5 overflow-x-auto pb-0.5">
          {moments.map((moment) => (
            <TimestampButton
              key={moment.moment_id}
              seconds={moment.t_start}
              onSeek={onSeek}
              label={`Play moment ${moment.moment_id} at ${formatTime(moment.t_start)}`}
            />
          ))}
        </div>
      ) : null}
    </>
  );
});

function EntityGraph({
  entities,
  edges,
  onMoment,
}: {
  entities: EntitiesPayload["entities"];
  edges: EntitiesPayload["edges"];
  onMoment: (momentId: string) => void;
}) {
  const nodes = entities.slice(0, 14);
  const width = 720;
  const height = 380;
  const centerX = width / 2;
  const centerY = height / 2;
  const radius = Math.min(width, height) * 0.36;
  const maxCount = Math.max(1, ...nodes.map((entity) => entity.moment_ids.length));
  const positions = new Map(
    nodes.map((entity, index) => {
      const angle = (index / Math.max(1, nodes.length)) * Math.PI * 2 - Math.PI / 2;
      return [
        entity.name,
        {
          x: centerX + Math.cos(angle) * radius,
          y: centerY + Math.sin(angle) * radius,
          r: 10 + (entity.moment_ids.length / maxCount) * 10,
        },
      ] as const;
    }),
  );
  const maxWeight = Math.max(1, ...edges.map((edge) => edge.weight));

  return (
    <div className="h-[380px] w-full">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-full w-full"
        role="img"
        aria-label="Entity co-occurrence network"
      >
        {edges.map((edge) => {
          const source = positions.get(edge.source);
          const target = positions.get(edge.target);
          if (!source || !target) {
            return null;
          }
          return (
            <line
              key={`${edge.source}-${edge.target}`}
              x1={source.x}
              y1={source.y}
              x2={target.x}
              y2={target.y}
              stroke="rgb(var(--accent))"
              strokeOpacity={0.16 + 0.4 * (edge.weight / maxWeight)}
              strokeWidth={0.8 + (edge.weight / maxWeight) * 2.2}
            />
          );
        })}
        {nodes.map((entity) => {
          const position = positions.get(entity.name);
          if (!position) {
            return null;
          }
          return (
            <g
              key={entity.name}
              role="button"
              tabIndex={entity.moment_ids.length ? 0 : -1}
              aria-label={
                entity.moment_ids.length
                  ? `${entity.name}, ${entity.moment_ids.length} moments. Jump to the first.`
                  : entity.name
              }
              onClick={() => {
                if (entity.moment_ids[0]) {
                  onMoment(entity.moment_ids[0]);
                }
              }}
              onKeyDown={(event) => {
                if ((event.key === "Enter" || event.key === " ") && entity.moment_ids[0]) {
                  event.preventDefault();
                  onMoment(entity.moment_ids[0]);
                }
              }}
              className={entity.moment_ids.length ? "cursor-pointer focus:outline-none" : undefined}
            >
              <circle
                cx={position.x}
                cy={position.y}
                r={position.r}
                fill="rgb(var(--accent))"
                fillOpacity={0.16}
                stroke="rgb(var(--accent))"
                strokeOpacity={0.7}
                strokeWidth={1.4}
              >
                <title>
                  {entity.name} · {entity.moment_ids.length} moments
                </title>
              </circle>
              <text
                x={position.x}
                y={position.y + position.r + 13}
                textAnchor="middle"
                fill="rgb(var(--text))"
                fontSize={10}
                fontWeight={500}
              >
                {entity.name.length > 20 ? `${entity.name.slice(0, 18)}…` : entity.name}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function WorkspaceScreen({ jobId }: { jobId: string }) {
  const { notify } = useApp();
  const [job, setJob] = useState<Job | null>(null);
  const [script, setScript] = useState<VideoScript | null>(null);
  const [report, setReport] = useState<ResearchDoc | null>(null);
  const [entities, setEntities] = useState<EntitiesPayload | null>(null);
  const [frames, setFrames] = useState<FrameManifest | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("report");
  const [hasVisitedMap, setHasVisitedMap] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const selectTab = useCallback((nextTab: Tab) => {
    if (nextTab === "map") {
      setHasVisitedMap(true);
    }
    setTab(nextTab);
  }, []);

  useEffect(() => {
    document.title = "Workspace — Video-T-Research";
    let active = true;
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const jobPayload = await getJob(jobId);
        if (!active) {
          return;
        }
        setJob(jobPayload);
        document.title = `${jobPayload.source_name} — Video-T-Research`;
        const tasks: Array<Promise<void>> = [];
        if (jobPayload.artifacts.script) {
          tasks.push(
            getScript(jobId)
              .then((payload) => {
                if (active) {
                  setScript(payload);
                }
              })
              .catch(() => undefined),
          );
        }
        if (jobPayload.artifacts.report) {
          tasks.push(
            getReport(jobId)
              .then((payload) => {
                if (active) {
                  setReport(payload);
                }
              })
              .catch(() => undefined),
          );
        }
        if (jobPayload.artifacts.frames) {
          tasks.push(
            getFrames(jobId)
              .then((payload) => {
                if (active) {
                  setFrames(payload);
                }
              })
              .catch(() => undefined),
          );
        }
        tasks.push(
          getEntities(jobId)
            .then((payload) => {
              if (active) {
                setEntities(payload);
              }
            })
            .catch(() => undefined),
        );
        await Promise.all(tasks);
        if (active && !jobPayload.artifacts.report) {
          setTab("evidence");
        }
      } catch (loadError) {
        if (active) {
          setError(messageFor(loadError));
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [jobId, reloadKey]);

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (
        event.target instanceof HTMLElement &&
        (event.target.isContentEditable ||
          ["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName))
      ) {
        return;
      }
      const numeric = Number(event.key);
      if (numeric >= 1 && numeric <= TABS.length && !event.metaKey && !event.ctrlKey) {
        event.preventDefault();
        selectTab(TABS[numeric - 1].id);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectTab]);

  const frameTimes = useMemo(() => {
    const map = new Map<string, number>();
    for (const frame of frames?.frames ?? []) {
      map.set(frame.path, frame.timestamp);
    }
    return map;
  }, [frames]);

  const seek = useCallback((seconds: number) => {
    const video = videoRef.current;
    if (!video) {
      return;
    }
    video.currentTime = Math.max(0, seconds);
    void video.play().catch(() => undefined);
  }, []);

  const seekMoment = (momentId: string) => {
    const moment = script?.moments.find((entry) => entry.moment_id === momentId);
    if (moment) {
      seek(moment.t_start);
      return;
    }
    notify("That moment is not in the current Script.", "error");
  };

  const downloadReport = () => {
    if (!report) {
      return;
    }
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${(job?.source_name ?? "research").replace(/\.[^.]+$/, "")}-report.json`;
    anchor.click();
    URL.revokeObjectURL(url);
    notify("Report JSON downloaded.", "success");
  };

  if (loading) {
    return (
      <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3 text-muted">
        <Spinner className="h-7 w-7 text-accent" />
        <p className="text-sm">Loading research workspace…</p>
      </div>
    );
  }

  if (error || !job) {
    return (
      <div className="mx-auto max-w-xl py-16">
        <Card className="p-6 text-center">
          <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-danger/30 bg-danger/10 text-danger">
            <Icon name="alert" className="h-7 w-7" />
          </span>
          <h1 className="mt-4 text-xl font-semibold text-text">Workspace unavailable</h1>
          <p className="mt-2 text-sm leading-6 text-muted">{error ?? "This job could not be found."}</p>
          <div className="mt-6 flex flex-wrap justify-center gap-2">
            <Button variant="primary" onClick={() => navigate("/library")}>
              Go to library
            </Button>
            <Button variant="secondary" onClick={() => setReloadKey((key) => key + 1)}>
              Retry
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  const posterMoment = script?.moments.find((moment) => moment.frames.length);
  const poster = posterMoment?.frames[0] ? frameUrl(jobId, posterMoment.frames[0]) : undefined;
  const duration = script?.duration || job.duration || 0;
  const chapters = report?.chapters ?? [];
  const topEntities = (entities?.entities ?? []).slice(0, 8);
  const markdown = mindMapMarkdown(report);

  const counts: Record<Tab, number | null> = {
    report: report ? report.chapters.length : null,
    evidence: script ? script.moments.length : null,
    ask: null,
    map: entities ? entities.entities.length : null,
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <a
          href="#/library"
          className="inline-flex items-center gap-2 rounded-lg text-sm text-muted transition hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <Icon name="arrow-left" className="h-4 w-4" />
          Library
        </a>
        <div className="flex flex-wrap items-center gap-2">
          <JobStatusBadge status={job.status} />
          <Badge tone="neutral">{titleCase(job.profile)} profile</Badge>
          {report ? (
            <Button size="sm" variant="secondary" icon="download" onClick={downloadReport}>
              Export report
            </Button>
          ) : null}
          {job.status !== "done" ? (
            <Button size="sm" variant="ghost" icon="activity" onClick={() => navigate(`/processing/${jobId}`)}>
              Pipeline
            </Button>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-accent">
            Research workspace
          </p>
          <h1 className="mt-1 break-words text-2xl font-semibold tracking-tight text-text sm:text-3xl">
            {job.source_name}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
            <span className="inline-flex items-center gap-1">
              <Icon name="clock" className="h-3.5 w-3.5" />
              {formatDuration(duration)}
            </span>
            <span aria-hidden="true">·</span>
            <span>
              {script?.moments.length ?? 0}{" "}
              {(script?.moments.length ?? 0) === 1 ? "Moment" : "Moments"}
            </span>
            <span aria-hidden="true">·</span>
            <span>
              {chapters.length} {chapters.length === 1 ? "chapter" : "chapters"}
            </span>
            <span aria-hidden="true">·</span>
            <span>{formatBytes(job.size_bytes)}</span>
            {script?.language ? (
              <>
                <span aria-hidden="true">·</span>
                <span className="uppercase">{script.language}</span>
              </>
            ) : null}
          </div>
        </div>
        {!report && job.status !== "done" ? (
          <Badge tone="warning">Report not synthesized yet</Badge>
        ) : null}
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(280px,0.7fr)]">
        <div className="space-y-3">
          <Card className="overflow-hidden bg-black/40">
            {job.artifacts.video ? (
              <video
                ref={videoRef}
                controls
                preload="metadata"
                poster={poster}
                src={videoUrl(jobId)}
                className="aspect-video w-full bg-black"
                aria-label={`Video player for ${job.source_name}`}
              >
                Your browser does not support video playback.
              </video>
            ) : (
              <div className="flex aspect-video w-full flex-col items-center justify-center gap-2 bg-surface-raised text-muted">
                <Icon name="film" className="h-8 w-8" />
                <p className="text-sm">Source media is not available.</p>
              </div>
            )}
            <div className="border-t border-line bg-surface px-3 py-2.5">
              <div className="flex items-center justify-between gap-2 text-[10px] uppercase tracking-wider text-muted">
                <span>Moment timeline</span>
                <span className="font-mono normal-case tracking-normal">
                  {formatTime(0)} – {formatTime(duration)}
                </span>
              </div>
              <MomentTimeline
                moments={script?.moments ?? EMPTY_MOMENTS}
                duration={duration}
                onSeek={seek}
              />
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card className="p-4">
            <h2 className="text-sm font-semibold text-text">Research at a glance</h2>
            <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
              {[
                ["Chapters", chapters.length],
                ["Moments", script?.moments.length ?? 0],
                ["Entities", entities?.entities.length ?? 0],
                ["Claims", report?.claims.length ?? 0],
              ].map(([label, value]) => (
                <div key={String(label)} className="rounded-lg border border-line bg-surface-raised/50 p-2">
                  <dt className="text-[10px] uppercase tracking-wider text-muted">{label}</dt>
                  <dd className="mt-0.5 font-mono text-lg font-semibold text-text">{value}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-3 space-y-2 text-[11px] text-muted">
              <div className="flex justify-between gap-2">
                <span>Created</span>
                <span className="font-mono text-text">{new Date(job.created_at).toLocaleDateString()}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span>Content hash</span>
                <span className="font-mono text-text">{job.sha256 ? `${job.sha256.slice(0, 10)}…` : "—"}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span>Stage</span>
                <span className="font-mono text-text">{titleCase(job.stage)}</span>
              </div>
            </div>
          </Card>

          {topEntities.length ? (
            <Card className="p-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-text">Entities</h2>
                <button
                  type="button"
                  onClick={() => selectTab("map")}
                  className="rounded text-[11px] font-medium text-accent transition hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  Map view
                </button>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {topEntities.map((entity) => (
                  <button
                    key={entity.name}
                    type="button"
                    onClick={() => {
                      const first = entity.moment_ids[0];
                      if (first) {
                        seekMoment(first);
                      }
                    }}
                    disabled={!entity.moment_ids.length}
                    className="rounded-full border border-line bg-surface-raised px-2.5 py-1 text-[11px] text-text transition hover:border-accent/50 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:cursor-default disabled:hover:border-line disabled:hover:text-text"
                  >
                    {entity.name}
                    <span className="ml-1.5 font-mono text-[9px] text-muted">
                      {entity.moment_ids.length}
                    </span>
                  </button>
                ))}
              </div>
            </Card>
          ) : null}

          {job.warnings.length ? (
            <Card className="border-warning/30 p-4">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-warning">
                <Icon name="alert" className="h-4 w-4" />
                Warnings
              </h2>
              <ul className="mt-2 space-y-1.5">
                {job.warnings.slice(0, 4).map((warning) => (
                  <li key={warning} className="text-[11px] leading-5 text-muted">
                    {warning}
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}

          {!report ? (
            <Card className="border-warning/30 p-4">
              <h2 className="text-sm font-semibold text-warning">Report pending</h2>
              <p className="mt-1.5 text-[11px] leading-5 text-muted">
                Evidence and chat are available now. Resume the pipeline to synthesize chapters,
                claims, and the mind map.
              </p>
              <Button
                variant="secondary"
                size="sm"
                icon="activity"
                className="mt-3"
                onClick={() => navigate(`/processing/${jobId}`)}
              >
                Open pipeline
              </Button>
            </Card>
          ) : null}
        </div>
      </div>

      <div className="border-b border-line">
        <div role="tablist" aria-label="Workspace sections" className="flex gap-1 overflow-x-auto">
          {TABS.map((entry, index) => {
            const active = tab === entry.id;
            const count = counts[entry.id];
            return (
              <button
                key={entry.id}
                type="button"
                role="tab"
                id={`tab-${entry.id}`}
                aria-selected={active}
                aria-controls={`panel-${entry.id}`}
                tabIndex={active ? 0 : -1}
                onClick={() => selectTab(entry.id)}
                onKeyDown={(event) => {
                  if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") {
                    return;
                  }
                  event.preventDefault();
                  const offset = event.key === "ArrowRight" ? 1 : -1;
                  const next = (index + offset + TABS.length) % TABS.length;
                  selectTab(TABS[next].id);
                  document.getElementById(`tab-${TABS[next].id}`)?.focus();
                }}
                className={cx(
                  "flex shrink-0 items-center gap-2 border-b-2 px-4 py-3 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
                  active
                    ? "border-accent text-accent"
                    : "border-transparent text-muted hover:text-text",
                )}
              >
                <Icon name={entry.icon} className="h-4 w-4" />
                {entry.label}
                {count !== null ? (
                  <span
                    className={cx(
                      "rounded-full px-1.5 py-0.5 font-mono text-[10px]",
                      active ? "bg-accent-soft text-accent" : "bg-surface-raised text-muted",
                    )}
                  >
                    {count}
                  </span>
                ) : null}
                {!active ? (
                  <span className="sr-only">Press {index + 1} to open</span>
                ) : null}
              </button>
            );
          })}
        </div>
      </div>

      <div
        role="tabpanel"
        id={`panel-${tab}`}
        aria-labelledby={`tab-${tab}`}
        tabIndex={0}
        className="focus-visible:outline-none"
      >
        {/* Keep every panel mounted. Switching tabs must not rebuild the evidence
            cards or reset an in-progress question; `hidden` removes the inactive
            panel from layout and the accessibility tree. */}
        <div hidden={tab !== "report"}>
          {report && script ? (
            <ReportView
              report={report}
              script={script}
              jobId={jobId}
              onSeek={seek}
              onMoment={seekMoment}
            />
          ) : (
            <EmptyState
              icon="book"
              title={report ? "Script unavailable" : "Report not ready"}
              description={
                report
                  ? "The research report exists, but its Script could not be loaded."
                  : "Resume the pipeline to synthesize the report, or explore the evidence that already exists."
              }
              action={
                <div className="flex gap-2">
                  <Button variant="primary" icon="activity" onClick={() => navigate(`/processing/${jobId}`)}>
                    Open pipeline
                  </Button>
                  {script ? (
                    <Button variant="secondary" onClick={() => selectTab("evidence")}>
                      Browse evidence
                    </Button>
                  ) : null}
                </div>
              }
            />
          )}
        </div>

        <div hidden={tab !== "evidence"}>
          {script ? (
            <EvidencePanel
              jobId={jobId}
              script={script}
              frameTimes={frameTimes}
              onSeek={seek}
            />
          ) : (
            <EmptyState
              icon="search"
              title="No Script yet"
              description="Evidence appears after transcription and Moment construction finish."
              action={
                <Button variant="primary" icon="activity" onClick={() => navigate(`/processing/${jobId}`)}>
                  Open pipeline
                </Button>
              }
            />
          )}
        </div>

        <div hidden={tab !== "ask"}>
          <AskPanel
            jobId={jobId}
            sourceName={job.source_name}
            report={report}
            script={script}
            onSeek={seek}
          />
        </div>

        <div hidden={tab !== "map"}>
          <div className="space-y-5">
            {markdown ? (
              hasVisitedMap ? (
                <Suspense fallback={<MindMapLoading />}>
                  <LazyMindMap markdown={markdown} />
                </Suspense>
              ) : null
            ) : (
              <EmptyState
                icon="map"
                title="Mind map not ready"
                description="Synthesize the report to build the mind map, or inspect the entity network below."
              />
            )}

            {entities?.entities.length ? (
              <div className="grid gap-5 lg:grid-cols-[minmax(0,1.5fr)_minmax(280px,0.6fr)]">
                <Card className="p-4 sm:p-5">
                  <h2 className="text-base font-semibold text-text">Entity co-occurrence</h2>
                  <p className="mt-0.5 text-[11px] text-muted">
                    Entities sharing a Moment. Node size reflects mention count; click to jump.
                  </p>
                  <EntityGraph
                    entities={entities.entities}
                    edges={entities.edges}
                    onMoment={seekMoment}
                  />
                </Card>
                <Card className="p-4 sm:p-5">
                  <h2 className="text-base font-semibold text-text">Strongest links</h2>
                  <ul className="mt-3 space-y-2">
                    {entities.edges.slice(0, 8).map((edge) => (
                      <li
                        key={`${edge.source}-${edge.target}`}
                        className="flex items-center justify-between gap-2 rounded-lg border border-line bg-surface-raised/50 px-2.5 py-2 text-xs"
                      >
                        <span className="min-w-0 truncate text-text">
                          {edge.source} <span className="text-muted">↔</span> {edge.target}
                        </span>
                        <Badge tone="accent">{edge.weight}</Badge>
                      </li>
                    ))}
                    {!entities.edges.length ? (
                      <li className="text-xs text-muted">No co-occurring entities yet.</li>
                    ) : null}
                  </ul>
                </Card>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}
