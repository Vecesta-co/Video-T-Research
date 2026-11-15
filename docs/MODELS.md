# Models and hardware profiles

Video-T-Research has four independent model slots. A hardware profile chooses
sensible local defaults for all four, and any slot can be overridden with an
environment variable, the Settings screen, or a provider/model pair.

```text
stt        speech-to-text          faster-whisper (local)
vision     frame understanding     Ollama qwen3-vl (local)
reasoning  chapters and reports    Ollama qwen3 (local)
embedding  retrieval vectors       Ollama nomic-embed-text (local)
```

`auto` resolves to exactly this local stack. Nothing is downloaded silently: run
`vtr models pull --profile <name>` to install the Ollama models, and let
faster-whisper download its speech model on first use (or pre-seed the cache).

## Profiles

Profiles are defined in [`src/video_t_research/profiles.yaml`](../src/video_t_research/profiles.yaml).
`auto` picks one from detected NVIDIA VRAM, Apple unified memory, and system RAM.

| Profile | Best for | Speech | Vision | Reasoning | Embedding | Frames/min | Max frames |
| --- | --- | --- | --- | --- | --- | ---: | ---: |
| `lite` | 8–12 GB RAM, no discrete GPU | `tiny` | `qwen3-vl:2b` | `qwen3:1.7b` | `nomic-embed-text` | 1 | 120 |
| `standard` | 16–24 GB RAM or 6–8 GB VRAM | `base` | `qwen3-vl:4b` | `qwen3:4b` | `nomic-embed-text` | 2 | 300 |
| `pro` | 32–48 GB RAM or 12–16 GB VRAM | `small` | `qwen3-vl:8b` | `qwen3:8b` | `nomic-embed-text` | 4 | 600 |
| `max` | 24 GB+ VRAM or 48 GB+ unified memory | `medium` | `qwen3-vl:30b` | `qwen3:32b` | `nomic-embed-text` | 6 | 1200 |

Approximate download sizes (Ollama tags move; treat these as planning numbers,
not guarantees):

These profiles are a **selection guide** based on model memory needs. Only the
`lite` profile on an 8 GB CPU-only machine was exercised for this release, and
with deterministic fake providers for the quality run. Real-model timings are
listed as **not run** in [BENCHMARKS.md](BENCHMARKS.md); do not read the table as
a measured speed claim.

| Model | Approx. size |
| --- | ---: |
| `qwen3:1.7b` | 1–2 GB |
| `qwen3:4b` | 2–3 GB |
| `qwen3:8b` | 5–6 GB |
| `qwen3:32b` | 19–21 GB |
| `qwen3-vl:2b` | 2–3 GB |
| `qwen3-vl:4b` | 3–4 GB |
| `qwen3-vl:8b` | 6–8 GB |
| `qwen3-vl:30b` | 20–24 GB |
| `nomic-embed-text` | under 1 GB |

The `lite` profile sets `swap_models: true`, so vision and reasoning models are
unloaded between stages to keep a small machine responsive. Higher profiles keep
models resident and run more vision workers in parallel.

## Choosing a profile

```bash
vtr doctor --profile auto     # recommendation from detected hardware
vtr doctor --json             # machine-readable checks and model names
vtr models pull --profile standard
```

If `doctor` reports less memory than expected, pass a profile explicitly to
`run`:

```bash
vtr run lecture.mp4 --profile pro --out exports/lecture
```

Frame budgets are deliberately conservative. A static slide deck does not need a
frame every second; a fast demo does. Raise `frames_per_minute` in a profile only
after checking free disk space, because frames are stored as JPEGs per job.

## Overriding individual slots

Environment variables are the most portable override:

```bash
VTR_VISION__PROVIDER=ollama
VTR_VISION__MODEL=qwen3-vl:8b
VTR_REASONING__PROVIDER=openai
VTR_REASONING__MODEL=gpt-5-mini
VTR_STT__PROVIDER=faster-whisper
VTR_STT__MODEL=small
```

The same fields exist in the Settings screen. An explicit provider or model
always wins over the profile default. See [PROVIDERS.md](PROVIDERS.md) for cloud
and local-server options, base URLs, and key variables.

## Speech models

faster-whisper downloads CTranslate2 models on first use into the configured
model cache (`data/models/faster-whisper`). `tiny`, `base`, `small`, `medium`, and
`large-v3` are the usual choices. On CPU, `tiny`/`base` are the only realistic
options for long videos; on a modern GPU, `small` or `medium` is a good accuracy
trade-off. The pipeline always requests word timestamps and merges overlapping
chunks, so a faster model degrades wording before it degrades citation timing.

## Vision models

Vision quality matters most for slides, code, diagrams, and on-screen numbers.
`qwen3-vl:2b` can describe a talking head but will miss small text; `4b` is the
practical floor for screenshots; `8b` and above are worth it for dense slides.
The pipeline sends at most three frames per Moment and validates every response
against a JSON schema, so a weak model produces fewer accepted fields rather than
breaking the job.

## Reasoning models

Chapters, reports, and answers are generated with a JSON schema and then
validated. Any citation that does not resolve to a Moment is removed, so a small
reasoning model can be used safely; it just yields a shorter, more extractive
report. `qwen3:4b` is the default for a reason: it is the smallest model that
consistently follows the chapter schema on a laptop.

## Embeddings

`nomic-embed-text` is the default because it is small, fast, and good enough for
Moment-level retrieval. Embeddings are optional: if the embedding slot is
unavailable, the pipeline falls back to deterministic local hashing and FTS5
keyword search, and the report still completes. Cloud embedding models can be
selected per slot, but doing so sends Moment text to that provider.

## Model storage and offline use

- Ollama models live in Ollama's own store, not in the Video-T-Research data
  directory.
- faster-whisper models live under `data/models/faster-whisper/`.
- Once models are installed, set `VTR_OFFLINE=true` (the default) and the whole
  pipeline runs without network access. Cloud slots fail closed in offline mode.
- `VTR_FAKE_PROVIDERS=1` replaces all four slots with deterministic fakes for
  tests, demos, and CI. It never downloads a model.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `doctor` cannot reach Ollama | Ollama is not running | Start Ollama, then re-run `vtr doctor` |
| A model is missing | Profile models were never pulled | `vtr models pull --profile <name>` |
| Vision stage is very slow | Model is swapping or running on CPU | Use `lite`, or lower `frames_per_minute` |
| Report is short | Reasoning model failed schema validation | Try a larger reasoning model; check job warnings |
| Speech is inaccurate | `tiny` on accented or technical audio | Move to `base`/`small` or supply a transcript |
| Out of memory | Two large models resident at once | Use `lite` (`swap_models: true`) |
