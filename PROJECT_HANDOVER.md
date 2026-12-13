# Project Handover: Video-T-Research

**Investigation date:** 2026-12-09 (workspace client date)  
**Inspected revision:** `0345627` (`v0.1.0`, branch `main`) plus the current working-tree edits  
**Scope:** Read-only source, configuration, documentation, tests inventory, Git state, and prior verification records. No tests or runtime jobs were executed during this investigation.

## 1. Executive Summary

Video-T-Research is a local-first Python video research application. It ingests video, extracts and transcribes audio, samples and describes frames, organizes evidence into timestamped Moments, synthesizes a cited report, and supports search and grounded Q&A. It has a CLI, loopback FastAPI service, and a React single-page application. Its differentiator is a source-grounding model: report claims and answers must cite Moments, and quotes are checked against transcript text.

The repository contains a broad, mature v0.1.0 implementation: resumable staged processing, SQLite storage/search, multiple model adapters, exports, settings, a local web workspace, packaging, Docker, CI/release workflows, and extensive unit/integration/browser/evaluation assets. The docs record substantial prior verification (including 349 Python tests, static checks, Playwright, synthetic quality and Docker checks); those are historical claims from the project’s own records, not rerun here. Real-model quality, real-world evaluation coverage, a full real two-hour run, and actual hosted CI/release execution remain unproven.

**Critical provenance caveat:** `git status` showed 20 modified tracked files spanning CI/release workflows, changelog, Docker, README, release/roadmap/testing docs, dependencies/lockfile, smoke script, doctor/export/pipeline code, and tests. This report describes the working tree as inspected, which may differ materially from the tagged commit. The edits were neither attributed nor reverted. Re-review and commit-state verification are necessary before treating the handover as a description of the release tag.

## 2. Project Identity and Purpose

- **Name:** Video-T-Research (Python distribution `video-t-research`; CLI aliases `vtr`, `video-t-research`, `Video-T-Research`).
- **Purpose:** Turn lectures, interviews, talks, tutorials, and screen recordings into searchable, timestamped research evidence and reports.
- **Users:** Individual researchers, students, analysts, and people reviewing long-form video; the CLI/server are explicitly single-user.
- **Product type/target:** Local desktop-style web workspace served from a Python process, command-line tool, and Python package. Python 3.11+; the browser UI is React/TypeScript. Docker deployment is provided.
- **Privacy posture:** Local storage and local model defaults; cloud model adapters are optional and require explicit configuration. No account or telemetry is described. URL ingest and cloud calls are subject to configured network policy.
- **Intended flow:** Select/upload a local video or provide a URL; monitor staged processing; inspect a report, transcript, Moments, frames and citations; search or ask questions; export results.

Evidence: README, `pyproject.toml`, `src/video_t_research/cli/main.py`, `server/`, and `web/src/screens/`.

## 3. Intended Final Product

The intended v0.1 product is a usable local workspace rather than a hosted service. It aims to make video claims auditable: a report has chapters and structured findings tied to Moments, Q&A returns citations and source frames, and users can inspect evidence at timestamps. The README documents local provider defaults, profiles for different hardware budgets, offline operation, local UI, and portable report/subtitle exports. The roadmap explicitly leaves multi-user hosting, sync, telemetry, diarization, and cross-video collections outside the initial scope.

## 4. Technology Stack

| Area | Technology and actual use |
|---|---|
| Runtime/language | Python >=3.11 implements CLI, pipeline, API, persistence, providers, synthesis, QA and exports. TypeScript/TSX implements the browser UI. |
| API/UI | FastAPI + Uvicorn serve API and packaged SPA; React 18, Vite, TypeScript and Tailwind build the UI. Hash-based routing is used. |
| Persistence | SQLite catalog, WAL mode, FTS5 lexical search, optional `sqlite-vec`, and NumPy fallback. Artifacts are filesystem files under data/job directories. |
| Models | faster-whisper speech transcription (optional `stt` extra); Ollama default for vision, reasoning and embeddings; adapters for Gemini, OpenAI-compatible services, NVIDIA, DeepSeek and local OpenAI-compatible servers. Deterministic fakes support offline tests. |
| Media | ffmpeg/ffprobe subprocesses; yt-dlp plus yt-dlp-ejs/runtime for URL extraction; Pillow for frame/image work. |
| Validation/config/secrets | Pydantic models/settings, YAML profiles, OS keyring with protected local fallback, guarded HTTP transport. |
| Exports | Markdown, self-contained HTML, JSON, Obsidian vault, SRT, VTT and optional PDF (`fpdf2`). |
| Web data visuals | Recharts, D3, Markmap. Browser tests use Playwright and axe. |
| Packaging/build | uv + hatchling for Python; npm for web; Make targets; multi-stage Docker build. |
| Quality tools | pytest, pytest-cov, Hypothesis, pytest-randomly, timeout, Ruff, mypy, mutmut; Playwright. GitHub Actions workflows exist but have not run against a remote per release docs. |

Listed dependencies are not all necessarily active in every install; optional extras include `stt`, `vectors`, `gpu`, and `pdf`.

## 5. Repository Structure

```text
.
├── src/video_t_research/
│   ├── cli/                 CLI argument parsing and commands
│   ├── pipeline/            ingest, probe, audio, frames, scenes, STT, Moments, vision, orchestration
│   ├── providers/           provider protocols, adapters, presets, registry, fakes
│   ├── server/              FastAPI app/routes and background job runner
│   ├── store/               SQLite jobs, events, stage cache, search/index, entities and chat
│   ├── prompts/             prompts and JSON schemas
│   ├── utils/               media, path, text and time helpers
│   ├── models.py            central evidence/report models
│   ├── synthesis.py         report generation and validation
│   ├── qa.py                retrieval and cited answers
│   ├── export.py            report/subtitle export
│   ├── settings.py          runtime settings
│   ├── doctor.py, hardware.py, netguard.py, keys.py
│   └── webdist/             generated/bundled UI when built (presence should be checked per checkout)
├── web/                     React/Vite app, browser e2e tests and demo script
├── tests/unit, integration, golden/  Python tests and expected output fixtures
├── eval/                    synthetic fixture generator, cases, ground truth and recorded results
├── docs/                    architecture, quality, UX, security, release, provider and roadmap evidence
├── scripts/                 build/bundle, smoke, soak, licence and fixture tools
├── samples/                 sample video fixture
├── data/, runs/             runtime data and output locations
├── .github/workflows/       CI and release definitions
├── Dockerfile, docker-compose.yml
├── pyproject.toml, uv.lock, Makefile
└── README.md, CHANGELOG.md, SECURITY.md, CONTRIBUTING.md
```

Generated/cache directories observed include `.venv`, `dist`, `.coverage`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.hypothesis`, `.e2e-data`, runtime data and runs. They were excluded from the source tree summary. `rg --files -g AGENTS.md` found no repository `AGENTS.md` in the initial inventory command.

## 6. System Architecture

```mermaid
flowchart LR
  User --> CLI
  User --> Browser
  Browser -->|HTTP / SSE, loopback| API[FastAPI]
  CLI --> Orchestrator
  API --> Runner[Job runner]
  Runner --> Orchestrator
  Orchestrator --> Media[ffmpeg / ffprobe / yt-dlp]
  Orchestrator --> STT[Speech provider]
  Orchestrator --> Vision[Vision provider]
  Orchestrator --> LLM[Reasoning / embedding providers]
  Orchestrator --> Files[Job artifact directory]
  API --> SQLite[(SQLite catalog)]
  Orchestrator --> SQLite
  SQLite --> Search[FTS5 / optional vectors / entities]
  Search --> QA[Grounded retrieval and Q&A]
  QA --> API
  Orchestrator --> Synthesis[Validated ResearchDoc]
  Synthesis --> Export[Markdown / HTML / JSON / Obsidian / SRT / VTT / PDF]
```

Pipeline stages documented and visible in code: ingest → probe → audio → frames → STT → Moments → vision → synthesis → index → done. Stage outputs are persisted as artifacts, and jobs can pause/resume; content-hash caching applies to selected stages. SQLite contains job state/progress/events, cache, workspaces/chat/reports and indexed Moments/entities/embeddings. The UI polls APIs and consumes SSE for job/chat streaming. API route groupings and security invariants are detailed in `docs/ARCHITECTURE.md`.

## 7. Feature Inventory

| Feature | Status | Evidence / limitation |
|---|---|---|
| Local file upload and processing pipeline | Implemented; documented as verified | Upload endpoints, staged pipeline, sample fixture and integration tests. Current run not repeated. |
| URL ingest | Implemented with external runtime dependencies | yt-dlp/direct URL pipeline and helper checks. Site behavior is inherently changeable; current live behavior not independently verified. |
| Transcription and timestamped evidence | Implemented | faster-whisper adapter, chunk handling, transcript and Moments models. Accuracy on real content is unmeasured in current release evidence. |
| Visual frame description and OCR-like on-screen text | Implemented | Frame selection and provider-based JSON vision. Quality depends on model; live provider not called in this investigation. |
| Validated report synthesis | Implemented | Map/reduce prompts, schemas and validation; unsupported citations are filtered per design. |
| Search and cited Q&A | Implemented | FTS5, optional vectors/entity retrieval, RRF and streamed answers with citation validation. |
| Job lifecycle, progress, cancellation/resume | Implemented | SQLite-backed state/events and runner/orchestrator. Full crash behavior is supported by tests per docs. |
| Web workspace/library/settings | Implemented | Five screens and API client; screenshots and Playwright suite are committed. |
| Export formats | Implemented | Export module and golden tests; PDF requires optional dependency. |
| Provider switching | Implemented in adapters/config; live integrations unverified | Tests cover adapters; real calls/cloud costs absent in recorded evidence. Speech is local-only. |
| Docker packaging | Implemented; prior local verification documented | Compose, non-root image, healthcheck; public registry workflow has not executed. |
| Cross-video collections, diarization, visual embeddings, export plugin hook, signed desktop app | Planned | Explicit roadmap items, not current functionality. |
| Two-hour real workload and real-world quality benchmark | Unknown/unverified | Explicitly not run in release/benchmark records. |

## 8. Backend Analysis

`cli/main.py` is the command entry point. It exposes run, serve, doctor, export, ask, jobs and upload maintenance commands (exact flags are documented in README/help source). `pipeline/orchestrator.py` coordinates discrete processing stages and progress; modules implement URL/upload ingest, probe, audio chunking, scene/frame extraction, transcription, Moment formation, vision and embedding. `synthesis.py` builds validated report models; `qa.py` retrieves and validates grounded answers. `server/routes.py` exposes settings/provider checks, uploads, jobs, artifacts, search, chat/history, workspaces and streaming. `server/runner.py` runs jobs in background with bounded stage concurrency.

## 9. Frontend Analysis

`web/src` contains Home, Processing, Workspace, Library and Settings screens, a small router, shared app state/API client, report/evidence/ask/mind-map/chart components and styles. Vite builds a static bundle that can be served by FastAPI or run in development. The UI relies on server APIs; the API can still run without the built SPA in a source checkout. Project docs report a large single main chunk and identify code splitting and true list virtualization as future improvements.

## 10. Database and Data Flow

No external database server is present. The catalog is SQLite at the configured data directory; media and detailed stage artifacts live under per-job filesystem directories. Tables documented include jobs/events, stage cache, workspaces/chat turns/reports, Moments/FTS, embeddings, entities and mentions. Data moves from source video through extracted audio/frames and transcript/script artifacts, into report/index records, then retrieval/Q&A and exports. Validation is based on Pydantic schemas and explicit citation checks. Artifacts are described as atomically written; deletion removes catalog rows and job files.

## 11. API and External Integrations

The API is local FastAPI, normally bound to `127.0.0.1:8765`, with loopback CORS/origin controls, SSE, upload endpoints, job endpoints, search and workspace/chat APIs. External integrations: ffmpeg/ffprobe, yt-dlp, optional Ollama, faster-whisper models, Gemini/OpenAI-compatible/NVIDIA/DeepSeek endpoints, optional keyring, and optional sqlite-vec. Cloud access requires explicit configuration; offline policy blocks non-loopback provider traffic. The server is single-user and unauthenticated; documentation says not to expose it to a network.

## 12. Security Findings

Preliminary source/document review only; not a new penetration test or dependency scan. The project records prior security work: SSRF/IP checks and DNS pinning, offline transport guard, origin checks, disabled external Swagger assets, upload/download bounds, path containment, scrubbed downloader environment, escaped prompt delimiters, HTML/script-context escaping, log redaction, key storage protections, and non-root Docker. Existing scan outputs are committed under `docs/audit/`.

| Severity | Finding / risk |
|---|---|
| Medium (documented) | No API authentication; local malicious web content/processes may interact with a loopback service. Roadmap calls for optional per-install token. |
| Medium (documented) | No route rate limiting or bounded job queue depth; local resource exhaustion remains possible. |
| Low/Medium (documented) | Prompt budgets are character-based, not token-aware; oversized content may waste model context/cost. |
| Informational | Windows fallback provider-key file is plain text protected by ACL if keyring unavailable. |
| Informational | This is an unauthenticated single-user local app; bind only to loopback unless protected by a trusted authenticated proxy. |

No secret values are reproduced. No obvious credential contents were included in this report. Current modified security-adjacent files mean committed scan reports may not describe the current working tree exactly.

## 13. Testing and Execution Status

- **This investigation:** No commands that execute the application or tests were run. No installation or environment changes were made.
- **Historical repository evidence:** `docs/STATUS.md`, `docs/TESTING.md`, and `docs/RELEASE_READINESS.md` record successful Python tests, lint/format/mypy, web build and Playwright, synthetic evaluation, Docker and security scans. Counts differ by document/revision (e.g. 346 vs 349 passed), so use the after-state and commit-specific records rather than combining numbers.
- **Not demonstrated per project docs:** Real local/cloud model quality, real-video ground-truth scores, full two-hour real-model soak, GitHub CI matrix, tag release workflow. Some docs are modified in the present working tree, so their exact current values should be reviewed against Git diff.
- **Environment:** `.venv`, Python caches, `dist`, Node lockfile and coverage artifact exist, but existence does not prove dependencies are complete or that the present tree builds.
- **Safe next verification:** First establish the intended working-tree changes and snapshot/diff; then run the project’s documented non-destructive checks in an isolated output location if authorized. Avoid `make clean`, `format`, build/bundle commands, or test/eval commands that write into the checkout unless their outputs are redirected/isolated.

## 14. Existing Problems and Technical Debt

1. Release evidence has unavoidable scope gaps: real providers, representative evaluation set, full-duration run and actual CI/release pipeline.
2. API has no authentication; queue depth and request rate are not bounded.
3. Provider quality, speed, and hardware profiles are partly model-selection guidance rather than measured performance.
4. UI bundle is large and evidence rendering is paginated/content-visibility based rather than full windowed virtualization.
5. Large modules identified by roadmap: routes, synthesis, export, index, orchestrator.
6. No dead-code scan; mutation score has surviving mutants and many synthesis mutants not covered by selected test set, according to roadmap.
7. Speech adapter is local-only; no diarization.
8. URL ingestion depends on a moving upstream tool/runtime and site behavior.
9. Current checkout has 20 modified tracked files and no attribution/change summary in this investigation; release claims are therefore not safely attributable to HEAD/tag alone.

## 15. Original Development Direction

Git history shows a sustained hardening/release-readiness effort: security fixes, testing evidence, artifact packaging, Docker, status documentation, and release workflow preparation. HEAD is tagged `v0.1.0` with commit subject “docs: record the fresh-clone acceptance run.” The README and plan frame the product as local-first, evidence-first, with deterministic fakes for reproducible development and real providers for actual use. This indicates the immediate development direction was to make a local v0.1 code drop reproducible and auditable; public release readiness was explicitly contingent on missing real-world evidence and an available remote/CI environment.

## 16. Incomplete Features

- Before public 1.0: run real-model benchmarks, build real evaluation corpus/ground truth, score representative videos, perform two-hour real workload, obtain CI runs on supported OS/Python matrix, exercise tag release workflow.
- Product roadmap: cloud speech, speaker diarization, cross-video collections/reports, visual embedding search, export plugin API, signed desktop wrapper.
- Hardening roadmap: API token, request/queue limits, token-aware prompt budgets, hostile local server download/redirect tests.
- Engineering roadmap: split large modules, code-split frontend, dead-code scan, true long-list virtualization, frame dedup tuning, extend mutation-test coverage.

## 17. Completion Gap Analysis

| Component | Current status | Missing work | Priority | Dependencies |
|---|---|---|---|---|
| Working-tree provenance | 20 modified tracked files | Review and classify every diff; decide whether edits are intended; refresh evidence against that state | P0 | Maintainer context/Git diff |
| Real-model quality | Implemented pipeline, unmeasured quality | Run documented real smoke on capable machine; record model, hardware, latency, errors | P0 for quality claims | Ollama/models or cloud credentials, test video |
| Real evaluation corpus | Synthetic evaluation exists | Create representative labeled videos and score citations/coverage/vision | P1 | Rights-cleared videos and ground truth |
| Cross-platform CI | Workflow defined, no remote execution evidenced | Connect intended remote and inspect all matrix/workflow results | P1 for public release | Repository remote and CI access |
| Long-duration reliability | Short soak/UI mock documented | Two-hour real pipeline and memory/resource report | P1 | Source video, real models, capable hardware |
| Release workflow | Configured but unexecuted publicly | Dry run then verify artifacts, image, provenance, publishing config | P1 | Remote, credentials/settings, accepted release plan |
| API resource/security controls | Local-only without auth/rate/queue cap | Decide threat model; add optional token and bounded admission/rate controls | P2 | Product decision |
| Model/context efficiency | Character bounds | Token-aware budgets and cost/context tests | P2 | Provider tokenizer/model strategy |
| Frontend scale/performance | Works per historical tests; large chunk/pagination | Code splitting and windowed list as needed | P2 | Bundle/perf targets |
| Product expansion | Explicitly planned | Prioritize based on user needs | P3 | Human product decision |

## 18. Recommended Development Roadmap

1. Reconcile the dirty checkout: inspect `git diff --stat` and each patch, identify owner/intent, and ensure release-tag claims map to an exact commit.
2. Once the intended tree is fixed, run local deterministic gates and rebuild artifacts in a separate worktree/output environment; update stale documentation with exact results.
3. Run real-model smoke and record hardware/model/version, wall time, peak memory and report quality; do not convert synthetic results into real-quality claims.
4. Add rights-cleared representative evaluation clips and ground truth; report per-case failures and metrics.
5. Execute real two-hour workload and actual CI matrix; then exercise release workflow on the configured remote.
6. Address API authentication and queue/rate limits before any network-exposed deployment.
7. Prioritize product roadmap only after those release and safety gaps are measured.

## 19. Dependencies and Blockers

- Real-model work needs Ollama and model weights or configured cloud credentials; these were not demonstrated by current release records.
- Evaluation requires videos the project owner may process and human-labeled ground truth.
- Cross-platform CI and release automation require a repository remote and configured platform credentials/settings. Release docs say no remote was configured at the time recorded.
- URL ingest requires current yt-dlp, yt-dlp-ejs and supported JavaScript runtime; source docs describe doctor checks and fixes.
- Local actual media processing requires ffmpeg/ffprobe; faster-whisper is an optional install extra.
- Product expansion requires prioritization decisions; avoid treating roadmap items as committed acceptance criteria.

## 20. Human Decisions Required

1. What are the 20 uncommitted edits for, and should the handover represent them or the tagged `v0.1.0` baseline?
2. Is the objective a private local code release, a public v0.1 launch, or a quality-backed 1.0? The readiness bar differs.
3. Which real providers/hardware are supported targets, and what quality/latency thresholds define success?
4. Which evaluation videos can legally be retained and processed, and who will label ground truth?
5. Should any deployment beyond loopback be supported? If yes, what authentication model is required?
6. Which roadmap items are product commitments versus ideas?

## Project Manager Handover Summary

**PROJECT NAME:** Video-T-Research (distribution: `video-t-research`; command: `vtr`)  
**ONE-LINE DESCRIPTION:** A local-first workspace that turns video into searchable, timestamped evidence and cited research reports.  
**WHAT THE SOFTWARE DOES:** Ingests local video or URLs, extracts and transcribes media, builds timestamped Moments with visual context, creates reports, indexes evidence for search/Q&A and exports results.  
**WHO IT IS FOR:** Individual researchers, students and analysts working with long-form video.  
**CURRENT DEVELOPMENT STATUS:** Broad v0.1.0 implementation; historical local gates documented as passing, but this checkout is dirty and real-world/provider/CI/release evidence remains incomplete.  
**WHAT ALREADY WORKS:** Pipeline architecture, CLI/API/UI, local/fake provider paths, SQLite search/catalog, cited synthesis and Q&A, exports, settings, packaging and Docker are implemented; historical docs show extensive deterministic verification.  
**WHAT IS INCOMPLETE:** Real model/video quality evidence, full-duration soak, actual cross-platform CI/release execution, plus roadmap product features.  
**BIGGEST TECHNICAL PROBLEMS:** Unreviewed dirty working tree, no API auth/rate or queue limits, unmeasured real-model quality, unverified hosted CI/release.  
**MOST IMPORTANT MISSING FEATURES:** First close evidence gaps; then auth/queue controls, broader eval corpus; later diarization, cross-video research, visual search and desktop signing if prioritized.  
**TECHNOLOGY STACK:** Python 3.11+, FastAPI/Uvicorn, SQLite/FTS5, React/TypeScript/Vite/Tailwind, ffmpeg, yt-dlp, faster-whisper, Ollama and optional provider adapters, uv/npm, pytest/Playwright, Docker/GitHub Actions.  
**HOW TO RUN THE PROJECT:** Per README: install Python 3.11+, uv, ffmpeg/ffprobe; `uv sync --all-groups`; set `VTR_FAKE_PROVIDERS=1`; run `uv run vtr run samples/sample.mp4 --out exports/demo`. To serve UI from source: build with `npm --prefix web ci` and `npm --prefix web run build`, then `uv run vtr serve`. Not executed in this investigation.  
**FIRST FIVE DEVELOPMENT PRIORITIES:** (1) reconcile 20 working-tree edits; (2) rerun isolated deterministic gates; (3) real-model smoke; (4) representative labeled evaluations; (5) two-hour workload and actual CI/release.  
**ESTIMATED COMPLEXITY:** High (core product exists; remaining validation and release engineering are moderate/high, roadmap expansion is substantial).  
**CRITICAL UNKNOWNS:** Intended current diff, real provider quality/performance, representative accuracy, long-run resource profile, CI/release outcome, future security/deployment scope.  
**RECOMMENDED NEXT ACTION:** Review and attribute the current diff before any implementation or release decision.
# Phase 4M current acceptance update (2026-12-12)

Current local baseline: 350 passed, 0 failed, 0 skipped in the Phase 4L full Python run; key tests 10/10; mypy passed for 53 files via `python -m mypy`; frontend TypeScript/Vite production build passed. Browser acceptance is unverified: Phase 4C–4K produced no successful current-tree run, and Phase 4L did not run browsers. Workspace and MindMap have implementation and test coverage, but browser runtime behavior is not confirmed. The MindMap chunk still emits Vite's large-chunk warning. Whole-repository Ruff was obstructed by `artifacts/phase4i/tcp_owner.py`; scoped maintained-code Ruff checks passed in Phase 4M. No fresh comprehensive security audit or end-to-end GitHub CI/release execution is available. The release workflow targets `linux/amd64`; there is no native ARM64 release claim. Fake-provider tests do not establish real-model accuracy/performance. Treat prior live URL results only in their recorded date/context. Assessment: **READY WITH DOCUMENTED LIMITATIONS — LOCAL v0.1.0**.

