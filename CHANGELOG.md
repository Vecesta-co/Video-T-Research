# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

- Final local v0.1.0 acceptance documentation reconciled to the Phase 4L
  current-tree result (350 Python tests passed). Browser acceptance, current
  dependency audit, and hosted CI/release execution remain explicitly unverified.

### Planned

- Cloud speech providers and speaker diarization.
- Cross-video collections and comparative reports.
- Optional visual embedding search.
- A signed desktop build.

## [0.1.0] - 2026-11-15

### Added

- Local upload and public-URL ingest with streaming staging, resumable uploads,
  yt-dlp argument-list downloads, ffprobe metadata, 16 kHz mono audio chunks,
  scene detection, dHash frame deduplication, and profile-aware frame budgets.
- yt-dlp runtime diagnostics: current version check, JavaScript runtime detection
  (Deno, Node, Bun, QuickJS), optional `yt-dlp-ejs`, opt-in browser-cookie
  selector, cookie redaction, and plain-language failure mapping. `doctor` prints
  a one-line fix for each missing piece.
- A quality evaluation harness (`eval/`) with a generated two-minute slide talk,
  ground-truth templates for a coding tutorial and a conversation, citation
  validity, chapter F1, on-screen capture, entity precision, hallucination flags,
  coverage, runtime, and memory. CI gates citation validity.
- Verbatim quote enforcement: a quote must appear word-for-word in the cited
  Moment transcript; paraphrases and fabrications are dropped.
- Random-order testing (`pytest-randomly`), Hypothesis invariants for citations
  and time bounds, a 10 GB sparse-upload test, and a mutation-testing
  configuration for Moments and the citation validator.
- A browser quality gate: zero external requests, axe WCAG 2.2 AA on five screens
  × three viewports × two themes, responsive screenshots, empty/failed/long-title/
  RTL states, keyboard-only navigation, and a 2,000-Moment performance budget.
- Evidence pagination, `content-visibility` virtualization, lazy frames, and
  memoized timeline/card components for long videos.
- An adversarial audit with pip-audit, Trivy, Bandit, Semgrep, gitleaks, a
  CycloneDX SBOM, and an npm licence report, plus file/line findings in
  `docs/AUDIT.md`.
- Benchmarks, quality, testing, UX, troubleshooting, roadmap, repository metadata,
  and release-readiness documents. A 1280×640 social preview image.
- Profiling and evaluation scripts: `scripts/smoke_real.py`, `scripts/soak.py`,
  and `scripts/licenses.py`.
- A lowercase `video-t-research` console script alias for case-sensitive systems.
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
  `export`, `ask`, `list`, `jobs list`, `show`, `cancel`, `uploads prune`, and
  `serve`.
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
  80% coverage gate on `pipeline`/`providers`/`store`/`export`/`synthesis`/`qa`,
  a synthetic quality job, a mutation job, and a dependency-licence report.
- Release workflow for wheel/sdist, GitHub release notes, and optional PyPI
  trusted publishing.
- `scripts/smoke_real.py` for a user-run real-model pass/fail checklist.
- Provider documentation, current architecture and plan documents, models,
  privacy, release notes, audit/launch checklist, and refreshed README.

### Fixed

- URL ingest now rejects shared address space, benchmarking, and other special-use
  ranges by requiring a globally routable IP.
- Direct downloads connect to the exact address that passed the SSRF check
  (`PinnedHostTransport`), closing the DNS-rebinding window; the original `Host`
  header and TLS SNI are preserved.
- A configurable download cap (`VTR_MAX_DOWNLOAD_BYTES`, 8 GiB default) is
  enforced on declared and streamed bytes and passed to yt-dlp as
  `--max-filesize`, with a plain-language failure.
- Abandoned upload staging folders are swept at startup, and
  `vtr uploads prune [--older-than-hours N] [--json]` removes the rest.
- On Windows the fallback key file and the config file get an explicit
  owner-only ACL instead of inheriting the profile-directory permissions.
- Every GitHub Action is pinned to a full commit SHA, and the release workflow
  runs tests before building and gated publication.
- Cross-origin browser requests to the loopback API are rejected, and interactive
  API docs are disabled so the app never loads Swagger assets from a CDN.
- Prompt delimiters are escaped in vision and synthesis context so untrusted
  transcript text cannot close an untrusted block.
- yt-dlp runs with a scrubbed environment and no API keys or `VTR_*` secrets.
- Exports reject absolute evidence paths when no job root is available, and
  uploads are capped at 32 GiB per session.
- A stale `webdist` copy could shadow a fresh `web/dist` build in a source
  checkout; the current build now wins.
- KaTeX was pinned to `^0.19.1` to clear CVE-2026-103923 in a transitive package.
- Accessibility fixes: accessible names, valid description-list markup,
  long-title overflow, and deterministic colour-contrast sampling.
- Moment rounding could push `t_end` past the source duration; values are clamped
  after rounding.
- yt-dlp version lookup no longer imports yt-dlp modules, removing an
  order-dependent test failure.
- PDF export no longer crashes on the second paragraph: fpdf2 leaves the cursor
  at the right margin after `multi_cell`, so every paragraph now returns to the
  left margin before drawing.
- `doctor` no longer tells a working setup to install Ollama when its daemon is
  reachable but the binary is missing from `PATH`.
- The mutmut configuration copies the whole `src/video_t_research` package (so
  tests can import it) and limits mutation to `moments.py` and `synthesis.py`
  with `only_mutate`.
- The container installs the `pdf` extra, so `vtr export --format pdf` works in
  Docker without a rebuild.

### Notes

- Ollama and ffmpeg are optional at install time and detected by `doctor`.
- The default data directory is `./data`; media never leaves the machine unless a
  cloud provider is explicitly configured with offline mode disabled.
- Real-model quality, a live YouTube download, Docker, and the three-OS CI matrix
  are **not demonstrated** in this release. `docs/RELEASE_READINESS.md` marks
  them as not run; `docs/BENCHMARKS.md` labels every measured number.
