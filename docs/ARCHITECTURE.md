# Architecture

This is the current v0.1 architecture. Scope and milestones live in
[PLAN.md](PLAN.md); provider setup lives in [PROVIDERS.md](PROVIDERS.md).

## 1. Context

Video-T-Research is one Python package with three surfaces:

- a CLI for ingest, resumable pipeline runs, grounded questions, and serving,
- a loopback FastAPI server with an SSE job/chat stream,
- a static React app served by that server or by Vite in development.

Media, artifacts, indexes, chat, and reports stay under the configured data
directory. There is no hosted service, account system, or telemetry.

```text
+--------------------------- Python process ---------------------------+
|                                                                      |
|  vtr CLI                     FastAPI server                           |
|     |                              |                                  |
|     +--------------+---------------+                                  |
|                    v                                                  |
|              pipeline / jobs  --->  SQLite catalog                    |
|                    |                    |                             |
|         ffmpeg, STT, vision,      FTS5 + vectors + entities            |
|         reasoning, embeddings                                          |
|                    |                                                  |
|                    +----> data/jobs/<job_id>/ artifacts               |
+----------------------------------------------------------------------+
                              |
                       local browser UI
```

## 2. Pipeline stages

```text
ingest -> probe -> audio -> frames -> stt -> moments -> vision -> synthesize -> index -> done
```

| Stage | Main output | Notes |
| --- | --- | --- |
| `ingest` | `source.*`, content SHA-256 | Copies local uploads or runs yt-dlp for URLs |
| `probe` | `metadata.json` | ffprobe streams, duration, rotation, VFR |
| `audio` | `audio/` chunks + manifest | 16 kHz mono, silence boundaries, 2 s overlap |
| `frames` | `frames/`, `frames.json` | Scene detection, dHash dedup, profile frame budget |
| `stt` | `transcript.json` | Word timestamps, language, overlap merge, hallucination guard |
| `moments` | `script.json` | 20–60 s sentence-safe Moments with up to three frames |
| `vision` | updated `script.json` | Validated JSON descriptions, retries, per-Moment warnings |
| `synthesize` | `report.json` | Chapters, citations, entities, charts, mind map |
| `index` | catalog rows | FTS5, embeddings, entities, report copy |

A job can pause after any stage with `--until`; completed artifacts are validated
and skipped on resume. `probe` and `stt` also consult a content-hash cache in
SQLite, so re-uploading the same media does not repeat expensive work. Cancellation
is cooperative: the orchestrator sets a status, providers stop between items, and
completed artifacts remain on disk.

Long media is chunked before transcription and frame extraction. The stage
reporter maps local progress to a weighted global percentage, writes an event row
for SSE/console progress, and estimates an ETA when the provider does not supply
one.

## 3. Evidence model

`VideoScript` is the central artifact. It contains `Moment` records with a stable
ID, millisecond-accurate start/end times in seconds, transcript text, frame paths,
and optional `MomentVision` (description, on-screen text, content type, entities,
numbers).

`ResearchDoc` is the report. Chapters, quotes, claims, takeaways, timeline entries,
numbers, action items, open questions, and FAQ entries reference Moment IDs.
Synthesis validates every reference against the Script. A quote must also appear
word-for-word in the cited Moment transcript, ignoring case, punctuation, and
whitespace. Unsupported content is dropped rather than emitted as an unciteable
statement. `Answer` does the same for QA citations, and the API only returns
citations that resolve to a Moment.

## 4. Modules

| Package | Responsibility |
| --- | --- |
| `cli` | Argparse commands, console progress, exit codes |
| `settings` | Layered pydantic-settings, user config, key paths |
| `hardware` | CPU/RAM/GPU detection and profile resolution |
| `doctor` | Environment checks (ffmpeg, yt-dlp runtime, models, cookies) and model pull commands |
| `netguard` | Offline transport and URL/SSRF validation |
| `keys` | Keyring lookup with owner-only fallback |
| `providers` | Protocol adapters, presets, registry, deterministic fakes |
| `pipeline` | Resumable media/evidence stages and orchestrator |
| `store` | SQLite jobs/events/cache, FTS5, vectors, entities, chat |
| `synthesis` | Topic chapters, map-reduce report, validation, charts |
| `qa` | Hybrid retrieval, RRF, answer synthesis, citation validation |
| `export` | Markdown/HTML/JSON/Obsidian/SRT/VTT/PDF exporters |
| `server` | FastAPI app, routes, uploads, SSE, background runner |
| `utils` | ffmpeg discovery, paths, text, timecodes, yt-dlp runtime helpers |

Dependency direction is `cli`/`server` → `pipeline`/`qa`/`synthesis` → `store` →
`providers`/`utils`. Lower layers do not import upper layers.

## 5. Storage

One SQLite catalog at `<data_dir>/catalog.db`, WAL mode, short-lived connections.
The core tables are:

- `jobs` and `job_events` for state, progress, ETA, cancellation, and SSE replay.
- `stage_cache` keyed by content hash and stage.
- `workspaces`, `chat_turns`, and `reports` for conversation memory and reports.
- `moments`, `moments_fts`, and `embeddings` for lexical and vector retrieval.
- `entities` and `entity_mentions` for co-occurrence edges.

FTS5 is the primary lexical index. If the SQLite build lacks FTS5, search falls
back to a LIKE query. Embeddings are float32 BLOBs. `sqlite-vec` supplies
`vec_distance_cosine` when available; NumPy cosine similarity is the portable
fallback. A deterministic hashed local embedding provider keeps search usable
when no embedding model is configured.

Artifacts are written atomically. Job directories are self-contained: source,
metadata, audio chunks, scene list, frames/manifest, transcript, Script, and
report. Deleting a job removes both its catalog rows and its job directory.

## 6. Synthesis and QA

Synthesis is hierarchical:

1. Embed Moments (or use lexical similarity) and choose topic boundaries from
   adjacent similarity drops, with a time-based fallback.
2. Map each chapter independently with a context-window-aware chunker.
3. Merge chapter dedupes deterministically, validates Moment references, and
   builds the executive layer.
4. If a reasoning provider is unavailable, produce an extractive report from
   transcript and vision evidence with warnings instead of failing the job.
5. Derive chart data from the Script, never from model prose.

QA fuses three rankings with reciprocal-rank fusion: FTS5/BM25, vector cosine,
and entity-name matches. It expands neighboring Moments for context, constructs
a prompt with explicit untrusted-transcript delimiters, streams tokens over SSE,
and validates `[mm:ss]` / `m_XXXXXX` citations before sending the final citation
list. Insufficient evidence produces a refusal rather than an invented answer.

## 7. Providers

Four slots select independently: `stt`, `vision`, `reasoning`, `embedding`.
Protocols are `STTProvider`, `VisionProvider`, `LLMProvider`, and
`EmbeddingProvider`. `auto` resolves to faster-whisper plus Ollama models from the
active profile; `VTR_FAKE_PROVIDERS=1` overrides every slot with deterministic
fakes.

All HTTP adapters use the same guarded transport and error mapping. Structured
output is schema-first where supported, with JSON repair and prompt fallback where
not. Speech is faster-whisper only. See [PROVIDERS.md](PROVIDERS.md).

## 8. API

The server binds to `127.0.0.1` by default. Routes are grouped as follows:

```text
GET    /api/health, /api/hardware, /api/doctor
GET    /api/settings                  PUT /api/settings
GET    /api/settings/keys             POST/DELETE keys
POST   /api/providers/test
POST   /api/uploads                   PATCH /api/uploads/{id}
POST   /api/uploads/{id}/complete
POST   /api/jobs/url                  GET  /api/jobs
GET    /api/jobs/{id}                 DELETE /api/jobs/{id}
POST   /api/jobs/{id}/cancel|resume
GET    /api/jobs/{id}/events          (SSE)
GET    /api/jobs/{id}/script|report|transcript|metadata|frames|entities
GET    /api/jobs/{id}/frames/{path}
GET    /api/jobs/{id}/video           (HTTP Range)
GET    /api/search
POST   /api/jobs/{id}/ask             POST /api/jobs/{id}/chat (SSE)
GET    /api/jobs/{id}/history
GET/POST /api/workspaces              GET /api/workspaces/{id}/history
```

CORS is limited to loopback origins, and a request-level `Origin` check rejects
foreign browser origins before routing. Interactive API docs and the OpenAPI
endpoint are disabled. Security headers include a strict CSP, frame denial, MIME
sniffing protection, and a no-referrer policy. The SPA is served from the bundled
`webdist` package directory, or `web/dist` in a source checkout.

## 9. Exports

`export.py` consumes only the validated `ResearchDoc` and `VideoScript`. Each
exporter is pure with respect to the catalog:

- Markdown writes `report.md` and copies evidence frames into `images/`.
- HTML writes one file with inline CSS/JS, data-URI thumbnails, escaped report
  text, script-safe JSON, and click-to-seek buttons against a relative video path.
- JSON writes both models verbatim.
- Obsidian writes one note per chapter plus entity notes and wikilinks.
- SRT/VTT render Moment boundaries; PDF uses the optional `fpdf2` extra.

Evidence paths resolve under the job directory. Absolute paths are rejected when
no job root is supplied, filenames are sanitised, and remote/data references are
never copied.

## 10. UI

Development commands:

- build: `npm --prefix web run build`
- typecheck: `npm --prefix web run lint`
- browser smoke: `npm --prefix web run test:e2e`
- quality gate: `cd web && npx playwright test quality.spec.ts --project=chromium`
- bundle into the Python package: `uv run python scripts/bundle_ui.py`

The app uses a small hash router (`#/`, `#/processing/:id`, `#/workspace/:id`,
`#/library`, `#/settings`) so no server rewrite is required. Theme tokens are
CSS-variable-backed Tailwind colors with paired dark/light values. Recharts only
renders `report.chart_data`; Markmap renders the report's Markdown mind map.
Playwright runs against the built app and a real local API using fake providers,
an isolated `.e2e-data` folder, and desktop plus mobile Chromium profiles.

The evidence list paginates 25 Moments at a time, uses `content-visibility: auto`
for off-screen cards, and lazy-loads frames. Timeline and card components are
memoized so a three-hour, 2,000-Moment script stays responsive. See
[UX.md](UX.md) for the measured budget.

## 11. Security invariants

- Loopback binding by default; non-loopback requires an explicit flag/config.
- Offline mode rejects every non-loopback provider request before transmission.
- URL ingest accepts only `http(s)` without credentials and blocks special-use
  destinations (including shared address space) unless allow-listed. Direct
  downloads connect to the checked IP, so a second DNS answer cannot rebind the
  socket. yt-dlp runs with a scrubbed environment; browser cookies are an opt-in
  selector, never copied or logged.
- Requests whose `Origin` is not a loopback origin are rejected before routing.
- Keys are never logged, stored in artifacts, or returned unmasked. The fallback
  key file is owner-only on POSIX and gets an explicit ACL on Windows.
- Downloader and model output are untrusted: argument lists, path containment,
  escaped prompt delimiters, Pydantic validation, and citation checks apply.
- Uploads are size-capped and swept when abandoned; direct downloads and yt-dlp
  share a configurable byte cap; exports reject evidence paths outside the job
  root.
- No telemetry or background update traffic.

## 12. Quality gates

- `ruff check` and `ruff format --check`.
- `mypy --strict` on `src/`.
- `pytest` offline by default, with deterministic fake providers, five
  random-order runs, Hypothesis properties, and failure injection.
- Coverage gate of 80% on `pipeline`, `providers`, `store`, `export`,
  `synthesis`, and `qa`.
- CI matrix: Ubuntu/macOS/Windows × Python 3.11/3.12, lint/type/coverage on one
  job, a web build, a synthetic quality gate, a mutation job, and a
  dependency-licence artifact.
- `tsc --noEmit` and `vite build`.
- Playwright smoke plus a quality gate for network isolation, axe WCAG 2.2 AA,
  responsive/theme screenshots, edge states, keyboard flow, and a 2,000-Moment
  performance budget.
- `make build` produces a wheel/sdist containing the bundled UI and sample.
