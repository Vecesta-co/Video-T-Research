// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Library screen: browse, filter, resume, and remove local research jobs. */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useApp } from "../app-context";
import { ApiError, cancelJob, deleteJob, listJobs, resumeJob } from "../lib/api";
import { formatBytes, formatDateTime, formatDuration, timeAgo, titleCase } from "../lib/format";
import { navigate } from "../lib/router";
import type { Job } from "../types";
import { Icon } from "../components/Icons";
import {
  Badge,
  Button,
  Card,
  Dialog,
  EmptyState,
  JobStatusBadge,
  ProgressBar,
  Spinner,
  cx,
} from "../components/ui";

type Filter = "all" | "ready" | "processing" | "attention";
type View = "grid" | "list";

const FILTERS: Array<{ id: Filter; label: string }> = [
  { id: "all", label: "All" },
  { id: "ready", label: "Ready" },
  { id: "processing", label: "Processing" },
  { id: "attention", label: "Needs attention" },
];

const ACTIVE_STATUSES = new Set(["queued", "running", "cancelling"]);
const RESUME_STATUSES = new Set(["paused", "failed", "cancelled"]);

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} ${error.hint}` : error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

function matchesFilter(job: Job, filter: Filter): boolean {
  if (filter === "ready") {
    return job.status === "done";
  }
  if (filter === "processing") {
    return ACTIVE_STATUSES.has(job.status);
  }
  if (filter === "attention") {
    return RESUME_STATUSES.has(job.status);
  }
  return true;
}

function workspacePath(job: Job): string {
  return job.artifacts.script ? `/workspace/${job.job_id}` : `/processing/${job.job_id}`;
}

function ArtifactDots({ job }: { job: Job }) {
  const artifacts = [
    { key: "video", label: "Video", present: job.artifacts.video },
    { key: "script", label: "Script", present: job.artifacts.script },
    { key: "report", label: "Report", present: job.artifacts.report },
    { key: "frames", label: "Frames", present: job.artifacts.frames },
    { key: "transcript", label: "Transcript", present: job.artifacts.transcript },
  ];
  return (
    <div className="flex flex-wrap gap-1.5" aria-label="Completed artifacts">
      {artifacts.map((artifact) => (
        <span
          key={artifact.key}
          title={`${artifact.label}: ${artifact.present ? "ready" : "missing"}`}
          className={cx(
            "inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px]",
            artifact.present
              ? "border-accent/25 bg-accent-soft/70 text-accent"
              : "border-line bg-surface text-muted/60",
          )}
        >
          <span
            className={cx(
              "h-1 w-1 rounded-full",
              artifact.present ? "bg-accent" : "bg-muted/40",
            )}
            aria-hidden="true"
          />
          {artifact.label}
        </span>
      ))}
    </div>
  );
}

function JobActions({
  job,
  busy,
  onCancel,
  onResume,
  onDelete,
}: {
  job: Job;
  busy: string | null;
  onCancel: (job: Job) => void;
  onResume: (job: Job) => void;
  onDelete: (job: Job) => void;
}) {
  const active = ACTIVE_STATUSES.has(job.status) && job.status !== "cancelling";
  const resumable = RESUME_STATUSES.has(job.status);
  const terminal = ["done", "failed", "cancelled"].includes(job.status);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Button
        size="sm"
        variant={job.status === "done" ? "secondary" : "primary"}
        icon={job.status === "done" ? "book" : "activity"}
        onClick={() => navigate(workspacePath(job))}
      >
        {job.status === "done" ? "Open" : "View pipeline"}
      </Button>
      {resumable ? (
        <Button
          size="sm"
          variant="secondary"
          icon="refresh"
          loading={busy === `resume:${job.job_id}`}
          onClick={() => onResume(job)}
        >
          Resume
        </Button>
      ) : null}
      {active ? (
        <Button
          size="sm"
          variant="ghost"
          icon="stop"
          loading={busy === `cancel:${job.job_id}`}
          onClick={() => onCancel(job)}
        >
          Cancel
        </Button>
      ) : null}
      {terminal ? (
        <Button
          size="sm"
          variant="ghost"
          icon="trash"
          className="text-muted hover:text-danger"
          onClick={() => onDelete(job)}
          aria-label={`Delete ${job.source_name}`}
        >
          Delete
        </Button>
      ) : null}
    </div>
  );
}

function JobCard({
  job,
  busy,
  onCancel,
  onResume,
  onDelete,
}: {
  job: Job;
  busy: string | null;
  onCancel: (job: Job) => void;
  onResume: (job: Job) => void;
  onDelete: (job: Job) => void;
}) {
  return (
    <Card as="article" className="flex h-full min-w-0 flex-col p-4 transition hover:border-accent/30">
      <div className="flex items-start justify-between gap-3">
        <a
          href={`#${workspacePath(job)}`}
          className="group flex min-w-0 items-start gap-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span
            className={cx(
              "grid h-10 w-10 shrink-0 place-items-center rounded-xl border",
              job.status === "done"
                ? "border-accent/30 bg-accent-soft text-accent"
                : job.status === "failed"
                  ? "border-danger/30 bg-danger/10 text-danger"
                  : "border-line bg-surface-raised text-muted",
            )}
          >
            <Icon
              name={job.status === "done" ? "film" : ACTIVE_STATUSES.has(job.status) ? "activity" : "alert"}
              className="h-5 w-5"
            />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-semibold text-text transition group-hover:text-accent">
              {job.source_name}
            </span>
            <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted">
              <span>{formatDuration(job.duration)}</span>
              <span aria-hidden="true">·</span>
              <span>{formatBytes(job.size_bytes)}</span>
              <span aria-hidden="true">·</span>
              <span>{timeAgo(job.updated_at)}</span>
            </span>
          </span>
        </a>
        <JobStatusBadge status={job.status} className="shrink-0" />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <Badge tone="neutral">{titleCase(job.profile)}</Badge>
        {job.stage !== "done" ? <Badge tone="neutral">{titleCase(job.stage)}</Badge> : null}
        {job.warnings.length ? (
          <Badge tone="warning">
            {job.warnings.length} warning{job.warnings.length === 1 ? "" : "s"}
          </Badge>
        ) : null}
      </div>

      <div className="mt-3">
        <ArtifactDots job={job} />
      </div>

      <div className="mt-3 min-h-5">
        {ACTIVE_STATUSES.has(job.status) ? (
          <div className="space-y-1.5">
            <ProgressBar value={job.progress} label={`Progress for ${job.source_name}`} />
            <p className="flex items-center justify-between gap-2 text-[10px] text-muted">
              <span className="truncate">{job.message || "Waiting for the worker…"}</span>
              <span className="shrink-0 font-mono">{Math.round(job.progress * 100)}%</span>
            </p>
          </div>
        ) : job.error ? (
          <p className="line-clamp-2 text-[11px] leading-5 text-danger">{job.error}</p>
        ) : (
          <p className="line-clamp-2 text-[11px] leading-5 text-muted">
            {job.status === "done"
              ? "Ready for search, questions, and cited research."
              : job.message || `Last updated ${formatDateTime(job.updated_at)}`}
          </p>
        )}
      </div>

      <div className="mt-auto pt-4">
        <JobActions
          job={job}
          busy={busy}
          onCancel={onCancel}
          onResume={onResume}
          onDelete={onDelete}
        />
      </div>
    </Card>
  );
}

function JobRow({
  job,
  busy,
  onCancel,
  onResume,
  onDelete,
}: {
  job: Job;
  busy: string | null;
  onCancel: (job: Job) => void;
  onResume: (job: Job) => void;
  onDelete: (job: Job) => void;
}) {
  return (
    <div className="flex flex-col gap-3 border-b border-line px-4 py-3 last:border-b-0 sm:flex-row sm:items-center">
      <a
        href={`#${workspacePath(job)}`}
        className="group flex min-w-0 flex-1 items-center gap-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <span
          className={cx(
            "grid h-8 w-8 shrink-0 place-items-center rounded-lg border",
            job.status === "done"
              ? "border-accent/30 bg-accent-soft text-accent"
              : "border-line bg-surface-raised text-muted",
          )}
        >
          <Icon name={job.status === "done" ? "film" : "activity"} className="h-4 w-4" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium text-text transition group-hover:text-accent">
            {job.source_name}
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted">
            <span className="font-mono">{formatDuration(job.duration)}</span>
            <span aria-hidden="true">·</span>
            <span>{titleCase(job.profile)}</span>
            <span aria-hidden="true">·</span>
            <span>{timeAgo(job.updated_at)}</span>
            {ACTIVE_STATUSES.has(job.status) ? (
              <>
                <span aria-hidden="true">·</span>
                <span className="font-mono text-accent">{Math.round(job.progress * 100)}%</span>
              </>
            ) : null}
          </span>
        </span>
        <span className="hidden shrink-0 sm:block">
          <JobStatusBadge status={job.status} />
        </span>
      </a>
      <div className="flex flex-wrap items-center gap-2 sm:justify-end">
        <span className="sm:hidden">
          <JobStatusBadge status={job.status} />
        </span>
        <JobActions
          job={job}
          busy={busy}
          onCancel={onCancel}
          onResume={onResume}
          onDelete={onDelete}
        />
      </div>
    </div>
  );
}

export function LibraryScreen() {
  const { notify } = useApp();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [view, setView] = useState<View>("grid");
  const [busy, setBusy] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Job | null>(null);
  const [deleting, setDeleting] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    document.title = "Library — Video-T-Research";
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const refresh = useCallback(
    async (quiet = false) => {
      if (!quiet) {
        setRefreshing(true);
      }
      try {
        const payload = await listJobs();
        if (mounted.current) {
          setJobs(payload.jobs);
          setError(null);
        }
      } catch (loadError) {
        if (mounted.current) {
          setError(messageFor(loadError));
        }
      } finally {
        if (mounted.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    void refresh(true);
  }, [refresh]);

  const hasActive = useMemo(
    () => jobs.some((job) => ACTIVE_STATUSES.has(job.status)),
    [jobs],
  );

  useEffect(() => {
    if (!hasActive) {
      return;
    }
    const timer = window.setInterval(() => {
      void refresh(true);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [hasActive, refresh]);

  useEffect(() => {
    const focus = () => inputRef.current?.focus();
    window.addEventListener("vtr:focus-search", focus);
    return () => window.removeEventListener("vtr:focus-search", focus);
  }, []);

  const counts = useMemo(
    () => ({
      all: jobs.length,
      ready: jobs.filter((job) => job.status === "done").length,
      processing: jobs.filter((job) => ACTIVE_STATUSES.has(job.status)).length,
      attention: jobs.filter((job) => RESUME_STATUSES.has(job.status)).length,
    }),
    [jobs],
  );

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return [...jobs]
      .filter((job) => matchesFilter(job, filter))
      .filter((job) => {
        if (!needle) {
          return true;
        }
        return [job.source_name, job.job_id, job.stage, job.profile, job.sha256 ?? ""]
          .join(" ")
          .toLowerCase()
          .includes(needle);
      })
      .sort((left, right) => right.updated_at.localeCompare(left.updated_at));
  }, [filter, jobs, query]);

  const replaceJob = (job: Job) => {
    setJobs((current) => current.map((entry) => (entry.job_id === job.job_id ? job : entry)));
  };

  const handleCancel = async (job: Job) => {
    setBusy(`cancel:${job.job_id}`);
    try {
      const payload = await cancelJob(job.job_id);
      replaceJob(payload.job);
      notify(`Cancellation requested for ${job.source_name}.`, "info");
    } catch (cancelError) {
      notify(messageFor(cancelError), "error");
    } finally {
      setBusy(null);
    }
  };

  const handleResume = async (job: Job) => {
    setBusy(`resume:${job.job_id}`);
    try {
      const payload = await resumeJob(job.job_id);
      replaceJob(payload.job);
      notify(
        payload.scheduled
          ? `Resuming ${job.source_name} from completed stages.`
          : `${job.source_name} is already active.`,
        payload.scheduled ? "success" : "info",
      );
      navigate(`/processing/${job.job_id}`);
    } catch (resumeError) {
      notify(messageFor(resumeError), "error");
    } finally {
      setBusy(null);
    }
  };

  const handleDelete = async () => {
    if (!pendingDelete) {
      return;
    }
    setDeleting(true);
    try {
      const result = await deleteJob(pendingDelete.job_id);
      if (result.deleted) {
        setJobs((current) => current.filter((job) => job.job_id !== pendingDelete.job_id));
        notify(`Deleted ${pendingDelete.source_name} and its local artifacts.`, "success");
        setPendingDelete(null);
      } else {
        if (result.job) {
          replaceJob(result.job);
        }
        notify("The job is still running. Its cancellation was requested.", "info");
        setPendingDelete(null);
      }
    } catch (deleteError) {
      notify(messageFor(deleteError), "error");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-accent">Catalog</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-text sm:text-3xl">
            Library
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
            Every job, artifact, and conversation for this data directory. Resume interrupted work
            without redoing completed stages.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            icon="refresh"
            loading={refreshing}
            onClick={() => void refresh()}
          >
            Refresh
          </Button>
          <Button variant="primary" icon="upload" onClick={() => navigate("/")}>
            New research
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {(
          [
            { label: "Jobs", value: counts.all, icon: "library" as const },
            { label: "Ready", value: counts.ready, icon: "check" as const },
            { label: "Processing", value: counts.processing, icon: "activity" as const },
            { label: "Needs attention", value: counts.attention, icon: "alert" as const },
          ] as const
        ).map((stat) => (
          <Card key={stat.label} className="flex items-center gap-3 p-3.5">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-line bg-surface-raised text-accent">
              <Icon name={stat.icon} className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <p className="font-mono text-lg font-semibold leading-none text-text">{stat.value}</p>
              <p className="mt-1 truncate text-[11px] text-muted">{stat.label}</p>
            </div>
          </Card>
        ))}
      </div>

      {error ? (
        <div
          className="flex items-start gap-3 rounded-xl border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-danger"
          role="alert"
        >
          <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="min-w-0 flex-1">{error}</p>
          <button
            type="button"
            onClick={() => void refresh()}
            className="rounded px-1 text-xs font-medium underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-danger"
          >
            Retry
          </button>
        </div>
      ) : null}

      <Card className="p-3">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="relative min-w-0 flex-1 lg:max-w-md">
            <Icon
              name="search"
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            />
            <input
              ref={inputRef}
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Filter by name, job ID, stage, or hash…"
              className="w-full rounded-lg border border-line bg-background py-2 pl-9 pr-3 text-sm text-text placeholder:text-muted/70 shadow-sm transition focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30"
              aria-label="Filter library"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap gap-1" role="group" aria-label="Filter by status">
              {FILTERS.map((option) => {
                const active = filter === option.id;
                return (
                  <button
                    key={option.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setFilter(option.id)}
                    className={cx(
                      "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                      active
                        ? "border-accent/40 bg-accent-soft text-accent"
                        : "border-transparent text-muted hover:bg-surface-raised hover:text-text",
                    )}
                  >
                    {option.label}
                    <span
                      className={cx(
                        "rounded px-1 font-mono text-[10px]",
                        active ? "bg-accent/15 text-accent" : "bg-surface-raised text-muted",
                      )}
                    >
                      {counts[option.id]}
                    </span>
                  </button>
                );
              })}
            </div>
            <span className="hidden h-5 w-px bg-line sm:block" aria-hidden="true" />
            <div className="flex rounded-lg border border-line p-0.5" role="group" aria-label="View">
              {(
                [
                  { id: "grid" as const, label: "Grid", icon: "grid" as const },
                  { id: "list" as const, label: "List", icon: "list" as const },
                ] as const
              ).map((option) => (
                <button
                  key={option.id}
                  type="button"
                  aria-pressed={view === option.id}
                  onClick={() => setView(option.id)}
                  className={cx(
                    "inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-[11px] font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    view === option.id
                      ? "bg-surface-raised text-text"
                      : "text-muted hover:text-text",
                  )}
                >
                  <Icon name={option.icon} className="h-3.5 w-3.5" />
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </Card>

      {loading ? (
        <div className="flex min-h-[240px] flex-col items-center justify-center gap-3 rounded-2xl border border-line bg-surface/50 text-muted">
          <Spinner className="h-6 w-6 text-accent" />
          <p className="text-sm">Loading the local catalog…</p>
        </div>
      ) : filtered.length ? (
        view === "grid" ? (
          <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
            {filtered.map((job) => (
              <JobCard
                key={job.job_id}
                job={job}
                busy={busy}
                onCancel={(entry) => void handleCancel(entry)}
                onResume={(entry) => void handleResume(entry)}
                onDelete={setPendingDelete}
              />
            ))}
          </div>
        ) : (
          <Card className="overflow-hidden">
            {filtered.map((job) => (
              <JobRow
                key={job.job_id}
                job={job}
                busy={busy}
                onCancel={(entry) => void handleCancel(entry)}
                onResume={(entry) => void handleResume(entry)}
                onDelete={setPendingDelete}
              />
            ))}
          </Card>
        )
      ) : jobs.length ? (
        <EmptyState
          icon="search"
          title="No jobs match this filter"
          description="Try clearing the search text or choosing a different status."
          action={
            <Button
              variant="secondary"
              onClick={() => {
                setQuery("");
                setFilter("all");
              }}
            >
              Clear filters
            </Button>
          }
        />
      ) : (
        <EmptyState
          icon="library"
          title="Your library is empty"
          description="Upload a lecture, interview, or talk to build searchable evidence on this machine. Every artifact stays local."
          action={
            <Button variant="primary" icon="upload" onClick={() => navigate("/")}>
              Start your first research
            </Button>
          }
        />
      )}

      <Dialog
        open={pendingDelete !== null}
        onClose={() => {
          if (!deleting) {
            setPendingDelete(null);
          }
        }}
        title="Delete this research?"
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() => setPendingDelete(null)}
              disabled={deleting}
            >
              Keep it
            </Button>
            <Button
              variant="danger"
              icon="trash"
              loading={deleting}
              onClick={() => void handleDelete()}
            >
              Delete permanently
            </Button>
          </>
        }
      >
        {pendingDelete ? (
          <div className="space-y-2">
            <p>
              <span className="font-medium text-text">{pendingDelete.source_name}</span> and its
              source media, transcript, frames, Script, report, embeddings, and chat history will be
              removed from this data directory.
            </p>
            <p className="text-xs text-muted">This cannot be undone.</p>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
