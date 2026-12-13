# Benchmarks

Every number in this file was produced on the machine below by running the
command next to it. Numbers that were not measured are labelled **not run**, not
estimated. If a claim in the README or another page needs a performance figure,
it must point here.

## Machine

| Item | Value |
| --- | --- |
| OS | Windows 10 (AMD64) |
| CPU | 12 logical cores |
| RAM | 8 GB (7.8 GB usable) |
| GPU | none detected (`nvidia-smi` absent) |
| Python | 3.11.9 in `.venv` |
| ffmpeg / ffprobe | 9.0.2-full_build (Gyan) |
| yt-dlp | 2026.10.26 |
| Node | installed; Deno, Bun, QuickJS absent |
| Ollama | not installed; no local models |
| Cloud keys | none (`GEMINI`, `OPENAI`, `NVIDIA`, `DEEPSEEK` absent) |
| Docker | Docker Desktop 4.98.0 with WSL 2; client/server 29.9.2 |

`vtr doctor` recommends the `lite` profile on this machine: 8 GB of usable
memory, CPU only.

## What was measured

### 1. Fake-provider pipeline, 42-second sample

Deterministic providers remove model variance, so this measures pipeline
overhead: ingest, ffprobe, 16 kHz audio, frames, transcription, Moments, vision,
synthesis, indexing, and export.

```powershell
$env:VTR_FAKE_PROVIDERS = "1"
$env:VTR_OFFLINE = "1"
Measure-Command {
  .venv\Scripts\python.exe -m video_t_research.cli.main `
    --data-dir "$env:TEMP\opencode\vtr-bench" `
    run samples\sample.mp4 --profile lite `
    --out "$env:TEMP\opencode\vtr-bench\out"
}
```

| Metric | Result |
| --- | ---: |
| Wall time, full job + all core exports | 1.88 s |
| Export files | 13 files, 93 KB |
| Job artifacts (source copy, audio, frames, transcript, Script, report, index) | 13 files, 4.6 MB |

This is a plumbing number, not a claim about real-model speed. Real speech and
vision models dominate a real run.

### 2. Synthetic quality fixture, two minutes

`eval/generate_synthetic.py` builds a four-slide, two-minute talk. `eval/run.py`
runs the real pipeline and scores the report. Fake providers are used so the
gate is deterministic.

```powershell
$env:VTR_FAKE_PROVIDERS = "1"
.venv\Scripts\python.exe eval\run.py --case synthetic-talk `
  --data-dir eval\.runs --json-out eval\results\synthetic.json `
  --markdown-out eval\results\synthetic.md
```

| Metric | Result |
| --- | ---: |
| Runtime | 2.2 s |
| Peak Python allocation | 3.79 MB |
| Citation validity | 1.000 |
| Coverage | 1.000 |
| Chapter F1 | 0.000 |
| On-screen capture | 0.125 |
| Entity precision | 1.000 |
| Hallucination flags | 2 |

The three low scores are expected fake-provider limits, explained in
[QUALITY.md](QUALITY.md). They are not quality claims about a real model.

### 3. Browser interactions, 2,000 Moments / 3-hour video

A mocked finished job drives the real Workspace. Measured from click to second
rendered frame after one warm-up switch; gate is 100 ms.

| Interaction | Median (ms, 3 samples) |
| --- | ---: |
| Report → Evidence tab | 47–61 |
| Evidence → Report tab | 65–83 |
| Report → Ask tab | 17–56 |
| Seek to a Moment at 2 h 59 m | 4–30 |
| "Show 25 more" evidence cards | 42–57 |

Full method and matrix: [UX.md](UX.md).

### 4. Test suite and soak

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe scripts\soak.py --seconds 60
```

| Metric | Result |
| --- | ---: |
| Python suite | 350 passed in 29.36 s (Phase 4L current tree; existing PDF-enabled environment) |
| Skips | none with the PDF extra; one PDF test skips without it |
| 60-second soak | 3,033 iterations, 0.01 MB retained growth (limit 24 MB), pass |
| Playwright suite | Historical repository report: 14 passed; current-tree browser acceptance is unverified |
| Web build | ~5 s; main chunk 1.42 MB, 448 KB gzip |
| Fresh clone, README path only (`uv sync`, `npm ci`, `npm run build`, fake-provider run) | 7.2 s, 13 export files |

### 5. Docker image

```powershell
docker build -t video-t-research:dev .
docker compose up -d
docker run --rm -e VTR_FAKE_PROVIDERS=1 -e VTR_OFFLINE=1 `
  -v "${PWD}/samples:/samples:ro" -v "$env:TEMP/vtr-out:/out" `
  video-t-research:dev run /samples/sample.mp4 --profile lite --out /out
```

| Metric | Result |
| --- | ---: |
| Cold build (base pulls, Debian ffmpeg, 249 npm packages, `stt` extra) | about 10 min |
| Rebuild after adding `yt-dlp-ejs` and the `pdf` extra (cached base) | 398 s |
| Warm rebuild with only metadata changed | 3.9 s |
| Image on disk | 2.38 GB (`linux/amd64`) |
| Container user | UID 10001 (`app`) |
| Compose healthcheck | `healthy`; `/api/health` 200 |
| In-container fake-provider job | 3.8 s, 13 export files |
| In-container PDF export | 14 files total; `report.pdf` 1,742 bytes, `%PDF-` header |

The image is `linux/amd64`. It is CPU-first; GPU access still requires the
NVIDIA Container Toolkit and a service configured with a GPU.

The PDF test runs locally when the `pdf` extra is installed and in CI, which now
installs `--extra pdf`. The main JavaScript chunk is above Vite's 500 KB warning;
code splitting is tracked in [ROADMAP.md](ROADMAP.md).

### 6. Live YouTube URL

```powershell
$env:VTR_FAKE_PROVIDERS = "1"
$env:VTR_OFFLINE = "false"
.venv\Scripts\video-t-research.exe run `
  "https://www.youtube.com/watch?v=jNQXAC9IVRw" --profile lite --out $env:TEMP\vtr-live-url
```

| Metric | Result |
| --- | ---: |
| Download | 474,478 bytes, 19.021 s, 320×240, AV1/Opus |
| Full pipeline (fake providers) | exit 0 in 28.8 s |
| Exports | 13 files |

This proves yt-dlp, the JavaScript runtime, and `yt-dlp-ejs` work together on a
live YouTube URL. The transcript came from the deterministic fake provider, so it
is not an accuracy measurement.

### 7. Mutation testing (moments + citation validator)

```bash
docker run --rm -v "$PWD:/work" -w /work python:3.11-slim bash -lc \
  "pip install uv==0.13.7 && uv sync --all-groups --frozen && \
   uv run mutmut run --max-children 2 && uv run mutmut results --all true"
```

| Metric | Result |
| --- | ---: |
| Mutants generated (`moments.py`, `synthesis.py`) | 2,113 |
| Killed | 352 |
| Survived | 186 |
| No covering test in the selected suite | 1,575 |
| Killed / checked | 65.4% (352 / 538) |
| Killed / generated | 16.7% (352 / 2,113) |
| Throughput | 0.99 mutations/s |

The selected tests are `test_moments.py`, `test_synthesis_validation.py`, and
`test_hypothesis_properties.py`. They exercise every Moment path and the report
validator, but not most of the `synthesis.py` helpers (`_assemble`,
`_chapter_content`, `_extractive_chapter`), which account for the 1,575
"no tests" mutants. The 65.4% score applies only to the 538 mutants those tests
reach; it is not a whole-codebase score. Expanding the selection is tracked in
[ROADMAP.md](ROADMAP.md).

### 8. arm64 image (emulated)

```powershell
docker buildx build --platform linux/arm64 --load -t video-t-research:arm64 .
docker run --rm --platform linux/arm64 video-t-research:arm64 --version
```

| Metric | Result |
| --- | ---: |
| Build | 641.9 s, `linux/arm64` |
| Image | `sha256:e9c80c14e166…`, 1.98 GB |
| Runtime imports | `platform.machine() == "aarch64"`, `yt_dlp_ejs`, `faster_whisper` |
| `--version` | `Video-T-Research 0.1.0` |
| Fake-provider job | exit 0, 65.8 s, 13 export files |

This build ran under QEMU emulation on an x86 host. It proves the arm64 image
builds and imports its native wheels, not that inference on Apple Silicon or an
arm64 server has acceptable latency.

## What was not measured

These are release requirements that this machine cannot exercise. They are
blockers for a **real-model quality claim**, not for the local 0.1.0 code
release.

| Requirement | Status | Why | How to run it |
| --- | --- | --- | --- |
| 2-minute speech + slides, Standard profile, real report | **Not run** | Ollama is not installed and no local models exist | `vtr models pull --profile standard` then `python scripts/smoke_real.py` |
| Real YouTube URL ingest end to end | **PASS (fake providers)** | Downloaded a 19.021 s video (474,478 bytes) and completed the full pipeline in 28.8 s | `uv run vtr run <url> --out …` |
| Local ↔ cloud slot switching | **Not run** | No cloud key is set | Add a key in Settings, switch one slot, run the smoke script |
| Gemini / OpenAI / NVIDIA quality | **Not run** | No keys present | Set the key + model name; no code change is needed |
| DeepSeek reasoning-only quality | **Not run** | No key present; vision/speech are intentionally unsupported | Set keys for vision/speech elsewhere, reasoning to DeepSeek |
| 2-hour pipeline, flat memory | **Not run** | No 2-hour source video; only the 60-second soak and 3-hour UI mock exist | `python scripts/soak.py --seconds 7200` with the real job |
| Peak system RAM / VRAM during real inference | **Not run** | Ollama is absent and `nvidia-smi` reports no GPU | `scripts/smoke_real.py` samples process memory |
| PDF export | **PASS** | `report.pdf` written locally (1,752 bytes, `%PDF-` header) with `--extra pdf` | `uv sync --extra pdf` then `vtr export <job> --format pdf` |

The smoke script records wall time and peak process memory for each real run and
writes JSON next to the report. Add rows to this file when those runs exist.

## Reading the hardware table

The profile table in the README is a **selection guide**, derived from the
memory needs of the named models, not from benchmarks on this machine. The only
measured recommendation here is `lite` for 8 GB RAM / CPU only.

| Profile | Intended hardware | Measured here? |
| --- | --- | --- |
| `lite` | 8–12 GB RAM, CPU-only | Selection only; fake run used `lite` |
| `standard` | 16–24 GB RAM or 6–8 GB VRAM | No |
| `pro` | 32–48 GB RAM or 12–16 GB VRAM | No |
| `max` | 24 GB+ VRAM or 48 GB+ unified memory | No |

## Reproduce

```powershell
$env:VTR_FAKE_PROVIDERS = "1"
$env:VTR_OFFLINE = "1"
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe scripts\soak.py --seconds 60
.venv\Scripts\python.exe eval\run.py --case synthetic-talk --data-dir eval\.runs `
  --json-out eval\results\synthetic.json --markdown-out eval\results\synthetic.md
cd web
npx playwright test quality.spec.ts --project=chromium
```

Real-model results require Ollama and the profile models:

```powershell
ollama serve
uv sync --extra stt
uv run vtr models pull --profile standard
uv run python scripts/smoke_real.py
```
