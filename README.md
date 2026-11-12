# Video-T-Research

**Local-first, evidence-first research for video.**

Video-T-Research turns lectures, interviews, screen recordings, and talks into a
searchable evidence base. It extracts audio and frames, transcribes speech,
builds timestamped Moments, describes what is on screen, and produces a cited
research report. Ask a question and every answer points back to the exact video
moment and frame that support it.

Media, transcripts, frames, indexes, and reports stay on your machine. Cloud
models are optional per task, never the default. There is no telemetry.

Built by [Vansh Dhawan](https://vecesta.co) / [Vecesta.co](https://vecesta.co).

## What works today

- **Ingest:** local uploads, streaming/resumable upload API, and public
  `http(s)` URLs through yt-dlp. ffprobe metadata, 16 kHz mono audio, silence-aware
  chunks, scene detection, dHash frame deduplication, and profile-aware frame
  budgets.
- **Evidence:** faster-whisper word timestamps with overlap merging and a
  hallucination guard; 20–60 second Moments that never split sentences; up to
  three frames per Moment.
- **Vision:** Ollama, Gemini, OpenAI-compatible, or deterministic fake providers
  describe frames and read on-screen text into validated JSON.
- **Research:** hierarchical map-reduce synthesis, embedding-based chapters,
  validated quotes and claims, a full `ResearchDoc`, charts, glossary, timeline,
  FAQ, and Markmap mind map.
- **Search and Q&A:** SQLite FTS5 plus optional sqlite-vec vectors, entity
  co-occurrence, reciprocal-rank fusion, and streamed answers with validated
  `[mm:ss]` citations and source frames.
- **Jobs:** resumable and cancellable stage machine, content-hash cache, SSE
  progress and ETA, bounded concurrency, and per-workspace conversation memory.
- **Interfaces:** CLI, FastAPI server on loopback, and a dark-first responsive
  React workspace with Home, Processing, Workspace, Library, and Settings.
- **Bundled app:** `make build` builds the Vite app, copies it into the Python
  package, and produces a wheel/sdist that serves the UI with `vtr serve`.

## Requirements

- Python **3.11+**
- [uv](https://docs.astral.sh/uv/) for Python dependencies
- Node.js **20+** and npm for the web app
- ffmpeg and ffprobe on `PATH`, or discoverable in a standard Windows install
- Ollama for the default local models
- GNU Make is optional; every target has a direct command equivalent

The speech extra is optional but required for real transcription:

```bash
uv sync --all-groups
uv sync --extra stt        # faster-whisper
# uv sync --extra vectors  # optional sqlite-vec acceleration
# uv sync --extra gpu      # optional NVIDIA memory detection
npm --prefix web install
```

## Quickstart

```bash
uv run vtr doctor
uv run vtr models pull --profile standard
uv run vtr serve
```

`doctor` checks ffmpeg, ffprobe, yt-dlp, Ollama, installed models, GPU memory, and
the recommended hardware profile. It still produces useful output when Ollama is
missing. `models pull` runs the exact `ollama pull` commands for the chosen
profile. `serve` binds to `127.0.0.1:8765` and opens the local web app.

Try the included 42-second synthetic fixture without a model server:

```bash
# Deterministic providers for a smoke run (no network, no model downloads).
VTR_FAKE_PROVIDERS=1 uv run vtr run samples/sample.mp4

VTR_FAKE_PROVIDERS=1 uv run vtr list
VTR_FAKE_PROVIDERS=1 uv run vtr ask <job_id> "What did revenue do?"
```

On PowerShell:

```powershell
$env:VTR_FAKE_PROVIDERS = "1"
uv run vtr run samples/sample.mp4
```

## CLI

| Command | Purpose |
| --- | --- |
| `vtr doctor [--json] [--profile PROFILE]` | Check tools, hardware, Ollama, models, and pull commands |
| `vtr models pull [--profile PROFILE]` | Pull the profile's Ollama models |
| `vtr ingest <file>` | Ingest, probe, extract audio, and sample frames |
| `vtr run <file-or-job> [--until STAGE]` | Run or resume the full pipeline |
| `vtr ask <job_id> "question" [--stream] [--workspace ID]` | Grounded answer with citations |
| `vtr list [--status STATUS]` | Recent jobs |
| `vtr show <job_id>` | Job metadata and artifacts |
| `vtr cancel <job_id>` | Request cancellation; keep completed artifacts |
| `vtr serve [--host HOST] [--port PORT] [--no-open]` | Local web app and API |

Stages run in this order:

```text
ingest -> probe -> audio -> frames -> stt -> moments -> vision -> synthesize -> index -> done
```

`--until moments` pauses after the Script is written; the same job ID resumes
from the first missing artifact. A content hash lets repeated uploads reuse
transcription and probe results.

## Web app

```bash
uv run vtr serve
# http://127.0.0.1:8765
```

- **Home:** upload or URL submission, profile choice, recent research.
- **Processing:** live stage progress, ETA, warnings, cancel/resume, and logs.
- **Workspace:** report, evidence search, Moment frames, streamed chat, and mind
  map.
- **Library:** search, status filters, grid/list views, resume, and delete.
- **Settings:** model slots, provider tests, API keys, local data paths, hardware,
  and theme.

The SPA uses a small hash router, so the bundled app works from FastAPI without a
server-side rewrite rule. The UI is keyboard navigable, supports a dark/light
toggle, uses bundled Inter and JetBrains Mono fonts, and respects reduced motion.

For UI development:

```bash
npm --prefix web run dev
# Vite proxies /api to the local server on 127.0.0.1:8765
```

## Configuration

Settings layer as **defaults < user config file < environment variables**. The
user config file lives in the platform config directory; `VTR_CONFIG_FILE`
overrides it. The default data directory is `./data`; `VTR_DATA_DIR` overrides it.

The main defaults are local-first:

```text
offline   = true
profile   = auto
data_dir  = ./data
slots     = auto
```

Set a provider or model per slot:

```bash
VTR_STT__PROVIDER=auto
VTR_VISION__PROVIDER=ollama
VTR_VISION__MODEL=qwen3-vl:4b
VTR_REASONING__PROVIDER=openai
VTR_REASONING__MODEL=gpt-5-mini
VTR_EMBEDDING__PROVIDER=ollama
VTR_EMBEDDING__MODEL=nomic-embed-text
```

Cloud providers require an explicit `VTR_OFFLINE=false` and an API key. Keys are
read from the environment, the OS keyring, or an owner-only fallback file. They
are never written to job artifacts or logs. See [docs/PROVIDERS.md](docs/PROVIDERS.md)
for every adapter, default model, base URL, capability, and setup command.

Useful environment variables:

| Variable | Meaning |
| --- | --- |
| `VTR_DATA_DIR` | Catalog, jobs, uploads, model cache, and reports |
| `VTR_CONFIG_FILE` | Per-user JSON settings path |
| `VTR_OFFLINE` | `true` blocks non-loopback HTTP; default `true` |
| `VTR_PROFILE` | `auto`, `lite`, `standard`, `pro`, or `max` |
| `VTR_ALLOW_PRIVATE_HOSTS` | Comma-separated URL-ingest allow list |
| `VTR_FAKE_PROVIDERS` | `1` routes all slots to deterministic fakes |
| `VTR_STT__PROVIDER` / `_MODEL` | Speech slot |
| `VTR_VISION__PROVIDER` / `_MODEL` | Vision slot |
| `VTR_REASONING__PROVIDER` / `_MODEL` | Text/reporting slot |
| `VTR_EMBEDDING__PROVIDER` / `_MODEL` | Vector slot |

## Local-first guarantees

- **No telemetry, ever.** No analytics, crash reporting, or update pings.
- **No hidden network calls.** Every provider HTTP client goes through the
  offline guard. In offline mode, non-loopback requests fail before bytes leave.
- **Cloud is opt-in.** The default pipeline uses faster-whisper and Ollama only.
- **Secrets stay secret.** Keys are redacted and excluded from the catalog,
  artifacts, and logs.
- **Evidence is inspectable.** Every job has plain JSON artifacts plus the source
  media, transcript, frames, Script, and report under `data/jobs/<job_id>/`.
- **URLs are constrained.** Only `http(s)` without credentials; private and
  special-use addresses are rejected unless explicitly allow-listed.

## Data layout

```text
data/
  catalog.db                 # SQLite WAL catalog, events, FTS5, embeddings, chat
  uploads/                   # Staged uploads
  models/faster-whisper/     # Speech model cache
  jobs/<job_id>/
    source.*                 # Local media copy
    metadata.json            # ffprobe metadata
    audio/                   # 16 kHz mono chunks + manifest
    scenes.json              # Scene boundaries
    frames/                  # JPEG frames, max 1024 px
    frames.json              # Frame manifest
    transcript.json          # Merged transcript with word timings
    script.json              # Validated VideoScript and Moments
    report.json              # Validated ResearchDoc
  runs/                      # QA history and workspace memory
```

The SQLite catalog is the source of truth for job state, events, search, entities,
and chat. FTS5 is primary; a LIKE-based fallback keeps search usable on SQLite
builds without FTS5. Vectors are stored as float32 BLOBs with optional sqlite-vec
cosine acceleration and a NumPy fallback.

## Development

```bash
make setup
make test          # pytest
make lint          # ruff, ruff format --check, mypy, tsc
make build         # Vite build -> package webdist -> wheel + sdist
make clean
```

Without Make:

```bash
uv run pytest
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run mypy
npm --prefix web run lint
npm --prefix web run build
uv run python scripts/bundle_ui.py
uv build
```

Browser smoke tests use deterministic fake providers and an isolated data folder:

```bash
npm --prefix web run test:e2e
```

They exercise upload, ingest, transcription, Moments, vision, synthesis, report
rendering, evidence search, streamed chat, mind map, library, settings, and the
theme toggle at desktop and mobile sizes.

## Repository layout

```text
src/video_t_research/
  cli/          Argument parsing and console output
  pipeline/     Ingest, probe, audio, frames, scenes, STT, Moments, vision
  providers/    Protocol adapters and deterministic fakes
  server/       FastAPI app, routes, and job runner
  store/        SQLite jobs, FTS5/vector index, entities, chat
  prompts/      Packaged prompts and JSON schemas
  synthesis.py  Hierarchical report synthesis and validation
  qa.py         Hybrid retrieval, citations, streamed answers
  settings.py   Layered pydantic-settings configuration
web/            Vite + React + TypeScript + Tailwind app
tests/          Unit and integration tests
samples/        Deterministic 42-second fixture
scripts/        Fixture generation and UI bundling
docs/           Plan, architecture, providers, credits
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the component overview and
[docs/PLAN.md](docs/PLAN.md) for scope and milestones.

## Security

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).
Please do not open a public issue for a security report.

## License

Apache-2.0. Copyright 2026 Vansh Dhawan (Vecesta.co). See [LICENSE](LICENSE) and
[NOTICE](NOTICE).

## Citation

If you reference the project academically, use [CITATION.cff](CITATION.cff).

## Credits

Design inspiration is documented in [docs/CREDITS.md](docs/CREDITS.md). Ideas
only; no code has been copied from those projects.
