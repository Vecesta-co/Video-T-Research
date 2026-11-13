# Video-T-Research — Project Plan

> Status: v0.1 implementation. Scope, architecture, milestones, and repository
> layout are current as of 2026-11-12. Feature details live in the README,
> [ARCHITECTURE.md](ARCHITECTURE.md), and [PROVIDERS.md](PROVIDERS.md).

## 1. Vision

**Video-T-Research** is an open-source, local-first research workspace for video.
It turns long recordings — lectures, interviews, conference talks, screen
captures, documentaries — into searchable, citable knowledge without requiring
users to upload their media to a hosted service.

The product should feel like a research assistant that actually watched the
video: it can find the moment a claim was made, show the frame, quote the
transcript, and assemble a report whose every claim is traceable to a timestamp.

Built by [Vansh Dhawan](https://vecesta.co) / [Vecesta.co](https://vecesta.co).

## 2. Goals

1. **Local-first by default.** Media, transcripts, frames, indexes, and reports
   stay on the user's machine. Cloud providers are opt-in per slot.
2. **Evidence over prose.** Every answer, claim, and quote links back to a video,
   a timestamp range, and the supporting transcript or frame.
3. **Provider-agnostic.** Small protocols support local and hosted models with
   explicit selection per capability.
4. **Boring, inspectable storage.** SQLite, FTS5, optional sqlite-vec, and plain
   JSON artifacts. No opaque service is required to read your own library.
5. **Resumable by construction.** Each stage writes a validated artifact; a crash,
   cancel, or pause never discards completed work.
6. **No telemetry, ever.** No analytics, crash reporting, or update pings.

## 3. Non-goals (v0.x)

- Real-time capture or live streaming analysis.
- Cloud sync, multi-user accounts, or a hosted SaaS.
- Video editing, generation, or publishing.
- Training foundation models.
- DRM circumvention or downloading in violation of platform terms.
- Native mobile or desktop clients. The web app is a local browser app.

## 4. Personas and workflows

- **Researcher / student:** import lectures, search concepts, collect timestamped
  quotes, export a cited memo.
- **Journalist / analyst:** ingest interviews, compare statements, verify claims
  against the exact source moment.
- **Developer / operator:** run headlessly, script ingestion, keep a private
  corpus, inspect every prompt and artifact.

Primary workflow:

```text
add video -> probe & extract -> transcribe -> build Moments
          -> describe frames -> synthesize report -> ask/search -> cite evidence
```

## 5. Product principles

1. **Local-first, cloud-optional.** Default compute is local; a network call is
   always attributable to a configured provider and capability.
2. **Evidence-first UX.** Citations are part of the data model, not a rendering
   afterthought.
3. **Small, composable modules.** Each stage reads and writes typed artifacts so
   stages can be rerun, swapped, and tested in isolation.
4. **Progressive enhancement.** Core ingest and speech work with ffmpeg and a
   local ASR model; vision, cloud reasoning, and vector acceleration are optional.
5. **Boring dependencies.** Prefer the standard library and SQLite. Keep heavy ML
   dependencies behind optional extras.
6. **Inspectable failures.** Missing tools and models produce actionable hints,
   not silent downgrades.

## 6. Repository layout (current)

```text
Video-T-Research/
  .github/                 CI and issue/PR templates
  docs/
    ARCHITECTURE.md        Current component and data-flow reference
    PROVIDERS.md          Every provider, slot, model, and key
    PLAN.md               This document
    CREDITS.md            Design inspiration
  samples/
    sample.mp4            Deterministic 42-second fixture
  scripts/
    bundle_ui.py          Copy web/dist into the Python package
    make_fixture_video.py Generate the sample fixture
  src/video_t_research/
    cli/                  CLI commands and console progress
    pipeline/             Ingest, probe, audio, frames, scenes, STT, Moments, vision
    providers/            Protocols, adapters, presets, fake providers
    prompts/              Packaged prompts and JSON schemas
    server/               FastAPI app, routes, runner
    store/                SQLite catalog, FTS5/vector search, jobs, entities, chat
    utils/                ffmpeg, paths, text, timecode
    settings.py           Layered settings and user config
    hardware.py           Hardware detection and profile resolution
    doctor.py             Diagnostics and model pulling
    synthesis.py          Hierarchical report synthesis and validation
    qa.py                 Hybrid retrieval, citations, streamed answers
    keys.py               Keyring and owner-only fallback
    netguard.py           Offline guard and URL validation
  tests/
    unit/                 Offline unit tests
    integration/          Pipeline and API tests with fake providers
  web/
    src/                  React screens, components, API client, hash router
    e2e/                  Playwright smoke test
  data/                   Runtime data (git-ignored)
```

## 7. Architecture summary

### 7.1 Process shape

One Python package exposes:

- `vtr` / `Video-T-Research` for the CLI,
- a loopback FastAPI app for the API and bundled SPA,
- an SSE stream for job progress and chat tokens.

The web app is a static Vite build. Vite proxies `/api` in development; FastAPI
serves the bundled `webdist` package directory in production.

### 7.2 Pipeline

```text
ingest -> probe -> audio -> frames -> stt -> moments -> vision -> synthesize -> index -> done
```

Every stage:

- reads explicit input artifacts and writes one validated output artifact;
- records tool/model parameters in the artifact or job record;
- is idempotent: rerunning with valid inputs reuses the artifact;
- reports weighted progress and checks cancellation between items;
- can pause with `--until` and resume from the first missing artifact.

`probe` and `stt` use a content-hash cache. Ingest files are stored under
`data/uploads`, then copied into `data/jobs/<job_id>/source.*`. HTTP Range serving
keeps the browser video usable without loading the whole file.

### 7.3 Evidence and synthesis

- Transcript chunks overlap and merge on word timestamps; a hallucination guard
  removes repeated or low-confidence artifacts.
- Moments are 20–60 seconds, sentence-safe, and carry up to three deduplicated
  frames.
- Vision returns schema-validated descriptions, on-screen text, content type,
  entities, and numbers.
- Synthesis segments chapters by adjacent embedding similarity, maps each
  chapter with a context-aware chunker, validates every Moment reference, and
  merges deterministically.
- Charts are derived from the Script, not model prose.

### 7.4 Retrieval and QA

1. Normalize the question and load workspace memory.
2. Retrieve Moments with FTS5/BM25, vectors, and entity matches.
3. Fuse rankings with reciprocal-rank fusion.
4. Expand neighboring Moments for context.
5. Delimit transcripts as untrusted data and stream an answer.
6. Validate `[mm:ss]` and `m_XXXXXX` citations against real Moments.
7. Persist the turn and return only supported citations and frames.

If no reasoning model is available, QA and synthesis fall back to extractive
output with warnings rather than failing the whole job.

### 7.5 Storage

`<data_dir>/catalog.db` is a WAL-mode SQLite catalog with jobs, events, stage
cache, workspaces, chat turns, reports, moments, FTS5, embeddings, entities, and
entity mentions. Embeddings are float32 BLOBs; sqlite-vec cosine acceleration is
optional with a NumPy fallback. The job directory remains the durable evidence
store.

### 7.6 Providers

Four slots: `stt`, `vision`, `reasoning`, `embedding`. Defaults are
faster-whisper plus Ollama. Supported adapters include Ollama, OpenAI, Gemini,
NVIDIA NIM, DeepSeek, LM Studio, llama.cpp, vLLM, custom OpenAI-compatible
servers, and deterministic fakes. See [PROVIDERS.md](PROVIDERS.md).

## 8. Configuration

Priority: environment variables > user JSON config > defaults. `.env` is loaded
by pydantic-settings but remains git-ignored; `.env.example` documents the current
variables.

Key settings:

- `VTR_DATA_DIR` (default `./data`), `VTR_RUNS_DIR`, `VTR_CONFIG_FILE`.
- `VTR_OFFLINE` (default `true`), `VTR_PROFILE` (default `auto`).
- `VTR_HOST` / `VTR_PORT` (default `127.0.0.1:8765`).
- `VTR_STT__PROVIDER` / `VTR_STT__MODEL` and the same pattern for `VISION`,
  `REASONING`, and `EMBEDDING`.
- `VTR_ALLOW_PRIVATE_HOSTS` for URL-ingest allow-listing.
- Provider keys: `OPENAI_API_KEY`, `GEMINI_API_KEY`, `NVIDIA_API_KEY`,
  `DEEPSEEK_API_KEY`, plus optional local-server keys.

Keys are never stored in the config file. The key store checks environment first,
then the OS keyring, then a `keys.json` fallback created with owner-only
permissions.

## 9. Security and privacy

- Server binds to loopback by default.
- Every provider HTTP client uses the offline guard. In offline mode, non-loopback
  requests fail before transmission; loopback hosts remain usable.
- URL ingest accepts only `http(s)` URLs without credentials, resolves DNS, and
  blocks private/link-local/reserved addresses unless allow-listed.
- Downloaded media and model output are untrusted. yt-dlp is called with an
  argument list, output paths are contained in the job directory, and all
  structured output is schema-validated.
- API keys are redacted from logs and absent from artifacts, the catalog, and the
  UI.
- No telemetry, analytics, crash reporting, or update checks.
- Security headers include a strict CSP and denial of framing.

## 10. Testing and quality

- `ruff check` and `ruff format --check`.
- `mypy --strict` on `src/`.
- `pytest` offline by default; integration tests use fake providers and the
  synthetic fixture.
- `tsc --noEmit` and `vite build` for `web/`.
- Playwright full-flow smoke on desktop and mobile Chromium against the built SPA
  and a real local API with fake providers.
- `make build` builds the SPA, bundles it into the package, and produces a
  wheel/sdist containing the UI and sample.
- `make test` is the required gate before every commit.

## 11. Delivered milestones

| Milestone | Scope | Status |
| --- | --- | --- |
| M0 — Scaffold | Packaging, settings, lint/type/test, web shell, docs | Complete |
| M1 — Ingest and speech | Probe, audio, frames, scenes, faster-whisper, cache, SQLite | Complete |
| M2 — Evidence | Moments, vision JSON, entities, FTS5/vectors, hybrid search | Complete |
| M3 — Research | Hierarchical report, citation validation, QA, FastAPI, all screens | Complete |
| M4 — Polish | Playwright, bundled UI, provider docs, hardware doctor, packaging | Complete |
| M5 — Release | CLI export/run/serve, seven export formats, security audit, CI matrix, Docker, release docs | Complete |

## 12. Next (v0.2 candidates)

- Cloud STT and additional speech providers behind the same protocol.
- Speaker diarization and per-speaker evidence filters.
- Optional visual embedding search (scene/frame vectors) alongside text.
- Collections that span multiple videos and cross-video synthesis.
- Larger automated corpus tests and profiling for very long recordings.

## 13. Risks and open questions

- **ASR quality:** domain vocabulary and overlapping speech need glossaries and
  custom prompts. Word timestamps increase storage.
- **Visual cost:** frame descriptions are the expensive stage. Profile budgets and
  deduplication bound the cost; a future visual index must stay optional.
- **Citation hallucination:** never trust model timestamps. Validate against the
  Script and drop unsupported claims.
- **Long videos:** stream extraction, chunked audio, and bounded concurrency keep
  memory stable; very large files still need profiling on low-memory machines.
- **Codec portability:** ffmpeg is a system dependency. Discovery and doctor hints
  must remain platform-aware.
- **Model licensing:** do not bundle weights. Document defaults and let users
  choose alternatives.

## 14. Licensing and credits

Apache-2.0. Copyright 2026 Vansh Dhawan (Vecesta.co). See `LICENSE`, `NOTICE`,
and `docs/CREDITS.md`. The design is inspired by prior work in video
understanding and retrieval; no code is copied from reference projects.
