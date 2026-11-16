# CLAUDE.md

Guidance for AI coding agents working on **Video-T-Research** (Vansh Dhawan /
Vecesta.co). The current architecture lives in `docs/ARCHITECTURE.md`; provider
setup lives in `docs/PROVIDERS.md`; scope and milestones live in `docs/PLAN.md`.

## What this is

A local-first, evidence-first research workspace for video. Users ingest local
recordings or public URLs, build timestamped transcript and visual evidence,
search and ask grounded questions, and produce reports whose claims link to exact
Moments. Python 3.11+ `src/` layout with hatchling and uv; Vite + React +
TypeScript + Tailwind in `web/`.

## Architecture summary

```text
CLI / FastAPI  ->  pipeline  ->  store  ->  providers
                     |            |
                  ffmpeg       SQLite
                  ASR/vision   FTS5/vectors
```

- `pipeline/`: resumable stages — ingest, probe, audio, frames, scenes, STT,
  Moments, vision. Each stage takes explicit paths and writes one validated
  artifact; the orchestrator owns progress, cancellation, pause/resume, and cache
  reuse.
- `store/`: one SQLite catalog (WAL) for jobs, events, cache, workspaces, chat,
  reports, FTS5 Moments, float32 embeddings, entities, and co-occurrence edges.
- `providers/`: four slot protocols (`STTProvider`, `VisionProvider`,
  `LLMProvider`, `EmbeddingProvider`) with Ollama, OpenAI-compatible, Gemini,
  faster-whisper, and deterministic fake adapters.
- `synthesis.py`: embedding-based chapters, map-reduce report, validation,
  extractive fallback, and deterministic charts.
- `qa.py`: FTS5/vector/entity retrieval with reciprocal-rank fusion, workspace
  memory, streamed answers, and validated timestamp citations.
- `server/`: loopback FastAPI app, uploads, jobs, SSE, search, chat, settings,
  provider tests, and bundled SPA serving.
- `web/`: React app with hash routing, semantic theme tokens, Home, Processing,
  Workspace, Library, and Settings screens.
- Runtime state lives in `data/` (catalog, uploads, model cache, job artifacts)
  and `<data_dir>/runs` (QA history). Both are git-ignored.

## Commands

```bash
make setup      # uv sync --all-groups + npm install (web)
make test       # pytest (offline; required before every commit)
make lint       # ruff check + format check + mypy strict + web tsc
make format     # ruff --fix + ruff format
make typecheck  # mypy only
make build      # Vite build -> bundle SPA into package -> wheel/sdist
make dev        # prints CLI help
uv run vtr --help
uv run vtr doctor
uv run vtr serve
npm --prefix web run dev
npm --prefix web run test:e2e
```

On Windows without Make, run the equivalent commands directly:

```powershell
uv run pytest
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run mypy
npm --prefix web run lint
npm --prefix web run build
uv run python scripts/bundle_ui.py
uv build
```

## Conventions

- Python 3.11+, full type annotations, `mypy --strict`, 100-column lines,
  double quotes, ruff for lint/format.
- Every source file starts with `SPDX-License-Identifier: Apache-2.0` and
  `Copyright 2026 Vansh Dhawan (Vecesta.co)`.
- Module and public-function docstrings explain intent. Keep pipeline stages
  idempotent and artifact-based.
- Tests: `tests/unit` and `tests/integration`; the default suite is offline and
  uses synthetic fixtures. Mark cross-module tests `@pytest.mark.integration`.
- Web: TypeScript strict, accessible components, semantic Tailwind classes
  (`background`, `surface`, `text`, `muted`, `accent`, etc.). Do not reintroduce
  scaffold-only `ink`/`signal` classes.
- Update `CHANGELOG.md` under `[Unreleased]` for notable changes; update the docs
  when behavior or scope changes.

## Hard rules

1. **Never copy code from reference repos.** The projects in
   `docs/CREDITS.md` are inspiration only. Open an issue before proposing any
   reuse; approved reuse needs a compatible license and attribution.
2. **No telemetry ever.** No analytics, crash reporting, remote logging, or
   silent update checks. Do not add outbound calls that are not explicitly
   configured by the user.
3. **Never log API keys.** Read secrets from the environment or key store,
   redact them from logs and errors, and keep them out of `data/`, job artifacts,
   the catalog, and exports.
4. **All provider HTTP calls go through `netguard.build_http_client`.** Offline
   mode must fail closed for non-loopback destinations.
5. **Run `make test` before every commit.** Run `make lint` too; CI enforces both.

## Current state

v0.1 is feature-complete for the local-first workflow: ingest (file, folder, and URL),
probe, audio, frames, STT, Moments, vision, synthesis, search, QA, FastAPI, the
five-screen React app, CLI, doctor, provider adapters, Playwright smoke and quality
tests, seven export formats, and bundled-UI packaging. Remaining work is real-model
and Docker validation, three-OS CI, hardening tracked in `docs/TODO.md`, speaker
diarization, cross-video collections, and the product work in `docs/ROADMAP.md`.
The pass/fail record is `docs/RELEASE_READINESS.md`.

Use `VTR_FAKE_PROVIDERS=1` for deterministic local runs without Ollama or API
keys. `doctor` should remain useful on machines with no models installed. The
sample fixture is `samples/sample.mp4`.
