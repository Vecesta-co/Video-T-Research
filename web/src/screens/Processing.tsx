// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Processing screen: live stage progress from the SQLite event journal. */

import { useEffect, useMemo, useState } from "react";

import { useApp } from "../app-context";
import {
  ApiError,
  cancelJob,
  getJob,
  jobEventsUrl,
  resumeJob,
} from "../lib/api";
import { formatBytes, formatDateTime, formatDuration, percent, titleCase } from "../lib/format";
import { navigate } from "../lib/router";
import type { Job, ProgressEvent } from "../types";
import { Icon, type IconName } from "../components/Icons";
import {
  Badge,
  Button,
  Card,
  JobStatusBadge,
  ProgressBar,
  Spinner,
  cx,
} from "../components/ui";

const STAGES: Array<{ id: string; label: string; description: string; icon: IconName }> = [
  { id: "ingest", label: "Ingest", description: "Copy, verify, and hash the source", icon: "upload" },
  { id: "probe", label: "Probe", description: "Read duration, streams, and rotation", icon: "activity" },
  { id: "audio", label: "Audio", description: "Extract 16 kHz mono speech chunks", icon: "mic" },
  { id: "frames", label: "Frames", description: "Scene-aware evidence stills", icon: "film" },
  { id: "stt", label: "Transcribe", description: "Word-level speech with overlap merge", icon: "book" },
  { id: "moments", label: "Moments", description: "Build 20–60 s evidence units", icon: "layers" },
  { id: "vision", label: "Vision", description: "Describe frames and on-screen text", icon: "eye" },
  { id: "synthesize", label: "Synthesize", description: "Write the grounded research report", icon: "sparkles" },
  { id: "index", label: "Index", description: "FTS5, vectors, and entity graph", icon: "database" },
  { id: "done", label: "Done", description: "Everything is ready to explore", icon: "check" },
];

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} ${error.hint}` : error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

function estimateRemaining(job: Job | null): number | null {
  if (!job || !job.started_at || job.progress <= 0.02 || job.progress >= 1) {
    return null;
  }
  const elapsed = (Date.now() - new Date(job.started_at).getTime()) / 1000;
  if (!Number.isFinite(elapsed) || elapsed <= 0) {
    return null;
  }
  return Math.max(0, elapsed / job.progress - elapsed);
}

export function ProcessingScreen({ jobId }: { jobId: string }) {
  const { notify } = useApp();
  const [job, setJob] = useState<Job | null>(null);
  const [lastEvent, setLastEvent] = useState<ProgressEvent | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"cancel" | "resume" | null>(null);
  const [streamKey, setStreamKey] = useState(0);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    document.title = "Processing — Video-T-Research";
    let active = true;
    setLoadError(null);
    void getJob(jobId)
      .then((payload) => {
        if (active) {
          setJob(payload);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setLoadError(messageFor(error));
        }
      });

    const source = new EventSource(jobEventsUrl(jobId));
    source.addEventListener("open", () => setConnected(true));
    source.addEventListener("snapshot", (event) => {
      try {
        setJob(JSON.parse((event as MessageEvent).data) as Job);
      } catch {
        // Ignore malformed snapshots; the next poll will recover.
      }
    });
    source.addEventListener("progress", (event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data) as ProgressEvent;
        setLastEvent(payload);
        setJob((current) =>
          current
            ? {
                ...current,
                stage: payload.stage,
                progress: payload.fraction,
                message: payload.message,
              }
            : current,
        );
      } catch {
        // Ignore malformed events.
      }
    });
    source.addEventListener("end", (event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data) as {
          job: Job | null;
          missing?: boolean;
        };
        if (payload.job) {
          setJob(payload.job);
        }
        if (payload.missing) {
          setLoadError("That job no longer exists in the catalog.");
        }
      } catch {
        // Ignore malformed terminal events.
      }
      setConnected(false);
      source.close();
    });
    source.onerror = () => setConnected(false);

    return () => {
      active = false;
      source.close();
    };
  }, [jobId, streamKey]);

  const currentIndex = useMemo(() => {
    if (!job) {
      return 0;
    }
    if (job.status === "done") {
      return STAGES.length - 1;
    }
    const index = STAGES.findIndex((stage) => stage.id === job.stage);
    return index < 0 ? 0 : index;
  }, [job]);

  const activeJob = job ? !["done", "failed", "cancelled"].includes(job.status) : false;
  const canCancel = job ? ["queued", "running"].includes(job.status) : false;
  const canResume = job ? ["paused", "failed", "cancelled"].includes(job.status) : false;
  const eta = estimateRemaining(job);
  const progress = job?.progress ?? 0;
  const workspaceReady = Boolean(job?.artifacts.script);

  const doCancel = async () => {
    if (!job || busy) {
      return;
    }
    setBusy("cancel");
    try {
      const payload = await cancelJob(job.job_id);
      setJob(payload.job);
      notify("Cancellation requested. Completed stage artifacts are kept.", "info");
    } catch (error) {
      notify(messageFor(error), "error");
    } finally {
      setBusy(null);
    }
  };

  const doResume = async () => {
    if (!job || busy) {
      return;
    }
    setBusy("resume");
    try {
      const payload = await resumeJob(job.job_id);
      setJob(payload.job);
      setLastEvent(null);
      setStreamKey((key) => key + 1);
      notify(
        payload.scheduled ? "Resuming from the last completed stage." : "This job is already active.",
        "success",
      );
    } catch (error) {
      notify(messageFor(error), "error");
    } finally {
      setBusy(null);
    }
  };

  if (loadError && !job) {
    return (
      <div className="mx-auto max-w-xl py-16">
        <Card className="p-6 text-center">
          <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-danger/30 bg-danger/10 text-danger">
            <Icon name="alert" className="h-7 w-7" />
          </span>
          <h1 className="mt-4 text-xl font-semibold text-text">Job unavailable</h1>
          <p className="mt-2 text-sm leading-6 text-muted">{loadError}</p>
          <div className="mt-6 flex justify-center gap-2">
            <Button variant="primary" onClick={() => navigate("/")}>
              Back home
            </Button>
            <Button variant="secondary" onClick={() => window.location.reload()}>
              Retry
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <a
          href="#/library"
          className="inline-flex items-center gap-2 rounded-lg text-sm text-muted transition hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <Icon name="arrow-left" className="h-4 w-4" />
          Library
        </a>
        <div className="flex items-center gap-2">
          {job ? <JobStatusBadge status={job.status} /> : null}
          <Badge tone={connected ? "accent" : "neutral"}>
            <span
              className={cx("h-1.5 w-1.5 rounded-full", connected ? "animate-pulse bg-accent" : "bg-muted")}
              aria-hidden="true"
            />
            {connected ? "Live progress" : "Reconnecting…"}
          </Badge>
        </div>
      </div>

      <Card className="overflow-hidden">
        <div className="grid gap-6 p-5 sm:p-8 lg:grid-cols-[auto_minmax(0,1fr)] lg:items-center">
          <div
            className="relative mx-auto grid h-40 w-40 place-items-center rounded-full"
            style={{
              background: `conic-gradient(rgb(var(--accent)) ${Math.round(progress * 360)}deg, rgb(var(--line)) 0deg)`,
            }}
            aria-hidden="true"
          >
            <div className="grid h-[8.5rem] w-[8.5rem] place-items-center rounded-full bg-surface text-center shadow-inner">
              <div>
                <p className="font-mono text-3xl font-semibold tabular-nums text-text">
                  {Math.round(progress * 100)}
                  <span className="text-base text-muted">%</span>
                </p>
                <p className="mt-0.5 text-[10px] uppercase tracking-[0.18em] text-muted">
                  {job?.status === "done" ? "Complete" : "Overall"}
                </p>
              </div>
            </div>
          </div>

          <div className="min-w-0">
            <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-accent">
              {job?.status === "done"
                ? "Research ready"
                : job?.status === "paused"
                  ? "Paused safely"
                  : job?.status === "failed"
                    ? "Stopped with an error"
                    : job?.status === "cancelled"
                      ? "Cancelled"
                      : "Local pipeline running"}
            </p>
            <h1 className="mt-2 break-words text-2xl font-semibold tracking-tight text-text sm:text-3xl">
              {job?.source_name ?? "Loading job…"}
            </h1>
            <p className="mt-2 flex min-h-5 items-center gap-2 text-sm leading-6 text-muted">
              {!job ? (
                <Spinner className="h-4 w-4" />
              ) : activeJob ? (
                <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-accent" aria-hidden="true" />
              ) : null}
              {lastEvent?.message || job?.message || "Waiting for the worker to report progress."}
            </p>

            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Badge tone="accent">{titleCase(job?.stage ?? "ingest")}</Badge>
              <Badge tone="neutral">{titleCase(job?.profile ?? "auto")} profile</Badge>
              {job?.duration ? <Badge tone="neutral">{formatDuration(job.duration)}</Badge> : null}
              {eta !== null && activeJob ? (
                <Badge tone="neutral">≈ {formatDuration(eta)} left</Badge>
              ) : null}
              {job && job.warnings.length ? (
                <Badge tone="warning">
                  {job.warnings.length} warning{job.warnings.length === 1 ? "" : "s"}
                </Badge>
              ) : null}
            </div>

            <div className="mt-5 flex flex-wrap gap-2">
              {workspaceReady ? (
                <Button
                  variant="primary"
                  iconRight="arrow-right"
                  onClick={() => navigate(`/workspace/${jobId}`)}
                >
                  Open workspace
                </Button>
              ) : null}
              {canCancel ? (
                <Button
                  variant="danger"
                  icon="stop"
                  loading={busy === "cancel"}
                  onClick={() => void doCancel()}
                >
                  Cancel job
                </Button>
              ) : null}
              {canResume ? (
                <Button
                  variant="primary"
                  icon="refresh"
                  loading={busy === "resume"}
                  onClick={() => void doResume()}
                >
                  Resume from artifacts
                </Button>
              ) : null}
              <Button variant="ghost" icon="library" onClick={() => navigate("/library")}>
                Library
              </Button>
            </div>
          </div>
        </div>

        <div className="border-t border-line px-5 py-4 sm:px-8">
          <ProgressBar value={progress} label="Overall job progress" />
          <div className="mt-2 flex flex-wrap justify-between gap-2 text-[11px] text-muted">
            <span>
              Stage {Math.min(currentIndex + 1, STAGES.length)} of {STAGES.length} ·{" "}
              {STAGES[currentIndex]?.label}
            </span>
            <span className="font-mono">
              {percent(progress)} · {formatBytes(job?.size_bytes ?? 0)}
            </span>
          </div>
        </div>
      </Card>

      {job?.error ? (
        <Card className="border-danger/40 bg-danger/5 p-5">
          <div className="flex items-start gap-3">
            <Icon name="alert" className="mt-0.5 h-5 w-5 shrink-0 text-danger" />
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-danger">The pipeline stopped</h2>
              <p className="mt-1 whitespace-pre-wrap break-words text-sm leading-6 text-text">
                {job.error}
              </p>
              {job.error_hint ? (
                <p className="mt-2 text-xs leading-5 text-muted">{job.error_hint}</p>
              ) : null}
              <p className="mt-3 text-xs leading-5 text-muted">
                Completed stages stay on disk. Fix the cause, then resume — finished stages are
                skipped automatically.
              </p>
            </div>
          </div>
        </Card>
      ) : null}

      {job?.status === "paused" ? (
        <Card className="border-warning/40 bg-warning/5 p-5">
          <div className="flex items-start gap-3">
            <Icon name="clock" className="mt-0.5 h-5 w-5 shrink-0 text-warning" />
            <div>
              <h2 className="text-sm font-semibold text-warning">Paused at {titleCase(job.stage)}</h2>
              <p className="mt-1 text-sm leading-6 text-muted">
                The job stopped cleanly at the requested stage. Resume whenever you are ready; the
                audio, frames, and transcript already on disk will be reused.
              </p>
            </div>
          </div>
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(280px,0.65fr)]">
        <Card className="p-5 sm:p-6">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-base font-semibold text-text">Pipeline stages</h2>
            <span className="text-[11px] text-muted">Resumable at every step</span>
          </div>
          <ol className="mt-4 grid gap-2 sm:grid-cols-2">
            {STAGES.map((stage, index) => {
              const complete = index < currentIndex || job?.status === "done";
              const current = index === currentIndex && job?.status !== "done";
              const failed = current && job?.status === "failed";
              return (
                <li
                  key={stage.id}
                  className={cx(
                    "flex items-start gap-3 rounded-xl border px-3 py-3",
                    current
                      ? failed
                        ? "border-danger/40 bg-danger/5"
                        : "border-accent/40 bg-accent-soft/60"
                      : complete
                        ? "border-line bg-surface-raised/50"
                        : "border-line/60 bg-transparent",
                  )}
                  aria-current={current ? "step" : undefined}
                >
                  <span
                    className={cx(
                      "mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full border",
                      complete
                        ? "border-accent/40 bg-accent text-accent-contrast"
                        : current
                          ? failed
                            ? "border-danger/40 bg-danger/10 text-danger"
                            : "border-accent/40 bg-surface text-accent"
                          : "border-line bg-surface text-muted",
                    )}
                  >
                    {complete ? (
                      <Icon name="check" className="h-3.5 w-3.5" />
                    ) : (
                      <Icon name={stage.icon} className="h-3.5 w-3.5" />
                    )}
                  </span>
                  <span className="min-w-0">
                    <span
                      className={cx(
                        "flex items-center gap-2 text-sm font-medium",
                        current ? (failed ? "text-danger" : "text-accent") : "text-text",
                      )}
                    >
                      {stage.label}
                      {current && job?.status === "running" ? (
                        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" aria-hidden="true" />
                      ) : null}
                    </span>
                    <span className="mt-0.5 block text-[11px] leading-4 text-muted">
                      {stage.description}
                    </span>
                  </span>
                </li>
              );
            })}
          </ol>
        </Card>

        <div className="space-y-6">
          <Card className="p-5">
            <h2 className="text-base font-semibold text-text">Job details</h2>
            <dl className="mt-4 space-y-3 text-xs">
              {[
                ["Job", job?.job_id ?? "—"],
                ["Profile", titleCase(job?.profile ?? "auto")],
                ["Created", formatDateTime(job?.created_at)],
                ["Source size", formatBytes(job?.size_bytes ?? 0)],
                ["Duration", formatDuration(job?.duration)],
                ["Content hash", job?.sha256 ? `${job.sha256.slice(0, 12)}…` : "—"],
              ].map(([label, value]) => (
                <div key={label} className="flex items-start justify-between gap-3">
                  <dt className="text-muted">{label}</dt>
                  <dd className="max-w-[62%] break-all text-right font-mono text-[11px] text-text">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          </Card>

          {job && job.warnings.length ? (
            <Card className="border-warning/30 p-5">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-warning">
                <Icon name="alert" className="h-4 w-4" />
                Warnings
              </h2>
              <ul className="mt-3 space-y-2">
                {job.warnings.map((warning) => (
                  <li key={warning} className="text-xs leading-5 text-muted">
                    {warning}
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}

          <Card className="p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-text">
              <Icon name="shield" className="h-4 w-4 text-accent" />
              Safe to close
            </h2>
            <p className="mt-2 text-xs leading-5 text-muted">
              The job runs in the local server and journals every stage. Closing this tab does not
              stop it; progress resumes here when you return.
            </p>
          </Card>
        </div>
      </div>
    </div>
  );
}
