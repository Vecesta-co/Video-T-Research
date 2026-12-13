# Status: v0.1.0 inspection and after-state

> Phase A evidence report, followed by the after-state of the hardening pass.
> Every claim below was checked by running the command shown. "Verified" means
> the command completed and its output was inspected, not that the code looks
> plausible.
>
> - **Before:** 2026-11-13, commit `09d4967`.
> - **After:** 2026-11-16, either the final release commit or the commit named in
>   each row. The after-state section records what changed and what is still
>   blocked.

## After-state (2026-12-08)

### Current local v0.1.0 acceptance (2026-12-12)

Phase 4L freshly verified 350 Python tests passed (0 failed/skipped), key tests
10/10, mypy 53 source files, and the TypeScript/Vite production build. Browser
acceptance remains unverified: Phase 4C–4K produced no successful current-tree
browser run and Phase 4L did not attempt one. Workspace/MindMap behavior has
implementation and test coverage, not runtime browser confirmation. The
MindMap chunk still triggers Vite's large-chunk warning. Current dependencies
have no fresh comprehensive security audit; GitHub CI/release were not verified
end-to-end. Ruff whole-repository checks were obstructed by a diagnostic file
under `artifacts/phase4i/`; do not treat them as a clean current result. Mypy
passed via `python -m mypy`; its executable launcher failed.

The P0 and P1 gaps in section 4 were worked one commit at a time, each with a
regression test. This table is the short version; the evidence follows.

| Gap from section 4 | After-state | Evidence |
| --- | --- | --- |
| No real-model evidence | Still blocked: Ollama and models are absent, so no real-model number is claimed. The harness to produce it exists. | `scripts/smoke_real.py`; blocked rows in [BENCHMARKS.md](BENCHMARKS.md) |
| No quality measurement | Fixed. `eval/` generates a two-minute talk, scores a real pipeline run, and CI gates citation validity. | `eval/run.py`, `eval/results/synthetic.json`, [QUALITY.md](QUALITY.md) |
| yt-dlp/YouTube requirements | Fixed. Detection, runtime selection, `yt-dlp-ejs` check, opt-in cookies, redaction, and plain-language failure mapping. | `src/video_t_research/utils/ytdlp.py`, `tests/unit/test_ytdlp_helpers.py` |
| `doctor` not actionable | Fixed. Every warning has a one-line platform fix; the summary is honest about missing models. | `vtr doctor --json`, [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Release readiness not evidenced | Partly fixed. `docs/RELEASE_READINESS.md` exists with pass/fail evidence. Docker now builds, serves, and completes a job; CI remains blocked. | [RELEASE_READINESS.md](RELEASE_READINESS.md) |
| Accessibility/network tests missing | Fixed. axe WCAG 2.2 AA on 5 screens × 3 viewports × 2 themes, plus a zero-external-request assertion. | `web/e2e/quality.spec.ts`, [UX.md](UX.md) |
| Testing evidence thin | Fixed. Five random-order runs, Hypothesis properties, failure injection, mutation config, soak, 10 GB sparse upload. | [TESTING.md](TESTING.md) |
| Adversarial audit missing | Fixed. pip-audit, Trivy, Bandit, Semgrep, gitleaks, SBOM, npm licences, file/line findings. | [AUDIT.md](AUDIT.md), `docs/audit/` |
| Documentation incomplete | Fixed. Benchmarks, quality, testing, audit, UX, roadmap, troubleshooting, repo metadata, release readiness. | `docs/` |
| UX states unverified | Fixed. Empty, failed, long-title, RTL, keyboard-only, and 2,000-Moment states are browser-tested with screenshots. | `docs/screenshots/ux/`, [UX.md](UX.md) |

### Final gate

```text
$ .venv\Scripts\python.exe -m pytest -q
349 passed in 27.07s

$ .venv\Scripts\python.exe -m ruff check .
All checks passed!

$ .venv\Scripts\python.exe -m ruff format --check .
129 files already formatted

$ .venv\Scripts\python.exe -m mypy src
Success: no issues found in 53 source files

$ npm --prefix web run build
✓ built in ~5.4s

$ cd web; npx playwright test
14 passed (~2.5 min)
```

The suite runs with the PDF extra installed, so no test is skipped.

### What the after-state proves

- **Citations are verbatim.** Quotes must appear word-for-word in the cited
  Moment transcript. A paraphrase or fabricated quote is dropped.
  `synthesis.validate_report`, plus Hypothesis and unit tests.
- **The UI is local-only.** The browser test fails on any request outside the
  local origin, and the server sends `script-src 'self'` and `font-src 'self'`.
- **Long videos stay usable.** A 2,000-Moment, three-hour Workspace mounts 25
  cards, virtualizes off-screen cards, lazy-loads frames, and keeps every measured
  interaction under 100 ms.
- **Dependencies are clean.** No known Python or npm vulnerabilities after the
  KaTeX override; secret scans are clean; the SBOM and licence list are
  committed.
- **Failures stay explainable.** `doctor`, URL ingest, provider failures, and job
  errors map to plain language with a fix.
- **The container works without root or models.** Compose reports healthy, serves
  the SPA, and a fake-provider job exports 13 files as UID 10001.

### What the after-state still does not prove

These are the same honest limits as before, narrowed but not gone:

- No real Ollama, Gemini, OpenAI, NVIDIA, or DeepSeek call was made.
- No real YouTube video was downloaded end to end after the yt-dlp changes;
  extraction behaviour was unit-tested with mocked subprocess output.
- CI has never executed on GitHub, so the Ubuntu/macOS/Windows matrix is
  unverified.
- Mutation testing is configured but has not run locally; native Windows is
  unsupported.
- The full two-hour real-model soak has not run. Only the 60-second memory soak
  and a three-hour UI mock exist.
- Real-video quality has not been scored; `eval/videos/` needs user-supplied
  videos and ground truth.

Anything not measured is labelled **not run** in [BENCHMARKS.md](BENCHMARKS.md)
and treated as **NOT READY** in [RELEASE_READINESS.md](RELEASE_READINESS.md).

---

## Phase A snapshot (2026-11-13, before the hardening pass)

> The rest of this page is the original inspection. It is kept because the
> before/after contrast is evidence that the gaps were real, and because it names
> the commands that found them.

## Environment used for this report

| Item | Value |
| --- | --- |
| OS | Windows 10 (AMD64), 12 CPU cores, 8 GB RAM |
| Python | 3.11.9 (`.venv`, uv 0.13.7) |
| ffmpeg / ffprobe | 9.0.2-full_build (Gyan) on `PATH` |
| yt-dlp | 2026.10.26 (Python module) |
| Node | installed (`C:\Program Files\nodejs\node.exe`) |
| Deno / Bun / QuickJS | not installed |
| `yt-dlp-ejs` | not installed |
| Ollama | not installed |
| Cloud keys | none set (`GEMINI`, `OPENAI`, `NVIDIA`, `DEEPSEEK` all absent) |
| Docker | Docker Desktop 4.98.0, daemon running; image `video-t-research:dev` built |

## 1. Feature reality

| Feature | Status | Evidence |
| --- | --- | --- |
| Local file upload | **Verified** | `vtr run samples/sample.mp4` completed; upload API tests pass (`tests/unit/test_upload.py`, `tests/integration/test_api.py`). |
| URL ingest | **Partial** | Direct-media and yt-dlp paths exist and are tested offline (`tests/unit/test_url.py`, 20 tests). Live yt-dlp metadata extraction succeeded for a public YouTube URL, but yt-dlp printed: `No supported JavaScript runtime could be found... YouTube extraction without a JS runtime has been deprecated`. No JS-runtime, `yt-dlp-ejs`, cookie opt-in, or plain-language failure mapping is implemented yet. |
| Audio extraction | **Verified** | Pipeline log: `audio` stage completed; `tests/unit/test_audio.py` passes. |
| Frame extraction | **Verified** | Pipeline log: `frames Extracting frames`; 3 frames written to `status-exports/images/`. |
| Speech-to-text | **Verified with fakes; real model unverified** | `stt` stage produced 12 segments with `VTR_FAKE_PROVIDERS=1`. `faster-whisper` is not installed and no real model was run. |
| Moment Script | **Verified** | `moments Script ready (1 moments)`; `report.json.script` present. |
| Vision | **Verified with fakes; real model unverified** | `vision Vision ready (1 described, 0 skipped)`. Ollama is not installed. |
| Synthesis and report | **Verified** | `synthesize Research report ready`; `report.json` contains title, TLDR, summary, chapters, claims, quotes. |
| Search and chat with citations | **Verified** | `tests/unit/test_qa.py` and `tests/integration/test_api.py` assert citations resolve to existing Moments. No UI session was run against a real model. |
| Exports | **Verified** | `vtr run ... --out status-exports` wrote `report.md`, `images/`, `report.html`, `report.json`, `index.md`, `Chapters/`, `Entities/`, `transcript.srt`, `transcript.vtt`. PDF is implemented but skipped because `fpdf2` is not installed (`1 skipped`). |
| Resume after kill | **Verified by test** | `tests/unit/test_failure_injection.py::test_killed_stage_keeps_artifacts_and_resumes` passes; orchestrator reuses existing artifacts. |
| Offline mode | **Verified** | Defaults to `offline=True`; `tests/unit/test_netguard.py` and `tests/unit/test_security.py` prove non-loopback hosts are rejected before bytes leave. `vtr doctor` printed `offline=on`. |
| Provider slots (Ollama, OpenAI-compatible, Gemini) | **Verified by tests; live cloud unverified** | Adapters and slot resolution tests pass (`tests/unit/test_registry.py`, `test_provider_adapters.py`). No key and no Ollama on this machine, so no live call was possible. |
| `doctor` | **Verified, but not fully actionable** | Output is shown below. It detects ffmpeg, yt-dlp, Ollama, hardware, profile, and models. It does **not** detect the JS runtime, `yt-dlp-ejs`, cookies, or outdated yt-dlp, and it prints "Doctor is happy" while Ollama and the speech extra are missing. |
| Web screens: Home, Processing, Workspace, Settings, Library | **Verified by Playwright** | `web/e2e/smoke.spec.ts` covers upload, processing, report, evidence, chat, mind map, library, settings, theme; 2 projects pass. Screenshots exist in `docs/screenshots/`. No axe/WCAG or network-log assertion yet. |

### Commands and outputs

```text
$ .venv\Scripts\python.exe -m pytest -q
281 passed, 1 skipped, 1 warning in 15.46s

$ .venv\Scripts\python.exe -m ruff check .
All checks passed!

$ .venv\Scripts\python.exe -m ruff format --check .
108 files already formatted

$ .venv\Scripts\python.exe -m mypy src
Success: no issues found in 52 source files

$ npm --prefix web run build
✓ built in 7.22s
(!) Some chunks are larger than 500 kB after minification
```

Coverage (full suite):

```text
TOTAL   6979 statements   1175 missing   2062 branches   384 partial   80%
```

## 2. Failures, stubs, dead code, large files

- **Failing tests:** none.
- **Lint / format / type errors:** none.
- **TODO/FIXME/`NotImplementedError` in `src/`:** none found
  (`Select-String` over every `.py` file returned no matches).
- **Dead code:** no automated dead-code scan was run; no obvious unreferenced
  modules were found by import inspection. This remains a P2 item.
- **Files over 600 lines** (Python, source only):

  | Lines | File |
  | ---: | --- |
  | 986 | `src/video_t_research/server/routes.py` |
  | 961 | `src/video_t_research/synthesis.py` |
  | 851 | `src/video_t_research/export.py` |
  | 668 | `src/video_t_research/store/index.py` |
  | 645 | `src/video_t_research/pipeline/orchestrator.py` |

  These are cohesive but should be split when touched; not a release blocker.

- **Bundled JS chunk:** 1,419 kB minified (447 kB gzip), above Vite's 500 kB
  warning. Not a correctness bug, but a P2 performance item.

## 3. Documentation vs. code

| Claim | Reality |
| --- | --- |
| README: "public `http(s)` URLs through yt-dlp" | Works only when yt-dlp can extract the page. Recent YouTube extraction needs a JS runtime and `yt-dlp-ejs`; neither is detected or documented in `doctor`. |
| README: "Doctor is happy" implied when tools are usable | `doctor` says "Doctor is happy" even with Ollama and faster-whisper missing. Misleading. |
| README: "No hidden network calls... `doctor` go[es] through the offline guard" | True. |
| README: "The UI is keyboard navigable" | Basic keyboard use exists, but there is no documented shortcut list, no help dialog, and no keyboard-only test. |
| README: "Every job has plain JSON artifacts..." | True for completed jobs. |
| README points at `docs/TODO.md` for the audit | `docs/AUDIT.md` does not exist; the audit is only summarised in TODO. |
| README "What works today" lists PDF | PDF is optional and skipped without `fpdf2`; README does say "optional PDF". Accurate. |
| `CLAUDE.md` says export formats are still remaining | Stale: all formats are implemented. |
| `docs/PLAN.md` status says v0.1 implementation | Mostly accurate; no benchmark or quality numbers exist yet. |

## 4. Prioritised gaps

### P0 — blocks release

1. **No real-model end-to-end evidence.** Ollama is not installed, no local
   models are present, and no cloud key is set. The Standard-profile 2-minute
   report, real URL ingest, and slot-switching requirements are therefore
   unproven on this machine. `docs/BENCHMARKS.md` does not exist.
2. **No quality measurement.** `eval/`, `docs/QUALITY.md`, and a citation-validity
   CI gate do not exist. The product's central promise (valid, verbatim
   citations) has unit coverage but no measured end-to-end number.
3. **yt-dlp/YouTube requirements are not implemented.** No JS-runtime detection,
   no `yt-dlp-ejs` detection, no plain-language failure mapping, no opt-in
   browser-cookie setting. Recent yt-dlp emits a deprecation warning today.
4. **`doctor` is not fully actionable.** It does not give a one-line fix for
   every problem and can report "happy" on a machine that cannot run a real job.
5. **Release readiness is not evidenced.** `docs/RELEASE_READINESS.md` does not
   exist; CI has never run on three operating systems; the Docker image has never
   been built or run.

### P1 — should fix before v0.1.0

6. **Accessibility and network-safety tests are missing.** No axe scan, no
   WCAG AA contrast check, no Playwright assertion that the app makes zero
   non-localhost requests and loads no external font/script.
7. **Testing evidence is thin.** `docs/TESTING.md` does not exist; the suite has
   not been run five times in random order; `pytest-randomly`, Hypothesis, and
   mutmut are not installed or configured.
8. **Adversarial audit is not a standalone artifact.** `docs/AUDIT.md` is
   missing; pip-audit/bandit/gitleaks/SBOM/trivy evidence is missing.
9. **Documentation set is incomplete.** Missing: `docs/BENCHMARKS.md`,
   `docs/QUALITY.md`, `docs/TESTING.md`, `docs/AUDIT.md`, `docs/ROADMAP.md`,
   `docs/RELEASE_READINESS.md`, `docs/REPO_META.md`, troubleshooting page.
10. **UX states are unverified.** No-model first run, provider unreachable,
    failed-stage retry, cancel, resume, offline indicator, empty library, long
    titles, RTL/non-English, and 2,000-Moment virtualisation have no browser
    test or screenshot evidence.

### P2 — later

11. Split the five files over 600 lines; add a dead-code scan.
12. Code-split the 1.4 MB web bundle; lazy-load charts and markmap.
13. Add rate limiting (the upload-session garbage collector now ships as
    `vtr uploads prune` and a startup sweep).
14. Add cross-video collections, cloud STT, and diarization (roadmap).

## 5. What this report does not prove

- No real Ollama, Gemini, OpenAI, or NVIDIA call was made.
- No public video was fully downloaded and processed; only metadata extraction
  was attempted.
- CI has not run on GitHub.
- The 2-hour soak has only been exercised for 60 seconds previously; the full
  run is opt-in.

These are recorded again in `docs/RELEASE_READINESS.md`.
