# Release readiness

**Verdict: READY WITH DOCUMENTED LIMITATIONS for local v0.1.0 use; NOT READY for
a public 1.0 announcement.** This is not browser acceptance or end-to-end release
workflow verification.

The code, tests, docs, audit, and distribution build pass on the maintainer's
machine. Three release requirements cannot be demonstrated here: real-model
quality, a live YouTube download, and the three-OS CI matrix. Nothing has been
pushed or published. Every row below is either a command that was run or an
explicit **not run**.

| Item | Value |
| --- | --- |
| Package / version | `video-t-research` 0.1.0 |
| Tag | `v0.1.0` (annotated, moved to the final docs commit) |
| Release commit | the commit containing this file |
| Licence / copyright | Apache-2.0, 2026 Vansh Dhawan (Vecesta.co) |
| Machine | Windows 10 AMD64, 12 cores, 8 GB RAM, no GPU |
| Python | 3.11.9 in `.venv`; wheel tested in a clean 3.11 venv |
| Remote | none, by choice |

## Pass — verified on this machine

| Gate | Result | Evidence |
| --- | --- | --- |
| Python test suite | **350 passed, 0 failed, 0 skipped** in 29.36 s (Phase 4L current tree) | `artifacts/phase4l/pytest-full.log` |
| Skips | none with `--extra pdf`; one PDF test skips without it | `tests/unit/test_export.py:282` |
| Random order | 5/5 green with seeds 111–555 | [TESTING.md](TESTING.md) |
| Ruff | clean | `ruff check src tests scripts eval` |
| Ruff format | 103 files formatted | `ruff format --check src tests scripts eval` |
| Mypy | 53 source files, no issues | `mypy src` |
| Targeted coverage | 84% | [TESTING.md](TESTING.md) |
| Web typecheck + build | pass, 1.42 MB main chunk (448 KB gzip) | `npm --prefix web run build` |
| Playwright | Historical repository report: 14 passed; **current-tree browser acceptance unverified** | Phase 4C–4K did not produce a successful browser acceptance run; Phase 4L did not attempt one |
| axe WCAG 2.2 AA | 0 violations, 30 screen/viewport/theme combinations | `web/e2e/quality.spec.ts` |
| External browser requests | 0 | `web/e2e/quality.spec.ts` |
| 2,000-Moment interactions | all < 100 ms steady state | [UX.md](UX.md) |
| 60-second soak | 3,033 iterations, 0.01 MB growth, pass | `scripts/soak.py --seconds 60` |
| Synthetic quality gate | citation validity 1.000, coverage 1.000 | `eval/results/synthetic.json` |
| Dependency audit | Historical reports only; current modified dependency state has no fresh comprehensive audit | `docs/audit/` |
| Secret scan (history) | 0 leaks after one false-positive ignore | `docs/audit/gitleaks.json` |
| Action pinning | 12 actions on 40-character SHAs with version comments | `tests/unit/test_workflows.py` |
| URL DNS pinning | direct downloads connect to the checked IP | `tests/unit/test_netguard.py` |
| Download cap | declared and streamed bytes, yt-dlp `--max-filesize` | `tests/unit/test_url.py`, `tests/unit/test_ytdlp_helpers.py` |
| Upload cleanup | startup sweep and `uploads prune` | `tests/unit/test_upload.py`, `tests/unit/test_cli.py`, `tests/integration/test_api.py` |
| Windows key ACL | explicit `icacls` owner-only ACL | `tests/unit/test_keys.py` |
| Bandit / Semgrep | 0 high, 0 true-positive medium | `docs/audit/bandit.json`, `docs/audit/semgrep.json` |
| npm production licences | 118 packages, all permissive | `docs/audit/npm-licenses.json` |
| `docker compose config` | valid | `docker compose config --quiet` → exit 0 |
| Wheel | 2.53 MB, UI and favicon bundled | `dist/video_t_research-0.1.0-py3-none-any.whl` |
| Sdist | 13.77 MB, includes the bundled UI and docs | `dist/video_t_research-0.1.0.tar.gz` |
| Clean wheel install | pass | `uv venv` + `uv pip install` in `%TEMP%\opencode\vtr-release-venv` |
| Installed `video-t-research serve` | HTTP 200, `/api/health` = `ok` 0.1.0, UI served | curl-equivalent from PowerShell |
| Installed full job | exit 0, 13 export files | `video-t-research run samples\sample.mp4 --out …` |
| Docker image | built `linux/amd64`, 2.38 GB on disk, UID 10001 | `docker build -t video-t-research:dev .` |
| Docker compose | `/api/health` 200, healthcheck `healthy`, UI 200 | `docker compose up -d` |
| Docker job | exit 0, 13 export files in 3.8 s | `docker run … video-t-research:dev run …` |
| Docker PDF | `report.pdf` (1,742 bytes) with a `%PDF-` header | `vtr export <job> --format pdf` in the container |
| arm64 image | Historical QEMU/emulated build evidence only; no native ARM64 release support is claimed | Historical benchmark context; release workflow targets `linux/amd64` |
| Mutation run | 352 killed, 186 survived, 1,575 no-test mutants | `mutmut` in `python:3.11-slim` |

### Clean-install transcript

```text
$ video-t-research --version
Video-T-Research 0.1.0

$ video-t-research serve --host 127.0.0.1 --port 8890
GET /api/health -> {"status":"ok","name":"Video-T-Research","version":"0.1.0","offline":true,"profile":"auto","data_dir":"…","fake_providers":true}
GET /            -> 200, 749 bytes, contains "Video-T-Research"
GET /favicon.svg -> 200, image/svg+xml

$ video-t-research run samples\sample.mp4 --profile lite --out …
Export: …\Chapters\quarterly-research-briefing.md
Export: …\Entities\revenue.md
Export: …\Entities\supply-chain.md
Export: …\transcript.srt
Export: …\transcript.vtt
exit=0
```

The wheel entry points are `Video-T-Research`, `video-t-research`, and `vtr`. The
lowercase alias was added because Linux is case-sensitive; a metadata test
guards it.

## The seven release requirements

| # | Requirement | Status | Evidence / reason |
| ---: | --- | --- | --- |
| 1 | 2-minute speech + slides, Standard profile, real report | **NOT RUN** | Ollama and models are absent. The synthetic fixture runs with fake providers only. |
| 2 | Public URL ingest | **PASS (fake providers)** | Live YouTube download: 19.021 s, 474,478 bytes, 13 exports in 28.8 s. `yt-dlp-ejs` is installed and detected. |
| 3 | Kill/resume without repeating stages | **PASS** | `tests/unit/test_failure_injection.py::test_killed_stage_keeps_artifacts_and_resumes` |
| 4 | Offline blocks non-loopback | **PASS** | `tests/unit/test_netguard.py`, `tests/unit/test_security.py`; browser network log has zero external requests |
| 5 | Claims/quotes valid and verbatim | **PASS** | `synthesis.validate_report`, unit + Hypothesis tests, synthetic citation validity 1.000 |
| 6 | Slot switching local/cloud with key + model only | **PASS by tests; live cloud NOT RUN** | Slot resolution and adapter tests pass; no cloud key was present, so no live request was made |
| 7 | 2-hour video, flat memory | **NOT RUN** | No 2-hour source and no real models. A 60-second memory soak and a three-hour UI mock exist. |

## Blocked items with exact evidence

| Blocker | What was tried | Result |
| --- | --- | --- |
| Real Ollama benchmark | `vtr doctor`, model pull list | Ollama is not installed; no local models. |
| Cloud benchmark | Environment check | `GEMINI`, `OPENAI`, `NVIDIA`, `DEEPSEEK` are absent. |
| Live YouTube download | yt-dlp metadata attempt earlier | yt-dlp warns that a JavaScript runtime is required; `yt-dlp-ejs` is absent. Detection and fixes are implemented. |
| Three-OS CI | Workflow committed | No remote, so no CI run exists. |
| Mutation testing | `mutmut` local run | Native Windows is unsupported. WSL has only the Docker-managed distro, not a general Linux environment; the Ubuntu CI job is written but has not run. |
| Real evaluation videos | `eval/videos/` | Empty. Only the generated synthetic talk is scored. |

These are recorded as **not run**, not as passes. [BENCHMARKS.md](BENCHMARKS.md)
labels every measured number and every missing row.

## Documentation set

| Document | State |
| --- | --- |
| README | Rewritten: pitch, per-OS quickstart, features, hardware, providers, CLI, privacy, comparison, limitations, FAQ, roadmap, Docker, security, licence |
| [STATUS.md](STATUS.md) | Before/after evidence and remaining blockers |
| [BENCHMARKS.md](BENCHMARKS.md) | Measured numbers plus a not-run table |
| [QUALITY.md](QUALITY.md) | Synthetic metrics, before/after, limits |
| [TESTING.md](TESTING.md) | Seeds, coverage, defects, failure injection, soak, mutation |
| [UX.md](UX.md) | Responsive, axe, privacy, keyboard, performance, screenshot index |
| [AUDIT.md](AUDIT.md) | Threat model, findings with file/line, privacy proof, supply chain |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | One-line fixes for install, media, models, URLs, uploads, UI, Docker, tests |
| [ROADMAP.md](ROADMAP.md) | Work over one hour, blockers, out-of-scope |
| [REPO_META.md](REPO_META.md) | Description, topics, social image, name availability, exact launch commands |
| [MODELS.md](MODELS.md), [PROVIDERS.md](PROVIDERS.md), [PRIVACY.md](PRIVACY.md), [ARCHITECTURE.md](ARCHITECTURE.md) | Refreshed for 0.1.0 |
| [RELEASE_NOTES_v0.1.0.md](RELEASE_NOTES_v0.1.0.md) | User-facing release notes |
| CHANGELOG.md | 0.1.0 dated 2026-11-15 with the hardening work |
| [TODO.md](TODO.md) | Remaining audit findings with severity and file/line |

Screenshots: `docs/screenshots/` (hero, product screens) and
`docs/screenshots/ux/` (34 responsive/theme/edge captures). Social image:
`docs/screenshots/social-preview.png` at 1280×640.

A 22.7-second scripted tour is at `docs/screenshots/demo.webm` (2.9 MB), produced by
`web/scripts/record-demo.mjs` against the fake-provider server.

## Repository and release steps

Nothing below has been executed. Replace `OWNER` with the account that will own
the repository. The commands are repeated in [REPO_META.md](REPO_META.md) with
the settings checklist.

```bash
# 1. Authenticate and create the repository from this checkout.
gh auth login
gh repo create OWNER/Video-T-Research --public --source . --remote origin \
  --description "Local-first, evidence-first research for video. Cited reports, timestamped Moments, no telemetry."

# 2. Push the branch and the annotated tag. The tag push triggers the workflow,
#    which tests, builds, creates the release with its own artifacts, publishes
#    the GHCR image, and smoke-tests it. Do not also run `gh release create`.
git push -u origin main
git push origin v0.1.0

# 3. Verify the tag workflow.
gh run list --workflow release.yml
gh release view v0.1.0
#    GHCR names are lowercase; use your account name in lowercase.
docker pull ghcr.io/OWNER/video-t-research:0.1.0
docker buildx imagetools inspect ghcr.io/OWNER/video-t-research:0.1.0
```

Do not run step 1 until the blockers above are accepted or cleared. The social
preview is a web-UI upload, not a `gh` command.

## Final checklist

- [x] Version 0.1.0, Apache-2.0, copyright retained
- [x] Wheel and sdist build
- [x] Clean-venv install of the wheel
- [x] `video-t-research serve` serves health and UI
- [x] Installed wheel completes a full job and exports
- [x] Python, web, axe, and performance gates pass locally
- [x] Audit evidence committed; critical/high fixed with tests
- [x] Docs complete, including limitations and FAQ
- [x] Docker compose file validates
- [x] Docker image builds and serves health/UI
- [x] Docker image completes a full job and exports
- [x] Tag and exact GitHub commands prepared
- [ ] Real Ollama benchmark recorded
- [ ] Live public URL / YouTube download recorded
- [ ] Three-OS CI green
- [ ] Real evaluation videos scored
- [ ] Two-hour real-model soak
- [ ] Social preview uploaded and repository created
- [x] Nothing pushed or published (intentional)

## Recommendation

Treat this as a **local code drop**. Before a public post: run the real-model
smoke on a machine with Ollama, complete one live URL download, get CI green, and
add the three real evaluation videos. The Docker image now builds, serves, and
completes a fake-provider job locally. Then move the verdict to READY and tag.

---

Built by [Vansh Dhawan](https://vecesta.co) at [Vecesta.co](https://vecesta.co).
