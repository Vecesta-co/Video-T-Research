# Video-T-Research v0.1.0

**Local-first, evidence-first research for video.** This is the first public
release: a complete pipeline, a local web workspace, a CLI, and portable exports,
with no hosted service and no telemetry.

## Highlights

- **Video in, cited research out.** Ingest a local file, a folder, or a public
  URL; get timestamped Moments, frame descriptions, a structured `ResearchDoc`,
  and grounded answers with `[mm:ss]` citations.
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
npm --prefix web install
uv run vtr doctor
uv run vtr models pull --profile standard
uv run vtr serve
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

- Python package `video-t-research` with `vtr` and `Video-T-Research` entry points.
- Bundled React workspace served by the loopback FastAPI app.
- Dockerfile and compose file with ffmpeg, non-root runtime, and GPU notes.
- Documentation: architecture, providers, models, privacy, plan, credits, and
  the audit/launch checklist.
- Deterministic 42-second sample fixture and a golden-file export suite.

## Known limitations

- URL ingest is best-effort through yt-dlp; sites that require login are not
  automated.
- Direct URL downloads have no byte cap beyond free-disk checks.
- DNS rebinding is narrowed but not eliminated; see `docs/TODO.md`.
- The API is loopback-only and unauthenticated by design. Do not bind it to a
  public interface without your own authenticated proxy.
- PDF export needs the optional `pdf` extra (`uv sync --extra pdf`).
- Cross-platform CI and the real-model smoke checklist are validated on the
  maintainer's machine first; report platform-specific issues.

## Security

The hostile audit and the fixes in this release are documented in
[docs/TODO.md](TODO.md). Report vulnerabilities privately per
[SECURITY.md](../SECURITY.md), not in a public issue.

## Credits

Built by [Vansh Dhawan](https://vecesta.co) at [Vecesta.co](https://vecesta.co).
Design inspiration is documented in [docs/CREDITS.md](CREDITS.md); no code was
copied from those projects. Apache-2.0.
