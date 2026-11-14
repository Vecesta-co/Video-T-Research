// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Home screen: start a local upload or URL job and see recent research. */

import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";

import { useApp } from "../app-context";
import { ApiError, listJobs, submitUrl, uploadFile } from "../lib/api";
import { formatBytes, formatDuration, timeAgo, titleCase } from "../lib/format";
import { navigate } from "../lib/router";
import type { Job, ProfileName } from "../types";
import { Icon } from "../components/Icons";
import {
  Badge,
  Button,
  Card,
  Field,
  JobStatusBadge,
  ProgressBar,
  Select,
  Spinner,
  cx,
} from "../components/ui";

const PROFILES: Array<{ value: ProfileName; label: string }> = [
  { value: "auto", label: "Auto (recommended)" },
  { value: "lite", label: "Lite — small models, low memory" },
  { value: "standard", label: "Standard — balanced" },
  { value: "pro", label: "Pro — higher quality" },
  { value: "max", label: "Max — largest local models" },
];

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} ${error.hint}` : error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Something went wrong.";
}

export function HomeScreen() {
  const { settings, hardware, notify, bootError } = useApp();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [profile, setProfile] = useState<ProfileName>("auto");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [url, setUrl] = useState("");
  const [urlBusy, setUrlBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);
  const urlInput = useRef<HTMLInputElement | null>(null);
  const abortController = useRef<AbortController | null>(null);

  useEffect(() => {
    document.title = "Video-T-Research — local-first video research";
    let active = true;
    setJobsLoading(true);
    void listJobs()
      .then((payload) => {
        if (active) {
          setJobs(payload.jobs);
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setError(messageFor(loadError));
        }
      })
      .finally(() => {
        if (active) {
          setJobsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (settings) {
      setProfile(settings.profile);
    }
  }, [settings]);

  useEffect(() => {
    const focusUpload = () => fileInput.current?.click();
    const focusSearch = () => urlInput.current?.focus();
    window.addEventListener("vtr:focus-upload", focusUpload);
    window.addEventListener("vtr:focus-search", focusSearch);
    return () => {
      window.removeEventListener("vtr:focus-upload", focusUpload);
      window.removeEventListener("vtr:focus-search", focusSearch);
    };
  }, []);

  const pickFile = (candidate: File | null | undefined) => {
    if (!candidate) {
      return;
    }
    setError(null);
    setUploadProgress(0);
    setFile(candidate);
  };

  const onFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    pickFile(event.target.files?.[0]);
    event.target.value = "";
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    pickFile(event.dataTransfer.files?.[0]);
  };

  const startUpload = async () => {
    if (!file || uploading) {
      return;
    }
    setUploading(true);
    setUploadProgress(0);
    setError(null);
    const controller = new AbortController();
    abortController.current = controller;
    try {
      const job = await uploadFile(file, {
        profile,
        signal: controller.signal,
        onProgress: (fraction) => setUploadProgress(fraction),
      });
      notify(`Queued ${job.source_name}.`, "success");
      navigate(`/processing/${job.job_id}`);
    } catch (uploadError) {
      if (uploadError instanceof DOMException && uploadError.name === "AbortError") {
        notify("Upload cancelled.", "info");
      } else {
        setError(messageFor(uploadError));
      }
    } finally {
      setUploading(false);
      abortController.current = null;
    }
  };

  const startUrl = async () => {
    const cleaned = url.trim();
    if (!cleaned || urlBusy) {
      return;
    }
    setUrlBusy(true);
    setError(null);
    try {
      const job = await submitUrl(cleaned, profile);
      notify(`Queued ${job.source_name}.`, "success");
      setUrl("");
      navigate(`/processing/${job.job_id}`);
    } catch (urlError) {
      setError(messageFor(urlError));
    } finally {
      setUrlBusy(false);
    }
  };

  const ready = jobs.filter((job) => job.status === "done");
  const active = jobs.filter((job) => !["done", "failed", "cancelled"].includes(job.status));
  const indexedMinutes = ready.reduce((total, job) => total + (job.duration ?? 0), 0) / 60;
  const recent = jobs.slice(0, 4);

  return (
    <div className="space-y-8">
      <section className="relative overflow-hidden rounded-3xl border border-line bg-surface/70 px-5 py-8 shadow-2xl shadow-black/10 sm:px-8 sm:py-10">
        <div
          className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-accent/10 blur-3xl"
          aria-hidden="true"
        />
        <div className="relative max-w-3xl">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="accent">
              <Icon name="shield" className="h-3 w-3" />
              Local-first research
            </Badge>
            {settings?.fake_providers ? <Badge tone="warning">Fake providers</Badge> : null}
            {hardware?.recommended_profile ? (
              <Badge tone="neutral">Hardware says {titleCase(hardware.recommended_profile)}</Badge>
            ) : null}
          </div>
          <h1 className="mt-5 max-w-3xl text-4xl font-semibold leading-[1.08] tracking-tight text-text sm:text-5xl lg:text-[3.5rem]">
            Ask better questions
            <span className="text-accent"> of every video.</span>
          </h1>
          <p className="mt-4 max-w-2xl text-sm leading-6 text-muted sm:text-base sm:leading-7">
            Turn lectures, interviews, and talks into searchable evidence. Every answer points
            back to the exact moment, frame, and sentence it came from — and your media never
            leaves this machine.
          </p>
          <dl className="mt-7 flex flex-wrap gap-x-8 gap-y-3">
            {[
              { label: "Research jobs", value: String(jobs.length) },
              { label: "Ready to explore", value: String(ready.length) },
              { label: "Video indexed", value: indexedMinutes > 0 ? `${indexedMinutes.toFixed(1)} min` : "—" },
              { label: "Processing now", value: String(active.length) },
            ].map((stat) => (
              <div key={stat.label}>
                <dt className="text-[11px] font-medium uppercase tracking-wider text-muted">
                  {stat.label}
                </dt>
                <dd className="mt-0.5 font-mono text-lg font-semibold text-text">{stat.value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      {bootError ? (
        <Card className="flex flex-wrap items-center gap-3 border-warning/40 bg-warning/10 p-4">
          <Icon name="alert" className="h-5 w-5 text-warning" />
          <p className="min-w-0 flex-1 text-sm text-text">
            The local API is not reachable. Start it with{" "}
            <code className="rounded bg-surface px-1.5 py-0.5 font-mono text-xs">vtr serve</code>{" "}
            and refresh. ({bootError})
          </p>
        </Card>
      ) : null}

      {error ? (
        <div
          className="flex items-start gap-3 rounded-xl border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-danger"
          role="alert"
        >
          <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="min-w-0 flex-1">{error}</p>
          <button
            type="button"
            onClick={() => setError(null)}
            className="rounded p-0.5 hover:bg-danger/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-danger"
            aria-label="Dismiss error"
          >
            <Icon name="x" className="h-4 w-4" />
          </button>
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.55fr)_minmax(300px,0.85fr)]">
        <Card className="overflow-hidden">
          <div className="border-b border-line px-5 py-4 sm:px-6">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-text">New research</h2>
                <p className="mt-0.5 text-xs text-muted">
                  Upload a file or point at a public video URL.
                </p>
              </div>
              <Icon name="sparkles" className="h-5 w-5 text-accent" />
            </div>
          </div>

          <div className="space-y-5 p-5 sm:p-6">
            <div
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              className={cx(
                "relative rounded-2xl border border-dashed px-5 py-8 text-center transition",
                dragging
                  ? "border-accent bg-accent-soft"
                  : "border-line bg-background/40 hover:border-accent/50",
              )}
            >
              <input
                ref={fileInput}
                type="file"
                accept="video/*,audio/*,.mkv,.m4v,.mov,.mp4,.webm,.avi,.mp3,.m4a,.wav,.flac,.ogg"
                className="sr-only"
                onChange={onFileChange}
                aria-label="Choose a video or audio file"
              />
              <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-raised text-accent">
                <Icon name="upload" className="h-6 w-6" />
              </span>
              {file ? (
                <div className="mt-4">
                  <p className="break-all text-sm font-medium text-text">{file.name}</p>
                  <p className="mt-1 text-xs text-muted">
                    {formatBytes(file.size)} · ready to upload
                  </p>
                  <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                    <Button
                      variant="primary"
                      icon="arrow-right"
                      onClick={() => void startUpload()}
                      loading={uploading}
                      disabled={uploading}
                    >
                      Start research
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => {
                        if (uploading) {
                          abortController.current?.abort();
                        } else {
                          setFile(null);
                        }
                      }}
                    >
                      {uploading ? "Cancel" : "Choose another"}
                    </Button>
                  </div>
                  {uploading ? (
                    <div className="mx-auto mt-4 max-w-sm space-y-2">
                      <ProgressBar value={uploadProgress} label="Upload progress" />
                      <p className="text-[11px] text-muted">
                        Uploading {Math.round(uploadProgress * 100)}% — resumable and chunked.
                      </p>
                    </div>
                  ) : null}
                </div>
              ) : (
                <>
                  <p className="mt-4 text-sm font-medium text-text">
                    Drop a video here, or{" "}
                    <button
                      type="button"
                      onClick={() => fileInput.current?.click()}
                      className="rounded text-accent underline decoration-accent/40 underline-offset-4 transition hover:decoration-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    >
                      browse files
                    </button>
                  </p>
                  <p className="mt-1.5 text-xs leading-5 text-muted">
                    MP4, MOV, MKV, WebM, MP3, WAV, and more. Uploads resume after interruption.
                  </p>
                </>
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] sm:items-end">
              <Field
                label="Hardware profile"
                htmlFor="profile"
                hint={
                  settings?.profile_info
                    ? `Recommended: ${titleCase(settings.profile_info.recommended)}. ${settings.profile_info.reason}`
                    : "Auto detects the best profile for this machine."
                }
              >
                <Select
                  id="profile"
                  value={profile}
                  onChange={(event) => setProfile(event.target.value as ProfileName)}
                  disabled={uploading}
                >
                  {PROFILES.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="flex flex-wrap gap-2 pb-0.5">
                <Badge tone="neutral">
                  <Icon name="mic" className="h-3 w-3" />
                  10-min audio chunks
                </Badge>
                <Badge tone="neutral">
                  <Icon name="film" className="h-3 w-3" />
                  Scene-aware frames
                </Badge>
                <Badge tone="neutral">
                  <Icon name="database" className="h-3 w-3" />
                  SQLite + FTS5
                </Badge>
              </div>
            </div>

            <div className="flex items-center gap-3 text-[11px] uppercase tracking-wider text-muted">
              <span className="h-px flex-1 bg-line" />
              or start from a URL
              <span className="h-px flex-1 bg-line" />
            </div>

            <form
              className="flex flex-col gap-2 sm:flex-row"
              onSubmit={(event) => {
                event.preventDefault();
                void startUrl();
              }}
            >
              <div className="relative min-w-0 flex-1">
                <Icon
                  name="link"
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
                />
                <input
                  ref={urlInput}
                  type="url"
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder="https://example.com/talk"
                  className="w-full rounded-lg border border-line bg-background py-2 pl-9 pr-3 text-sm text-text placeholder:text-muted/70 shadow-sm transition focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30"
                  aria-label="Public video URL"
                />
              </div>
              <Button
                type="submit"
                variant="secondary"
                icon="download"
                loading={urlBusy}
                disabled={!url.trim() || urlBusy}
              >
                Fetch URL
              </Button>
            </form>
            <p className="text-[11px] leading-5 text-muted">
              Only http(s) URLs are accepted. Private and link-local addresses are blocked unless
              you allow-list them in Settings. Offline mode blocks public downloads entirely.
            </p>
            <p className="rounded-lg border border-line bg-surface-raised/60 px-3 py-2 text-[11px] leading-5 text-muted">
              <strong className="font-semibold text-text">Your rights:</strong> only process video
              you own or have permission to use. URL ingest does not bypass logins, paywalls, DRM,
              or region blocks. If a site refuses, download the file yourself and upload it.
            </p>
          </div>
        </Card>

        <div className="space-y-6">
          <Card className="p-5 sm:p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-text">This machine</h2>
                <p className="mt-0.5 text-xs text-muted">Detected locally, never uploaded.</p>
              </div>
              <Badge tone={settings?.offline === false ? "warning" : "accent"}>
                {settings?.offline === false ? "Network on" : "Offline"}
              </Badge>
            </div>
            <dl className="mt-5 space-y-3 text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-2 text-muted">
                  <Icon name="cpu" className="h-4 w-4" /> CPU
                </dt>
                <dd className="text-right font-medium text-text">
                  {hardware ? `${hardware.cpu_cores} cores · ${hardware.ram_gb} GB RAM` : "Detecting…"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-2 text-muted">
                  <Icon name="layers" className="h-4 w-4" /> GPU
                </dt>
                <dd className="max-w-[60%] text-right font-medium text-text">
                  {hardware?.gpu_names?.length ? hardware.gpu_names.join(", ") : "CPU inference"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-2 text-muted">
                  <Icon name="sparkles" className="h-4 w-4" /> Profile
                </dt>
                <dd className="text-right font-medium text-text">
                  {hardware ? titleCase(hardware.effective_profile) : titleCase(settings?.profile ?? "auto")}
                </dd>
              </div>
            </dl>
            <p className="mt-4 rounded-lg border border-line bg-surface-raised/60 px-3 py-2 text-[11px] leading-5 text-muted">
              {hardware?.reason ?? settings?.profile_info.reason ?? "Profiles tune models, frames, and concurrency."}
            </p>
            <Button
              variant="ghost"
              size="sm"
              icon="settings"
              className="mt-3 -ml-2"
              onClick={() => navigate("/settings")}
            >
              Review providers & profiles
            </Button>
          </Card>

          <Card className="p-5 sm:p-6">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-text">Recent research</h2>
              <a
                href="#/library"
                className="rounded text-xs font-medium text-accent transition hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                View all
              </a>
            </div>
            {jobsLoading ? (
              <div className="mt-6 flex items-center gap-2 text-sm text-muted">
                <Spinner className="h-4 w-4" /> Loading catalog…
              </div>
            ) : recent.length ? (
              <ul className="mt-4 divide-y divide-line">
                {recent.map((job) => (
                  <li key={job.job_id}>
                    <a
                      href={`#${job.artifacts.script ? `/workspace/${job.job_id}` : `/processing/${job.job_id}`}`}
                      className="group flex items-start gap-3 py-3 focus-visible:outline-none"
                    >
                      <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-surface-raised text-muted transition group-hover:text-accent">
                        <Icon name={job.status === "done" ? "film" : "activity"} className="h-4 w-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium text-text group-hover:text-accent">
                          {job.source_name}
                        </span>
                        <span className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                          <JobStatusBadge status={job.status} />
                          <span>{formatDuration(job.duration)}</span>
                          <span>·</span>
                          <span>{timeAgo(job.updated_at)}</span>
                        </span>
                        {job.status !== "done" && job.status !== "failed" ? (
                          <ProgressBar value={job.progress} className="mt-2" label="Job progress" />
                        ) : null}
                      </span>
                      <Icon
                        name="chevron-right"
                        className="mt-1 h-4 w-4 shrink-0 text-muted transition group-hover:translate-x-0.5 group-hover:text-accent"
                      />
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-4 text-sm leading-6 text-muted">
                Nothing here yet. Your first upload will appear in the library and stay on disk.
              </p>
            )}
          </Card>
        </div>
      </div>

      <Card className="flex flex-wrap items-center gap-x-6 gap-y-3 px-5 py-4">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-muted">
          The pipeline
        </p>
        <ol className="flex flex-wrap items-center gap-x-2 gap-y-2 text-[11px] text-muted">
          {[
            "Ingest",
            "Probe",
            "Audio",
            "Frames",
            "Transcribe",
            "Moments",
            "Vision",
            "Synthesize",
            "Index",
          ].map((stage, index, all) => (
            <li key={stage} className="flex items-center gap-2">
              <span className="rounded-md border border-line bg-surface-raised px-2 py-1 font-mono">
                {String(index + 1).padStart(2, "0")} {stage}
              </span>
              {index < all.length - 1 ? (
                <Icon name="chevron-right" className="h-3 w-3 text-muted/50" />
              ) : null}
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}
