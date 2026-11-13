# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned

- Cloud speech providers and speaker diarization.
- Cross-video collections and comparative reports.
- Optional visual embedding search.
- A signed desktop build.

## [0.1.0] - 2026-11-13

### Added

- Local upload and public-URL ingest with streaming staging, resumable uploads,
  yt-dlp argument-list downloads, ffprobe metadata, 16 kHz mono audio chunks,
  scene detection, dHash frame deduplication, and profile-aware frame budgets.
- faster-whisper transcription with word timestamps, overlap merging, language
  detection, VAD, and a hallucination guard.
- Sentence-safe 20–60 second Moments with transcript, frames, and validated
  vision JSON (description, on-screen text, content type, entities, numbers).
- Provider protocols for speech, vision, reasoning, and embeddings, with Ollama,
  OpenAI-compatible (OpenAI, NVIDIA, DeepSeek, LM Studio, llama.cpp, vLLM,
  custom), native Gemini, faster-whisper, and deterministic fake adapters.
- Hierarchical map-reduce synthesis with embedding-based chapters, validated
  quotes and claims, charts, glossary, timeline, FAQ, and a Markmap mind map.
- SQLite catalog with FTS5, optional sqlite-vec acceleration with NumPy fallback,
  entities, co-occurrence edges, workspace chat memory, SSE events, and a
  content-hash stage cache.
- Hybrid QA with reciprocal-rank fusion, streamed answers, `[mm:ss]` citations,
  source frames, and citation validation against real Moments.
- FastAPI server with resumable uploads, job control, SSE progress, range video,
  frame serving, search, ask/chat, settings, provider tests, hardware, and
  workspace history. Binds to loopback and enforces a strict CSP and CORS policy.
- React workspace with Home, Processing, Workspace, Library, and Settings screens;
  dark/light themes, keyboard navigation, bundled fonts, Recharts, and Markmap.
- CLI commands for `doctor`, `models pull`, `ingest`, `run` (file, URL, folder),
  `export`, `ask`, `list`, `jobs list`, `show`, `cancel`, and `serve`.
- Exports: Markdown with an images folder, self-contained interactive HTML with
  embedded thumbnails and click-to-seek, JSON, an Obsidian vault with chapter
  notes and entity wikilinks, SRT, VTT, and optional PDF via the `pdf` extra.
- Hardware profiles, `doctor` diagnostics with exact Ollama pull commands, OS
  keyring storage with an owner-only fallback, offline guard, URL SSRF checks,
  and secret redaction.
- Deterministic 42-second sample fixture, Playwright full-flow smoke tests for
  desktop and mobile Chromium, and a `make build` target that bundles the SPA into
  the Python wheel/sdist.
- Property tests for time alignment and chunk merging, media fuzz tests, provider
  failure injection, an opt-in two-hour soak harness, and security regressions for
  SSRF, path traversal, subprocess environments, log redaction, CORS, and offline
  mode.
- CI matrix across Ubuntu/macOS/Windows and Python 3.11/3.12, lint/type checks, an
  80% coverage gate on `pipeline`/`providers`/`store`, and a dependency-licence
  report.
- Release workflow for wheel/sdist, GitHub release notes, and optional PyPI
  trusted publishing.
- `scripts/smoke_real.py` for a user-run real-model pass/fail checklist.
- Provider documentation, current architecture and plan documents, models,
  privacy, release notes, audit/launch checklist, and refreshed README.

### Fixed

- URL ingest now rejects shared address space, benchmarking, and other special-use
  ranges by requiring a globally routable IP.
- Cross-origin browser requests to the loopback API are rejected, and interactive
  API docs are disabled so the app never loads Swagger assets from a CDN.
- Prompt delimiters are escaped in vision and synthesis context so untrusted
  transcript text cannot close an untrusted block.
- yt-dlp runs with a scrubbed environment and no API keys or `VTR_*` secrets.
- Exports reject absolute evidence paths when no job root is available, and
  uploads are capped at 32 GiB per session.

### Notes

- Ollama and ffmpeg are optional at install time and detected by `doctor`.
- The default data directory is `./data`; media never leaves the machine unless a
  cloud provider is explicitly configured with offline mode disabled.
