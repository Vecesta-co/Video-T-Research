# Roadmap

Work that is larger than a short fix, or that is blocked on hardware, keys,
network access, or a product decision, lives here. Small defects and audit
findings stay in [TODO.md](TODO.md).

## Before a public 1.0

These are release-quality gaps, not missing features. None blocks the local
0.1.0 code drop, but each blocks a confident public announcement.

| Item | Why it matters | Rough size | Blocker |
| --- | --- | --- | --- |
| Real-model benchmark on Ollama (`lite` and `standard`) | The README must not claim accuracy or speed without measured rows in [BENCHMARKS.md](BENCHMARKS.md) | 1 day | Ollama and models not installed |
| Real cloud benchmark: Gemini, OpenAI, NVIDIA, DeepSeek reasoning | Proves slot switching with keys only, and documents cost/latency | 1 day | No keys |
| Three real evaluation videos: slide talk, coding tutorial, two-person conversation | [QUALITY.md](QUALITY.md) currently scores a fake-provider fixture only | 1–2 days | Videos and ground truth must be recorded |
| Two-hour pipeline soak with real models | Proves flat memory on a real workload, not a 60-second loop | 4 hours unattended | A 2-hour source and models |
| Docker build and full job on a machine with a running daemon | The image is written and `compose config` validates, but it has never run | 2 hours | Docker Desktop cannot start on the build machine |
| CI green on Ubuntu/macOS/Windows × 3.11/3.12 | The matrix is committed but has never executed | 1 hour after first push | No remote |
| Tag workflow dry run | Tests, build, release, optional PyPI, GHCR image with SBOM/provenance and a health smoke test are all written but have never executed | 2 hours | No remote and no credentials |
| Pin every GitHub Action to a commit SHA | A moved tag can run arbitrary code with release credentials | 1 hour | Requires network to resolve SHAs |
| Mutation testing in CI (`mutmut` on moments + citation validator) | Stronger than line coverage for the two invariants that matter | 2 hours | CI job exists but has not run; native Windows unsupported |
| arm64 container image | The release image is `linux/amd64` only; the speech extra has no verified arm64 build | 4 hours | No arm64 runner or Apple Silicon build tested |

## Correctness and hardening

| Item | Detail | Size |
| --- | --- | --- |
| Pin the resolved IP for URL ingest | Close the DNS-rebinding window between validation and download | 1 day |
| Byte cap for direct media downloads | Stop a public URL from filling the disk; configurable `Content-Length`/stream cap | Half day |
| Upload-session garbage collector | Sweep abandoned `.part` files at startup and add `vtr uploads prune` | Half day |
| Windows ACL for the fallback key file | Replace inherited permissions with an explicit owner-only ACL | Half day |
| Per-install API token | Close the "any page on a loopback port" gap; keep the default frictionless | 1 day |
| Rate limiting and bounded queue depth | A local process can currently queue many jobs | 1 day |
| Token-aware prompt budgets | Character caps can still waste a large model call | Half day |
| Download-session and redirect tests against a hostile local server | Exercise the SSRF and redirect paths with real sockets | 1 day |

## Performance and structure

| Item | Detail | Size |
| --- | --- | --- |
| Code-split the web bundle | 1.42 MB main chunk; lazy-load charts, markmap, and the report view | 1–2 days |
| Split files over 600 lines | `server/routes.py`, `synthesis.py`, `export.py`, `store/index.py`, `pipeline/orchestrator.py` | 2–3 days |
| Dead-code scan in CI | No automated scan exists; use `vulture` with a reviewed allow-list | Half day |
| True list virtualization for evidence | `content-visibility` plus pagination is enough now; a windowed list would remove the 50-card page boundary | 1 day |
| Visual frame deduplication tuning | Compare dHash thresholds on the coding-tutorial case | 1 day |

## Product

| Item | Detail | Size |
| --- | --- | --- |
| Cloud speech providers | The `stt` slot is local-only today; add a hosted adapter behind the same interface | 2–3 days |
| Speaker diarization | Useful for interviews and two-person conversations | 3–5 days |
| Cross-video collections | Compare claims and entities across jobs; new store schema and UI | 1 week |
| Visual embedding search | Search frames by image, not only text | 1 week |
| Export plugin hook | Stable interface for custom formats | 2–3 days |
| Signed desktop build | Tauri or similar around the local server | 1–2 weeks |
| Scripted screen recording | A repeatable demo video for the README | Half day |

## Deliberately out of scope for 0.1.0

- Hosted accounts, sync, or a multi-user server.
- Bypassing logins, paywalls, DRM, or region blocks.
- Telemetry, crash reporting, update pings, or remote fonts/scripts.
- Claiming benchmark or accuracy numbers without a row in
  [BENCHMARKS.md](BENCHMARKS.md) or [QUALITY.md](QUALITY.md).
- Copying code from the projects listed in [CREDITS.md](CREDITS.md).

## Order of work after the first push

1. Get the six CI jobs green and pin Actions to SHAs.
2. Run the Docker image and the real smoke script on a model-capable machine.
3. Record the three evaluation videos and fill in real quality rows.
4. Fix the DNS-rebinding and download-cap findings.
5. Code-split the bundle and split the largest modules.
6. Re-run the full audit, then tag a public release.
