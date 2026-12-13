# Video-T-Research

![Video-T-Research workspace](docs/screenshots/hero.png)

**Local-first, evidence-first research for video.**

Video-T-Research turns lectures, interviews, screen recordings, and talks into a
searchable evidence base. It extracts audio and frames, transcribes speech,
builds timestamped Moments, describes what is on screen, and produces a cited
research report. Ask a question and every answer points back to the exact video
moment and frame that support it.

Media, transcripts, frames, indexes, reports, and exports stay on your machine.
Cloud models are optional per task, never the default. There is no telemetry.

Built by [Vansh Dhawan](https://vecesta.co) at [Vecesta.co](https://vecesta.co).

## 60-second quickstart

You need Python 3.11+, [uv](https://docs.astral.sh/uv/), and ffmpeg/ffprobe on
`PATH`. This path uses deterministic fake providers, so it needs no Ollama and no
network:

**macOS / Linux**

```bash
git clone https://github.com/OWNER/Video-T-Research.git
cd Video-T-Research
uv sync --all-groups
VTR_FAKE_PROVIDERS=1 uv run vtr run samples/sample.mp4 --out exports/demo
```

**Windows PowerShell**

```powershell
git clone https://github.com/OWNER/Video-T-Research.git
cd Video-T-Research
uv sync --all-groups
$env:VTR_FAKE_PROVIDERS = "1"
uv run vtr run samples/sample.mp4 --out exports/demo
```

**Windows cmd.exe**

```bat
set VTR_FAKE_PROVIDERS=1
uv run vtr run samples/sample.mp4 --out exports/demo
```

That command runs ingest, ffprobe, audio, frames, transcription, Moments, vision,
synthesis, indexing, and every core export. You should see a finished report and
a list of files under `exports/demo/`.

Install ffmpeg first if `vtr doctor` cannot find it:

| Platform | Command |
| --- | --- |
| Windows | `winget install Gyan.FFmpeg` |
| macOS | `brew install ffmpeg` |
| Debian / Ubuntu | `sudo apt install ffmpeg` |
| Fedora | `sudo dnf install ffmpeg` |

Open the local workspace:

```bash
# Source checkout: build the bundled UI once (Node 22)
npm --prefix web ci
npm --prefix web run build
uv run vtr serve
# or, after a wheel install: video-t-research serve
# http://127.0.0.1:8765
```

A wheel or the container already contains the built UI. A source checkout without
`web/dist` still serves the API, but `/` returns a short JSON notice instead of
the workspace until you run the two `npm` commands above.

For a real local run, install the speech extra and pull the profile models:

```bash
uv sync --extra stt
uv run vtr doctor
uv run vtr models pull --profile standard
uv run vtr run samples/sample.mp4 --profile standard --out exports/real
```

`doctor` recommends a profile from your hardware and prints the exact model
commands. It still produces useful output when Ollama is missing. The real-model
checklist is `uv run python scripts/smoke_real.py`.

### YouTube and URL ingest

YouTube extraction changes often. `vtr doctor` checks the four things yt-dlp
currently needs and prints a one-line fix for each:

1. an up-to-date `yt-dlp`;
2. a JavaScript runtime (Deno is recommended; Node, Bun, and QuickJS work);
3. the `yt-dlp-ejs` component, installed with the package;
4. optionally, browser cookies for a site that requires your signed-in session.

Browser cookies are **off by default**. Enable them only when a site refuses
anonymous access: set `VTR_YT_DLP_COOKIES_FROM_BROWSER=firefox` or use Settings.
The value is a browser selector, never cookie contents; the app never logs,
copies, or stores cookies. Video-T-Research does not bypass logins, paywalls,
DRM, or region blocks. If a site still refuses, download the file yourself and
upload it: that path is always supported.

You must have the right to process any video you submit.

## Why this exists

Most video "summarizers" return a paragraph you have to trust. Video-T-Research
returns evidence you can check: a transcript with word timings, 20–60 second
Moments that never split a sentence, frames with validated visual descriptions,
and citations that resolve back to a timestamp. If a claim cannot be tied to a
Moment, it is removed before the report is written.

It is also local-first by construction. The default pipeline is faster-whisper
plus Ollama on loopback, the offline guard blocks every non-loopback provider
request, and the web app ships with its fonts and assets. There is no account,
hosted service, analytics, crash reporting, or update ping.

## Screenshots

| Workspace | Processing |
| --- | --- |
| ![Report and evidence](docs/screenshots/workspace.png) | ![Live stage progress](docs/screenshots/processing.png) |

| Library | Settings |
| --- | --- |
| ![Job library](docs/screenshots/library.png) | ![Model slots](docs/screenshots/settings.png) |

Screenshots are captured with Playwright against the bundled app and the
deterministic sample fixture. Responsive and themed captures for every screen are
in [`docs/screenshots/ux/`](docs/screenshots/ux/). A 23-second scripted tour is
recorded at [`docs/screenshots/demo.webm`](docs/screenshots/demo.webm); reproduce
it with `cd web && node scripts/record-demo.mjs`.

## Documentation

| Page | What it answers |
| --- | --- |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | Measured timings, memory, and exactly what is **not run** |
| [docs/QUALITY.md](docs/QUALITY.md) | Citation, chapter, vision, and hallucination metrics |
| [docs/UX.md](docs/UX.md) | Responsive, accessibility, privacy, keyboard, and performance evidence |
| [docs/TESTING.md](docs/TESTING.md) | Random-order runs, coverage, failure injection, soak, mutation |
| [docs/AUDIT.md](docs/AUDIT.md) | Adversarial audit with file/line references and scan evidence |
| [docs/MODELS.md](docs/MODELS.md) | Profiles, model sizes, overrides, and tuning |
| [docs/PROVIDERS.md](docs/PROVIDERS.md) | Every adapter, base URL, capability, and setup |
| [docs/PRIVACY.md](docs/PRIVACY.md) | Exactly what stays local and what a cloud slot receives |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | One-line fixes for common failures |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Work beyond v0.1 and what is deliberately out of scope |
| [docs/RELEASE_READINESS.md](docs/RELEASE_READINESS.md) | Pass/fail release record, including what was not run |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, and invariants |

The short version of the current state: the local pipeline, citations, exports,
UI, and audit are tested and working; real-model quality, Docker, CI on three
operating systems, and a full two-hour run are **not yet demonstrated** on this
machine. [docs/RELEASE_READINESS.md](docs/RELEASE_READINESS.md) is the pass/fail
record.

## What works today

- **Ingest:** local uploads, streaming/resumable upload API, public `http(s)`
  URLs through yt-dlp, and folder runs that continue past a failed video.
  URL ingest needs an up-to-date yt-dlp, a JavaScript runtime (Deno recommended;
  Node, Bun, and QuickJS supported), and `yt-dlp-ejs` (installed with the
  package); `doctor` checks all three and prints one-line fixes. Browser cookies
  are opt-in and off by default. ffprobe metadata, 16 kHz mono audio,
  silence-aware chunks, scene
  detection, dHash frame deduplication, and profile-aware frame budgets.
- **Evidence:** faster-whisper word timestamps with overlap merging and a
  hallucination guard; 20–60 second Moments that never split sentences; up to
  three frames per Moment.
- **Vision:** Ollama, Gemini, OpenAI-compatible, NVIDIA, DeepSeek, LM Studio,
  llama.cpp, vLLM, or deterministic fakes describe frames and read on-screen text
  into validated JSON.
- **Research:** hierarchical map-reduce synthesis, embedding-based chapters,
  validated quotes and claims, a full `ResearchDoc`, charts, glossary, timeline,
  FAQ, and Markmap mind map.
- **Search and Q&A:** SQLite FTS5 plus optional sqlite-vec vectors, entity
  co-occurrence, reciprocal-rank fusion, and streamed answers with validated
  `[mm:ss]` citations and source frames.
- **Jobs:** resumable and cancellable stage machine, content-hash cache, SSE
  progress and ETA, bounded concurrency, and per-workspace conversation memory.
- **Exports:** Markdown with an images folder, self-contained interactive HTML,
  JSON, an Obsidian vault, SRT, VTT, and optional PDF.
- **Interfaces:** CLI, FastAPI server on loopback, and a dark-first responsive
  React workspace with Home, Processing, Workspace, Library, and Settings.
- **Bundled app:** `make build` builds the Vite app, copies it into the Python
  package, and produces a wheel/sdist that serves the UI with `vtr serve`.

## Export formats

| Format | What you get |
| --- | --- |
| `markdown` | `report.md` plus an `images/` folder with copied evidence frames |
| `html` | One self-contained file: inline CSS/JS, embedded thumbnails, click-to-seek against a relative video path |
| `json` | Both validated models verbatim (`ResearchDoc` + `VideoScript`) for your own tooling |
| `obsidian` | A vault folder with one note per chapter, an entity index, and wikilinks |
| `srt` / `vtt` | Timestamped subtitles rendered from Moment boundaries |
| `pdf` | A printable report; requires `uv sync --extra pdf` (`fpdf2`) |

```bash
uv run vtr export <job_id> --format html --out exports/my-video
uv run vtr export <job_id> --format all   # core formats, not PDF
uv run vtr export <job_id> --format pdf
```

`run --out <dir>` exports each completed job automatically. A folder run writes
`<dir>/<video-slug>/` per video and exits non-zero if any video failed, while
still finishing the rest.

HTML export never phones home: thumbnails are data URIs and the video is a
relative path. Report text is escaped and inline JSON is escaped for a script
context.

## Hardware profiles

`auto` detects NVIDIA VRAM, Apple unified memory, and system RAM. You can force a
profile with `--profile` or `VTR_PROFILE`.

| Profile | Best for | Speech | Vision | Reasoning | Frames/min | Max frames |
| --- | --- | --- | --- | --- | ---: | ---: |
| `lite` | 8–12 GB RAM, CPU-only | `tiny` | `qwen3-vl:2b` | `qwen3:1.7b` | 1 | 120 |
| `standard` | 16–24 GB RAM or 6–8 GB VRAM | `base` | `qwen3-vl:4b` | `qwen3:4b` | 2 | 300 |
| `pro` | 32–48 GB RAM or 12–16 GB VRAM | `small` | `qwen3-vl:8b` | `qwen3:8b` | 4 | 600 |
| `max` | 24 GB+ VRAM or 48 GB+ unified memory | `medium` | `qwen3-vl:30b` | `qwen3:32b` | 6 | 1200 |

`lite` unloads models between stages to keep a small machine responsive. See
[docs/MODELS.md](docs/MODELS.md) for download sizes, overrides, and tuning.

## Providers

Four independent slots: `stt`, `vision`, `reasoning`, `embedding`. The default is
fully local:

```text
stt        faster-whisper (profile-sized model)
vision     Ollama qwen3-vl (profile-sized)
reasoning  Ollama qwen3 (profile-sized)
embedding  Ollama nomic-embed-text
```

Cloud and local-server adapters are available for OpenAI, Gemini, NVIDIA NIM,
DeepSeek, LM Studio, llama.cpp, vLLM, and any OpenAI-compatible endpoint. An
explicit provider or model always wins over the profile default. Cloud access
requires `VTR_OFFLINE=false` and a key. Keys live in the OS keyring when
available, never in job artifacts or logs.

See [docs/PROVIDERS.md](docs/PROVIDERS.md) for base URLs, defaults, capabilities,
and setup commands.

## CLI

| Command | Purpose |
| --- | --- |
| `vtr doctor [--json] [--profile PROFILE]` | Check tools, hardware, Ollama, models, and pull commands |
| `vtr models pull [--profile PROFILE]` | Pull the profile's Ollama models |
| `vtr ingest <file>` | Ingest, probe, extract audio, and sample frames |
| `vtr run <file\|url\|folder\|job> [--profile P] [--until STAGE] [--out DIR]` | Run or resume the pipeline, optionally exporting |
| `vtr export <job> [--format F] [--out DIR]` | Write Markdown, HTML, JSON, Obsidian, SRT, VTT, or PDF |
| `vtr ask <job> "question" [--stream] [--workspace ID]` | Grounded answer with citations |
| `vtr jobs list [--limit N] [--status STATUS]` | Recent jobs |
| `vtr show <job>` | Job metadata and artifacts |
| `vtr cancel <job>` | Request cancellation; keep completed artifacts |
| `vtr uploads prune [--older-than-hours N] [--json]` | Delete abandoned resumable upload staging folders |
| `vtr serve [--host HOST] [--port PORT] [--no-open]` | Local web app and API |

Stages run in this order:

```text
ingest -> probe -> audio -> frames -> stt -> moments -> vision -> synthesize -> index -> done
```

`--until moments` pauses after the Script is written; the same job ID resumes
from the first missing artifact. A content hash lets repeated uploads reuse
transcription and probe results.

## Web app

`uv run vtr serve` binds to `127.0.0.1:8765` and opens the workspace:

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

Useful environment variables:

| Variable | Meaning |
| --- | --- |
| `VTR_DATA_DIR` | Catalog, jobs, uploads, model cache, and reports |
| `VTR_CONFIG_FILE` | Per-user JSON settings path |
| `VTR_OFFLINE` | `true` blocks non-loopback HTTP; default `true` |
| `VTR_PROFILE` | `auto`, `lite`, `standard`, `pro`, or `max` |
| `VTR_ALLOW_PRIVATE_HOSTS` | Comma-separated URL-ingest allow list |
| `VTR_YT_DLP_COOKIES_FROM_BROWSER` | Opt-in browser cookie selector, e.g. `firefox`; off by default |
| `VTR_YT_DLP_JS_RUNTIME` | `auto`, `deno`, `node`, `bun`, `qjs`, or `none` |
| `VTR_MAX_DOWNLOAD_BYTES` | Cap for a URL download or yt-dlp transfer; default 8 GiB |
| `VTR_FAKE_PROVIDERS` | `1` routes all slots to deterministic fakes |
| `VTR_STT__PROVIDER` / `_MODEL` | Speech slot |
| `VTR_VISION__PROVIDER` / `_MODEL` | Vision slot |
| `VTR_REASONING__PROVIDER` / `_MODEL` | Text/reporting slot |
| `VTR_EMBEDDING__PROVIDER` / `_MODEL` | Vector slot |

## Privacy promise

- **No telemetry, ever.** No analytics, crash reporting, or update pings.
- **No hidden network calls.** Every provider HTTP client and `doctor` go through
  the offline guard. In offline mode, non-loopback requests fail before bytes
  leave.
- **Cloud is opt-in.** The default pipeline uses faster-whisper and Ollama only.
- **Secrets stay secret.** Keys are redacted, excluded from artifacts, and
  stripped from the yt-dlp subprocess environment.
- **Evidence is inspectable.** Every job has plain JSON artifacts plus the source
  media, transcript, frames, Script, and report under `data/jobs/<job_id>/`.
- **URLs are constrained.** Only `http(s)` without credentials; private,
  loopback, link-local, and special-use addresses are rejected unless explicitly
  allow-listed.
- **The local API is locked down.** CORS and `Origin` checks allow loopback only;
  interactive API docs are disabled.

The full statement, including exactly what a cloud slot receives, is in
[docs/PRIVACY.md](docs/PRIVACY.md).

## How it compares

| | Video-T-Research | Hosted video summarizers | Manual notes |
| --- | --- | --- | --- |
| Media leaves your machine | Only if you opt into a cloud slot | Yes, by default | No |
| Citations to a timestamp | Yes, validated against Moments | Usually timestamps, not validated | You write them |
| Runs offline | Yes, after models are installed | No | Yes |
| Cost | Your hardware | Subscription | Your time |
| Export ownership | Markdown/HTML/JSON/Obsidian/SRT/VTT/PDF | Usually a share link | Whatever you write |
| Setup effort | Medium (Python, ffmpeg, Ollama) | Low | Low |
| Accuracy on dense slides | Depends on the vision model you choose | Provider-controlled | High, if you keep up |

It is not a replacement for watching a video when nuance matters. It is a way to
find the exact minute and frame that does.

## Limitations

These are real limits of v0.1.0, not roadmap wishes:

- **Real-model quality is unmeasured here.** The shipped pipeline supports
  Ollama and cloud slots, but this release was verified with deterministic fake
  providers. Model accuracy depends on the model you choose.
- **YouTube extraction is fragile by nature.** It depends on yt-dlp, a
  JavaScript runtime, and `yt-dlp-ejs` (installed with the package). `vtr doctor`
  checks all three.
  Sites that require a login, DRM, or region access are not supported; download
  the file yourself and upload it.
- **The CLI and API are single-user.** The server binds to loopback and has no
  accounts. Do not expose it to a network.
- **No speaker diarization.** Two-person conversations are transcribed, not
  separated by speaker.
- **Windows key-file permissions are explicit.** The OS keyring is preferred; the
  fallback file gets an owner-only `icacls` ACL, but it is still plain text on the
  local disk.
- **The web bundle is one 1.4 MB chunk.** It works, but code splitting is in the
  roadmap.
- **Only Chromium is in the browser gate.** Firefox and WebKit are not tested in
  CI.
- **Docker is verified for `linux/amd64`; arm64 is emulated.** The release image
  completes a fake-provider job and a PDF export. The `arm64` image builds and
  imports its wheels under QEMU, but native arm64 inference has not been measured.
  No CI run exists because the repository has no remote.

## FAQ

**Does anything leave my machine?**
Not unless you set a cloud provider for a slot **and** set `VTR_OFFLINE=false`.
The default is local faster-whisper plus Ollama. There is no telemetry. See
[docs/PRIVACY.md](docs/PRIVACY.md).

**Do I need a GPU?**
No. The `lite` profile runs on CPU with 8–12 GB RAM. A GPU makes vision and
reasoning much faster. [docs/BENCHMARKS.md](docs/BENCHMARKS.md) lists what was
actually measured and what was not.

**Do I need Ollama?**
For real transcription and reports, yes: the default `vision`, `reasoning`, and
`embedding` slots use Ollama. The fake-provider quickstart needs nothing beyond
ffmpeg. Cloud providers can replace Ollama per slot.

**Can I use it completely offline?**
Yes. Install ffmpeg and the models once, then keep `VTR_OFFLINE=true`. URL ingest
and cloud slots are disabled by design.

**How accurate are the citations?**
Every retained claim and quote must reference an existing Moment; a quote must
also appear verbatim in that Moment's transcript. Paraphrases and fabricated
quotes are dropped. The synthetic gate reports citation validity 1.000; real
videos are measured in [docs/QUALITY.md](docs/QUALITY.md).

**Can I export into my notes app?**
Yes: Markdown with images, self-contained HTML, JSON, an Obsidian vault, SRT,
VTT, and optional PDF.

**Why did a claim disappear from my report?**
Because it could not be tied to evidence. This is the central guarantee, not a
bug. Check the transcript and the Reasoning model.

**Can I process a two-hour lecture?**
Yes, but it is slower and uses more disk. The UI is tested with 2,000 Moments and
a three-hour video; the full two-hour real-model pipeline soak is still **not
run**.

**Does it download YouTube videos?**
Only when you give it a public URL you have the right to process. Browser
cookies for a signed-in session are opt-in and off by default. The manual
download-and-upload path always works.

**What is the licence?**
Apache-2.0, copyright 2026 Vansh Dhawan (Vecesta.co).

## Roadmap

- Cloud speech providers and speaker diarization.
- Cross-video collections and comparative reports.
- Broader export targets and a stable export plugin hook.
- Optional visual embedding search.
- A signed desktop build.

Planned work and its blockers are in [docs/ROADMAP.md](docs/ROADMAP.md). Audit
findings and small defects are in [docs/TODO.md](docs/TODO.md). Shipped scope and
milestones are in [docs/PLAN.md](docs/PLAN.md).

## Development

```bash
make setup
make test          # pytest with the 80% coverage gate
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

The test suite includes golden-file export tests, property tests for time
alignment and chunk merging, media fuzz tests, provider failure injection, a
short soak harness, and security regressions for SSRF, path traversal, subprocess
environments, log redaction, CORS, and offline mode. The full two-hour soak is
opt-in:

```bash
uv run python scripts/soak.py --seconds 7200
```

Browser smoke tests use deterministic fake providers and an isolated data folder:

```bash
npm --prefix web run test:e2e
```

They exercise upload, ingest, transcription, Moments, vision, synthesis, report
rendering, evidence search, streamed chat, mind map, library, settings, and the
theme toggle at desktop and mobile sizes. The quality gate adds network
isolation, axe WCAG AA, responsive/theme screenshots, edge states, and a
2,000-Moment performance budget:

```bash
cd web
npx playwright test quality.spec.ts --project=chromium
```

Quality metrics and audit checks:

```bash
uv run python eval/run.py --case synthetic-talk --data-dir eval/.runs
uv run python scripts/soak.py --seconds 60
uv run python scripts/licenses.py
```

## Docker

```bash
docker compose up --build
# http://127.0.0.1:8765
```

Run a one-off job in the same image (no models needed):

```bash
docker run --rm -e VTR_FAKE_PROVIDERS=1 -e VTR_OFFLINE=1 \
  -v "$PWD/samples:/samples:ro" -v "$PWD/exports:/out" \
  video-t-research:dev run /samples/sample.mp4 --profile lite --out /out
```

The image installs ffmpeg and the `stt` extra, builds the SPA, runs as a non-root
user, and exposes a container healthcheck. Compose publishes the port on loopback
only, keeps runtime data on mounted volumes, and leaves model weights outside the
image. For host Ollama, keep
`OLLAMA_HOST=http://host.docker.internal:11434` and set `VTR_OFFLINE=false`
inside the container. On Linux, make `./data` and `./runs` writable by UID 10001.
For GPU, install the NVIDIA Container Toolkit and grant the service a GPU; the
image itself is CPU-first.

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
  export.py     Markdown, HTML, JSON, Obsidian, SRT, VTT, PDF
  settings.py   Layered pydantic-settings configuration
web/            Vite + React + TypeScript + Tailwind app
tests/          Unit, integration, fuzz, and golden-file tests
samples/        Deterministic 42-second fixture
scripts/        Fixture generation, UI bundling, soak, licence report, real smoke
docs/           Architecture, providers, models, privacy, plan, audit, credits
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the component overview,
[docs/MODELS.md](docs/MODELS.md) for profiles, and [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
for fixes. Release status is in [docs/STATUS.md](docs/STATUS.md) and
[docs/RELEASE_READINESS.md](docs/RELEASE_READINESS.md).

## Security

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).
Please do not open a public issue for a security report. The v0.1 hostile audit,
its fixes, and the remaining risk are documented in [docs/AUDIT.md](docs/AUDIT.md).

## License

Apache-2.0. Copyright 2026 Vansh Dhawan (Vecesta.co). See [LICENSE](LICENSE) and
[NOTICE](NOTICE). Third-party licences are listed in
[docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).

## Citation

If you reference the project academically, use [CITATION.cff](CITATION.cff).

## Credits

Design inspiration is documented in [docs/CREDITS.md](docs/CREDITS.md). Ideas
only; no code has been copied from those projects.

---

Built by [Vansh Dhawan](https://vecesta.co) at [Vecesta.co](https://vecesta.co).
