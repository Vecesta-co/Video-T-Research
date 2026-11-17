# Video-T-Research v0.1.0

**Local-first, evidence-first research for video.** This is the first public
release: a complete pipeline, a local web workspace, a CLI, and portable exports,
with no hosted service and no telemetry.

## Highlights

- **Video in, cited research out.** Ingest a local file, a folder, or a public
  URL; get timestamped Moments, frame descriptions, a structured `ResearchDoc`,
  and grounded answers with `[mm:ss]` citations.
- **Evidence that cannot be paraphrased.** A retained quote must appear
  word-for-word in the cited Moment; a claim must resolve to a Moment. Unsupported
  text is dropped, and the synthetic quality gate reports citation validity 1.000.
- **YouTube-aware diagnostics.** `doctor` checks yt-dlp freshness, the JavaScript
  runtime, `yt-dlp-ejs`, and opt-in browser cookies, and prints a one-line fix for
  each. Manual download-and-upload always works.
- **A measured interface.** Network isolation, axe WCAG 2.2 AA, responsive
  screenshots, keyboard-only flow, and a 2,000-Moment, three-hour Workspace with
  every measured interaction under 100 ms.
- **Fully local by default.** faster-whisper for speech and Ollama for vision,
  reasoning, and embeddings. Cloud providers are optional per slot and blocked
  by the offline guard until you explicitly enable them.
- **Resumable, inspectable jobs.** Every stage writes plain JSON artifacts under
  `data/jobs/<job_id>/`; a killed run resumes from the first missing artifact.
- **Seven export formats.** Markdown with an images folder, self-contained
  interactive HTML that seeks a relative video, JSON, an Obsidian vault with one
  note per chapter and entity wikilinks, SRT, VTT, and optional PDF.
- **Search that cites frames.** SQLite FTS5 plus optional sqlite-vec vectors,
  entity co-occurrence, reciprocal-rank fusion, and source frames attached to
  every answer.
- **A real local workspace.** Home, Processing, Workspace, Library, and Settings,
  with SSE progress, cancel/resume, streamed chat, mind map, and dark/light themes.

## Install

```bash
git clone https://github.com/OWNER/Video-T-Research.git
cd Video-T-Research
uv sync --all-groups
uv sync --extra stt
uv run vtr doctor
uv run vtr models pull --profile standard
uv run vtr serve
```

A built wheel installs the same app without a checkout:

```bash
pip install video_t_research-0.1.0-py3-none-any.whl
video-t-research serve
```

Requirements: Python 3.11+, ffmpeg/ffprobe on `PATH`, Node.js 20+ for the UI, and
Ollama for the default local models. The speech extra is required for real
transcription. See the README for the 60-second fake-provider quickstart.

## First run without models

```bash
VTR_FAKE_PROVIDERS=1 uv run vtr run samples/sample.mp4 --out exports/demo
```

This exercises ingest, ffprobe, audio, frames, Moments, vision, synthesis,
indexing, and every core export with deterministic fakes. It never touches the
network and is the fastest way to confirm the install.

## What is in the box

- Python package `video-t-research` with `vtr`, `video-t-research`, and
  `Video-T-Research` entry points.
- Bundled React workspace served by the loopback FastAPI app.
- Dockerfile and compose file with ffmpeg, non-root runtime, and GPU notes.
- Documentation: architecture, providers, models, privacy, plan, credits, and
  the audit/launch checklist.
- Deterministic 42-second sample fixture and a golden-file export suite.

## Known limitations

- **Real-model quality is not measured in this release.** The pipeline, citations,
  exports, UI, and security are tested; the shipped numbers use deterministic fake
  providers. See `docs/BENCHMARKS.md` for the **not run** table.
- URL ingest is best-effort through yt-dlp; sites that require login, DRM, or
  region access are not automated. Browser cookies are opt-in and off by default.
- Direct URL downloads connect to the checked IP and are capped at 8 GiB by
  default (`VTR_MAX_DOWNLOAD_BYTES`). yt-dlp handles its own redirects and is
  covered by the offline guard rather than IP pinning.
- The API is loopback-only and unauthenticated by design. Do not bind it to a
  public interface without your own authenticated proxy.
- PDF export needs the optional `pdf` extra (`uv sync --extra pdf`).
- Docker, the three-OS CI matrix, and the full two-hour real-model soak are not
  demonstrated here. `docs/RELEASE_READINESS.md` records the exact status.

## Security

The hostile audit and the fixes in this release are documented in
[docs/AUDIT.md](AUDIT.md). Report vulnerabilities privately per
[SECURITY.md](../SECURITY.md), not in a public issue.

## Credits

Built by [Vansh Dhawan](https://vecesta.co) at [Vecesta.co](https://vecesta.co).
Design inspiration is documented in [docs/CREDITS.md](CREDITS.md); no code was
copied from those projects. Apache-2.0.
